from __future__ import annotations

import sqlite3

import pytest

from agents.workflow.task_store import TaskStore


def test_token_consumption_and_invocation_lifecycle(tmp_path):
    store = TaskStore(tmp_path / "task.db")
    token = store.issue_token("pkg", "checkpoint", "approver")
    assert store.consume_token(token, "pkg", "checkpoint") is True
    assert store.consume_token(token, "pkg", "checkpoint") is False
    other = store.issue_token("pkg", "checkpoint", "approver")
    assert store.consume_token(other, "wrong", "checkpoint") is False
    store.begin_invocation("inv1", "research", "web_search", "input")
    store.complete_invocation("inv1", ok=True, result_hash="result")
    with sqlite3.connect(tmp_path / "task.db") as conn:
        status, result = conn.execute(
            "SELECT status, result_hash FROM receipts WHERE invocation_id='inv1'",
        ).fetchone()
    assert (status, result) == ("completed", "result")


def test_task_store_validates_finding_and_closes_resources(tmp_path):
    path = tmp_path / "task.db"
    store = TaskStore(path)
    with pytest.raises(ValueError):
        store.record_finding("claim", "inv1", "fabricated", "actual evidence")
    assert store.record_finding("claim", "inv1", "exact", "actual exact evidence") == 1
    # A new connection can immediately initialize the same database on Windows.
    TaskStore(path)


async def test_writer_begin_complete_and_invalid_records(tmp_path):
    from agents.tools import SQLWriteTool

    writer = SQLWriteTool(str(tmp_path / "task.db"))
    import json
    begin = json.loads(await writer.execute("begin_invocation", {
        "invocation_id": "inv2", "stage": "research", "tool": "web_search", "input_hash": "abc",
    }))
    assert begin["ok"] is True
    complete = json.loads(await writer.execute("complete_invocation", {
        "invocation_id": "inv2", "ok": False, "result_hash": "def",
    }))
    assert complete["status"] == "failed"
    invalid = json.loads(await writer.execute("receipt", {"stage": None}))
    assert invalid["error"]["code"] == "invalid_input"
