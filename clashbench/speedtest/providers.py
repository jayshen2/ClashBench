"""Default pluggable HTTP download & latency speedtester implementations."""

from __future__ import annotations

import time
from typing import Callable

import httpx

from clashbench.config import SpeedtestConfig, SpeedtestProviderConfig
from clashbench.speedtest.base import BaseSpeedTester, LatencyResult, SpeedResult


class HttpDownloadSpeedTester(BaseSpeedTester):
    """Configurable HTTP streaming speedtester (Cloudflare, CacheFly, OVH, or any custom URL)."""

    def __init__(self, config: SpeedtestConfig, provider: SpeedtestProviderConfig) -> None:
        self.config = config
        self.provider = provider

    async def measure_latency(self, proxy_url: str) -> LatencyResult:
        url = self.config.latency_url
        attempts = max(1, min(5, self.config.latency_attempts))
        timeout = httpx.Timeout(self.config.latency_timeout_sec, connect=self.config.latency_timeout_sec)

        samples: list[float] = []
        last_err = ""
        try:
            async with httpx.AsyncClient(
                proxy=proxy_url,
                trust_env=False,
                timeout=timeout,
                follow_redirects=False,
            ) as client:
                for _ in range(attempts):
                    t0 = time.perf_counter()
                    try:
                        resp = await client.get(url, headers={"User-Agent": "ClashBench/1.0"})
                        elapsed_ms = (time.perf_counter() - t0) * 1000.0
                        if resp.status_code < 500:
                            samples.append(elapsed_ms)
                        else:
                            last_err = f"HTTP {resp.status_code}"
                    except Exception as e:
                        last_err = f"{type(e).__name__}: {e}"
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"

        if not samples:
            return LatencyResult(ok=False, latency_ms=None, error=last_err or "连接超时")

        # If multiple attempts succeeded on a reused keep-alive socket, the last/min sample reflects
        # steady-state RTT rather than initial TLS handshake overhead.
        best_ms = min(samples) if len(samples) == 1 else min(samples[1:])
        return LatencyResult(ok=True, latency_ms=round(best_ms, 1))

    async def measure_download(self, proxy_url: str) -> SpeedResult:
        res = await self._measure_single(proxy_url, self.provider)
        if res.ok:
            return res
        # Automatic fallback when primary endpoint is unreachable (e.g. Cloudflare Workers cannot connect to speed.cloudflare.com)
        fb_id = (self.config.fallback_provider or "").strip()
        if fb_id and fb_id != self.provider.id:
            fb_provider = next((p for p in self.config.providers if p.id == fb_id), None)
            if fb_provider is not None:
                fb_res = await self._measure_single(proxy_url, fb_provider)
                if fb_res.ok:
                    return fb_res
        return res

    async def _measure_single(self, proxy_url: str, p: SpeedtestProviderConfig) -> SpeedResult:
        headers = {"User-Agent": "ClashBench/1.0", **p.headers}
        timeout = httpx.Timeout(p.timeout_sec, connect=min(6.0, p.timeout_sec))

        total_bytes = 0
        post_warmup_bytes = 0
        post_warmup_start: float | None = None
        peak_bps = 0.0

        # Track sliding 1-second bucket for peak throughput
        window_start = 0.0
        window_bytes = 0

        try:
            async with httpx.AsyncClient(
                proxy=proxy_url,
                trust_env=False,
                timeout=timeout,
                follow_redirects=True,
            ) as client:
                async with client.stream(p.method.upper(), p.url, headers=headers) as resp:
                    if resp.status_code >= 400:
                        return SpeedResult(
                            ok=False,
                            provider_id=p.id,
                            error=f"HTTP {resp.status_code}",
                        )

                    t_start = time.perf_counter()
                    window_start = t_start

                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                        if not chunk:
                            continue
                        now = time.perf_counter()
                        chunk_len = len(chunk)
                        total_bytes += chunk_len
                        window_bytes += chunk_len

                        elapsed = now - t_start
                        if elapsed >= p.warmup_sec:
                            if post_warmup_start is None:
                                post_warmup_start = now
                            else:
                                post_warmup_bytes += chunk_len

                        win_dt = now - window_start
                        if win_dt >= 0.5:
                            bps = window_bytes / win_dt
                            if bps > peak_bps:
                                peak_bps = bps
                            window_start = now
                            window_bytes = 0

                        if total_bytes >= p.max_bytes or elapsed >= p.duration_sec:
                            break

                    t_end = time.perf_counter()
                    total_elapsed = max(0.001, t_end - t_start)

                    # Finalize partial peak window
                    rem_dt = t_end - window_start
                    if rem_dt >= 0.15 and window_bytes > 0:
                        peak_bps = max(peak_bps, window_bytes / rem_dt)

                    # Prefer post-warmup sustained speed if we had a meaningful post-warmup window
                    if post_warmup_start is not None and (t_end - post_warmup_start) >= 0.5 and post_warmup_bytes > 0:
                        avg_bps = post_warmup_bytes / (t_end - post_warmup_start)
                    else:
                        avg_bps = total_bytes / total_elapsed

                    if peak_bps < avg_bps:
                        peak_bps = avg_bps

                    if total_bytes == 0:
                        return SpeedResult(ok=False, provider_id=p.id, error="无下载数据")

                    mb = 1024.0 * 1024.0
                    return SpeedResult(
                        ok=True,
                        avg_mb_s=round(avg_bps / mb, 2),
                        peak_mb_s=round(peak_bps / mb, 2),
                        bytes_downloaded=total_bytes,
                        elapsed_sec=round(total_elapsed, 2),
                        provider_id=p.id,
                    )
        except Exception as e:
            # If we already downloaded significant data before timeout, still compute partial speed
            if total_bytes >= 256 * 1024:
                mb = 1024.0 * 1024.0
                avg_bps = total_bytes / max(0.1, p.timeout_sec)
                return SpeedResult(
                    ok=True,
                    avg_mb_s=round(avg_bps / mb, 2),
                    peak_mb_s=round(max(peak_bps, avg_bps) / mb, 2),
                    bytes_downloaded=total_bytes,
                    elapsed_sec=round(p.timeout_sec, 2),
                    provider_id=p.id,
                    error=f"部分完成 ({type(e).__name__})",
                )
            return SpeedResult(
                ok=False,
                provider_id=p.id,
                error=f"{type(e).__name__}: {e}",
            )


# Extensible factory registry so custom Python speedtester classes can be registered cleanly.
CUSTOM_SPEEDTEST_FACTORIES: dict[str, Callable[[SpeedtestConfig, SpeedtestProviderConfig], BaseSpeedTester]] = {}


def register_speedtester(
    provider_id: str,
    factory: Callable[[SpeedtestConfig, SpeedtestProviderConfig], BaseSpeedTester],
) -> None:
    CUSTOM_SPEEDTEST_FACTORIES[provider_id] = factory


def create_speedtester(config: SpeedtestConfig, provider_id: str | None = None) -> BaseSpeedTester:
    target_id = provider_id or config.active_provider
    provider = next((p for p in config.providers if p.id == target_id), None)
    if provider is None:
        if config.providers:
            provider = config.providers[0]
        else:
            provider = SpeedtestProviderConfig(
                id="cloudflare",
                name="Cloudflare (25MB)",
                url="https://speed.cloudflare.com/__down?bytes=26214400",
            )
    if provider.id in CUSTOM_SPEEDTEST_FACTORIES:
        return CUSTOM_SPEEDTEST_FACTORIES[provider.id](config, provider)
    return HttpDownloadSpeedTester(config, provider)
