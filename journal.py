"""SQLite Trade & Signal Audit Journal for Whook."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class TradeJournal:
    """Thread-safe SQLite audit log of incoming TradingView alerts and risk decisions."""

    def __init__(self, db_path: str | Path = "whook_journal.db") -> None:
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS alert_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp_utc TEXT NOT NULL,
                    source_ip TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    command TEXT NOT NULL,
                    leverage REAL,
                    notional_usd REAL,
                    decision TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    dry_run INTEGER NOT NULL,
                    raw_alert TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def record(
        self,
        *,
        source_ip: str,
        symbol: str,
        command: str,
        leverage: float | None,
        notional_usd: float | None,
        decision: str,
        reason: str,
        dry_run: bool,
        raw_alert: str,
    ) -> int:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO alert_events (
                    timestamp_utc, source_ip, symbol, command, leverage,
                    notional_usd, decision, reason, dry_run, raw_alert
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ts,
                    source_ip or "unknown",
                    symbol or "-",
                    command or "unknown",
                    leverage,
                    notional_usd,
                    decision,
                    reason,
                    1 if dry_run else 0,
                    raw_alert.strip(),
                ),
            )
            conn.commit()
            return int(cur.lastrowid)

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 500))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, timestamp_utc, source_ip, symbol, command, leverage,
                       notional_usd, decision, reason, dry_run, raw_alert
                FROM alert_events
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        return [
            {**dict(row), "dry_run": bool(row["dry_run"])}
            for row in rows
        ]

    def stats(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT decision, COUNT(*) AS cnt FROM alert_events GROUP BY decision"
            ).fetchall()
        counts = {row["decision"]: int(row["cnt"]) for row in rows}
        total = sum(counts.values())
        return {
            "total_alerts": total,
            "approved_count": counts.get("APPROVED", 0),
            "dry_run_count": counts.get("DRY_RUN", 0),
            "blocked_count": counts.get("BLOCKED", 0),
            "kill_switch_count": counts.get("KILL_SWITCH", 0),
        }

    def clear(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM alert_events")
            conn.commit()
