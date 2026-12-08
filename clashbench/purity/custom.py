"""Generic configurable HTTP JSON purity provider so any future website can be plugged in."""

from __future__ import annotations

from typing import Any

import httpx

from clashbench.config import CustomPurityConfig
from clashbench.purity.base import BasePurityProvider, PurityResult, score_to_grade


def _extract_path(data: Any, path: str) -> Any:
    if not path:
        return None
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


class CustomHttpPurityProvider(BasePurityProvider):
    """User-configurable HTTP JSON purity provider driven by `config.yaml`."""

    name = "custom"

    def __init__(self, cfg: CustomPurityConfig, timeout_sec: float = 10.0) -> None:
        self.cfg = cfg
        self.requires_proxy = bool(cfg.use_proxy)
        self.timeout_sec = timeout_sec

    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        url = self.cfg.url_template.replace("{ip}", ip)
        headers = {"User-Agent": "ClashBench/1.0", "Accept": "application/json", **self.cfg.headers}
        try:
            kwargs: dict[str, Any] = {"timeout": self.timeout_sec, "follow_redirects": True}
            if self.cfg.use_proxy and proxy_url:
                kwargs["proxy"] = proxy_url
                kwargs["trust_env"] = False

            async with httpx.AsyncClient(**kwargs) as client:
                resp = await client.request(self.cfg.method.upper(), url, headers=headers)
            if resp.status_code != 200:
                return PurityResult(
                    ok=False,
                    provider=self.name,
                    ip=ip,
                    error_code="http_error",
                    error=f"自定义纯净度接口 HTTP {resp.status_code}",
                )

            data = resp.json()
            fm = self.cfg.field_map or {}

            purity_val = _extract_path(data, fm.get("purity_score", ""))
            fraud_val = _extract_path(data, fm.get("fraud_score", ""))

            purity_score: int | None = None
            risk_score: int | None = None
            if purity_val is not None:
                purity_score = max(0, min(100, int(round(float(purity_val)))))
                risk_score = 100 - purity_score
            elif fraud_val is not None:
                risk_score = max(0, min(100, int(round(float(fraud_val)))))
                purity_score = 100 - risk_score

            grade_raw = _extract_path(data, fm.get("grade", ""))
            grade = str(grade_raw) if grade_raw else score_to_grade(purity_score)

            is_res_val = _extract_path(data, fm.get("is_residential", ""))
            is_res = bool(is_res_val) if isinstance(is_res_val, bool) else None
            usage = str(_extract_path(data, fm.get("usage_type", "")) or "")
            if is_res is True:
                ip_type = "住宅IP"
            elif usage:
                ip_type = usage
            else:
                ip_type = "未知"

            asn_val = _extract_path(data, fm.get("asn", ""))
            asn_str = f"AS{asn_val}" if asn_val and not str(asn_val).startswith("AS") else str(asn_val or "")

            return PurityResult(
                ok=True,
                provider=self.name,
                ip=str(_extract_path(data, fm.get("ip", "")) or ip),
                country=str(_extract_path(data, fm.get("country", "")) or ""),
                country_code=str(_extract_path(data, fm.get("country_code", "")) or "").upper(),
                city=str(_extract_path(data, fm.get("city", "")) or ""),
                asn=asn_str,
                org=str(_extract_path(data, fm.get("org", "")) or ""),
                purity_score=purity_score,
                risk_score=risk_score,
                grade=grade,
                ip_type=ip_type,
                usage_raw=usage,
                is_residential=is_res,
                raw=data if isinstance(data, dict) else {"data": data},
            )
        except Exception as e:
            return PurityResult(
                ok=False,
                provider=self.name,
                ip=ip,
                error_code="network_error",
                error=f"自定义纯净度接口失败: {type(e).__name__}: {e}",
            )
