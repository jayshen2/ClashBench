"""Unit and integration tests for ClashBench."""

from __future__ import annotations

import asyncio
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from clashbench.clash_source import discover_clash_profiles, load_clash_profile
from clashbench.config import AppConfig, load_config, save_config
from clashbench.engine import BenchmarkEngine, NodeBenchmarkResult, RunOptions
from clashbench.exporter import (
    FilterCriteria,
    export_clash_yaml,
    export_csv,
    export_html_report,
    filter_and_sort_results,
    format_node_name,
)
from clashbench.purity.base import PurityResult
from clashbench.purity.cache import PurityCache
from clashbench.purity.cleanip import _parse_cleanip_payload
from clashbench.purity.extra_providers import (
    parse_abuseipdb_payload,
    parse_ip2location_payload,
    parse_ip_api_entry,
    parse_ipquery_payload,
    parse_proxycheck_entry,
    parse_vpnapi_payload,
)
from clashbench.purity import create_purity_provider
from clashbench.web.app import create_app


def test_config_roundtrip(tmp_path: Path):
    p = tmp_path / "config.yaml"
    cfg = AppConfig()
    cfg.purity.cleanip_api_key = "cip_test_123"
    save_config(cfg, p)
    loaded = load_config(p)
    assert loaded.purity.cleanip_api_key == "cip_test_123"
    assert loaded.purity.provider == "ippure"
    assert len(loaded.speedtest.providers) >= 5


def test_cleanip_parser():
    sample = {
        "ok": True,
        "ip": "8.8.8.8",
        "ip_version": "IPv4",
        "location": {"country": "United States", "country_code": "US", "region": "California", "city": "Mountain View"},
        "asn": {"number": 15169, "name": "Google LLC", "type": "hosting"},
        "ip_type": {"origin": "native", "origin_label": "Native", "usage": "residential", "usage_label": "Residential"},
        "score": {"value": 92, "grade": "A"},
        "risk": {"proxy": False, "vpn": False, "threat_intel": True},
    }
    res = _parse_cleanip_payload("8.8.8.8", sample)
    assert res.ok is True
    assert res.purity_score == 92
    assert res.risk_score == 8
    assert res.grade == "A"
    assert res.is_residential is True
    assert res.is_native is True
    assert res.ip_type == "原生住宅"
    assert "威胁情报" in res.risk_flags


def test_extra_purity_parsers_and_factory():
    # IPQuery
    r_iq = parse_ipquery_payload(
        "1.1.1.1",
        {
            "ip": "1.1.1.1",
            "isp": {"asn": "AS13335", "org": "Cloudflare, Inc."},
            "location": {"country": "Australia", "country_code": "AU", "city": "Brisbane"},
            "risk": {"is_mobile": False, "is_vpn": False, "is_tor": False, "is_proxy": False, "is_datacenter": True, "risk_score": 25},
        },
    )
    assert r_iq.ok and r_iq.risk_score == 25 and r_iq.purity_score == 75 and r_iq.ip_type == "机房IP"

    # ProxyCheck
    r_pc = parse_proxycheck_entry(
        "2.2.2.2",
        {"asn": "AS7922", "provider": "Comcast", "country": "United States", "isocode": "US", "city": "Boston", "proxy": "no", "type": "Residential", "risk": 5},
    )
    assert r_pc.ok and r_pc.is_residential is True and r_pc.risk_score == 5 and r_pc.ip_type == "住宅IP"

    # ip-api
    r_ia = parse_ip_api_entry(
        "8.8.8.8",
        {"status": "success", "country": "美国", "countryCode": "US", "city": "Ashburn", "isp": "Google", "as": "AS15169 Google", "mobile": False, "proxy": True, "hosting": True, "query": "8.8.8.8"},
    )
    assert r_ia.ok and r_ia.is_residential is False and r_ia.risk_score == 80 and "代理/VPN" in r_ia.risk_flags

    # IP2Location
    r_i2 = parse_ip2location_payload(
        "8.8.8.8",
        {"ip": "8.8.8.8", "country_code": "US", "country_name": "United States", "city_name": "Mountain View", "asn": "15169", "as": "Google LLC", "is_proxy": False},
    )
    assert r_i2.ok and r_i2.asn == "AS15169" and r_i2.risk_score == 10

    # AbuseIPDB
    r_ab = parse_abuseipdb_payload(
        "9.9.9.9",
        {"data": {"ipAddress": "9.9.9.9", "abuseConfidenceScore": 12, "countryCode": "US", "usageType": "Fixed Line ISP", "isp": "AT&T", "isTor": False, "totalReports": 2}},
    )
    assert r_ab.ok and r_ab.is_residential is True and r_ab.risk_score == 12 and "举报2次" in r_ab.risk_flags

    # vpnapi
    r_vp = parse_vpnapi_payload(
        "3.3.3.3",
        {"ip": "3.3.3.3", "security": {"vpn": True, "proxy": False, "tor": False, "relay": False}, "location": {"country": "Japan", "country_code": "JP", "city": "Tokyo"}, "network": {"autonomous_system_number": "AS24940", "autonomous_system_organization": "Hetzner"}},
    )
    assert r_vp.ok and r_vp.is_residential is False and "VPN" in r_vp.risk_flags and r_vp.risk_score == 45

    # Factory instantiates every registered provider cleanly
    cfg = AppConfig()
    for name in ("cleanip", "ippure", "ipquery", "proxycheck", "ip_api", "ip2location", "ipapi_is", "abuseipdb", "vpnapi", "custom"):
        prov = create_purity_provider(cfg.purity, name)
        assert prov.name == name


def test_live_free_purity_providers():
    """Live smoke test verifying all new zero-key free purity providers return valid normalized data."""
    cfg = AppConfig()

    async def _run():
        out = {}
        for name in ("ipquery", "proxycheck", "ip_api", "ip2location"):
            prov = create_purity_provider(cfg.purity, name)
            res = await prov.check_batch(["1.1.1.1", "8.8.8.8"])
            out[name] = res
        return out

    results = asyncio.run(_run())
    for name, res_map in results.items():
        assert "1.1.1.1" in res_map and res_map["1.1.1.1"].ok, f"{name} failed: {res_map}"
        assert res_map["1.1.1.1"].country_code != ""
        assert res_map["1.1.1.1"].purity_score is not None
        assert res_map["1.1.1.1"].risk_score is not None


def test_purity_cache_roundtrip(tmp_path: Path):
    cache = PurityCache(tmp_path / "cache.db")
    pr = PurityResult(ok=True, provider="cleanip", ip="1.2.3.4", purity_score=88, risk_score=12, grade="A", country_code="US")
    cache.set("cleanip", "1.2.3.4", pr)
    hit = cache.get("cleanip", "1.2.3.4", ttl_hours=24)
    assert hit is not None
    assert hit.cached is True
    assert hit.purity_score == 88
    assert cache.stats()["cleanip"] == 1
    assert cache.clear("cleanip") == 1


def test_filter_rename_and_exporters(tmp_path: Path):
    sample_yaml = tmp_path / "sub.yaml"
    sample_yaml.write_text(
        yaml.safe_dump(
            {
                "mixed-port": 7890,
                "proxies": [
                    {"name": "Node-A", "type": "anytls", "server": "a.example.com", "port": 443, "password": "pw1"},
                    {"name": "Node-B", "type": "ss", "server": "b.example.com", "port": 8388, "cipher": "aes-256-gcm", "password": "pw2"},
                ],
                "proxy-groups": [
                    {"name": "PROXY", "type": "select", "proxies": ["Node-A", "Node-B", "DIRECT"]},
                ],
                "rules": ["MATCH,PROXY"],
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    loaded = load_clash_profile(str(sample_yaml))
    res_list = [
        NodeBenchmarkResult(
            index=1, name="Node-A", protocol="anytls", server="a.example.com", port=443,
            alive=True, latency_ms=42.3, avg_mb_s=25.4, peak_mb_s=31.0,
            exit_ip="1.2.3.4", flag="🇺🇸", country="United States", country_code="US",
            ip_type="原生住宅", purity_score=90, risk_score=10, grade="A", is_residential=True, is_broadcast=False,
        ),
        NodeBenchmarkResult(
            index=2, name="Node-B", protocol="ss", server="b.example.com", port=8388,
            alive=True, latency_ms=320.0, avg_mb_s=1.2, peak_mb_s=2.0,
            exit_ip="5.6.7.8", flag="🇸🇬", country="Singapore", country_code="SG",
            ip_type="机房IP", purity_score=40, risk_score=60, grade="D", is_residential=False, is_broadcast=True,
        ),
    ]
    matched = filter_and_sort_results(
        res_list,
        FilterCriteria(min_speed_mb_s=5.0, max_risk_score=30, residential_only=True),
    )
    assert len(matched) == 1
    assert matched[0].name == "Node-A"

    renamed = format_node_name("{flag} {name} | {speed} | {ip_type} | 风险{risk}", matched[0], 1)
    assert renamed == "🇺🇸 Node-A | 25.4MB/s | 原生住宅 | 风险10"

    out_yaml = export_clash_yaml(loaded, matched)
    parsed = yaml.safe_load(out_yaml)
    assert len(parsed["proxies"]) == 1
    assert parsed["proxies"][0]["name"] == renamed
    assert parsed["proxies"][0]["type"] == "anytls"
    assert parsed["proxies"][0]["password"] == "pw1"
    # Original group keeps renamed Node-A and DIRECT, drops filtered Node-B
    proxy_grp = next(g for g in parsed["proxy-groups"] if g["name"] == "PROXY")
    assert proxy_grp["proxies"] == [renamed, "DIRECT"]

    csv_data = export_csv(matched)
    assert b"Node-A" in csv_data
    html_data = export_html_report("TestSub", matched)
    assert "Node-A" in html_data


def test_web_api_basic(tmp_path: Path):
    app = create_app(config_path=tmp_path / "config.yaml")
    client = TestClient(app)
    r = client.get("/")
    assert r.status_code == 200
    assert "ClashBench" in r.text

    r_prof = client.get("/api/profiles")
    assert r_prof.status_code == 200
    data = r_prof.json()
    assert "profiles" in data

    r_cfg = client.get("/api/config")
    assert r_cfg.status_code == 200
    assert r_cfg.json()["purity"]["provider"] == "ippure"

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["app"] == "ClashBench"

    # Test YAML upload API (works even without Clash Verge installed)
    sample = yaml.safe_dump(
        {"proxies": [{"name": "Test'Node \"1\" \\A", "type": "ss", "server": "1.2.3.4", "port": 8388, "cipher": "aes-256-gcm", "password": "pw"}]},
        allow_unicode=True,
    )
    r_up = client.post("/api/profiles/upload", json={"filename": "unit_test_upload.yaml", "content": sample})
    assert r_up.status_code == 200
    assert r_up.json()["proxy_count"] == 1
    # Clean up uploaded test file
    uploaded_path = Path(r_up.json()["profile"]["path"])
    uploaded_path.unlink(missing_ok=True)


def test_live_e2e_active_clash_profile(tmp_path: Path):
    """Live smoke test against 2 nodes of the currently active Clash Verge subscription."""
    cfg = AppConfig()
    profiles = discover_clash_profiles(cfg.clash_data_dir)
    if not profiles:
        return  # Skip gracefully if no Clash profile exists on test machine

    active = profiles[0]
    loaded = load_clash_profile(active.path, profile_info=active)
    assert len(loaded.proxies) > 0

    # Use quick 10MB Cloudflare provider (capped at 3s) for fast smoke test
    cfg.probe_concurrency = 2
    cfg.speedtest.download_concurrency = 1
    cfg.speedtest.providers[1].duration_sec = 2.5
    cfg.speedtest.providers[1].max_bytes = 4 * 1024 * 1024

    engine = BenchmarkEngine(data_dir=tmp_path / "data")
    sample_names = [p["name"] for p in loaded.proxies[:2]]
    opts = RunOptions(
        profile_path=active.path,
        node_names=sample_names,
        run_speedtest=True,
        run_purity=True,
        run_unlock=False,
        speedtest_provider="cloudflare_10m",
        purity_provider="cleanip",  # Will auto-fallback to IPPure since no API key set in temp cfg
    )
    results = asyncio.run(engine.run(cfg, loaded, opts))
    assert len(results) == len(sample_names)
    alive = [r for r in results if r.alive]
    assert len(alive) >= 1, f"Expected at least 1 alive node, got: {results}"
    first = alive[0]
    assert first.latency_ms is not None and first.latency_ms > 0
    assert first.exit_ip != ""
    assert first.purity_score is not None
    assert first.risk_score is not None
    assert first.avg_mb_s > 0
    # Verify YAML export from real run results parses cleanly
    exported_yaml = export_clash_yaml(loaded, alive)
    parsed = yaml.safe_load(exported_yaml)
    assert len(parsed["proxies"]) == len(alive)
