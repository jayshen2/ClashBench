"""Purity provider factory and exports."""

from __future__ import annotations

from clashbench.config import PurityConfig
from clashbench.purity.base import BasePurityProvider, PurityResult, country_code_to_flag, score_to_grade
from clashbench.purity.cache import PurityCache
from clashbench.purity.cleanip import CleanIPProvider
from clashbench.purity.custom import CustomHttpPurityProvider
from clashbench.purity.extra_providers import (
    AbuseIPDBProvider,
    IP2LocationProvider,
    IPApiComProvider,
    IPQueryProvider,
    ProxyCheckProvider,
    VpnApiProvider,
)
from clashbench.purity.ipapi_is import IPApiIsProvider
from clashbench.purity.ippure import IPPureProvider


def create_purity_provider(cfg: PurityConfig, provider_name: str | None = None) -> BasePurityProvider:
    name = (provider_name or cfg.provider or "cleanip").lower().strip()
    if name == "cleanip":
        return CleanIPProvider(
            api_key=cfg.cleanip_api_key,
            base_url=cfg.cleanip_base_url,
            lang=cfg.cleanip_lang,
            timeout_sec=cfg.timeout_sec,
            use_batch=cfg.cleanip_use_batch,
        )
    if name == "ippure":
        return IPPureProvider(timeout_sec=cfg.timeout_sec)
    if name == "ipquery":
        return IPQueryProvider(timeout_sec=cfg.timeout_sec)
    if name == "proxycheck":
        return ProxyCheckProvider(api_key=cfg.proxycheck_api_key, timeout_sec=cfg.timeout_sec)
    if name == "ip_api":
        return IPApiComProvider(timeout_sec=cfg.timeout_sec)
    if name == "ip2location":
        return IP2LocationProvider(api_key=cfg.ip2location_api_key, timeout_sec=cfg.timeout_sec)
    if name == "ipapi_is":
        return IPApiIsProvider(api_key=cfg.ipapi_is_key, timeout_sec=cfg.timeout_sec)
    if name == "abuseipdb":
        return AbuseIPDBProvider(api_key=cfg.abuseipdb_api_key, timeout_sec=cfg.timeout_sec)
    if name == "vpnapi":
        return VpnApiProvider(api_key=cfg.vpnapi_key, timeout_sec=cfg.timeout_sec)
    if name == "custom":
        return CustomHttpPurityProvider(cfg.custom, timeout_sec=cfg.timeout_sec)
    raise ValueError(f"未知的纯净度检测源: {name}")


__all__ = [
    "BasePurityProvider",
    "PurityResult",
    "PurityCache",
    "CleanIPProvider",
    "IPPureProvider",
    "IPQueryProvider",
    "ProxyCheckProvider",
    "IPApiComProvider",
    "IP2LocationProvider",
    "IPApiIsProvider",
    "AbuseIPDBProvider",
    "VpnApiProvider",
    "CustomHttpPurityProvider",
    "create_purity_provider",
    "country_code_to_flag",
    "score_to_grade",
]
