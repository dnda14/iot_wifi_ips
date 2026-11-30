"""Persistent outbox with retry backoff for fog-to-cloud windows."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from shared.ips_core import canonical_json


@dataclass(frozen=True, slots=True)
class OutboxItem:
    window_id: str
    payload_json: str
    attempts: int
    next_attempt_at: float


class Outbox:
    """SQLite-backed FIFO queue that survives fog restarts."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
    ) -> None:
        self.db_path = str(db_path)
        self.base_delay = float(base_delay)
        self.max_delay = float(max_delay)
        Path(self.db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_db(self) -> None:
        with closing(self._connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS outbox (
                    window_id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    next_attempt_at REAL NOT NULL,
                    last_error TEXT
                )
                """
            )
            db.execute(
                "CREATE INDEX IF NOT EXISTS idx_outbox_due "
                "ON outbox(next_attempt_at, created_at)"
            )

    def enqueue(
        self,
        window_id: str,
        payload: Mapping[str, Any],
        *,
        now: float | None = None,
    ) -> bool:
        timestamp = time.time() if now is None else float(now)
        payload_json = canonical_json(payload)
        with closing(self._connect()) as db, db:
            cursor = db.execute(
                """
                INSERT OR IGNORE INTO outbox
                    (window_id, payload, created_at, attempts, next_attempt_at)
                VALUES (?, ?, ?, 0, ?)
                """,
                (window_id, payload_json, timestamp, timestamp),
            )
            return cursor.rowcount > 0

    def due(self, *, now: float | None = None, limit: int = 10) -> list[OutboxItem]:
        timestamp = time.time() if now is None else float(now)
        with closing(self._connect()) as db:
            rows = db.execute(
                """
                SELECT window_id, payload, attempts, next_attempt_at
                FROM outbox
                WHERE next_attempt_at <= ?
                ORDER BY next_attempt_at, created_at, window_id
                LIMIT ?
                """,
                (timestamp, max(1, int(limit))),
            ).fetchall()
        return [
            OutboxItem(
                window_id=row["window_id"],
                payload_json=row["payload"],
                attempts=row["attempts"],
                next_attempt_at=row["next_attempt_at"],
            )
            for row in rows
        ]

    def mark_sent(self, window_id: str) -> None:
        with closing(self._connect()) as db, db:
            db.execute("DELETE FROM outbox WHERE window_id = ?", (window_id,))

    def mark_failed(
        self,
        window_id: str,
        error: str,
        *,
        now: float | None = None,
    ) -> None:
        timestamp = time.time() if now is None else float(now)
        with closing(self._connect()) as db, db:
            row = db.execute(
                "SELECT attempts FROM outbox WHERE window_id = ?",
                (window_id,),
            ).fetchone()
            if row is None:
                return
            attempts = int(row["attempts"]) + 1
            delay = min(
                self.max_delay,
                self.base_delay * (2 ** min(attempts - 1, 16)),
            )
            db.execute(
                """
                UPDATE outbox
                SET attempts = ?, next_attempt_at = ?, last_error = ?
                WHERE window_id = ?
                """,
                (attempts, timestamp + delay, str(error)[:1000], window_id),
            )

    def get(self, window_id: str) -> OutboxItem | None:
        with closing(self._connect()) as db:
            row = db.execute(
                """
                SELECT window_id, payload, attempts, next_attempt_at
                FROM outbox
                WHERE window_id = ?
                """,
                (window_id,),
            ).fetchone()
        if row is None:
            return None
        return OutboxItem(
            window_id=row["window_id"],
            payload_json=row["payload"],
            attempts=row["attempts"],
            next_attempt_at=row["next_attempt_at"],
        )

    def pending_count(self) -> int:
        with closing(self._connect()) as db:
            row = db.execute("SELECT COUNT(*) AS total FROM outbox").fetchone()
        return int(row["total"]) if row is not None else 0

    def __len__(self) -> int:
        return self.pending_count()
