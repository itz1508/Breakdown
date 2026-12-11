"""SQLite-backed task receipt and finding storage for repo-local workflow tools."""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS receipts (
    invocation_id  TEXT,
    stage          TEXT NOT NULL,
    tool           TEXT NOT NULL,
    input_hash     TEXT NOT NULL,
    status         TEXT NOT NULL,
    result_hash    TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at   TEXT
);
CREATE TABLE IF NOT EXISTS stage_receipts (
    receipt_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    stage        TEXT NOT NULL,
    attempt      INTEGER NOT NULL DEFAULT 1,
    ok           INTEGER NOT NULL CHECK (ok IN (0,1)),
    input_hash   TEXT NOT NULL,
    output_hash  TEXT,
    error        TEXT,
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hook_decisions (
    decision_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    hook         TEXT NOT NULL,
    decision     TEXT NOT NULL,
    approver     TEXT NOT NULL,
    created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bearer_tokens (
    token_hash        TEXT PRIMARY KEY,
    package_sha256    TEXT NOT NULL,
    source_checkpoint TEXT NOT NULL,
    approver          TEXT NOT NULL,
    status            TEXT NOT NULL CHECK (status IN ('issued','consumed')),
    issued_at         TEXT NOT NULL,
    consumed_at       TEXT
);
CREATE TABLE IF NOT EXISTS findings (
    finding_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    claim       TEXT,
    source      TEXT,
    excerpt     TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class TaskStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = FULL")
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def begin_invocation(self, invocation_id: str, stage: str, tool: str, input_hash: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """INSERT INTO receipts
                   (invocation_id, stage, tool, input_hash, status, created_at)
                   VALUES (?,?,?,?,'started',?)""",
                (invocation_id, stage, tool, input_hash, _now()),
            )

    def complete_invocation(self, invocation_id: str, *, ok: bool, result_hash: str = "") -> None:
        status = "completed" if ok else "failed"
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """UPDATE receipts
                   SET status=?, result_hash=?, completed_at=?
                   WHERE invocation_id=? AND status='started'""",
                (status, result_hash, _now(), invocation_id),
            )

    def record_stage(
        self,
        stage: str,
        *,
        ok: bool,
        input_hash: str,
        output_hash: str = "",
        error: str | None = None,
        attempt: int = 1,
    ) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """INSERT INTO stage_receipts
                   (stage, attempt, ok, input_hash, output_hash, error, created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (stage, attempt, int(ok), input_hash, output_hash, error, _now()),
            )

    def record_hook(self, hook: str, decision: str, approver: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT INTO hook_decisions (hook, decision, approver, created_at) "
                "VALUES (?,?,?,?)",
                (hook, decision, approver, _now()),
            )

    def issue_token(self, package_sha256: str, source_checkpoint: str, approver: str) -> str:
        token = secrets.token_urlsafe(32)
        token_hash = _sha256(token)
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """INSERT INTO bearer_tokens
                   (token_hash, package_sha256, source_checkpoint, approver, status, issued_at)
                   VALUES (?,?,?,?,'issued',?)""",
                (token_hash, package_sha256, source_checkpoint, approver, _now()),
            )
        return token

    def consume_token(self, token: str, package_sha256: str, source_checkpoint: str) -> bool:
        token_hash = _sha256(token)
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT package_sha256, source_checkpoint, status FROM bearer_tokens "
                "WHERE token_hash=?",
                (token_hash,),
            ).fetchone()
            if (
                not row
                or row[0] != package_sha256
                or row[1] != source_checkpoint
                or row[2] != "issued"
            ):
                return False
            conn.execute(
                "UPDATE bearer_tokens SET status='consumed', consumed_at=? WHERE token_hash=?",
                (_now(), token_hash),
            )
            return True

    def record_finding(self, claim: str, source: str, excerpt: str, evidence: str | None) -> int:
        if not all(isinstance(value, str) and value for value in (claim, source, excerpt)):
            raise ValueError("claim, source, and excerpt must be non-empty strings")
        if not isinstance(evidence, str) or excerpt not in evidence:
            raise ValueError("finding evidence is missing or does not contain the exact excerpt")
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "INSERT INTO findings (claim, source, excerpt, created_at) VALUES (?,?,?,?)",
                (claim, source, excerpt, _now()),
            )
            return int(cursor.lastrowid)
