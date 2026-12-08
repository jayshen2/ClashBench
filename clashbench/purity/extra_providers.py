"""Additional verified IP purity providers:
- IPQuery (api.ipquery.io)         : Free, no API key, risk_score + datacenter/vpn/proxy/tor/mobile
- ProxyCheck (proxycheck.io)       : Free 100/day no key (1000/day w/ free key), batch support, 0-100 risk
- ip-api (ip-api.com)              : Free, no API key, batch up to 100 IPs, proxy/hosting/mobile
- IP2Location (api.ip2location.io) : Free 1000/day no key (50k/mo w/ free key), is_proxy + detailed proxy info
- AbuseIPDB (api.abuseipdb.com)    : Free 1000/day w/ key, abuseConfidenceScore + usageType + totalReports
- vpnapi.io (vpnapi.io)            : Free 1000/day w/ key, vpn/proxy/tor/relay detection
"""

from __future__ import annotations

from typing import Any

import httpx

from clashbench.purity.base import BasePurityProvider, PurityResult, score_to_grade

_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


# ── 1. IPQuery (api.ipquery.io) ──────────────────────────────────────────────
def parse_ipquery_payload(ip: str, data: dict[str, Any]) -> PurityResult:
    if not isinstance(data, dict) or data.get("error"):
        return PurityResult(
            ok=False,
            provider="ipquery",
            ip=ip,
            error=str(data.get("error") if isinstance(data, dict) else "返回格式异常"),
        )
    isp = data.get("isp") or {}
    loc = data.get("location") or {}
    risk_obj = data.get("risk") or {}

    is_mobile = bool(risk_obj.get("is_mobile"))
    is_vpn = bool(risk_obj.get("is_vpn"))
    is_tor = bool(risk_obj.get("is_tor"))
    is_proxy = bool(risk_obj.get("is_proxy"))
    is_dc = bool(risk_obj.get("is_datacenter"))

    raw_risk = risk_obj.get("risk_score")
    risk_score = max(0, min(100, int(round(float(raw_risk))))) if raw_risk is not None else 0
    # Boost risk slightly if flags are explicitly set even when raw risk_score is 0
    flags: list[str] = []
    if is_dc:
        flags.append("机房")
    if is_proxy:
        flags.append("代理")
    if is_vpn:
        flags.append("VPN")
    if is_tor:
        flags.append("Tor")
    if is_mobile:
        flags.append("移动网络")

    if risk_score == 0 and (is_proxy or is_vpn or is_tor):
        risk_score = 45 if not is_tor else 80
    elif risk_score == 0 and is_dc:
        risk_score = 20

    purity_score = max(0, min(100, 100 - risk_score))

    if is_mobile:
        ip_type = "移动IP"
        is_res = True
    elif is_dc:
        ip_type = "机房IP"
        is_res = False
    else:
        ip_type = "住宅IP"
        is_res = True

    asn_str = str(isp.get("asn") or "")
    if asn_str and not asn_str.upper().startswith("AS"):
        asn_str = f"AS{asn_str}"

    return PurityResult(
        ok=True,
        provider="ipquery",
        ip=str(data.get("ip") or ip),
        ip_version="IPv6" if ":" in str(data.get("ip") or ip) else "IPv4",
        country=str(loc.get("country") or ""),
        country_code=str(loc.get("country_code") or "").upper(),
        region=str(loc.get("state") or ""),
        city=str(loc.get("city") or ""),
        asn=asn_str,
        org=str(isp.get("org") or isp.get("isp") or ""),
        purity_score=purity_score,
        risk_score=risk_score,
        grade=score_to_grade(purity_score),
        ip_type=ip_type,
        usage_raw="datacenter" if is_dc else ("mobile" if is_mobile else "residential"),
        is_residential=is_res,
        risk_flags=flags,
        raw=data,
    )


class IPQueryProvider(BasePurityProvider):
    """Free zero-key provider using https://api.ipquery.io/{ip}."""

    name = "ipquery"
    requires_proxy = False

    def __init__(self, timeout_sec: float = 10.0) -> None:
        self.timeout_sec = timeout_sec

    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        url = f"https://api.ipquery.io/{ip}?format=json"
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_sec,
                follow_redirects=True,
                headers={"User-Agent": _BROWSER_UA, "Accept": "application/json"},
            ) as client:
                resp = await client.get(url)
            if resp.status_code == 429:
                return PurityResult(
                    ok=False, provider=self.name, ip=ip, error_code="quota_exceeded", error="IPQuery 触发限流 (HTTP 429)"
                )
            if resp.status_code != 200:
                return PurityResult(
                    ok=False, provider=self.name, ip=ip, error_code="http_error", error=f"IPQuery HTTP {resp.status_code}"
                )
            return parse_ipquery_payload(ip, resp.json())
        except Exception as e:
            return PurityResult(
                ok=False, provider=self.name, ip=ip, error_code="network_error", error=f"IPQuery 查询失败: {type(e).__name__}: {e}"
            )


# ── 2. ProxyCheck.io ─────────────────────────────────────────────────────────
_PROXYCHECK_TYPE_MAP = {
    "residential": ("住宅IP", True),
    "wireless": ("移动IP", True),
    "business": ("商业IP", False),
    "hosting": ("机房IP", False),
    "vpn": ("VPN节点", False),
    "tor": ("Tor出口", False),
    "socks": ("SOCKS代理", False),
    "http": ("HTTP代理", False),
    "compromised server": ("失陷主机", False),
    "inference engine": ("机房/代理", False),
}


def parse_proxycheck_entry(ip: str, entry: dict[str, Any]) -> PurityResult:
    if not isinstance(entry, dict):
        return PurityResult(ok=False, provider="proxycheck", ip=ip, error="ProxyCheck 返回条目异常")

    is_proxy = str(entry.get("proxy") or "no").lower() == "yes"
    ptype_raw = str(entry.get("type") or "").strip()
    ptype_low = ptype_raw.lower()

    raw_risk = entry.get("risk")
    risk_score = max(0, min(100, int(round(float(raw_risk))))) if raw_risk is not None else (60 if is_proxy else 10)
    purity_score = 100 - risk_score

    ip_type, is_res = _PROXYCHECK_TYPE_MAP.get(ptype_low, (ptype_raw or "未知", None))
    if is_res is None:
        if "residential" in ptype_low or "isp" in ptype_low:
            is_res = True
            ip_type = "住宅IP"
        elif any(k in ptype_low for k in ("vpn", "host", "server", "proxy", "socks", "datacenter")):
            is_res = False

    flags: list[str] = []
    if is_proxy:
        flags.append("代理/VPN")
    if ptype_raw and ptype_low not in ("residential", "wireless"):
        flags.append(ptype_raw)
    if entry.get("operator") and isinstance(entry["operator"], dict) and entry["operator"].get("name"):
        flags.append(str(entry["operator"]["name"]))

    asn_str = str(entry.get("asn") or "")
    if asn_str and not asn_str.upper().startswith("AS"):
        asn_str = f"AS{asn_str}"

    return PurityResult(
        ok=True,
        provider="proxycheck",
        ip=ip,
        ip_version="IPv6" if ":" in ip else "IPv4",
        country=str(entry.get("country") or ""),
        country_code=str(entry.get("isocode") or "").upper(),
        region=str(entry.get("region") or ""),
        city=str(entry.get("city") or ""),
        asn=asn_str,
        org=str(entry.get("provider") or entry.get("organisation") or ""),
        purity_score=purity_score,
        risk_score=risk_score,
        grade=score_to_grade(purity_score),
        ip_type=ip_type,
        usage_raw=ptype_low,
        is_residential=is_res,
        risk_flags=flags,
        raw=entry,
    )


class ProxyCheckProvider(BasePurityProvider):
    """ProxyCheck.io v2 API (free 100/day without key, 1000/day with free key, supports batch)."""

    name = "proxycheck"
    requires_proxy = False

    def __init__(self, api_key: str = "", timeout_sec: float = 10.0) -> None:
        self.api_key = (api_key or "").strip()
        self.timeout_sec = timeout_sec

    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        res = await self.check_batch([ip])
        return res.get(ip) or PurityResult(ok=False, provider=self.name, ip=ip, error="无返回数据")

    async def check_batch(self, ips: list[str], concurrency: int = 1) -> dict[str, PurityResult]:
        if not ips:
            return {}
        results: dict[str, PurityResult] = {}
        params: dict[str, str] = {"vpn": "1", "asn": "1", "risk": "1"}
        if self.api_key:
            params["key"] = self.api_key

        async with httpx.AsyncClient(
            timeout=max(12.0, self.timeout_sec),
            follow_redirects=True,
            headers={"User-Agent": _BROWSER_UA},
        ) as client:
            # Query up to 25 IPs per POST call
            for start in range(0, len(ips), 25):
                chunk = ips[start : start + 25]
                try:
                    resp = await client.post(
                        "https://proxycheck.io/v2/",
                        params=params,
                        data={"ips": ",".join(chunk)},
                    )
                    if resp.status_code != 200:
                        code = "quota_exceeded" if resp.status_code == 429 else "http_error"
                        for ip in chunk:
                            results[ip] = PurityResult(
                                ok=False, provider=self.name, ip=ip, error_code=code, error=f"ProxyCheck HTTP {resp.status_code}"
                            )
                        continue

                    body = resp.json()
                    status = str(body.get("status") or "").lower()
                    if status in ("denied", "error"):
                        msg = str(body.get("message") or "ProxyCheck 拒绝请求（可能已达每日额度）")
                        code = "quota_exceeded" if "exhausted" in msg.lower() or "limit" in msg.lower() else "api_error"
                        for ip in ips[start:]:
                            results[ip] = PurityResult(
                                ok=False, provider=self.name, ip=ip, error_code=code, error=msg
                            )
                        break

                    for ip in chunk:
                        entry = body.get(ip)
                        if isinstance(entry, dict):
                            results[ip] = parse_proxycheck_entry(ip, entry)
                        else:
                            results[ip] = PurityResult(ok=False, provider=self.name, ip=ip, error="响应中未包含该 IP")
                except Exception as e:
                    for ip in chunk:
                        results[ip] = PurityResult(
                            ok=False, provider=self.name, ip=ip, error_code="network_error", error=f"ProxyCheck 请求失败: {type(e).__name__}: {e}"
                        )
        return results


# ── 3. ip-api.com (Free batch up to 100 IPs!) ────────────────────────────────
def parse_ip_api_entry(ip: str, data: dict[str, Any]) -> PurityResult:
    if not isinstance(data, dict) or data.get("status") != "success":
        return PurityResult(
            ok=False,
            provider="ip_api",
            ip=ip,
            error=str((data or {}).get("message") or "ip-api 查询失败"),
        )

    is_mobile = bool(data.get("mobile"))
    is_proxy = bool(data.get("proxy"))
    is_hosting = bool(data.get("hosting"))

    risk = 5
    flags: list[str] = []
    if is_hosting:
        risk += 35
        flags.append("机房/IDC")
    if is_proxy:
        risk += 40
        flags.append("代理/VPN")
    if is_mobile:
        flags.append("移动网络")
    risk = max(0, min(100, risk))
    purity = 100 - risk

    if is_mobile:
        ip_type = "移动IP"
        is_res = True
    elif is_hosting:
        ip_type = "机房IP"
        is_res = False
    else:
        ip_type = "住宅IP"
        is_res = True

    as_field = str(data.get("as") or "")
    asn = as_field.split(" ", 1)[0] if as_field.upper().startswith("AS") else ""
    org = str(data.get("org") or data.get("isp") or as_field)

    return PurityResult(
        ok=True,
        provider="ip_api",
        ip=str(data.get("query") or ip),
        ip_version="IPv6" if ":" in str(data.get("query") or ip) else "IPv4",
        country=str(data.get("country") or ""),
        country_code=str(data.get("countryCode") or "").upper(),
        region=str(data.get("regionName") or ""),
        city=str(data.get("city") or ""),
        asn=asn,
        org=org,
        purity_score=purity,
        risk_score=risk,
        grade=score_to_grade(purity),
        ip_type=ip_type,
        usage_raw="hosting" if is_hosting else ("mobile" if is_mobile else "residential"),
        is_residential=is_res,
        risk_flags=flags,
        raw=data,
    )


class IPApiComProvider(BasePurityProvider):
    """Free zero-key provider using http://ip-api.com/batch (up to 100 IPs per request!)."""

    name = "ip_api"
    requires_proxy = False

    _FIELDS = "status,message,country,countryCode,regionName,city,isp,org,as,mobile,proxy,hosting,query"

    def __init__(self, timeout_sec: float = 10.0) -> None:
        self.timeout_sec = timeout_sec

    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        res = await self.check_batch([ip])
        return res.get(ip) or PurityResult(ok=False, provider=self.name, ip=ip, error="无返回数据")

    async def check_batch(self, ips: list[str], concurrency: int = 1) -> dict[str, PurityResult]:
        if not ips:
            return {}
        results: dict[str, PurityResult] = {}
        url = f"http://ip-api.com/batch?fields={self._FIELDS}&lang=zh-CN"

        async with httpx.AsyncClient(
            timeout=max(12.0, self.timeout_sec),
            headers={"User-Agent": _BROWSER_UA},
        ) as client:
            for start in range(0, len(ips), 100):
                chunk = ips[start : start + 100]
                try:
                    resp = await client.post(url, json=chunk)
                    if resp.status_code == 429:
                        for ip in chunk:
                            results[ip] = PurityResult(
                                ok=False, provider=self.name, ip=ip, error_code="quota_exceeded", error="ip-api 触发频率限制 (HTTP 429)"
                            )
                        continue
                    if resp.status_code != 200:
                        for ip in chunk:
                            results[ip] = PurityResult(
                                ok=False, provider=self.name, ip=ip, error_code="http_error", error=f"ip-api HTTP {resp.status_code}"
                            )
                        continue
                    arr = resp.json()
                    if isinstance(arr, list):
                        for item in arr:
                            q = str(item.get("query") or "")
                            if q:
                                results[q] = parse_ip_api_entry(q, item)
                    for ip in chunk:
                        if ip not in results:
                            results[ip] = PurityResult(ok=False, provider=self.name, ip=ip, error="批量结果缺失该 IP")
                except Exception as e:
                    for ip in chunk:
                        results[ip] = PurityResult(
                            ok=False, provider=self.name, ip=ip, error_code="network_error", error=f"ip-api 请求失败: {type(e).__name__}: {e}"
                        )
        return results


# ── 4. IP2Location.io (Free 1000/day no key, 50k/mo with free key) ───────────
def parse_ip2location_payload(ip: str, data: dict[str, Any]) -> PurityResult:
    if not isinstance(data, dict) or data.get("error"):
        err = data.get("error") if isinstance(data, dict) else "返回格式异常"
        if isinstance(err, dict):
            err = err.get("error_message") or str(err)
        return PurityResult(ok=False, provider="ip2location", ip=ip, error=str(err))

    is_proxy = bool(data.get("is_proxy"))
    proxy_obj = data.get("proxy") if isinstance(data.get("proxy"), dict) else {}
    fraud = data.get("fraud_score")

    flags: list[str] = []
    if is_proxy:
        flags.append("代理")
    if proxy_obj.get("is_vpn"):
        flags.append("VPN")
    if proxy_obj.get("is_tor"):
        flags.append("Tor")
    if proxy_obj.get("is_data_center"):
        flags.append("机房")
    if proxy_obj.get("is_residential_proxy"):
        flags.append("住宅代理")
    if proxy_obj.get("is_spammer"):
        flags.append("垃圾邮件")
    if proxy_obj.get("is_scanner"):
        flags.append("扫描器")
    if proxy_obj.get("threat") and str(proxy_obj.get("threat")) != "-":
        flags.append(str(proxy_obj.get("threat")))

    if fraud is not None:
        risk_score = max(0, min(100, int(round(float(fraud)))))
    else:
        risk_score = 10
        if is_proxy:
            risk_score += 45
        if proxy_obj.get("is_data_center"):
            risk_score += 25
        if proxy_obj.get("is_tor"):
            risk_score += 35
        if proxy_obj.get("is_vpn"):
            risk_score += 25
        risk_score = max(0, min(100, risk_score))

    purity_score = 100 - risk_score

    usage_type = str(data.get("usage_type") or proxy_obj.get("proxy_type") or "").upper()
    is_res: bool | None = None
    if proxy_obj.get("is_data_center") or "DCH" in usage_type:
        ip_type = "机房IP"
        is_res = False
    elif "MOB" in usage_type:
        ip_type = "移动IP"
        is_res = True
    elif "ISP" in usage_type:
        ip_type = "住宅IP"
        is_res = True
    elif "COM" in usage_type:
        ip_type = "商业IP"
        is_res = False
    elif is_proxy:
        ip_type = "代理IP"
        is_res = False
    else:
        ip_type = "常规IP"

    asn_num = str(data.get("asn") or "").strip()
    asn_str = f"AS{asn_num}" if asn_num and asn_num != "-" and not asn_num.upper().startswith("AS") else (asn_num if asn_num != "-" else "")

    return PurityResult(
        ok=True,
        provider="ip2location",
        ip=str(data.get("ip") or ip),
        ip_version="IPv6" if ":" in str(data.get("ip") or ip) else "IPv4",
        country=str(data.get("country_name") or ""),
        country_code=str(data.get("country_code") or "").upper(),
        region=str(data.get("region_name") or ""),
        city=str(data.get("city_name") or ""),
        asn=asn_str,
        org=str(data.get("as") or ""),
        purity_score=purity_score,
        risk_score=risk_score,
        grade=score_to_grade(purity_score),
        ip_type=ip_type,
        usage_raw=usage_type.lower(),
        is_residential=is_res,
        risk_flags=flags,
        raw=data,
    )


class IP2LocationProvider(BasePurityProvider):
    """IP2Location.io API (1000/day free without key; 50k/mo with free API key)."""

    name = "ip2location"
    requires_proxy = False

    def __init__(self, api_key: str = "", timeout_sec: float = 10.0) -> None:
        self.api_key = (api_key or "").strip()
        self.timeout_sec = timeout_sec

    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        params = {"ip": ip}
        if self.api_key:
            params["key"] = self.api_key
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_sec,
                follow_redirects=True,
                headers={"User-Agent": _BROWSER_UA},
            ) as client:
                resp = await client.get("https://api.ip2location.io/", params=params)
            if resp.status_code == 429:
                return PurityResult(
                    ok=False, provider=self.name, ip=ip, error_code="quota_exceeded", error="IP2Location 额度已用完 (HTTP 429)"
                )
            if resp.status_code != 200:
                return PurityResult(
                    ok=False, provider=self.name, ip=ip, error_code="http_error", error=f"IP2Location HTTP {resp.status_code}"
                )
            return parse_ip2location_payload(ip, resp.json())
        except Exception as e:
            return PurityResult(
                ok=False, provider=self.name, ip=ip, error_code="network_error", error=f"IP2Location 查询失败: {type(e).__name__}: {e}"
            )


# ── 5. AbuseIPDB (Free 1000/day with API key) ────────────────────────────────
def parse_abuseipdb_payload(ip: str, body: dict[str, Any]) -> PurityResult:
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, dict):
        return PurityResult(ok=False, provider="abuseipdb", ip=ip, error="AbuseIPDB 返回格式异常")

    score = data.get("abuseConfidenceScore")
    risk_score = max(0, min(100, int(round(float(score))))) if score is not None else 0
    purity_score = 100 - risk_score

    usage = str(data.get("usageType") or "")
    usage_low = usage.lower()
    is_tor = bool(data.get("isTor"))
    total_reports = int(data.get("totalReports") or 0)

    is_res: bool | None = None
    if "data center" in usage_low or "hosting" in usage_low or "transit" in usage_low:
        ip_type = "机房IP"
        is_res = False
    elif "fixed line isp" in usage_low or "residential" in usage_low:
        ip_type = "住宅IP"
        is_res = True
    elif "mobile" in usage_low:
        ip_type = "移动IP"
        is_res = True
    elif "commercial" in usage_low:
        ip_type = "商业IP"
        is_res = False
    else:
        ip_type = usage or "未知"

    flags: list[str] = []
    if is_tor:
        flags.append("Tor")
    if total_reports > 0:
        flags.append(f"举报{total_reports}次")
    if is_res is False:
        flags.append("机房")

    return PurityResult(
        ok=True,
        provider="abuseipdb",
        ip=str(data.get("ipAddress") or ip),
        ip_version=f"IPv{data.get('ipVersion', 4)}",
        country=str(data.get("countryName") or data.get("countryCode") or ""),
        country_code=str(data.get("countryCode") or "").upper(),
        org=str(data.get("isp") or data.get("domain") or ""),
        purity_score=purity_score,
        risk_score=risk_score,
        grade=score_to_grade(purity_score),
        ip_type=ip_type,
        usage_raw=usage_low,
        is_residential=is_res,
        risk_flags=flags,
        raw=data,
    )


class AbuseIPDBProvider(BasePurityProvider):
    """AbuseIPDB v2 API (free 1000/day with API key at abuseipdb.com)."""

    name = "abuseipdb"
    requires_proxy = False

    def __init__(self, api_key: str = "", timeout_sec: float = 10.0) -> None:
        self.api_key = (api_key or "").strip()
        self.timeout_sec = timeout_sec

    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        if not self.api_key:
            return PurityResult(
                ok=False,
                provider=self.name,
                ip=ip,
                error_code="need_key",
                error="未配置 AbuseIPDB API Key（可在 abuseipdb.com 免费申请每日 1000 次额度）",
            )
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.get(
                    "https://api.abuseipdb.com/api/v2/check",
                    params={"ipAddress": ip, "maxAgeInDays": "90", "verbose": ""},
                    headers={"Key": self.api_key, "Accept": "application/json", "User-Agent": _BROWSER_UA},
                )
            if resp.status_code == 401:
                return PurityResult(ok=False, provider=self.name, ip=ip, error_code="invalid_key", error="AbuseIPDB API Key 无效 (HTTP 401)")
            if resp.status_code == 429:
                return PurityResult(ok=False, provider=self.name, ip=ip, error_code="quota_exceeded", error="AbuseIPDB 每日额度已用完 (HTTP 429)")
            if resp.status_code != 200:
                return PurityResult(ok=False, provider=self.name, ip=ip, error_code="http_error", error=f"AbuseIPDB HTTP {resp.status_code}")
            return parse_abuseipdb_payload(ip, resp.json())
        except Exception as e:
            return PurityResult(ok=False, provider=self.name, ip=ip, error_code="network_error", error=f"AbuseIPDB 查询失败: {type(e).__name__}: {e}")


# ── 6. vpnapi.io (Free 1000/day with API key) ────────────────────────────────
def parse_vpnapi_payload(ip: str, data: dict[str, Any]) -> PurityResult:
    if not isinstance(data, dict) or data.get("message"):
        return PurityResult(ok=False, provider="vpnapi", ip=ip, error=str((data or {}).get("message") or "vpnapi 查询失败"))

    sec = data.get("security") or {}
    loc = data.get("location") or {}
    net = data.get("network") or {}

    is_vpn = bool(sec.get("vpn"))
    is_proxy = bool(sec.get("proxy"))
    is_tor = bool(sec.get("tor"))
    is_relay = bool(sec.get("relay"))

    risk = 5
    flags: list[str] = []
    if is_vpn:
        risk += 40
        flags.append("VPN")
    if is_proxy:
        risk += 40
        flags.append("代理")
    if is_tor:
        risk += 50
        flags.append("Tor")
    if is_relay:
        risk += 25
        flags.append("中继")
    risk = max(0, min(100, risk))
    purity = 100 - risk

    if is_tor:
        ip_type = "Tor出口"
        is_res = False
    elif is_vpn or is_proxy:
        ip_type = "机房/代理"
        is_res = False
    elif is_relay:
        ip_type = "中继IP"
        is_res = False
    else:
        ip_type = "纯净IP"
        is_res = True

    asn_str = str(net.get("autonomous_system_number") or "")
    if asn_str and not asn_str.upper().startswith("AS"):
        asn_str = f"AS{asn_str}"

    return PurityResult(
        ok=True,
        provider="vpnapi",
        ip=str(data.get("ip") or ip),
        ip_version="IPv6" if ":" in str(data.get("ip") or ip) else "IPv4",
        country=str(loc.get("country") or ""),
        country_code=str(loc.get("country_code") or "").upper(),
        region=str(loc.get("region") or ""),
        city=str(loc.get("city") or ""),
        asn=asn_str,
        org=str(net.get("autonomous_system_organization") or ""),
        purity_score=purity,
        risk_score=risk,
        grade=score_to_grade(purity),
        ip_type=ip_type,
        is_residential=is_res,
        risk_flags=flags,
        raw=data,
    )


class VpnApiProvider(BasePurityProvider):
    """vpnapi.io API (free 1000/day with API key at vpnapi.io)."""

    name = "vpnapi"
    requires_proxy = False

    def __init__(self, api_key: str = "", timeout_sec: float = 10.0) -> None:
        self.api_key = (api_key or "").strip()
        self.timeout_sec = timeout_sec

    async def check_ip(self, ip: str, proxy_url: str | None = None) -> PurityResult:
        if not self.api_key:
            return PurityResult(
                ok=False,
                provider=self.name,
                ip=ip,
                error_code="need_key",
                error="未配置 vpnapi.io API Key（可在 vpnapi.io 免费申请每日 1000 次额度）",
            )
        try:
            async with httpx.AsyncClient(timeout=self.timeout_sec, headers={"User-Agent": _BROWSER_UA}) as client:
                resp = await client.get(f"https://vpnapi.io/api/{ip}", params={"key": self.api_key})
            if resp.status_code == 401:
                return PurityResult(ok=False, provider=self.name, ip=ip, error_code="invalid_key", error="vpnapi.io Key 无效 (HTTP 401)")
            if resp.status_code == 429:
                return PurityResult(ok=False, provider=self.name, ip=ip, error_code="quota_exceeded", error="vpnapi.io 每日额度已用完 (HTTP 429)")
            if resp.status_code != 200:
                return PurityResult(ok=False, provider=self.name, ip=ip, error_code="http_error", error=f"vpnapi.io HTTP {resp.status_code}")
            return parse_vpnapi_payload(ip, resp.json())
        except Exception as e:
            return PurityResult(ok=False, provider=self.name, ip=ip, error_code="network_error", error=f"vpnapi.io 查询失败: {type(e).__name__}: {e}")
