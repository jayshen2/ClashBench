"""Pluggable speedtest interfaces and result models."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class LatencyResult:
    ok: bool
    latency_ms: float | None = None
    error: str = ""


@dataclass
class SpeedResult:
    ok: bool
    avg_mb_s: float = 0.0
    peak_mb_s: float = 0.0
    bytes_downloaded: int = 0
    elapsed_sec: float = 0.0
    provider_id: str = ""
    error: str = ""


class BaseSpeedTester(ABC):
    """Abstract interface so speedtest implementations can be swapped freely."""

    @abstractmethod
    async def measure_latency(self, proxy_url: str) -> LatencyResult:
        """Measure HTTP RTT through `proxy_url`."""

    @abstractmethod
    async def measure_download(self, proxy_url: str) -> SpeedResult:
        """Measure real download throughput (MB/s) through `proxy_url`."""
