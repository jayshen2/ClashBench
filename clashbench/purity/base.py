"""Normalized IP purity models and pluggable provider interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any


def score_to_grade(purity_score: int | None) -> str:
    if purity_score is None:
        return "-"
    if purity_score >= 95:
        return "A+"
    if purity_score >= 85:
        return "A"
    if purity_score >= 70:
        return "B"
    if purity_score >= 55:
        return "C"
    if purity_score >= 40:
        return "D"
    return "F"


def country_code_to_flag(code: str) -> str:
    """Convert 2-letter ISO country code (e.g. 'US') to emoji flag."""
    c = (code or "").strip().upper()
    if len(c) != 2 or not c.isalpha():
        return "🌐"
    return chr(0x1F1E6 + ord(c[0]) - ord("A")) + chr(0x1F1E6 + ord(c[1]) - ord("A"))


@dataclass
class PurityResult:
    """Unified IP purity report normalized across CleanIP, IPPure, ipapi.is, and custom sources."""

    ok: bool
    provider: str = ""
    ip: str = ""
    ip_version: str = "IPv4"
    country: str = ""
    country_code: str = ""
    region: str = ""
    city: str = ""
    asn: str = ""
    org: str = ""
    # purity_score: 0-100 (higher is cleaner); risk_score: 0-100 (lower is cleaner)
    purity_score: int | None = None
    risk_score: int | None = None
    grade: str = "-"
    ip_type: str = "未知"
    usage_raw: str = ""
    origin_raw: str = ""
    is_residential: bool | None = None
    is_broadcast: bool | None = None
    is_native: bool | None = None
    risk_flags: list[str] = field(default_factory=list)
    cached: bool = False
    error: str = ""
    error_code: str = ""  # e.g. "need_key" | "quota_exceeded" | "http_error"
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PurityResult":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in valid})


class BasePurityProvider(ABC):
    """Abstract IP purity provider so detection websites can be replaced anytime."""

    name: str = "base"
    requires_proxy: bool = False  # True if endpoint inspects caller IP (like /me)

    @abstractmethod
    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        """Query purity details for an exit IP."""

    async def check_batch(self, ips: list[str], concurrency: int = 5) -> dict[str, PurityResult]:
        """Optional batch lookup; defaults to bounded concurrent `check_ip` calls."""
        import asyncio

        if not ips:
            return {}
        sem = asyncio.Semaphore(max(1, concurrency))
        results: dict[str, PurityResult] = {}

        async def _one(ip: str) -> None:
            async with sem:
                results[ip] = await self.check_ip(ip)

        await asyncio.gather(*[_one(ip) for ip in ips])
        return results
