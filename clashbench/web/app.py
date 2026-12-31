"""FastAPI web server + SSE live stream for ClashBench."""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from clashbench import __version__
from clashbench.clash_source import discover_clash_profiles, load_clash_profile
from clashbench.config import (
    AppConfig,
    BUNDLE_DIR,
    CustomPurityConfig,
    DEFAULT_CONFIG_PATH,
    ExportConfig,
    PurityConfig,
    SpeedtestConfig,
    SpeedtestProviderConfig,
    UnlockConfig,
    load_config,
    save_config,
)
from clashbench.engine import BenchmarkEngine, RunOptions
from clashbench.exporter import (
    FilterCriteria,
    export_clash_yaml,
    export_csv,
    export_html_report,
    filter_and_sort_results,
    format_node_name,
)

STATIC_DIR = BUNDLE_DIR / "clashbench" / "web" / "static"


class EventBroadcaster:
    """Simple fan-out broadcaster for SSE subscribers."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=500)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    async def publish(self, event: dict[str, Any]) -> None:
        dead: list[asyncio.Queue[dict[str, Any]]] = []
        for q in list(self._subscribers):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except Exception:
                    dead.append(q)
            except Exception:
                dead.append(q)
        for q in dead:
            self._subscribers.discard(q)


class RunRequest(BaseModel):
    profile_path: str = ""
    node_names: list[str] | None = None
    run_speedtest: bool | None = None
    run_purity: bool | None = None
    run_unlock: bool | None = None
    speedtest_provider: str | None = None
    purity_provider: str | None = None
    bypass_cache: bool = False
    skip_high_latency: bool | None = None
    max_latency_threshold_ms: int | None = None


class ProfileUploadRequest(BaseModel):
    filename: str = "imported.yaml"
    content: str


class ProfileUrlImportRequest(BaseModel):
    url: str
    name: str = ""


class ExportRequest(BaseModel):
    profile_path: str = ""
    alive_only: bool = True
    min_speed_mb_s: float = 0.0
    max_latency_ms: int = 0
    max_risk_score: int = 100
    min_purity_score: int = 0
    residential_only: bool = False
    exclude_broadcast: bool = False
    countries: list[str] = Field(default_factory=list)
    keyword: str = ""
    selected_names: list[str] = Field(default_factory=list)
    sort_by: str = "speed_desc"
    rename_template: str = "{flag} {name} | {speed} | {ip_type} | 风险{risk}"
    keep_original_groups: bool = True
    add_filtered_group: bool = True
    filtered_group_name: str = "🏆 优选节点"


def create_app(config_path: Path = DEFAULT_CONFIG_PATH) -> FastAPI:
    app = FastAPI(title="ClashBench", version=__version__)
    engine = BenchmarkEngine()
    broadcaster = EventBroadcaster()
    run_task_holder: dict[str, asyncio.Task | None] = {"task": None}

    def _get_cfg() -> AppConfig:
        return load_config(config_path)

    @app.get("/", response_class=HTMLResponse)
    async def index():
        idx_file = STATIC_DIR / "index.html"
        if not idx_file.is_file():
            raise HTTPException(status_code=404, detail="index.html not found")
        return FileResponse(idx_file)

    @app.get("/api/health")
    async def api_health():
        return {"ok": True, "app": "ClashBench", "version": __version__}

    @app.get("/api/profiles")
    async def api_profiles():
        cfg = _get_cfg()
        uploads_dir = engine.data_dir / "uploads"
        profiles = discover_clash_profiles(cfg.clash_data_dir, cfg.custom_profile_path, uploads_dir=uploads_dir)
        return {
            "clash_data_dir": cfg.clash_data_dir,
            "mihomo_binary": cfg.mihomo_binary,
            "profiles": [asdict(p) for p in profiles],
        }

    def _safe_yaml_filename(raw_name: str, fallback: str = "imported") -> str:
        base = Path(raw_name or fallback).stem
        cleaned = re.sub(r"[^a-zA-Z0-9_\-\u4e00-\u9fff]+", "_", base).strip("_") or fallback
        return f"{cleaned[:60]}.yaml"

    @app.post("/api/profiles/upload")
    async def api_upload_profile(req: ProfileUploadRequest):
        if not req.content or not req.content.strip():
            raise HTTPException(status_code=400, detail="文件内容为空")
        uploads_dir = engine.data_dir / "uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        fname = _safe_yaml_filename(req.filename, f"upload_{int(time.time())}")
        dest = uploads_dir / fname
        dest.write_text(req.content, encoding="utf-8")
        try:
            loaded = load_clash_profile(str(dest))
            if not loaded.proxies:
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=400, detail="该 YAML 文件中未找到任何代理节点 (proxies 为空)")
        except HTTPException:
            raise
        except Exception as e:
            dest.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(e))
        return {"ok": True, "profile": asdict(loaded.info), "proxy_count": len(loaded.proxies)}

    @app.post("/api/profiles/import-url")
    async def api_import_url(req: ProfileUrlImportRequest):
        url = (req.url or "").strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise HTTPException(status_code=400, detail="请输入有效的 http:// 或 https:// Clash 订阅链接")
        try:
            async with httpx.AsyncClient(
                timeout=20.0,
                follow_redirects=True,
                headers={"User-Agent": "clash-verge/v2.0.0"},
            ) as client:
                resp = await client.get(url)
            if resp.status_code != 200:
                raise HTTPException(status_code=400, detail=f"拉取订阅失败: HTTP {resp.status_code}")
            content = resp.text
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"拉取订阅失败: {type(e).__name__}: {e}")

        uploads_dir = engine.data_dir / "uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        raw_name = req.name.strip() or parsed.hostname or f"sub_{int(time.time())}"
        fname = _safe_yaml_filename(raw_name, f"sub_{int(time.time())}")
        dest = uploads_dir / fname
        dest.write_text(content, encoding="utf-8")
        try:
            loaded = load_clash_profile(str(dest))
            if not loaded.proxies:
                dest.unlink(missing_ok=True)
                raise HTTPException(status_code=400, detail="订阅内容中未找到任何代理节点，请确认该链接返回 Clash YAML 格式")
        except HTTPException:
            raise
        except Exception as e:
            dest.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(e))
        return {"ok": True, "profile": asdict(loaded.info), "proxy_count": len(loaded.proxies)}

    @app.get("/api/profiles/nodes")
    async def api_profile_nodes(path: str = Query(..., description="Profile YAML path")):
        try:
            loaded = load_clash_profile(path)
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))
        return {
            "profile": asdict(loaded.info),
            "nodes": [
                {
                    "index": i + 1,
                    "name": p["name"],
                    "protocol": p.get("type", ""),
                    "server": p.get("server", ""),
                    "port": p.get("port", ""),
                }
                for i, p in enumerate(loaded.proxies)
            ],
        }

    @app.get("/api/config")
    async def api_get_config():
        cfg = _get_cfg()
        return cfg.to_dict()

    @app.put("/api/config")
    async def api_update_config(payload: dict[str, Any]):
        cur = _get_cfg()
        merged = cur.to_dict()

        for top_key in (
            "host",
            "port",
            "mihomo_binary",
            "clash_data_dir",
            "custom_profile_path",
            "probe_concurrency",
            "skip_high_latency",
            "max_latency_threshold_ms",
        ):
            if top_key in payload:
                merged[top_key] = payload[top_key]

        for nested_key in ("speedtest", "purity", "unlock", "export"):
            if isinstance(payload.get(nested_key), dict):
                base_nested = merged.get(nested_key, {})
                if isinstance(base_nested, dict):
                    base_nested.update(payload[nested_key])
                    merged[nested_key] = base_nested

        # Reconstruct typed config cleanly
        speed_raw = merged.get("speedtest", {})
        providers = [
            SpeedtestProviderConfig(**p)
            for p in speed_raw.get("providers", [])
            if isinstance(p, dict) and p.get("id") and p.get("url")
        ]
        speed_cfg = SpeedtestConfig(
            enabled=bool(speed_raw.get("enabled", True)),
            active_provider=str(speed_raw.get("active_provider", "cloudflare")),
            fallback_provider=str(speed_raw.get("fallback_provider", "hetzner_us")),
            latency_url=str(speed_raw.get("latency_url", "https://www.gstatic.com/generate_204")),
            latency_timeout_sec=float(speed_raw.get("latency_timeout_sec", 6.0)),
            latency_attempts=int(speed_raw.get("latency_attempts", 2)),
            download_concurrency=max(1, min(8, int(speed_raw.get("download_concurrency", 1)))),
            max_latency_for_speedtest_ms=int(speed_raw.get("max_latency_for_speedtest_ms", 0)),
            providers=providers or SpeedtestConfig().providers,
        )

        purity_raw = merged.get("purity", {})
        custom_raw = purity_raw.get("custom") if isinstance(purity_raw.get("custom"), dict) else {}
        purity_cfg = PurityConfig(
            enabled=bool(purity_raw.get("enabled", True)),
            provider=str(purity_raw.get("provider", "cleanip")),
            fallback_provider=str(purity_raw.get("fallback_provider", "ippure")),
            cleanip_api_key=str(purity_raw.get("cleanip_api_key", "")),
            cleanip_lang=str(purity_raw.get("cleanip_lang", "zh-cn")),
            cleanip_base_url=str(purity_raw.get("cleanip_base_url", "https://api.cleanip.io")),
            cleanip_use_batch=bool(purity_raw.get("cleanip_use_batch", True)),
            cleanip_max_queries_per_run=max(0, int(purity_raw.get("cleanip_max_queries_per_run", 0))),
            proxycheck_api_key=str(purity_raw.get("proxycheck_api_key", "")),
            ip2location_api_key=str(purity_raw.get("ip2location_api_key", "")),
            ipapi_is_key=str(purity_raw.get("ipapi_is_key", "")),
            abuseipdb_api_key=str(purity_raw.get("abuseipdb_api_key", "")),
            vpnapi_key=str(purity_raw.get("vpnapi_key", "")),
            exit_ip_urls=list(purity_raw.get("exit_ip_urls") or PurityConfig().exit_ip_urls),
            cache_ttl_hours=max(0, int(purity_raw.get("cache_ttl_hours", 24))),
            timeout_sec=float(purity_raw.get("timeout_sec", 10.0)),
            custom=CustomPurityConfig(
                url_template=str(custom_raw.get("url_template", CustomPurityConfig().url_template)),
                method=str(custom_raw.get("method", "GET")),
                use_proxy=bool(custom_raw.get("use_proxy", False)),
                headers=dict(custom_raw.get("headers") or {}),
                field_map=dict(custom_raw.get("field_map") or CustomPurityConfig().field_map),
            ),
        )

        unlock_raw = merged.get("unlock", {})
        unlock_cfg = UnlockConfig(
            enabled=bool(unlock_raw.get("enabled", False)),
            services=list(unlock_raw.get("services") or UnlockConfig().services),
            timeout_sec=float(unlock_raw.get("timeout_sec", 8.0)),
        )

        export_raw = merged.get("export", {})
        export_cfg = ExportConfig(
            rename_template=str(export_raw.get("rename_template", ExportConfig().rename_template)),
            keep_original_groups=bool(export_raw.get("keep_original_groups", True)),
            add_filtered_group=bool(export_raw.get("add_filtered_group", True)),
            filtered_group_name=str(export_raw.get("filtered_group_name", "🏆 优选节点")),
            min_speed_mbps=float(export_raw.get("min_speed_mbps", 0.0)),
            max_latency_ms=int(export_raw.get("max_latency_ms", 0)),
            max_risk_score=int(export_raw.get("max_risk_score", 100)),
            min_purity_score=int(export_raw.get("min_purity_score", 0)),
            residential_only=bool(export_raw.get("residential_only", False)),
            exclude_broadcast=bool(export_raw.get("exclude_broadcast", False)),
            alive_only=bool(export_raw.get("alive_only", True)),
            countries=list(export_raw.get("countries") or []),
        )

        new_cfg = AppConfig(
            host=str(merged.get("host", "127.0.0.1")),
            port=int(merged.get("port", 8765)),
            mihomo_binary=str(merged.get("mihomo_binary", cur.mihomo_binary)),
            clash_data_dir=str(merged.get("clash_data_dir", cur.clash_data_dir)),
            custom_profile_path=str(merged.get("custom_profile_path", "")),
            probe_concurrency=max(1, min(32, int(merged.get("probe_concurrency", 10)))),
            skip_high_latency=bool(merged.get("skip_high_latency", True)),
            max_latency_threshold_ms=max(100, int(merged.get("max_latency_threshold_ms", 1000))),
            speedtest=speed_cfg,
            purity=purity_cfg,
            unlock=unlock_cfg,
            export=export_cfg,
        )
        save_config(new_cfg, config_path)
        return new_cfg.to_dict()

    @app.get("/api/cache/stats")
    async def api_cache_stats():
        return {"providers": engine.cache.stats()}

    @app.post("/api/cache/clear")
    async def api_cache_clear(provider: str | None = Query(default=None)):
        deleted = engine.cache.clear(provider=provider)
        return {"deleted": deleted, "providers": engine.cache.stats()}

    @app.get("/api/status")
    async def api_status():
        return {
            "summary": engine.summary(),
            "results": [r.to_dict() for r in engine.results],
            "cache": engine.cache.stats(),
        }

    @app.post("/api/run")
    async def api_run(req: RunRequest):
        if engine.running:
            raise HTTPException(status_code=409, detail="已有测试正在进行中")
        cfg = _get_cfg()

        profile_path = req.profile_path
        profile_info = None
        profiles = discover_clash_profiles(
            cfg.clash_data_dir,
            cfg.custom_profile_path,
            uploads_dir=engine.data_dir / "uploads",
        )
        if not profile_path:
            if not profiles:
                raise HTTPException(status_code=400, detail="未找到可用的 Clash 订阅文件，请在设置中指定路径")
            profile_info = profiles[0]
            profile_path = profile_info.path
        else:
            for p in profiles:
                if Path(p.path).resolve() == Path(profile_path).resolve():
                    profile_info = p
                    break

        try:
            loaded = load_clash_profile(profile_path, profile_info=profile_info)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"读取订阅失败: {e}")

        if not loaded.proxies:
            raise HTTPException(status_code=400, detail="该订阅文件中没有可测试的节点")

        opts = RunOptions(
            profile_path=profile_path,
            node_names=req.node_names,
            run_speedtest=req.run_speedtest,
            run_purity=req.run_purity,
            run_unlock=req.run_unlock,
            speedtest_provider=req.speedtest_provider,
            purity_provider=req.purity_provider,
            bypass_cache=req.bypass_cache,
            skip_high_latency=req.skip_high_latency,
            max_latency_threshold_ms=req.max_latency_threshold_ms,
        )

        async def _runner_bg():
            try:
                await engine.run(cfg, loaded, opts, emit=broadcaster.publish)
            except Exception as exc:
                await broadcaster.publish({"type": "error", "data": {"message": str(exc)}})

        run_task_holder["task"] = asyncio.create_task(_runner_bg())
        return {"ok": True, "profile": asdict(loaded.info), "node_count": len(req.node_names or loaded.proxies)}

    @app.post("/api/stop")
    async def api_stop():
        engine.cancel()
        return {"ok": True}

    @app.get("/api/events")
    async def api_events(request: Request):
        q = broadcaster.subscribe()

        async def _stream():
            try:
                # Immediately push current state
                init_payload = json.dumps(
                    {
                        "type": "snapshot",
                        "data": {
                            "summary": engine.summary(),
                            "results": [r.to_dict() for r in engine.results],
                        },
                    },
                    ensure_ascii=False,
                )
                yield f"data: {init_payload}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        event = await asyncio.wait_for(q.get(), timeout=15.0)
                        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                broadcaster.unsubscribe(q)

        return StreamingResponse(_stream(), media_type="text/event-stream")

    def _resolve_export_results(req: ExportRequest):
        criteria = FilterCriteria(
            alive_only=req.alive_only,
            min_speed_mb_s=req.min_speed_mb_s,
            max_latency_ms=req.max_latency_ms,
            max_risk_score=req.max_risk_score,
            min_purity_score=req.min_purity_score,
            residential_only=req.residential_only,
            exclude_broadcast=req.exclude_broadcast,
            countries=req.countries,
            keyword=req.keyword,
            selected_names=req.selected_names,
            sort_by=req.sort_by,
        )
        return filter_and_sort_results(engine.results, criteria)

    @app.post("/api/export/preview")
    async def api_export_preview(req: ExportRequest):
        matched = _resolve_export_results(req)
        samples = [
            {
                "original": r.name,
                "renamed": format_node_name(req.rename_template, r, idx + 1),
            }
            for idx, r in enumerate(matched[:8])
        ]
        return {"matched_count": len(matched), "total_count": len(engine.results), "samples": samples}

    @app.post("/api/export/yaml")
    async def api_export_yaml(req: ExportRequest):
        matched = _resolve_export_results(req)
        if not matched:
            raise HTTPException(status_code=400, detail="没有符合筛选条件的节点可导出")
        profile_path = req.profile_path or engine.profile_path
        if not profile_path:
            raise HTTPException(status_code=400, detail="缺少源订阅文件路径")
        try:
            loaded = load_clash_profile(profile_path)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"加载源订阅失败: {e}")

        yaml_text = export_clash_yaml(
            profile=loaded,
            matched_results=matched,
            rename_template=req.rename_template,
            keep_original_groups=req.keep_original_groups,
            add_filtered_group=req.add_filtered_group,
            filtered_group_name=req.filtered_group_name,
        )
        fname = f"clashbench_{time.strftime('%Y%m%d_%H%M%S')}.yaml"
        return Response(
            content=yaml_text.encode("utf-8"),
            media_type="application/x-yaml; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"},
        )

    @app.post("/api/export/csv")
    async def api_export_csv(req: ExportRequest):
        matched = _resolve_export_results(req)
        csv_bytes = export_csv(matched)
        fname = f"clashbench_{time.strftime('%Y%m%d_%H%M%S')}.csv"
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"},
        )

    @app.post("/api/export/html")
    async def api_export_html(req: ExportRequest):
        matched = _resolve_export_results(req)
        html_text = export_html_report(engine.profile_name or "Clash 订阅", matched)
        fname = f"clashbench_{time.strftime('%Y%m%d_%H%M%S')}.html"
        return Response(
            content=html_text.encode("utf-8"),
            media_type="text/html; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"},
        )

    return app
