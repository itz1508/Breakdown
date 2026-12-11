"""Attach sanitized guard events to the active MLflow application trace.

Unlike the archived reference observer in ``system.guardrails.chat.integrations.mlflow``,
this observer does not start a second root trace. It records guard metadata as
child TOOL spans beneath the currently active application span and annotates the
active parent span with the final action/error summary.
"""

from __future__ import annotations

import threading
from contextlib import suppress
from typing import Any

from mlflow.entities import SpanType
from mlflow.tracing.fluent import get_active_trace_id, get_current_active_span
from mlflow.tracking import MlflowClient


class ActiveTraceMlflowGuardObserver:
    """Guard observer that contributes spans to the active MLflow trace.

    If no active MLflow span exists when the guarded request starts, this
    observer becomes a no-op rather than opening a separate trace.
    """

    def __init__(self, client: MlflowClient | None = None) -> None:
        self._client = client if client is not None else MlflowClient()
        self._lock = threading.Lock()
        self._active: dict[str, dict[str, Any]] = {}

    def on_request(self, question_ref: str, doc_count: int) -> None:
        trace_id = get_active_trace_id()
        parent_span = get_current_active_span()
        if not trace_id or parent_span is None or not getattr(parent_span, "span_id", None):
            return
        with self._lock:
            self._active[question_ref] = {
                "trace_id": trace_id,
                "parent_span": parent_span,
                "parent_id": parent_span.span_id,
                "doc_count": doc_count,
            }
        try:
            parent_span.set_attribute("guard.request_ref", question_ref)
            parent_span.set_attribute("guard.doc_count", doc_count)
        except Exception:
            pass

    def _state(self, question_ref: str) -> dict[str, Any] | None:
        with self._lock:
            return self._active.get(question_ref)

    def _pop(self, question_ref: str) -> dict[str, Any] | None:
        with self._lock:
            return self._active.pop(question_ref, None)

    def _tool_span(self, question_ref: str, name: str, data: dict[str, Any]) -> None:
        state = self._state(question_ref)
        if state is None:
            return
        try:
            span = self._client.start_span(
                name=name,
                trace_id=state["trace_id"],
                parent_id=state["parent_id"],
                span_type=SpanType.TOOL,
                inputs=data,
            )
            self._client.end_span(
                trace_id=state["trace_id"],
                span_id=span.span_id,
                outputs={"recorded": True},
            )
        except Exception:
            pass

    @staticmethod
    def _apply_parent_summary(
        parent_span: Any,
        *,
        action: str,
        attempts_total: int,
        error_code: str | None = None,
    ) -> None:
        with suppress(Exception):
            parent_span.set_attributes(
                {
                    "guard.action": action,
                    "guard.attempts": attempts_total,
                    **({"guard.error_code": error_code} if error_code else {}),
                }
            )

    def on_block(self, question_ref: str) -> None:
        self._tool_span(
            question_ref,
            "guard_pre_model",
            {"question_ref": question_ref, "decision": "BLOCK", "doc_count": 0},
        )

    def on_attempt(self, question_ref: str, attempt_number: int, doc_count: int) -> None:
        self._tool_span(
            question_ref,
            "guard_attempt",
            {"question_ref": question_ref, "attempt": attempt_number, "doc_count": doc_count},
        )

    def on_checks(
        self, question_ref: str, attempt_number: int, checks: list[dict[str, Any]]
    ) -> None:
        self._tool_span(
            question_ref,
            "guard_checks",
            {
                "question_ref": question_ref,
                "attempt": attempt_number,
                "checks": [
                    {"guard": check["guard"], "passed": check["passed"]}
                    for check in checks
                ],
            },
        )

    def on_action(self, question_ref: str, action: str, attempts_total: int) -> None:
        state = self._pop(question_ref)
        if state is None:
            return
        self._apply_parent_summary(
            state["parent_span"],
            action=action,
            attempts_total=attempts_total,
        )

    def on_error(self, question_ref: str, error_code: str) -> None:
        state = self._pop(question_ref)
        if state is None:
            return
        self._apply_parent_summary(
            state["parent_span"],
            action="error",
            attempts_total=0,
            error_code=error_code,
        )
