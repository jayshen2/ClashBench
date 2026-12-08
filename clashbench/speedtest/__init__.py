"""Speedtest package exports."""

from clashbench.speedtest.base import BaseSpeedTester, LatencyResult, SpeedResult
from clashbench.speedtest.providers import (
    HttpDownloadSpeedTester,
    create_speedtester,
    register_speedtester,
)

__all__ = [
    "BaseSpeedTester",
    "LatencyResult",
    "SpeedResult",
    "HttpDownloadSpeedTester",
    "create_speedtester",
    "register_speedtester",
]
