"""Filtering, smart node renaming, and Clash YAML / CSV / HTML report exporters."""

from __future__ import annotations

import copy
import csv
import html
import io
import time
from dataclasses import dataclass, field
from typing import Any

import yaml

from clashbench.clash_source import LoadedProfile
from clashbench.engine import NodeBenchmarkResult

BUILTIN_CLASH_TARGETS = {"DIRECT", "REJECT", "REJECT-DROP", "PASS", "COMPATIBLE"}


@dataclass
class FilterCriteria:
    alive_only: bool = True
    min_speed_mb_s: float = 0.0
    max_latency_ms: int = 0
    max_risk_score: int = 100
    min_purity_score: int = 0
    residential_only: bool = False
    exclude_broadcast: bool = False
    countries: list[str] = field(default_factory=list)
    keyword: str = ""
    selected_names: list[str] = field(default_factory=list)
    sort_by: str = "speed_desc"  # speed_desc | latency_asc | risk_asc | purity_desc | original


def filter_and_sort_results(
    results: list[NodeBenchmarkResult],
    criteria: FilterCriteria,
) -> list[NodeBenchmarkResult]:
    """Filter benchmark results according to user criteria and return sorted matches."""
    wanted_names = set(criteria.selected_names) if criteria.selected_names else None
    wanted_countries = {c.strip().upper() for c in criteria.countries if c.strip()}
    kw = criteria.keyword.strip().lower()

    matched: list[NodeBenchmarkResult] = []
    for r in results:
        if wanted_names is not None and r.name not in wanted_names:
            continue
        if criteria.alive_only and not r.alive:
            continue
        if criteria.min_speed_mb_s > 0 and r.avg_mb_s < criteria.min_speed_mb_s:
            continue
        if criteria.max_latency_ms > 0:
            if r.latency_ms is None or r.latency_ms > criteria.max_latency_ms:
                continue
        if criteria.max_risk_score < 100:
            if r.risk_score is None or r.risk_score > criteria.max_risk_score:
                continue
        if criteria.min_purity_score > 0:
            if r.purity_score is None or r.purity_score < criteria.min_purity_score:
                continue
        if criteria.residential_only and r.is_residential is not True:
            continue
        if criteria.exclude_broadcast and r.is_broadcast is True:
            continue
        if wanted_countries and (r.country_code or "").upper() not in wanted_countries:
            continue
        if kw:
            haystack = f"{r.name} {r.country} {r.country_code} {r.city} {r.ip_type} {r.org} {r.exit_ip}".lower()
            if kw not in haystack:
                continue
        matched.append(r)

    if criteria.sort_by == "speed_desc":
        matched.sort(key=lambda r: (-r.avg_mb_s, r.latency_ms if r.latency_ms is not None else 99999.0))
    elif criteria.sort_by == "latency_asc":
        matched.sort(key=lambda r: (r.latency_ms if r.latency_ms is not None else 99999.0, -r.avg_mb_s))
    elif criteria.sort_by == "risk_asc":
        matched.sort(key=lambda r: (r.risk_score if r.risk_score is not None else 999, -r.avg_mb_s))
    elif criteria.sort_by == "purity_desc":
        matched.sort(key=lambda r: (-(r.purity_score if r.purity_score is not None else -1), -r.avg_mb_s))
    else:
        matched.sort(key=lambda r: r.index)

    return matched


def format_node_name(
    template: str,
    res: NodeBenchmarkResult,
    seq: int,
) -> str:
    """Format renamed Clash node using user template placeholders."""
    tpl = (template or "").strip()
    if not tpl:
        return res.name

    values = {
        "flag": res.flag or "🌐",
        "cc": res.country_code or "XX",
        "country": res.country or res.country_code or "未知",
        "city": res.city or "",
        "name": res.name,
        "index": f"{seq:02d}",
        "speed": f"{res.avg_mb_s:.1f}MB/s" if res.avg_mb_s > 0 else "0MB/s",
        "peak": f"{res.peak_mb_s:.1f}MB/s" if res.peak_mb_s > 0 else "0MB/s",
        "latency": f"{int(round(res.latency_ms))}ms" if res.latency_ms is not None else "-",
        "ip_type": res.ip_type or "未知",
        "risk": str(res.risk_score) if res.risk_score is not None else "-",
        "purity": str(res.purity_score) if res.purity_score is not None else "-",
        "grade": res.grade or "-",
        "ip": res.exit_ip or "-",
        "asn": res.asn or "-",
    }

    class _SafeDict(dict):
        def __missing__(self, key):
            return "{" + key + "}"

    formatted = tpl.format_map(_SafeDict(values))
    # Clean up empty separators cleanly
    formatted = " ".join(formatted.split())
    return formatted or res.name


def export_clash_yaml(
    profile: LoadedProfile,
    matched_results: list[NodeBenchmarkResult],
    rename_template: str = "{flag} {name} | {speed} | {ip_type} | 风险{risk}",
    keep_original_groups: bool = True,
    add_filtered_group: bool = True,
    filtered_group_name: str = "🏆 优选节点",
) -> str:
    """Generate a valid Clash / Mihomo YAML with filtered & renamed nodes."""
    proxy_by_name = {p["name"]: p for p in profile.proxies}
    new_proxies: list[dict[str, Any]] = []
    rename_map: dict[str, str] = {}
    used_names: set[str] = set()

    for seq, res in enumerate(matched_results, start=1):
        orig = proxy_by_name.get(res.name)
        if not orig:
            continue
        new_name = format_node_name(rename_template, res, seq)
        base_name = new_name
        dup = 2
        while new_name in used_names:
            new_name = f"{base_name} #{dup}"
            dup += 1
        used_names.add(new_name)
        rename_map[res.name] = new_name

        node_copy = copy.deepcopy(orig)
        node_copy["name"] = new_name
        new_proxies.append(node_copy)

    new_proxy_names = [p["name"] for p in new_proxies]

    # Clone base config preserving dns, rules, rule-providers, tun, etc.
    out_cfg = copy.deepcopy(profile.raw_config)
    out_cfg["proxies"] = new_proxies

    raw_groups = out_cfg.get("proxy-groups")
    new_groups: list[dict[str, Any]] = []

    if add_filtered_group and new_proxy_names:
        new_groups.append(
            {
                "name": filtered_group_name,
                "type": "select",
                "proxies": list(new_proxy_names),
            }
        )
        new_groups.append(
            {
                "name": f"⚡ {filtered_group_name}自动测速",
                "type": "url-test",
                "url": "https://www.gstatic.com/generate_204",
                "interval": 300,
                "tolerance": 50,
                "proxies": list(new_proxy_names),
            }
        )

    if keep_original_groups and isinstance(raw_groups, list):
        group_names = {
            str(g.get("name"))
            for g in raw_groups
            if isinstance(g, dict) and g.get("name")
        }
        group_names.update(g["name"] for g in new_groups)

        for grp in raw_groups:
            if not isinstance(grp, dict):
                continue
            gcopy = copy.deepcopy(grp)
            if isinstance(gcopy.get("proxies"), list):
                updated_refs: list[str] = []
                for ref in gcopy["proxies"]:
                    ref_str = str(ref)
                    if ref_str in rename_map:
                        updated_refs.append(rename_map[ref_str])
                    elif ref_str in BUILTIN_CLASH_TARGETS or ref_str in group_names:
                        updated_refs.append(ref_str)
                # Ensure non-empty group so mihomo never rejects the YAML
                if not updated_refs and not gcopy.get("use"):
                    updated_refs = [filtered_group_name] if (add_filtered_group and new_proxy_names) else ["DIRECT"]
                gcopy["proxies"] = updated_refs
            new_groups.append(gcopy)
    elif not new_groups:
        new_groups.append(
            {
                "name": "PROXY",
                "type": "select",
                "proxies": new_proxy_names or ["DIRECT"],
            }
        )

    out_cfg["proxy-groups"] = new_groups

    header = (
        f"# Exported by ClashBench at {time.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"# Source: {profile.info.name} | Exported Nodes: {len(new_proxies)} / {len(profile.proxies)}\n"
    )
    return header + yaml.safe_dump(out_cfg, allow_unicode=True, sort_keys=False)


def export_csv(results: list[NodeBenchmarkResult]) -> bytes:
    """Export benchmark results as UTF-8-SIG CSV (Excel friendly on Windows)."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "序号",
            "节点名称",
            "协议",
            "存活",
            "延迟(ms)",
            "平均速度(MB/s)",
            "峰值速度(MB/s)",
            "出口IP",
            "国家/地区",
            "城市",
            "IP类型",
            "纯净分(0-100)",
            "风险分(0-100)",
            "等级",
            "ASN",
            "运营商/组织",
            "风险标签",
            "检测源",
            "解锁信息",
            "错误信息",
        ]
    )
    for r in results:
        unlock_str = " / ".join(f"{k}:{v}" for k, v in (r.unlocks or {}).items())
        writer.writerow(
            [
                r.index,
                r.name,
                r.protocol,
                "是" if r.alive else "否",
                r.latency_ms if r.latency_ms is not None else "",
                r.avg_mb_s,
                r.peak_mb_s,
                r.exit_ip,
                f"{r.country_code} {r.country}".strip(),
                r.city,
                r.ip_type,
                r.purity_score if r.purity_score is not None else "",
                r.risk_score if r.risk_score is not None else "",
                r.grade,
                r.asn,
                r.org,
                ", ".join(r.risk_flags),
                r.purity_provider,
                unlock_str,
                r.error or r.purity_error or r.speed_error,
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


def export_html_report(profile_name: str, results: list[NodeBenchmarkResult]) -> str:
    """Export a standalone dark-theme HTML report."""
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    alive = sum(1 for r in results if r.alive)
    rows_html: list[str] = []
    for r in results:
        lat = f"{r.latency_ms:.0f} ms" if r.latency_ms is not None else "-"
        spd = f"{r.avg_mb_s:.2f} MB/s" if r.avg_mb_s > 0 else "-"
        pk = f"{r.peak_mb_s:.2f}" if r.peak_mb_s > 0 else "-"
        risk = str(r.risk_score) if r.risk_score is not None else "-"
        purity = f"{r.purity_score} ({r.grade})" if r.purity_score is not None else "-"
        loc = f"{r.flag} {r.country_code} {r.city}".strip()
        flags = ", ".join(r.risk_flags) if r.risk_flags else "-"
        status_cls = "ok" if r.alive else "dead"
        rows_html.append(
            f"<tr class='{status_cls}'>"
            f"<td>{r.index}</td>"
            f"<td><strong>{html.escape(r.name)}</strong><br><small>{html.escape(r.protocol)}</small></td>"
            f"<td>{lat}</td>"
            f"<td><strong>{spd}</strong><br><small>峰值 {pk}</small></td>"
            f"<td><code>{html.escape(r.exit_ip or '-')}</code></td>"
            f"<td>{html.escape(loc)}</td>"
            f"<td>{html.escape(r.ip_type)}</td>"
            f"<td>{html.escape(purity)}</td>"
            f"<td>{html.escape(risk)}</td>"
            f"<td><small>{html.escape(r.asn)} {html.escape(r.org)}</small></td>"
            f"<td><small>{html.escape(flags)}</small></td>"
            f"<td><small>{html.escape(r.purity_provider or '-')}</small></td>"
            f"</tr>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>ClashBench 节点测速与纯净度报告 - {html.escape(profile_name)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:24px; }}
  h1 {{ margin:0 0 8px; font-size:22px; }}
  .meta {{ color:#94a3b8; margin-bottom:18px; font-size:13px; }}
  table {{ width:100%; border-collapse:collapse; background:#1e293b; border-radius:10px; overflow:hidden; font-size:13px; }}
  th, td {{ padding:10px 12px; text-align:left; border-bottom:1px solid #334155; }}
  th {{ background:#0b1220; color:#93c5fd; font-weight:600; }}
  tr.dead {{ opacity:0.5; }}
  code {{ background:#0f172a; padding:2px 6px; border-radius:4px; font-size:12px; }}
  small {{ color:#94a3b8; }}
</style>
</head>
<body>
  <h1>ClashBench 节点检测报告</h1>
  <div class="meta">订阅来源：{html.escape(profile_name)} | 生成时间：{ts} | 导出节点数：{len(results)}（存活 {alive}）</div>
  <table>
    <thead>
      <tr>
        <th>#</th><th>节点</th><th>延迟</th><th>下载速度</th><th>出口IP</th><th>地区</th>
        <th>IP类型</th><th>纯净分</th><th>风险分</th><th>ASN / 运营商</th><th>风险标签</th><th>检测源</th>
      </tr>
    </thead>
    <tbody>
      {"".join(rows_html)}
    </tbody>
  </table>
</body>
</html>"""
