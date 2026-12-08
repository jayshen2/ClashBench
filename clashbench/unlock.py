"""Optional lightweight AI & streaming platform unlock checks."""

from __future__ import annotations

import asyncio
import httpx


async def _check_chatgpt(client: httpx.AsyncClient) -> str:
    try:
        r = await client.get("https://chatgpt.com/cdn-cgi/trace")
        if r.status_code == 200:
            r2 = await client.get("https://api.openai.com/v1/models")
            if r2.status_code in (200, 401):
                return "解锁"
            if r2.status_code == 403:
                return "受限"
            return f"HTTP {r2.status_code}"
        return "受限"
    except Exception:
        return "失败"


async def _check_claude(client: httpx.AsyncClient) -> str:
    try:
        r = await client.get("https://claude.ai/login", follow_redirects=False)
        if r.status_code in (200, 301, 302, 307, 308):
            loc = r.headers.get("location", "")
            if "unavailable" in loc.lower():
                return "不支持"
            return "解锁"
        if r.status_code == 403:
            return "风控"
        return f"HTTP {r.status_code}"
    except Exception:
        return "失败"


async def _check_gemini(client: httpx.AsyncClient) -> str:
    try:
        r = await client.get("https://gemini.google.com/app", follow_redirects=True)
        txt = r.text[:4000] if r.status_code == 200 else ""
        if r.status_code == 200 and ("45631641,null,true" in txt or "gemini" in str(r.url).lower()):
            if "not available in your country" in txt.lower():
                return "不支持"
            return "解锁"
        return "受限"
    except Exception:
        return "失败"


async def _check_netflix(client: httpx.AsyncClient) -> str:
    try:
        # Non-originals title (Breaking Bad 70143836) vs originals (80018499)
        r = await client.get("https://www.netflix.com/title/70143836", follow_redirects=True)
        if r.status_code == 200:
            return "完整解锁"
        r2 = await client.get("https://www.netflix.com/title/80018499", follow_redirects=True)
        if r2.status_code == 200:
            return "仅自制剧"
        return "未解锁"
    except Exception:
        return "失败"


async def _check_tiktok(client: httpx.AsyncClient) -> str:
    try:
        r = await client.get("https://www.tiktok.com/cdn-cgi/trace")
        if r.status_code == 200 and "loc=" in r.text:
            for line in r.text.splitlines():
                if line.startswith("loc="):
                    loc = line.split("=", 1)[1].strip()
                    if loc in ("CN", "HK"):
                        return f"受限({loc})"
                    return f"解锁({loc})"
        return "未解锁"
    except Exception:
        return "失败"


_CHECKERS = {
    "chatgpt": _check_chatgpt,
    "claude": _check_claude,
    "gemini": _check_gemini,
    "netflix": _check_netflix,
    "tiktok": _check_tiktok,
}


async def check_unlocks(
    proxy_url: str,
    services: list[str],
    timeout_sec: float = 8.0,
) -> dict[str, str]:
    """Run requested platform unlock probes concurrently over `proxy_url`."""
    chosen = [s.lower().strip() for s in services if s.lower().strip() in _CHECKERS]
    if not chosen:
        return {}
    async with httpx.AsyncClient(
        proxy=proxy_url,
        trust_env=False,
        timeout=timeout_sec,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        },
    ) as client:
        tasks = [_CHECKERS[s](client) for s in chosen]
        results = await asyncio.gather(*tasks, return_exceptions=True)
    out: dict[str, str] = {}
    for svc, res in zip(chosen, results):
        out[svc] = res if isinstance(res, str) else "失败"
    return out
