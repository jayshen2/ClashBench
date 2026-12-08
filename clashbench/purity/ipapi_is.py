"""ipapi.is optional IP purity provider."""

from __future__ import annotations

import httpx

from clashbench.purity.base import BasePurityProvider, PurityResult, score_to_grade


class IPApiIsProvider(BasePurityProvider):
    """Queries `https://api.ipapi.is/?q={ip}` (optional API key)."""

    name = "ipapi_is"
    requires_proxy = False

    def __init__(self, api_key: str = "", timeout_sec: float = 10.0) -> None:
        self.api_key = (api_key or "").strip()
        self.timeout_sec = timeout_sec

    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        params = {"q": ip}
        if self.api_key:
            params["key"] = self.api_key
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, follow_redirects=True) as client:
                resp = await client.get(
                    "https://api.ipapi.is/",
                    params=params,
                    headers={"User-Agent": "ClashBench/1.0"},
                )
            if resp.status_code == 429:
                return PurityResult(
                    ok=False,
                    provider=self.name,
                    ip=ip,
                    error_code="quota_exceeded",
                    error="ipapi.is 触发频率限制 (HTTP 429)",
                )
            if resp.status_code != 200:
                return PurityResult(
                    ok=False,
                    provider=self.name,
                    ip=ip,
                    error_code="http_error",
                    error=f"ipapi.is HTTP {resp.status_code}",
                )

            data = resp.json()
            loc = data.get("location") or {}
            asn = data.get("asn") or {}
            comp = data.get("company") or {}

            is_dc = bool(data.get("is_datacenter"))
            is_proxy = bool(data.get("is_proxy"))
            is_vpn = bool(data.get("is_vpn"))
            is_tor = bool(data.get("is_tor"))
            is_abuser = bool(data.get("is_abuser"))
            is_bogon = bool(data.get("is_bogon"))
            is_mobile = bool(data.get("is_mobile"))

            # Derive normalized risk score from boolean indicators & abuser_score
            risk = 5
            flags: list[str] = []
            if is_dc:
                risk += 25
                flags.append("机房")
            if is_proxy:
                risk += 25
                flags.append("代理")
            if is_vpn:
                risk += 20
                flags.append("VPN")
            if is_tor:
                risk += 40
                flags.append("Tor")
            if is_abuser:
                risk += 30
                flags.append("滥用记录")
            if is_bogon:
                risk += 40
                flags.append("保留段")
            risk = max(0, min(100, risk))
            purity = 100 - risk

            comp_type = str(comp.get("type") or asn.get("type") or "").lower()
            is_res = (not is_dc) and (comp_type in ("isp", "residential") or is_mobile)
            if is_mobile:
                ip_type = "移动IP"
            elif is_res:
                ip_type = "住宅IP"
            elif is_dc or comp_type == "hosting":
                ip_type = "机房IP"
            elif comp_type == "business":
                ip_type = "商业IP"
            else:
                ip_type = comp_type or "未知"

            asn_num = asn.get("asn")
            return PurityResult(
                ok=True,
                provider=self.name,
                ip=str(data.get("ip") or ip),
                ip_version="IPv6" if ":" in str(data.get("ip") or ip) else "IPv4",
                country=str(loc.get("country") or ""),
                country_code=str(loc.get("country_code") or "").upper(),
                region=str(loc.get("state") or ""),
                city=str(loc.get("city") or ""),
                asn=f"AS{asn_num}" if asn_num else "",
                org=str(asn.get("org") or comp.get("name") or ""),
                purity_score=purity,
                risk_score=risk,
                grade=score_to_grade(purity),
                ip_type=ip_type,
                usage_raw=comp_type,
                is_residential=is_res,
                risk_flags=flags,
                raw=data,
            )
        except Exception as e:
            return PurityResult(
                ok=False,
                provider=self.name,
                ip=ip,
                error_code="network_error",
                error=f"ipapi.is 查询失败: {type(e).__name__}: {e}",
            )
