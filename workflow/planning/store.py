"""Planning-run storage backends."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Protocol

from system.memory.store import _ClosingConnection

from .contracts import PlanningRunState

_SCHEMA = """
CREATE TABLE IF NOT EXISTS planning_runs (
    run_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    lifecycle_phase TEXT NOT NULL,
    state_json TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class PlanningRunStore(Protocol):
    def save(self, state: PlanningRunState) -> None: ...

    def get(self, run_id: str) -> PlanningRunState: ...


class InMemoryPlanningRunStore:
    def __init__(self) -> None:
        self._runs: dict[str, PlanningRunState] = {}

    def save(self, state: PlanningRunState) -> None:
        self._runs[state.run.run_id] = PlanningRunState.model_validate(
            state.model_dump(mode="json"),
        )

    def get(self, run_id: str) -> PlanningRunState:
        try:
            state = self._runs[run_id]
        except KeyError as exc:
            raise KeyError(f"unknown planning run: {run_id}") from exc
        return PlanningRunState.model_validate(state.model_dump(mode="json"))


class SQLitePlanningRunStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = FULL")
            conn.executescript(_SCHEMA)

    def _connect(self) -> _ClosingConnection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        return _ClosingConnection(conn)

    def save(self, state: PlanningRunState) -> None:
        body = state.model_dump_json()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO planning_runs (run_id, request_id, lifecycle_phase, state_json)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(run_id) DO UPDATE SET
                     request_id=excluded.request_id,
                     lifecycle_phase=excluded.lifecycle_phase,
                     state_json=excluded.state_json,
                     updated_at=datetime('now')""",
                (
                    state.run.run_id,
                    state.request.request_id,
                    state.run.lifecycle_phase,
                    body,
                ),
            )

    def get(self, run_id: str) -> PlanningRunState:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT state_json FROM planning_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            if row is None:
                raise KeyError(f"unknown planning run: {run_id}")
            return PlanningRunState.model_validate_json(row["state_json"])
