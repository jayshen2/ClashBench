"""Concurrent benchmark orchestrator combining Mode A mihomo, speedtest, IP purity, and unlock."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from clashbench.clash_source import LoadedProfile
from clashbench.config import AppConfig, DEFAULT_DATA_DIR
from clashbench.mihomo_runner import MihomoRunner
from clashbench.purity import PurityCache, PurityResult, country_code_to_flag, create_purity_provider
from clashbench.speedtest import create_speedtester
from clashbench.unlock import check_unlocks

EventCallback = Callable[[dict[str, Any]], Awaitable[None]]

_IP_REGEX = re.compile(
    r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"
)


def _extract_ip_from_text(text: str) -> str:
    txt = (text or "").strip()
    if not txt:
        return ""
    # JSON format (e.g. {"ip": "1.2.3.4"})
    if txt.startswith("{"):
        try:
            obj = json.loads(txt)
            cand = str(obj.get("ip") or "").strip()
            ipaddress.ip_address(cand)
            return cand
        except Exception:
            pass
    # Cloudflare trace format (`ip=1.2.3.4`)
    for line in txt.splitlines():
        if line.startswith("ip="):
            cand = line.split("=", 1)[1].strip()
            try:
                ipaddress.ip_address(cand)
                return cand
            except Exception:
                pass
    # Plain IP text
    try:
        ipaddress.ip_address(txt)
        return txt
    except Exception:
        pass
    # Fallback IPv4 regex
    m = _IP_REGEX.search(txt)
    return m.group(0) if m else ""


async def fetch_exit_ip(proxy_url: str, urls: list[str], timeout_sec: float = 6.0) -> str:
    """Resolve the proxy node's public exit IP using lightweight free endpoints."""
    async with httpx.AsyncClient(
        proxy=proxy_url,
        trust_env=False,
        timeout=timeout_sec,
        follow_redirects=True,
    ) as client:
        for url in urls:
            try:
                resp = await client.get(url, headers={"User-Agent": "ClashBench/1.0"})
                if resp.status_code == 200:
                    ip = _extract_ip_from_text(resp.text)
                    if ip:
                        return ip
            except Exception:
                continue
    return ""


@dataclass
class NodeBenchmarkResult:
    """Complete benchmark result for a single Clash proxy node."""

    index: int
    name: str
    protocol: str
    server: str
    port: Any
    status: str = "pending"  # pending | probing | speedtesting | purity | done | failed | skipped
    alive: bool = False
    latency_ms: float | None = None
    avg_mb_s: float = 0.0
    peak_mb_s: float = 0.0
    bytes_downloaded: int = 0
    speed_provider: str = ""
    speed_error: str = ""
    exit_ip: str = ""
    flag: str = "🌐"
    country: str = ""
    country_code: str = ""
    city: str = ""
    asn: str = ""
    org: str = ""
    purity_provider: str = ""
    purity_score: int | None = None
    risk_score: int | None = None
    grade: str = "-"
    ip_type: str = "未知"
    is_residential: bool | None = None
    is_broadcast: bool | None = None
    is_native: bool | None = None
    risk_flags: list[str] = field(default_factory=list)
    purity_cached: bool = False
    purity_error: str = ""
    purity_raw: dict[str, Any] = field(default_factory=dict)
    unlocks: dict[str, str] = field(default_factory=dict)
    error: str = ""

    def apply_purity(self, pr: PurityResult) -> None:
        self.purity_provider = pr.provider
        self.purity_cached = pr.cached
        if pr.ok:
            if pr.ip:
                self.exit_ip = pr.ip
            self.country = pr.country
            self.country_code = pr.country_code
            self.flag = country_code_to_flag(pr.country_code)
            self.city = pr.city
            self.asn = pr.asn
            self.org = pr.org
            self.purity_score = pr.purity_score
            self.risk_score = pr.risk_score
            self.grade = pr.grade
            self.ip_type = pr.ip_type
            self.is_residential = pr.is_residential
            self.is_broadcast = pr.is_broadcast
            self.is_native = pr.is_native
            self.risk_flags = list(pr.risk_flags)
            self.purity_error = ""
            self.purity_raw = pr.raw
        else:
            self.purity_error = pr.error

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunOptions:
    """Per-run overrides selectable from the Web UI."""

    profile_path: str
    node_names: list[str] | None = None  # None = test all nodes
    run_speedtest: bool | None = None
    run_purity: bool | None = None
    run_unlock: bool | None = None
    speedtest_provider: str | None = None
    purity_provider: str | None = None
    bypass_cache: bool = False
    skip_high_latency: bool | None = None
    max_latency_threshold_ms: int | None = None


class BenchmarkEngine:
    """Coordinates staged concurrent benchmarking with live SSE progress updates."""

    def __init__(self, data_dir: Path = DEFAULT_DATA_DIR) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.cache = PurityCache(self.data_dir / "purity_cache.db")
        self.last_run_path = self.data_dir / "last_run.json"

        self.running: bool = False
        self.stage: str = "idle"
        self.started_at: float = 0.0
        self.finished_at: float = 0.0
        self.profile_path: str = ""
        self.profile_name: str = ""
        self.mihomo_version: str = ""
        self.last_error: str = ""
        self.notices: list[str] = []
        self.results: list[NodeBenchmarkResult] = []
        self._cancel_event: asyncio.Event = asyncio.Event()
        self._load_last_run()

    def _load_last_run(self) -> None:
        if not self.last_run_path.is_file():
            return
        try:
            data = json.loads(self.last_run_path.read_text(encoding="utf-8"))
            self.profile_path = str(data.get("profile_path") or "")
            self.profile_name = str(data.get("profile_name") or "")
            self.mihomo_version = str(data.get("mihomo_version") or "")
            self.finished_at = float(data.get("finished_at") or 0.0)
            self.notices = list(data.get("notices") or [])
            valid_keys = {f.name for f in NodeBenchmarkResult.__dataclass_fields__.values()}
            self.results = [
                NodeBenchmarkResult(**{k: v for k, v in item.items() if k in valid_keys})
                for item in (data.get("results") or [])
                if isinstance(item, dict)
            ]
        except Exception:
            pass

    def _save_last_run(self) -> None:
        payload = {
            "profile_path": self.profile_path,
            "profile_name": self.profile_name,
            "mihomo_version": self.mihomo_version,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "notices": self.notices,
            "results": [r.to_dict() for r in self.results],
        }
        try:
            self.last_run_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def cancel(self) -> None:
        self._cancel_event.set()

    def summary(self) -> dict[str, Any]:
        total = len(self.results)
        done = sum(1 for r in self.results if r.status in ("done", "failed", "skipped"))
        alive = sum(1 for r in self.results if r.alive)
        speeds = [r.avg_mb_s for r in self.results if r.avg_mb_s > 0]
        purity_ok = sum(1 for r in self.results if r.purity_score is not None)
        residential = sum(1 for r in self.results if r.is_residential is True)
        return {
            "running": self.running,
            "stage": self.stage,
            "profile_path": self.profile_path,
            "profile_name": self.profile_name,
            "mihomo_version": self.mihomo_version,
            "total": total,
            "completed": done,
            "alive": alive,
            "purity_checked": purity_ok,
            "residential_count": residential,
            "max_speed_mb_s": round(max(speeds), 2) if speeds else 0.0,
            "avg_speed_mb_s": round(sum(speeds) / len(speeds), 2) if speeds else 0.0,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "last_error": self.last_error,
            "notices": self.notices,
        }

    async def run(
        self,
        cfg: AppConfig,
        profile: LoadedProfile,
        options: RunOptions,
        emit: EventCallback | None = None,
    ) -> list[NodeBenchmarkResult]:
        if self.running:
            raise RuntimeError("已有测试任务正在运行，请等待完成或先停止当前任务")

        self.running = True
        self._cancel_event.clear()
        self.started_at = time.time()
        self.finished_at = 0.0
        self.profile_path = profile.info.path
        self.profile_name = profile.info.name
        self.last_error = ""
        self.notices = []

        async def _emit(event_type: str, data: dict[str, Any]) -> None:
            if emit:
                try:
                    await emit({"type": event_type, "data": data})
                except Exception:
                    pass

        async def _notice(msg: str) -> None:
            if msg not in self.notices:
                self.notices.append(msg)
            await _emit("notice", {"message": msg})

        # Filter target proxies if user selected a subset
        target_proxies = profile.proxies
        if options.node_names:
            wanted = set(options.node_names)
            target_proxies = [p for p in profile.proxies if p["name"] in wanted]

        self.results = [
            NodeBenchmarkResult(
                index=idx + 1,
                name=str(p["name"]),
                protocol=str(p.get("type") or ""),
                server=str(p.get("server") or ""),
                port=p.get("port", ""),
            )
            for idx, p in enumerate(target_proxies)
        ]
        by_name = {r.name: r for r in self.results}

        do_speed = cfg.speedtest.enabled if options.run_speedtest is None else options.run_speedtest
        do_purity = cfg.purity.enabled if options.run_purity is None else options.run_purity
        do_unlock = cfg.unlock.enabled if options.run_unlock is None else options.run_unlock
        do_skip_high_lat = (
            cfg.skip_high_latency
            if options.skip_high_latency is None
            else options.skip_high_latency
        )
        max_lat_threshold_ms = (
            cfg.max_latency_threshold_ms
            if options.max_latency_threshold_ms is None
            else max(100, int(options.max_latency_threshold_ms))
        )

        speedtester = create_speedtester(cfg.speedtest, options.speedtest_provider)
        primary_purity_name = (options.purity_provider or cfg.purity.provider or "cleanip").lower()
        primary_purity = create_purity_provider(cfg.purity, primary_purity_name)

        self.stage = "booting_mihomo"
        await _emit("state", self.summary())
        await _emit("snapshot", {"results": [r.to_dict() for r in self.results], "summary": self.summary()})

        try:
            num_slots = max(1, min(cfg.probe_concurrency, len(target_proxies)))
            async with MihomoRunner(
                mihomo_binary=cfg.mihomo_binary,
                proxies=target_proxies,
                num_slots=num_slots,
                clash_data_dir=cfg.clash_data_dir,
                proxy_providers=profile.proxy_providers,
            ) as runner:
                self.mihomo_version = runner.version
                await _emit("state", self.summary())

                # ── Stage 1: Concurrent Latency + Exit IP + Optional Unlock ───────────
                self.stage = "probing"
                await _emit("state", self.summary())

                probe_sem = asyncio.Semaphore(num_slots)

                async def _probe_node(res: NodeBenchmarkResult) -> None:
                    if self._cancel_event.is_set():
                        res.status = "skipped"
                        return
                    async with probe_sem:
                        if self._cancel_event.is_set():
                            res.status = "skipped"
                            return
                        res.status = "probing"
                        await _emit("node_update", res.to_dict())
                        slot = await runner.acquire_slot(res.name)
                        try:
                            lat = await speedtester.measure_latency(slot.proxy_url)
                            if not lat.ok:
                                res.alive = False
                                res.status = "failed"
                                res.error = lat.error
                                await _emit("node_update", res.to_dict())
                                return

                            res.alive = True
                            res.latency_ms = lat.latency_ms

                            # Skip speedtest, unlock, and purity checks for high-latency nodes when enabled
                            if (
                                do_skip_high_lat
                                and max_lat_threshold_ms > 0
                                and lat.latency_ms is not None
                                and lat.latency_ms > max_lat_threshold_ms
                            ):
                                res.status = "skipped"
                                res.error = f"延迟 {int(round(lat.latency_ms))}ms > {max_lat_threshold_ms}ms，已跳过测速与纯净度检测"
                                await _emit("node_update", res.to_dict())
                                return

                            # Fetch exit IP (needed for deduplicated IP purity checks)
                            if do_purity:
                                res.exit_ip = await fetch_exit_ip(
                                    slot.proxy_url,
                                    cfg.purity.exit_ip_urls,
                                    timeout_sec=min(8.0, cfg.purity.timeout_sec),
                                )

                            if do_unlock and not self._cancel_event.is_set():
                                res.unlocks = await check_unlocks(
                                    slot.proxy_url,
                                    cfg.unlock.services,
                                    timeout_sec=cfg.unlock.timeout_sec,
                                )

                            if not do_speed and not do_purity:
                                res.status = "done"
                            await _emit("node_update", res.to_dict())
                        except Exception as e:
                            res.alive = False
                            res.status = "failed"
                            res.error = f"{type(e).__name__}: {e}"
                            await _emit("node_update", res.to_dict())
                        finally:
                            runner.release_slot(slot)

                await asyncio.gather(*[_probe_node(r) for r in self.results])

                skipped_high_lat = [r for r in self.results if r.alive and r.status == "skipped"]
                if skipped_high_lat:
                    await _notice(
                        f"已跳过 {len(skipped_high_lat)} 个高延迟节点（延迟 > {max_lat_threshold_ms}ms），不进行测速与纯净度检测（取消勾选「跳过高延迟」可关闭）"
                    )

                # ── Stage 2: Download Speedtest (low concurrency for accurate MB/s) ───
                if do_speed and not self._cancel_event.is_set():
                    self.stage = "speedtesting"
                    await _emit("state", self.summary())

                    max_lat = cfg.speedtest.max_latency_for_speedtest_ms
                    alive_nodes = [
                        r
                        for r in self.results
                        if r.alive
                        and r.status != "skipped"
                        and (max_lat <= 0 or (r.latency_ms is not None and r.latency_ms <= max_lat))
                    ]
                    # Test lowest-latency nodes first so the UI populates fastest nodes early
                    alive_nodes.sort(key=lambda r: r.latency_ms if r.latency_ms is not None else 99999.0)

                    dl_conc = max(1, min(cfg.speedtest.download_concurrency, num_slots))
                    speed_sem = asyncio.Semaphore(dl_conc)

                    async def _speed_node(res: NodeBenchmarkResult) -> None:
                        if self._cancel_event.is_set():
                            return
                        async with speed_sem:
                            if self._cancel_event.is_set():
                                return
                            res.status = "speedtesting"
                            await _emit("node_update", res.to_dict())
                            slot = await runner.acquire_slot(res.name)
                            try:
                                sr = await speedtester.measure_download(slot.proxy_url)
                                res.speed_provider = sr.provider_id
                                if sr.ok:
                                    res.avg_mb_s = sr.avg_mb_s
                                    res.peak_mb_s = sr.peak_mb_s
                                    res.bytes_downloaded = sr.bytes_downloaded
                                    res.speed_error = sr.error
                                else:
                                    res.speed_error = sr.error
                                if not do_purity:
                                    res.status = "done"
                                await _emit("node_update", res.to_dict())
                            finally:
                                runner.release_slot(slot)

                    await asyncio.gather(*[_speed_node(r) for r in alive_nodes])

                # ── Stage 3: Deduplicated IP Purity Detection (CleanIP + Cache + Fallback) ─
                if do_purity and not self._cancel_event.is_set():
                    self.stage = "purity"
                    await _emit("state", self.summary())

                    # Group alive nodes by unique exit IP (excluding high-latency skipped nodes)
                    ip_to_nodes: dict[str, list[NodeBenchmarkResult]] = {}
                    no_ip_nodes: list[NodeBenchmarkResult] = []
                    for r in self.results:
                        if not r.alive or r.status == "skipped":
                            continue
                        if r.exit_ip:
                            ip_to_nodes.setdefault(r.exit_ip, []).append(r)
                        else:
                            no_ip_nodes.append(r)

                    # Prioritize unique IPs whose best node has highest download speed / lowest latency
                    def _ip_priority(ip: str) -> tuple[float, float]:
                        nodes = ip_to_nodes[ip]
                        best_spd = max((n.avg_mb_s for n in nodes), default=0.0)
                        best_lat = min((n.latency_ms for n in nodes if n.latency_ms is not None), default=99999.0)
                        return (-best_spd, best_lat)

                    unique_ips = sorted(ip_to_nodes.keys(), key=_ip_priority)
                    if unique_ips:
                        await _notice(
                            f"存活节点共解析出 {len(unique_ips)} 个去重出口 IP（已自动去重并启用 {cfg.purity.cache_ttl_hours}h 本地缓存）"
                        )

                    # Mark eligible alive nodes as purity-checking
                    for r in self.results:
                        if r.alive and r.status != "skipped":
                            r.status = "purity"
                    await _emit("state", self.summary())

                    ttl = 0 if options.bypass_cache else cfg.purity.cache_ttl_hours
                    resolved_map: dict[str, PurityResult] = {}
                    uncached_ips: list[str] = []

                    for ip in unique_ips:
                        cached = self.cache.get(primary_purity.name, ip, ttl_hours=ttl)
                        if cached is not None:
                            resolved_map[ip] = cached
                        else:
                            uncached_ips.append(ip)

                    # Apply cached hits immediately
                    for ip, pr in resolved_map.items():
                        for node in ip_to_nodes[ip]:
                            node.apply_purity(pr)
                            node.status = "done"
                            await _emit("node_update", node.to_dict())

                    # Query uncached IPs via primary provider
                    fallback_ips: list[str] = []
                    if uncached_ips and not self._cancel_event.is_set():
                        # Respect optional per-run CleanIP quota cap
                        query_list = uncached_ips
                        cap = cfg.purity.cleanip_max_queries_per_run
                        if primary_purity.name == "cleanip" and cap > 0 and len(uncached_ips) > cap:
                            query_list = uncached_ips[:cap]
                            fallback_ips.extend(uncached_ips[cap:])
                            await _notice(
                                f"已按配额上限仅对速度最快的 {cap} 个唯一 IP 调用 CleanIP，其余 {len(uncached_ips) - cap} 个交由备用源处理。"
                            )

                        if primary_purity.requires_proxy:
                            p_sem = asyncio.Semaphore(num_slots)

                            async def _check_proxy_ip(ip: str, provider) -> None:
                                if self._cancel_event.is_set():
                                    return
                                rep = ip_to_nodes[ip][0]
                                async with p_sem:
                                    slot = await runner.acquire_slot(rep.name)
                                    try:
                                        pr = await provider.check_ip(ip, proxy_url=slot.proxy_url)
                                    finally:
                                        runner.release_slot(slot)
                                if pr.ok:
                                    self.cache.set(provider.name, ip, pr)
                                resolved_map[ip] = pr
                                for node in ip_to_nodes[ip]:
                                    node.apply_purity(pr)
                                    node.status = "done"
                                    await _emit("node_update", node.to_dict())

                            await asyncio.gather(*[_check_proxy_ip(ip, primary_purity) for ip in query_list])
                        else:
                            batch_res = await primary_purity.check_batch(query_list)
                            noticed_codes: set[str] = set()
                            for ip in query_list:
                                pr = batch_res.get(ip) or PurityResult(
                                    ok=False, provider=primary_purity.name, ip=ip, error="无返回结果"
                                )
                                if pr.ok:
                                    self.cache.set(primary_purity.name, ip, pr)
                                    resolved_map[ip] = pr
                                    for node in ip_to_nodes[ip]:
                                        node.apply_purity(pr)
                                        node.status = "done"
                                        await _emit("node_update", node.to_dict())
                                else:
                                    if pr.error_code and pr.error_code not in noticed_codes:
                                        noticed_codes.add(pr.error_code)
                                        await _notice(f"[{primary_purity.name}] {pr.error}")
                                    if (
                                        cfg.purity.fallback_provider
                                        and cfg.purity.fallback_provider != "none"
                                        and cfg.purity.fallback_provider != primary_purity.name
                                    ):
                                        fallback_ips.append(ip)
                                    else:
                                        for node in ip_to_nodes[ip]:
                                            node.apply_purity(pr)
                                            node.status = "done"
                                            await _emit("node_update", node.to_dict())

                    # Handle fallback provider (e.g. IPPure when CleanIP key missing or quota hit)
                    if (
                        fallback_ips
                        and not self._cancel_event.is_set()
                        and cfg.purity.fallback_provider
                        and cfg.purity.fallback_provider != "none"
                        and cfg.purity.fallback_provider != primary_purity.name
                    ):
                        fb_provider = create_purity_provider(cfg.purity, cfg.purity.fallback_provider)
                        await _notice(
                            f"已自动降级使用备用检测源 [{fb_provider.name}] 检测 {len(fallback_ips)} 个唯一 IP。"
                        )
                        fb_uncached: list[str] = []
                        for ip in fallback_ips:
                            cached = self.cache.get(fb_provider.name, ip, ttl_hours=ttl)
                            if cached is not None:
                                for node in ip_to_nodes[ip]:
                                    node.apply_purity(cached)
                                    node.status = "done"
                                    await _emit("node_update", node.to_dict())
                            else:
                                fb_uncached.append(ip)

                        if fb_uncached:
                            if fb_provider.requires_proxy:
                                fb_sem = asyncio.Semaphore(num_slots)

                                async def _check_fb_proxy(ip: str) -> None:
                                    if self._cancel_event.is_set():
                                        return
                                    rep = ip_to_nodes[ip][0]
                                    async with fb_sem:
                                        slot = await runner.acquire_slot(rep.name)
                                        try:
                                            pr = await fb_provider.check_ip(ip, proxy_url=slot.proxy_url)
                                        finally:
                                            runner.release_slot(slot)
                                    if pr.ok:
                                        self.cache.set(fb_provider.name, ip, pr)
                                    for node in ip_to_nodes[ip]:
                                        node.apply_purity(pr)
                                        node.status = "done"
                                        await _emit("node_update", node.to_dict())

                                await asyncio.gather(*[_check_fb_proxy(ip) for ip in fb_uncached])
                            else:
                                fb_res = await fb_provider.check_batch(fb_uncached)
                                for ip in fb_uncached:
                                    pr = fb_res.get(ip) or PurityResult(
                                        ok=False, provider=fb_provider.name, ip=ip, error="备用源无结果"
                                    )
                                    if pr.ok:
                                        self.cache.set(fb_provider.name, ip, pr)
                                    for node in ip_to_nodes[ip]:
                                        node.apply_purity(pr)
                                        node.status = "done"
                                        await _emit("node_update", node.to_dict())

                    # Nodes whose exit IP could not be resolved directly (try IPPure directly if available)
                    for node in no_ip_nodes:
                        if node.status != "done":
                            node.purity_error = "未能获取出口 IP"
                            node.status = "done"
                            await _emit("node_update", node.to_dict())

                # Ensure every node has a terminal status
                for r in self.results:
                    if r.status not in ("done", "failed", "skipped"):
                        r.status = "done" if r.alive else "failed"

                self.stage = "cancelled" if self._cancel_event.is_set() else "completed"
        except Exception as exc:
            self.stage = "error"
            self.last_error = str(exc)
            raise
        finally:
            self.finished_at = time.time()
            self.running = False
            self._save_last_run()
            await _emit("completed", {"summary": self.summary(), "results": [r.to_dict() for r in self.results]})

        return self.results
