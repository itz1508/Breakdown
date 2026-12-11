"""Optional MLflow integration: MlflowGuardObserver.

Install with the ``mlflow`` extra (pip install chat-ai-guard[mlflow]).
NOT imported by chat_ai_guard/__init__ or any core/middleware/policies
module - import it explicitly.

Deprecated compatibility-only note: this observer opens its own root trace. Production
guarded tracing should use ``observability.guard_integrations.
ActiveTraceMlflowGuardObserver`` beneath an application-owned root span.

Payload-safe BY CONSTRUCTION: spans carry only sanitized metadata - an
opaque random request id (never derived from the question), guard names,
pass/trip decisions, document counts, attempt numbers, exception CLASS
names, and the final action. Span inputs/outputs are set EXPLICITLY via
the client API; the question, the response, and document contents are
never recorded. (The v0.1 decorator-based spans captured raw
docs/responses as span inputs/outputs; this replaces them.)

Request-scoped lifecycle: built on the explicit MlflowClient tracing API
(start_trace / start_span with explicit parent ids / end_span /
end_trace), NOT on the fluent start_span context manager. Per-request
state lives in a dict keyed by the request id (guarded by a lock), so a
SINGLE observer instance safely serves concurrent requests in multiple
threads, and interleaved hooks cannot cross wires. Every request opened
by on_request is closed exactly once - by on_action on success, by
on_error on any exception path - and closing is idempotent (an unknown
request id is a no-op). No ambient context variables are used, so this
observer never interferes with (or depends on) traces started elsewhere.

Non-authoritative: the pipeline already swallows observer exceptions;
this module additionally guards each client call, so a tracing failure
can never change a guard decision or escape to the caller.

Usage:
    from system.guardrails.chat.integrations.mlflow import MlflowGuardObserver
    result = guarded_answer(q, retriever, executor,
                            observer=MlflowGuardObserver())
"""

import threading
import warnings
from contextlib import suppress

from mlflow.entities import SpanType
from mlflow.tracking import MlflowClient


class MlflowGuardObserver:
    """Legacy compatibility observer writing sanitized MLflow spans.

    Opens a CHAIN trace (span) for the whole guarded request and short TOOL
    spans for the pre-model block, each attempt, and the post-model checks.
    """

    def __init__(self, experiment_id=None, client=None):
        warnings.warn(
            "MlflowGuardObserver is deprecated compatibility-only behavior; "
            "prefer execute_chat_request(..., tracing=...) or "
            "ActiveTraceMlflowGuardObserver for production traced execution.",
            DeprecationWarning,
            stacklevel=2,
        )
        self.experiment_id = experiment_id
        # Injectable for tests; defaults to the ambient tracking URI.
        self._client = client if client is not None else MlflowClient()
        self._lock = threading.Lock()
        self._active = {}  # request_id -> {"trace_id": ..., "span_id": ...}

    # -- request lifecycle ----------------------------------------------

    def on_request(self, question_ref, doc_count):
        """Open the CHAIN trace for this request (sanitized inputs only)."""
        try:
            span = self._client.start_trace(
                name="guarded_answer", span_type=SpanType.CHAIN,
                inputs={"question_ref": question_ref,
                        "doc_count": doc_count},
                experiment_id=self.experiment_id)
            with self._lock:
                self._active[question_ref] = {"trace_id": span.trace_id,
                                              "span_id": span.span_id}
        except Exception:
            pass  # observability is non-authoritative

    def _state(self, question_ref):
        with self._lock:
            return self._active.get(question_ref)

    def _pop(self, question_ref):
        with self._lock:
            return self._active.pop(question_ref, None)

    def _tool_span(self, question_ref, name, data):
        """One short TOOL span under this request's CHAIN span; sanitized."""
        try:
            state = self._state(question_ref)
            if state is None:
                return  # request never traced (or already closed)
            span = self._client.start_span(
                name=name, trace_id=state["trace_id"],
                parent_id=state["span_id"], span_type=SpanType.TOOL,
                inputs=data)
            self._client.end_span(trace_id=state["trace_id"],
                                  span_id=span.span_id,
                                  outputs={"recorded": True})
        except Exception:
            pass  # observability is non-authoritative

    def _close(self, question_ref, outputs):
        """Close this request's CHAIN trace (root span + trace); idempotent.

        end_trace ends the ROOT span (setting its outputs) and the trace in
        one call; ending the root span separately first would mark the
        trace finished and make end_trace raise.
        """
        state = self._pop(question_ref)
        if state is None:
            return  # already closed (or never opened): no-op
        with suppress(Exception):
            self._client.end_trace(trace_id=state["trace_id"],
                                   outputs=outputs)

    # -- GuardObserver hooks ---------------------------------------------

    def on_block(self, question_ref):
        self._tool_span(question_ref, "guard_pre_model",
                        {"question_ref": question_ref,
                         "decision": "BLOCK", "doc_count": 0})

    def on_attempt(self, question_ref, attempt_number, doc_count):
        self._tool_span(question_ref, "attempt",
                        {"question_ref": question_ref,
                         "attempt": attempt_number, "doc_count": doc_count})

    def on_checks(self, question_ref, attempt_number, checks):
        self._tool_span(question_ref, "guard_post_model",
                        {"question_ref": question_ref,
                         "attempt": attempt_number,
                         "checks": [{"guard": c["guard"],
                                     "passed": c["passed"]}
                                    for c in checks]})

    def on_action(self, question_ref, action, attempts_total):
        self._close(question_ref, {"action": action,
                                   "attempts": attempts_total})

    def on_error(self, question_ref, error_code):
        self._close(question_ref, {"action": "error",
                                   "error_code": error_code})
