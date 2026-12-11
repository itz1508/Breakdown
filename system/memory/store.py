"""SQLite-backed, revisioned memory with provenance and optimistic concurrency."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Literal

Access = Literal["read_only", "read_write"]
Provenance = Literal["user_confirmed", "verified_artifact", "agent_note", "summary"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_stores (
    store_id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL,
    scope TEXT NOT NULL, access TEXT NOT NULL CHECK(access IN ('read_only','read_write')),
    archived_at TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    store_id TEXT NOT NULL, path TEXT NOT NULL, content TEXT NOT NULL,
    content_sha256 TEXT NOT NULL, revision INTEGER NOT NULL,
    provenance TEXT NOT NULL, source_refs TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT,
    PRIMARY KEY(store_id, path),
    FOREIGN KEY(store_id) REFERENCES memory_stores(store_id)
);
CREATE TABLE IF NOT EXISTS memory_versions (
    store_id TEXT NOT NULL, path TEXT NOT NULL, revision INTEGER NOT NULL,
    content TEXT NOT NULL, content_sha256 TEXT NOT NULL,
    provenance TEXT NOT NULL, source_refs TEXT NOT NULL, created_at TEXT NOT NULL,
    PRIMARY KEY(store_id, path, revision),
    FOREIGN KEY(store_id, path) REFERENCES memories(store_id, path)
);
"""

class _ClosingConnection:
    """Close SQLite handles after context-managed commit or rollback."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def __enter__(self) -> sqlite3.Connection:
        return self.connection

    def __getattr__(self, name: str) -> Any:
        """Support legacy callers that use the wrapper as a connection directly."""
        return getattr(self.connection, name)

    def __exit__(self, exc_type: type[BaseException] | None,
                 exc: BaseException | None, traceback: object) -> None:
        try:
            if exc_type is None:
                self.connection.commit()
            else:
                self.connection.rollback()
        finally:
            self.connection.close()


class MemoryStoreError(RuntimeError):
    """Base memory error."""


class MemoryConflictError(MemoryStoreError):
    """The caller's content hash precondition was stale."""


class MemoryNotFoundError(MemoryStoreError):
    """The requested store or memory does not exist."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _path(value: str) -> str:
    if not isinstance(value, str) or not value.startswith("/") or "\\" in value or "\x00" in value:
        raise ValueError("memory path must be an absolute POSIX memory path")
    path = PurePosixPath(value)
    if ".." in path.parts or path.as_posix() != value or value == "/" or len(value) > 512:
        raise ValueError("memory path must be normalized, relative to its store, and non-root")
    return path.as_posix()


def _refs(refs: dict[str, Any] | None) -> str:
    if refs is None:
        return "{}"
    if not isinstance(refs, dict):
        raise TypeError("source references must be a JSON object")
    return json.dumps(refs, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class MemoryRecord:
    def __init__(self, row: sqlite3.Row) -> None:
        self.store_id: str = row["store_id"]
        self.path: str = row["path"]
        self.content: str = row["content"]
        self.content_sha256: str = row["content_sha256"]
        self.revision: int = row["revision"]
        self.provenance: Provenance = row["provenance"]
        self.source_refs: dict[str, Any] = json.loads(row["source_refs"])
        self.created_at: str = row["created_at"]
        self.updated_at: str = row["updated_at"]


class MemoryVersion:
    def __init__(self, row: sqlite3.Row) -> None:
        self.path: str = row["path"]
        self.revision: int = row["revision"]
        self.content: str = row["content"]
        self.content_sha256: str = row["content_sha256"]
        self.provenance: Provenance = row["provenance"]
        self.source_refs: dict[str, Any] = json.loads(row["source_refs"])
        self.created_at: str = row["created_at"]


class MemoryStore:
    """Local durable notes and derived artifacts; not a verified fact store."""

    def __init__(self, db_path: str | Path, *, max_content_bytes: int = 100_000,
                 max_memories: int = 10_000) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_content_bytes = max_content_bytes
        self.max_memories = max_memories
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = FULL")
            conn.executescript(_SCHEMA)

    def _connect(self) -> _ClosingConnection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return _ClosingConnection(conn)

    def create(self, store_id: str, name: str, description: str, *,
               scope: str = "project", access: Access = "read_write") -> None:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", store_id or ""):
            raise ValueError("store_id must be a bounded identifier")
        if not name.strip() or len(name) > 200 or len(description) > 2_000:
            raise ValueError("store name/description is invalid")
        if access not in {"read_only", "read_write"} or not scope.strip():
            raise ValueError("invalid store scope or access")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO memory_stores VALUES (?,?,?,?,?,NULL,?)",
                (store_id, name.strip(), description, scope.strip(), access, _now()),
            )

    def _store(self, conn: sqlite3.Connection, store_id: str, write: bool = False) -> None:
        row = conn.execute(
            "SELECT access, archived_at FROM memory_stores WHERE store_id = ?", (store_id,),
        ).fetchone()
        if row is None:
            raise MemoryNotFoundError(f"unknown memory store: {store_id}")
        if write and (row["access"] != "read_write" or row["archived_at"] is not None):
            raise PermissionError("memory store is read-only or archived")

    def _validate(self, content: str, provenance: str) -> None:
        if not isinstance(content, str) or not content.strip():
            raise ValueError("memory content must be non-empty text")
        if len(content.encode("utf-8")) > self.max_content_bytes:
            raise ValueError("memory content exceeds the store limit")
        if provenance not in {"user_confirmed", "verified_artifact", "agent_note", "summary"}:
            raise ValueError("invalid memory provenance")

    def get(self, store_id: str, path: str) -> MemoryRecord:
        with self._connect() as conn:
            self._store(conn, store_id)
            row = conn.execute(
                "SELECT * FROM memories WHERE store_id = ? AND path = ? AND deleted_at IS NULL",
                (store_id, _path(path)),
            ).fetchone()
            if row is None:
                raise MemoryNotFoundError(f"unknown memory: {path}")
            return MemoryRecord(row)

    def list(self, store_id: str, path_prefix: str = "/", depth: int = 0,
             limit: int = 100) -> list[MemoryRecord]:
        if path_prefix != "/" and (not path_prefix.endswith("/") or ".." in path_prefix):
            raise ValueError("path_prefix must be / or a normalized directory ending in /")
        if depth not in {0, 1} or isinstance(limit, bool) or not 1 <= limit <= 500:
            raise ValueError("depth must be 0 or 1 and limit must be from 1 to 500")
        with self._connect() as conn:
            self._store(conn, store_id)
            rows = conn.execute(
                """SELECT * FROM memories WHERE store_id = ? AND deleted_at IS NULL
                   AND substr(path, 1, ?) = ? ORDER BY path LIMIT ?""",
                (store_id, len(path_prefix), path_prefix, limit + 1),
            ).fetchall()
            result = [MemoryRecord(row) for row in rows if depth == 0 or
                      "/" not in row["path"][len(path_prefix):]]
            if len(result) > limit:
                raise MemoryStoreError("memory listing exceeded its limit; narrow path_prefix")
            return result

    def _insert_version(self, conn: sqlite3.Connection, store_id: str, path: str,
                        content: str, provenance: Provenance, refs: str, revision: int) -> None:
        digest = _digest(content)
        conn.execute(
            "INSERT INTO memory_versions VALUES (?,?,?,?,?,?,?,?)",
            (store_id, path, revision, content, digest, provenance, refs, _now()),
        )

    def create_memory(self, store_id: str, path: str, content: str, *,
                      provenance: Provenance = "agent_note",
                      source_refs: dict[str, Any] | None = None) -> MemoryRecord:
        path = _path(path)
        self._validate(content, provenance)
        refs = _refs(source_refs)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._store(conn, store_id, write=True)
            count = conn.execute(
                "SELECT COUNT(*) FROM memories WHERE store_id = ? AND deleted_at IS NULL",
                (store_id,),
            ).fetchone()[0]
            if count >= self.max_memories:
                raise MemoryStoreError("memory store is at capacity")
            now = _now()
            digest = _digest(content)
            conn.execute(
                "INSERT INTO memories VALUES (?,?,?,?,1,?,?,?,?,NULL)",
                (store_id, path, content, digest, provenance, refs, now, now),
            )
            self._insert_version(conn, store_id, path, content, provenance, refs, 1)
        return self.get(store_id, path)

    def update_memory(self, store_id: str, path: str, content: str, *,
                      expected_content_sha256: str,
                      provenance: Provenance = "agent_note",
                      source_refs: dict[str, Any] | None = None) -> MemoryRecord:
        path = _path(path)
        self._validate(content, provenance)
        refs = _refs(source_refs)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._store(conn, store_id, write=True)
            row = conn.execute(
                "SELECT * FROM memories WHERE store_id = ? AND path = ? AND deleted_at IS NULL",
                (store_id, path),
            ).fetchone()
            if row is None:
                raise MemoryNotFoundError(f"unknown memory: {path}")
            if row["content_sha256"] != expected_content_sha256:
                raise MemoryConflictError("memory changed; re-read before updating")
            revision = row["revision"] + 1
            conn.execute(
                """UPDATE memories SET content=?, content_sha256=?, revision=?, provenance=?,
                   source_refs=?, updated_at=? WHERE store_id=? AND path=?""",
                (content, _digest(content), revision, provenance, refs, _now(), store_id, path),
            )
            self._insert_version(conn, store_id, path, content, provenance, refs, revision)
        return self.get(store_id, path)

    def delete_memory(self, store_id: str, path: str, *,
                      expected_content_sha256: str) -> None:
        path = _path(path)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            self._store(conn, store_id, write=True)
            row = conn.execute(
                "SELECT content_sha256 FROM memories WHERE store_id=? AND path=? "
                "AND deleted_at IS NULL", (store_id, path),
            ).fetchone()
            if row is None:
                raise MemoryNotFoundError(f"unknown memory: {path}")
            if row["content_sha256"] != expected_content_sha256:
                raise MemoryConflictError("memory changed; re-read before deleting")
            conn.execute(
                "UPDATE memories SET deleted_at=?, updated_at=? WHERE store_id=? AND path=?",
                (_now(), _now(), store_id, path),
            )

    def list_versions(self, store_id: str, path: str, limit: int = 100) -> list[MemoryVersion]:
        path = _path(path)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("limit must be an integer from 1 to 500")
        with self._connect() as conn:
            self._store(conn, store_id)
            rows = conn.execute(
                """SELECT * FROM memory_versions WHERE store_id=? AND path=?
                   ORDER BY revision DESC LIMIT ?""", (store_id, path, limit),
            ).fetchall()
            return [MemoryVersion(row) for row in rows]

    def get_version(self, store_id: str, path: str, revision: int) -> MemoryVersion:
        with self._connect() as conn:
            self._store(conn, store_id)
            row = conn.execute(
                "SELECT * FROM memory_versions WHERE store_id=? AND path=? AND revision=?",
                (store_id, _path(path), revision),
            ).fetchone()
            if row is None:
                raise MemoryNotFoundError("memory version not found")
            return MemoryVersion(row)

    def archive(self, store_id: str) -> None:
        with self._connect() as conn:
            self._store(conn, store_id)
            conn.execute(
                "UPDATE memory_stores SET archived_at=? WHERE store_id=? AND archived_at IS NULL",
                (_now(), store_id),
            )
