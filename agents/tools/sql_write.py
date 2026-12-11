"""Application-internal task-record writer; never include in model tool allowlists."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agents._support import dumps, error
from system.memory.store import _ClosingConnection

from .base import Tool


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Receipt(_Record):
    stage: str = Field(min_length=1, max_length=100)
    tool: str = Field(min_length=1, max_length=100)
    input_hash: str = Field(min_length=1, max_length=128)
    status: str = Field(min_length=1, max_length=30)
    result_hash: str = Field(default="", max_length=128)


class _Finding(_Record):
    claim: str = Field(min_length=1, max_length=10_000)
    source: str = Field(min_length=1, max_length=500)
    excerpt: str = Field(min_length=1, max_length=20_000)


class _Begin(_Record):
    invocation_id: str = Field(min_length=1, max_length=200)
    stage: str = Field(min_length=1, max_length=100)
    tool: str = Field(min_length=1, max_length=100)
    input_hash: str = Field(min_length=1, max_length=128)


class _Complete(_Record):
    invocation_id: str = Field(min_length=1, max_length=200)
    ok: bool
    result_hash: str = Field(default="", max_length=128)


EvidenceResolver = Callable[[str], str | None]


class SQLWriteTool(Tool):
    """Compatibility adapter for trusted application callers, not a model tool.

    A database insert alone is not proof of execution. New workflow code should use
    TaskStore directly. Findings additionally require an evidence resolver that returns
    the actual same-phase successful tool result for exact excerpt validation.
    """

    model_allowed = False

    def __init__(self, db_path: str, *, evidence_resolver: EvidenceResolver | None = None) -> None:
        self.db_path = db_path
        self.evidence_resolver = evidence_resolver
        super().__init__(
            name="sql_write",
            description=(
                "APPLICATION-INTERNAL ONLY. Persist trusted task records, never expose to "
                "a model. Supports receipt lifecycle and evidence-validated findings. It "
                "does not authorize actions, create facts, or verify a receipt by itself."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "operation": {"type": "string"},
                    "data": {"type": "object"},
                },
                "required": ["operation", "data"],
                "additionalProperties": False,
            },
        )

    async def execute(self, operation: str, data: dict[str, Any]) -> str:
        return await asyncio.to_thread(self._execute, operation, data)

    def _execute(self, operation: str, data: dict[str, Any]) -> str:
        import sqlite3

        from workflow.task_store import TaskStore

        try:
            if not isinstance(data, dict):
                return error("invalid_input", "data must be an object")
            if operation == "finding":
                finding = _Finding.model_validate(data)
                if self.evidence_resolver is None:
                    return error("validation_required", "finding persistence requires evidence")
                source_content = self.evidence_resolver(finding.source)
                if not isinstance(source_content, str) or finding.excerpt not in source_content:
                    return error(
                        "invalid_evidence", "source or exact excerpt could not be verified",
                    )
                with _ClosingConnection(
                    sqlite3.connect(self.db_path, timeout=5.0)
                ) as conn:
                    finding_id = conn.execute(
                        "INSERT INTO findings (claim, source, excerpt, created_at) "
                        "VALUES (?, ?, ?, datetime('now'))",
                        (finding.claim, finding.source, finding.excerpt),
                    ).lastrowid
                return dumps({"ok": True, "finding_id": finding_id, "validated": True})

            store = TaskStore(self.db_path)
            if operation == "begin_invocation":
                item = _Begin.model_validate(data)
                store.begin_invocation(**item.model_dump())
                return dumps({"ok": True, "status": "started"})
            if operation == "complete_invocation":
                item = _Complete.model_validate(data)
                store.complete_invocation(**item.model_dump())
                return dumps({"ok": True, "status": "completed" if item.ok else "failed"})
            if operation == "receipt":
                # Legacy application-only compatibility. This is not a verified proof record.
                item = _Receipt.model_validate(data)
                with _ClosingConnection(
                    sqlite3.connect(self.db_path, timeout=5.0)
                ) as conn:
                    conn.execute(
                        """INSERT INTO receipts
                           (stage, tool, input_hash, status, result_hash, created_at)
                           VALUES (?, ?, ?, ?, ?, datetime('now'))""",
                        (*item.model_dump().values(),),
                    )
                return dumps({"ok": True, "operation": operation, "verified": False})
            return error("invalid_input", f"unknown operation: {operation!r}")
        except ValidationError:
            return error("invalid_input", "record fields failed schema validation")
        except Exception as exc:
            import sqlite3
            if isinstance(exc, sqlite3.DatabaseError):
                return error("write_failed", "task record could not be persisted")
            raise
