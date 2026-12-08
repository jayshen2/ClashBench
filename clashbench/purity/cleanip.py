"""CleanIP.io official API v2 provider (https://cleanip.io/).

Uses documented API endpoints:
- GET  /api/v2/{ip}?lang=zh-cn
- POST /api/v2/batch?lang=zh-cn  (up to 10 IPs per request)
Authenticated via `X-API-Key: cip_...`.
"""

from __future__ import annotations

from typing import Any

import httpx

from clashbench.purity.base import BasePurityProvider, PurityResult, score_to_grade

_USAGE_LABELS = {
    "residential": "住宅IP",
    "isp": "住宅IP",
    "datacenter": "机房IP",
    "hosting": "机房IP",
    "business": "商业IP",
    "mobile": "移动IP",
    "education": "教育网",
    "government": "政务网",
    "cdn": "CDN",
    "dns": "公共DNS",
}

_RISK_FLAG_LABELS = {
    "proxy": "代理",
    "vpn": "VPN",
    "tor": "Tor",
    "relay": "中继",
    "residential_proxy": "住宅代理",
    "crawler": "爬虫",
    "threat_intel": "威胁情报",
    "compromised": "失陷主机",
}


def _parse_cleanip_payload(ip: str, data: dict[str, Any]) -> PurityResult:
    if not isinstance(data, dict):
        return PurityResult(ok=False, provider="cleanip", ip=ip, error="返回格式异常")
    if data.get("ok") is False:
        err = str(data.get("error") or data.get("message") or "查询失败")
        code = str(data.get("code") or "api_error")
        return PurityResult(ok=False, provider="cleanip", ip=ip, error=err, error_code=code, raw=data)

    loc = data.get("location") or {}
    asn_info = data.get("asn") or {}
    ip_type_info = data.get("ip_type") or {}
    score_info = data.get("score") or {}
    risk_info = data.get("risk") or {}

    purity_val = score_info.get("value")
    purity_score = int(round(float(purity_val))) if purity_val is not None else None
    risk_score = max(0, min(100, 100 - purity_score)) if purity_score is not None else None
    grade = str(score_info.get("grade") or score_to_grade(purity_score))

    usage_raw = str(ip_type_info.get("usage") or asn_info.get("type") or "").lower().strip()
    origin_raw = str(ip_type_info.get("origin") or "").lower().strip()
    usage_label = str(ip_type_info.get("usage_label") or "")
    origin_label = str(ip_type_info.get("origin_label") or "")

    is_residential: bool | None = None
    if usage_raw in ("residential", "isp", "mobile"):
        is_residential = True
    elif usage_raw in ("datacenter", "hosting", "cdn", "dns", "business", "education"):
        is_residential = False

    is_broadcast: bool | None = None
    is_native: bool | None = None
    if origin_raw:
        if "broadcast" in origin_raw or "announced" in origin_raw:
            is_broadcast = True
            is_native = False
        elif "native" in origin_raw or "local" in origin_raw:
            is_broadcast = False
            is_native = True

    base_type = _USAGE_LABELS.get(usage_raw) or usage_label or "未知"
    if is_native and is_residential:
        ip_type = "原生住宅"
    elif is_broadcast:
        ip_type = f"广播{base_type}" if base_type != "未知" else "广播IP"
    elif origin_label and base_type == "未知":
        ip_type = origin_label
    else:
        ip_type = base_type

    risk_flags: list[str] = []
    if isinstance(risk_info, dict):
        for k, v in risk_info.items():
            if v is True:
                risk_flags.append(_RISK_FLAG_LABELS.get(k, k))

    asn_num = asn_info.get("number")
    asn_str = f"AS{asn_num}" if asn_num else ""

    return PurityResult(
        ok=True,
        provider="cleanip",
        ip=str(data.get("ip") or ip),
        ip_version=str(data.get("ip_version") or "IPv4"),
        country=str(loc.get("country") or ""),
        country_code=str(loc.get("country_code") or "").upper(),
        region=str(loc.get("region") or ""),
        city=str(loc.get("city") or ""),
        asn=asn_str,
        org=str(asn_info.get("name") or ""),
        purity_score=purity_score,
        risk_score=risk_score,
        grade=grade,
        ip_type=ip_type,
        usage_raw=usage_raw,
        origin_raw=origin_raw,
        is_residential=is_residential,
        is_broadcast=is_broadcast,
        is_native=is_native,
        risk_flags=risk_flags,
        raw=data,
    )


class CleanIPProvider(BasePurityProvider):
    """Official CleanIP.io v2 API provider."""

    name = "cleanip"
    requires_proxy = False

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.cleanip.io",
        lang: str = "zh-cn",
        timeout_sec: float = 10.0,
        use_batch: bool = True,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.base_url = base_url.rstrip("/")
        self.lang = lang or "zh-cn"
        self.timeout_sec = timeout_sec
        self.use_batch = use_batch

    def _headers(self) -> dict[str, str]:
        h = {
            "User-Agent": "ClashBench/1.0",
            "Accept": "application/json",
        }
        if self.api_key:
            h["X-API-Key"] = self.api_key
        return h

    def _classify_http_error(self, status_code: int, body_text: str) -> tuple[str, str]:
        if status_code == 401:
            if not self.api_key:
                return "need_key", "CleanIP API 需要配置 X-API-Key（可在 cleanip.io 免费申请）"
            return "invalid_key", f"CleanIP API Key 无效或未授权 (HTTP 401): {body_text[:120]}"
        if status_code == 403:
            return "forbidden", f"CleanIP 拒绝访问 (HTTP 403): {body_text[:120]}"
        if status_code == 429:
            return "quota_exceeded", "CleanIP API 额度已用完或触发频率限制 (HTTP 429)"
        return "http_error", f"CleanIP HTTP {status_code}: {body_text[:120]}"

    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        if not self.api_key:
            return PurityResult(
                ok=False,
                provider=self.name,
                ip=ip,
                error_code="need_key",
                error="未配置 CleanIP API Key（请在设置中填入 cleanip.io 获取的 cip_ 密钥）",
            )
        url = f"{self.base_url}/api/v2/{ip}"
        params = {"lang": self.lang} if self.lang else None
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, follow_redirects=True) as client:
                resp = await client.get(url, params=params, headers=self._headers())
            if resp.status_code != 200:
                code, msg = self._classify_http_error(resp.status_code, resp.text)
                return PurityResult(ok=False, provider=self.name, ip=ip, error_code=code, error=msg)
            return _parse_cleanip_payload(ip, resp.json())
        except Exception as e:
            return PurityResult(
                ok=False,
                provider=self.name,
                ip=ip,
                error_code="network_error",
                error=f"CleanIP 请求失败: {type(e).__name__}: {e}",
            )

    async def check_batch(self, ips: list[str]) -> dict[str, PurityResult]:
        """Batch lookup up to 10 IPs per request using CleanIP /api/v2/batch."""
        if not ips:
            return {}
        if not self.api_key:
            return {
                ip: PurityResult(
                    ok=False,
                    provider=self.name,
                    ip=ip,
                    error_code="need_key",
                    error="未配置 CleanIP API Key（请在设置中填入 cleanip.io 获取的 cip_ 密钥）",
                )
                for ip in ips
            }
        if not self.use_batch or len(ips) == 1:
            return await super().check_batch(ips)

        results: dict[str, PurityResult] = {}
        url = f"{self.base_url}/api/v2/batch"
        params = {"lang": self.lang} if self.lang else None

        async with httpx.AsyncClient(timeout=max(12.0, self.timeout_sec), follow_redirects=True) as client:
            for start in range(0, len(ips), 10):
                chunk = ips[start : start + 10]
                try:
                    resp = await client.post(
                        url,
                        params=params,
                        headers={**self._headers(), "Content-Type": "application/json"},
                        json={"ips": chunk},
                    )
                    if resp.status_code != 200:
                        code, msg = self._classify_http_error(resp.status_code, resp.text)
                        for ip in chunk:
                            results[ip] = PurityResult(
                                ok=False,
                                provider=self.name,
                                ip=ip,
                                error_code=code,
                                error=msg,
                            )
                        if code in ("quota_exceeded", "need_key", "invalid_key"):
                            # Mark remaining chunks with same error instead of hammering API
                            for rem_ip in ips[start + 10 :]:
                                results[rem_ip] = PurityResult(
                                    ok=False,
                                    provider=self.name,
                                    ip=rem_ip,
                                    error_code=code,
                                    error=msg,
                                )
                            break
                        continue

                    body = resp.json()
                    res_map = body.get("results") if isinstance(body, dict) else None
                    if isinstance(res_map, dict):
                        for ip in chunk:
                            item = res_map.get(ip)
                            if isinstance(item, dict):
                                results[ip] = _parse_cleanip_payload(ip, item)
                            else:
                                results[ip] = PurityResult(
                                    ok=False,
                                    provider=self.name,
                                    ip=ip,
                                    error="批量响应缺少该 IP",
                                )
                    else:
                        # Fallback to individual queries if batch schema differs
                        for ip in chunk:
                            results[ip] = await self.check_ip(ip)
                except Exception as e:
                    for ip in chunk:
                        results[ip] = PurityResult(
                            ok=False,
                            provider=self.name,
                            ip=ip,
                            error_code="network_error",
                            error=f"CleanIP 批量请求失败: {type(e).__name__}: {e}",
                        )
        return results
