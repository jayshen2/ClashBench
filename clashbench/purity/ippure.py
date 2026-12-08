"""IPPure (my.ippure.com/v1/info) free zero-key IP purity provider."""

from __future__ import annotations

import httpx

from clashbench.purity.base import BasePurityProvider, PurityResult, score_to_grade


class IPPureProvider(BasePurityProvider):
    """Queries `https://my.ippure.com/v1/info` through the proxy node (no API key required)."""

    name = "ippure"
    requires_proxy = True

    def __init__(self, timeout_sec: float = 10.0) -> None:
        self.timeout_sec = timeout_sec

    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        url = "https://my.ippure.com/v1/info"
        try:
            client_kwargs = {
                "timeout": self.timeout_sec,
                "follow_redirects": True,
            }
            if proxy_url:
                client_kwargs["proxy"] = proxy_url
                client_kwargs["trust_env"] = False

            async with httpx.AsyncClient(**client_kwargs) as client:
                resp = await client.get(url, headers={"User-Agent": "ClashBench/1.0"})
            if resp.status_code != 200:
                return PurityResult(
                    ok=False,
                    provider=self.name,
                    ip=ip,
                    error_code="http_error",
                    error=f"IPPure HTTP {resp.status_code}",
                )

            data = resp.json()
            fraud = data.get("fraudScore")
            risk_score = max(0, min(100, int(round(float(fraud))))) if fraud is not None else None
            purity_score = (100 - risk_score) if risk_score is not None else None

            is_res = data.get("isResidential")
            is_bc = data.get("isBroadcast")
            is_native = (not is_bc) if isinstance(is_bc, bool) else None

            if is_res is True and is_bc is False:
                ip_type = "原生住宅"
            elif is_res is True and is_bc is True:
                ip_type = "广播住宅"
            elif is_res is True:
                ip_type = "住宅IP"
            elif is_bc is True:
                ip_type = "广播机房"
            elif is_res is False:
                ip_type = "机房IP"
            else:
                ip_type = "未知"

            flags: list[str] = []
            if is_bc is True:
                flags.append("广播IP")
            if is_res is False:
                flags.append("机房")
            if risk_score is not None and risk_score >= 70:
                flags.append("高风险")

            asn_num = data.get("asn")
            return PurityResult(
                ok=True,
                provider=self.name,
                ip=str(data.get("ip") or ip),
                ip_version="IPv6" if ":" in str(data.get("ip") or ip) else "IPv4",
                country=str(data.get("country") or ""),
                country_code=str(data.get("countryCode") or "").upper(),
                region=str(data.get("region") or ""),
                city=str(data.get("city") or ""),
                asn=f"AS{asn_num}" if asn_num else "",
                org=str(data.get("asOrganization") or ""),
                purity_score=purity_score,
                risk_score=risk_score,
                grade=score_to_grade(purity_score),
                ip_type=ip_type,
                usage_raw="residential" if is_res else "datacenter",
                origin_raw="broadcast" if is_bc else "native",
                is_residential=is_res if isinstance(is_res, bool) else None,
                is_broadcast=is_bc if isinstance(is_bc, bool) else None,
                is_native=is_native,
                risk_flags=flags,
                raw=data,
            )
        except Exception as e:
            return PurityResult(
                ok=False,
                provider=self.name,
                ip=ip,
                error_code="network_error",
                error=f"IPPure 查询失败: {type(e).__name__}: {e}",
            )
