"""Durable event journal for provider-session execution."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS session_events (
    session_id TEXT NOT NULL, sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    provider_event_id TEXT NOT NULL, event_type TEXT NOT NULL,
    payload TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(session_id, provider_event_id)
);
CREATE TABLE IF NOT EXISTS session_commands (
    session_id TEXT NOT NULL, idempotency_key TEXT NOT NULL,
    payload TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')),
    contract_json TEXT,
    outcome_json TEXT,
    PRIMARY KEY(session_id, idempotency_key)
);
"""


class EventStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = FULL")
            conn.executescript(_SCHEMA)
            columns = {
                row[1] for row in conn.execute("PRAGMA table_info(session_commands)")
            }
            if "contract_json" not in columns:
                conn.execute("ALTER TABLE session_commands ADD COLUMN contract_json TEXT")
            if "outcome_json" not in columns:
                conn.execute("ALTER TABLE session_commands ADD COLUMN outcome_json TEXT")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        return conn

    def append(
        self,
        session_id: str,
        event_id: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> tuple[int, bool]:
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                """INSERT INTO session_events (session_id, provider_event_id, event_type, payload)
                   VALUES (?,?,?,?) ON CONFLICT(session_id, provider_event_id) DO NOTHING""",
                (session_id, event_id, event_type, body),
            )
            if not cursor.rowcount:
                row = conn.execute(
                    "SELECT sequence, payload, event_type FROM session_events "
                    "WHERE session_id=? AND provider_event_id=?",
                    (session_id, event_id),
                ).fetchone()
                if row["payload"] != body or row["event_type"] != event_type:
                    raise ValueError("provider event ID was reused with different content")
                return int(row["sequence"]), False
            return int(cursor.lastrowid), True

    def replay(
        self,
        session_id: str,
        after_sequence: int = 0,
        *,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        if not 1 <= limit <= 5_000:
            raise ValueError("limit must be from 1 to 5000")
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(
                """SELECT sequence, provider_event_id, event_type, payload FROM session_events
                   WHERE session_id=? AND sequence>? ORDER BY sequence LIMIT ?""",
                (session_id, after_sequence, limit),
            ).fetchall()
            return [
                {
                    "sequence": row["sequence"],
                    "event_id": row["provider_event_id"],
                    "type": row["event_type"],
                    **json.loads(row["payload"]),
                }
                for row in rows
            ]

    def record_command(
        self,
        session_id: str,
        idempotency_key: str,
        payload: dict[str, Any],
        contract: dict[str, Any],
    ) -> bool:
        body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        contract_json = json.dumps(contract, sort_keys=True, separators=(",", ":"))
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                """INSERT INTO session_commands
                   (session_id, idempotency_key, payload, created_at, contract_json)
                   VALUES (?,?,?,datetime('now'),?)
                   ON CONFLICT(session_id, idempotency_key) DO NOTHING""",
                (session_id, idempotency_key, body, contract_json),
            )
            if not cursor.rowcount:
                row = conn.execute(
                    """SELECT payload, contract_json FROM session_commands
                       WHERE session_id=? AND idempotency_key=?""",
                    (session_id, idempotency_key),
                ).fetchone()
                if row["payload"] != body:
                    raise ValueError("idempotency key was reused with a different command")
                if row["contract_json"] not in (None, contract_json):
                    raise ValueError("idempotency key was reused with a different session contract")
                if row["contract_json"] is None:
                    conn.execute(
                        """UPDATE session_commands SET contract_json=?
                           WHERE session_id=? AND idempotency_key=?""",
                        (contract_json, session_id, idempotency_key),
                    )
                return False
            return True

    def get_outcome(self, session_id: str, idempotency_key: str) -> dict[str, Any] | None:
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                """SELECT outcome_json FROM session_commands
                   WHERE session_id=? AND idempotency_key=?""",
                (session_id, idempotency_key),
            ).fetchone()
            if row is None or row["outcome_json"] is None:
                return None
            return json.loads(row["outcome_json"])

    def save_outcome(self, session_id: str, idempotency_key: str, outcome: dict[str, Any]) -> None:
        body = json.dumps(outcome, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                """UPDATE session_commands SET outcome_json=?
                   WHERE session_id=? AND idempotency_key=? AND outcome_json IS NULL""",
                (body, session_id, idempotency_key),
            )
            if cursor.rowcount != 1:
                row = conn.execute(
                    """SELECT outcome_json FROM session_commands
                       WHERE session_id=? AND idempotency_key=?""",
                    (session_id, idempotency_key),
                ).fetchone()
                if row is None or row["outcome_json"] != body:
                    raise ValueError("session outcome was changed after completion")
