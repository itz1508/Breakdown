from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from system.memory import (
    MemoryConflictError,
    MemoryNotFoundError,
    MemoryStore,
    MemoryStoreError,
)


def test_memory_versions_provenance_and_optimistic_concurrency(memory_db: MemoryStore):
    original = memory_db.create_memory(
        "project", "/notes/current.md", "first",
        provenance="agent_note", source_refs={"run_id": "r1"},
    )
    updated = memory_db.update_memory(
        "project", "/notes/current.md", "second",
        expected_content_sha256=original.content_sha256,
        provenance="user_confirmed", source_refs={"run_id": "r2"},
    )
    assert updated.revision == 2 and updated.provenance == "user_confirmed"
    assert memory_db.get_version("project", "/notes/current.md", 1).content == "first"
    with pytest.raises(MemoryConflictError):
        memory_db.update_memory(
            "project", "/notes/current.md", "lost update",
            expected_content_sha256=original.content_sha256,
        )
    assert memory_db.get("project", "/notes/current.md").content == "second"


def test_concurrent_writers_do_not_overwrite(memory_db: MemoryStore):
    original = memory_db.create_memory("project", "/shared.md", "initial")

    def update(value: str):
        memory_db.update_memory(
            "project", "/shared.md", value,
            expected_content_sha256=original.content_sha256,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda n: _capture(update, str(n)), range(2)))
    assert sorted(type(value).__name__ for value in results) == ["MemoryConflictError", "NoneType"]
    assert memory_db.get("project", "/shared.md").revision == 2


def _capture(fn, value):
    try:
        fn(value)
        return None
    except Exception as exc:
        return exc


def test_read_only_archive_capacity_and_delete(tmp_path):
    store = MemoryStore(tmp_path / "memory.db", max_content_bytes=20, max_memories=1)
    store.create("readonly", "Reference", "Read only", access="read_only")
    with pytest.raises(PermissionError):
        store.create_memory("readonly", "/a.md", "x")
    store.create("small", "Small", "Capacity")
    record = store.create_memory("small", "/a.md", "x")
    with pytest.raises(MemoryStoreError):
        store.create_memory("small", "/b.md", "y")
    with pytest.raises(ValueError):
        store.create_memory("small", "/../escape.md", "bad")
    with pytest.raises(ValueError):
        store.create_memory("small", "/big.md", "too long" * 20)
    store.delete_memory("small", "/a.md", expected_content_sha256=record.content_sha256)
    with pytest.raises(MemoryNotFoundError):
        store.get("small", "/a.md")
    store.archive("small")
    with pytest.raises(PermissionError):
        store.create_memory("small", "/new.md", "x")


def test_memory_persists_and_connections_close_on_rollback(tmp_path):
    path = tmp_path / "persistent.db"
    store = MemoryStore(path)
    store.create("p", "Project", "Persistent")
    store.create_memory("p", "/note.md", "one")
    with pytest.raises(sqlite3.IntegrityError):
        store.create_memory("p", "/note.md", "duplicate")
    reopened = MemoryStore(path)
    assert reopened.get("p", "/note.md").content == "one"
