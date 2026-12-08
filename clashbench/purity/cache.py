"""Local SQLite cache for IP purity lookups to save API quota (especially CleanIP daily quota)."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from clashbench.purity.base import PurityResult


class PurityCache:
    """Thread/async-safe simple SQLite cache keyed by (provider, ip)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ip_purity_cache (
                    provider TEXT NOT NULL,
                    ip TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (provider, ip)
                )
                """
            )
            conn.commit()

    def get(self, provider: str, ip: str, ttl_hours: int = 24) -> PurityResult | None:
        if ttl_hours <= 0 or not ip:
            return None
        cutoff = time.time() - ttl_hours * 3600
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT payload, updated_at FROM ip_purity_cache WHERE provider = ? AND ip = ?",
                (provider, ip),
            ).fetchone()
        if not row:
            return None
        payload_str, updated_at = row
        if updated_at < cutoff:
            return None
        try:
            res = PurityResult.from_dict(json.loads(payload_str))
            res.cached = True
            return res
        except Exception:
            return None

    def set(self, provider: str, ip: str, result: PurityResult) -> None:
        if not result.ok or not ip:
            return
        data = result.to_dict()
        data["cached"] = False
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO ip_purity_cache (provider, ip, payload, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (provider, ip, json.dumps(data, ensure_ascii=False), time.time()),
            )
            conn.commit()

    def clear(self, provider: str | None = None) -> int:
        with sqlite3.connect(self.db_path) as conn:
            if provider:
                cur = conn.execute("DELETE FROM ip_purity_cache WHERE provider = ?", (provider,))
            else:
                cur = conn.execute("DELETE FROM ip_purity_cache")
            conn.commit()
            return cur.rowcount

    def stats(self) -> dict[str, int]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT provider, COUNT(*) FROM ip_purity_cache GROUP BY provider"
            ).fetchall()
        return {str(r[0]): int(r[1]) for r in rows}
