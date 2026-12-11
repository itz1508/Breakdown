"""Compatibility tracing tests for the legacy separate-root MLflow observer.

ALL lifecycle and sanitization assertions run against a FAKE client
recorder implementing the MlflowClient tracing API surface
(start_trace / start_span / end_span / end_trace) - no Unity Catalog
traces, no experiment access, no real spans. The only real-mlflow action
in this file is the import itself (which creates nothing). The REAL
local-store integration test (actual mlflow API, temp file backend) lives
in tests/tracing/test_mlflow_store.py.

Request-scoped lifecycle contracts verified here:
  * ONE observer instance interleaved across two requests never crosses
    wires (every TOOL span parents to its own request's root span)
  * a single observer instance serves concurrent threads safely, and
    every opened trace is closed exactly once
  * executor exceptions close the trace via on_error (idempotent), with
    an error code that is the exception CLASS name only

main() returns the failure count (0 = all pass).
"""

import json
import threading

import pytest

from system.guardrails import chat as gm
from system.guardrails.chat.integrations import mlflow as gm_mlflow

SECRET_QUESTION = "SECRET QUESTION TEXT"
SECRET_ANSWER = "SECRET RESPONSE TEXT [0]"
SECRET_DOC = "SECRET DOCUMENT CONTENT"

DOCS = (gm.RetrievedDocument(content=SECRET_DOC, doc_id="kb://d1"),)

pytestmark = pytest.mark.filterwarnings(
    "ignore:MlflowGuardObserver is deprecated compatibility-only behavior:DeprecationWarning"
)


class _FakeSpan:
    def __init__(self, name, trace_id, span_id, parent_id, span_type):
        self.name = name
        self.trace_id = trace_id
        self.span_id = span_id
        self.parent_id = parent_id
        self.span_type = span_type


class _FakeClient:
    """Thread-safe recorder for the MlflowClient tracing API surface."""

    def __init__(self):
        self._lock = threading.Lock()
        self._n = 0
        self.records = []  # (op, span|id, payload) tuples
        self.spans = {}    # span_id -> _FakeSpan

    def start_trace(self, name, span_type=None, inputs=None, attributes=None,
                    tags=None, experiment_id=None):
        with self._lock:
            self._n += 1
            span = _FakeSpan(name, f"tr-{self._n}", f"sp-{self._n}", None,
                             span_type)
            self.spans[span.span_id] = span
            self.records.append(("start_trace", span, inputs))
            return span

    def start_span(self, name, trace_id, parent_id, span_type=None,
                   inputs=None):
        with self._lock:
            self._n += 1
            span = _FakeSpan(name, trace_id, f"sp-{self._n}", parent_id,
                             span_type)
            self.spans[span.span_id] = span
            self.records.append(("start_span", span, inputs))
            return span

    def end_span(self, trace_id, span_id, outputs=None, status="OK"):
        with self._lock:
            self.records.append(("end_span", span_id, outputs))

    def end_trace(self, trace_id, outputs=None, status="OK"):
        with self._lock:
            self.records.append(("end_trace", trace_id, outputs))


def _make_observer():
    fake = _FakeClient()
    return gm_mlflow.MlflowGuardObserver(client=fake), fake


def _dump(records):
    out = []
    for r in records:
        span = r[1] if isinstance(r[1], _FakeSpan) else None
        out.append({"op": r[0], "name": span.name if span else r[1],
                    "payload": r[-1]})
    return json.dumps(out, default=str)


# ------------------------------------------------------------------
# Cases
# ------------------------------------------------------------------

def test_optional_tracing_imports_with_mlflow():
    from system.guardrails.chat.integrations.mlflow import MlflowGuardObserver  # noqa: F401
    pass


def test_legacy_observer_emits_deprecation_warning():
    fake = _FakeClient()
    with pytest.deprecated_call(match="deprecated compatibility-only behavior"):
        gm_mlflow.MlflowGuardObserver(client=fake)
    pass
def test_observer_records_no_raw_payloads():
    obs, fake = _make_observer()
    r = gm.guarded_answer(SECRET_QUESTION, lambda q: DOCS,
                          lambda q, d: SECRET_ANSWER, observer=obs)
    assert r.passed
    # blocked path too: the pre-model span must also be payload-free
    r2 = gm.guarded_answer(SECRET_QUESTION, lambda q: (),
                           lambda q, d: SECRET_ANSWER, observer=obs)
    assert r2.blocked_pre_model
    dump = _dump(fake.records)
    for secret in (SECRET_QUESTION, SECRET_ANSWER, SECRET_DOC):
        assert secret not in dump, f"raw payload leaked into spans: {secret}"
    assert "citation_validity" in dump and "guard_pre_model" in dump
    assert "question_ref" in dump and "doc_count" in dump
    # both requests closed exactly once
    starts = [r for r in fake.records if r[0] == "start_trace"]
    ends = [r for r in fake.records if r[0] == "end_trace"]
    assert len(starts) == len(ends) == 2
    pass
def test_observer_failure_is_non_authoritative():
    class _BrokenObserver(gm.GuardObserver):
        def on_request(self, *a):
            raise RuntimeError("observer exploded")

        def on_block(self, *a):
            raise RuntimeError("observer exploded")

        def on_attempt(self, *a):
            raise RuntimeError("observer exploded")

        def on_checks(self, *a):
            raise RuntimeError("observer exploded")

        def on_action(self, *a):
            raise RuntimeError("observer exploded")

        def on_error(self, *a):
            raise RuntimeError("observer exploded")

    obs = _BrokenObserver()
    r = gm.guarded_answer(SECRET_QUESTION, lambda q: DOCS,
                          lambda q, d: SECRET_ANSWER, observer=obs)
    assert r.passed and r.action_taken == "pass_through"
    # error path: a raising on_error must neither swallow the executor
    # exception nor alter it
    def boom(question, documents):
        raise RuntimeError("model exploded")
    try:
        gm.guarded_answer(SECRET_QUESTION, lambda q: DOCS, boom,
                          observer=obs)
    except gm.GuardExecutionError as e:
        assert type(e.__cause__) is RuntimeError
    else:
        raise AssertionError("executor error swallowed by broken observer")
    pass
def test_interleaved_requests_never_cross_wires():
    obs, fake = _make_observer()
    # deterministic interleaving through ONE observer instance: no request
    # runs to completion before the next one starts
    obs.on_request("r1", 1)
    obs.on_request("r2", 2)
    obs.on_attempt("r1", 1, 1)
    obs.on_attempt("r2", 1, 2)
    obs.on_checks("r2", 1, [{"guard": "citation_validity", "passed": True}])
    obs.on_checks("r1", 1, [{"guard": "citation_validity", "passed": True}])
    obs.on_action("r2", "pass_through", 1)
    obs.on_action("r1", "pass_through", 1)
    assert obs._active == {}, obs._active
    roots = {r[1].trace_id: r[1] for r in fake.records if r[0] == "start_trace"}
    assert len(roots) == 2
    for trace_id, root in roots.items():
        kids = [r[1] for r in fake.records
                if r[0] == "start_span" and r[1].trace_id == trace_id]
        assert kids, "each interleaved request must own its tool spans"
        assert all(k.parent_id == root.span_id for k in kids)
    # every tool span parents to a span in its OWN trace
    for r in fake.records:
        if r[0] == "start_span":
            parent = fake.spans.get(r[1].parent_id)
            assert parent is not None
            assert parent.trace_id == r[1].trace_id
    ends = sorted(r[1] for r in fake.records if r[0] == "end_trace")
    assert ends == sorted(roots)
    pass
def test_concurrent_requests_close_all_traces():
    fake = _FakeClient()  # thread-safe recorder
    obs = gm_mlflow.MlflowGuardObserver(client=fake)
    n = 8
    errors = []

    def worker(i):
        try:
            if i % 2:
                def boom(question, documents):
                    raise RuntimeError(f"secret boom {i}")
                try:
                    gm.guarded_answer(f"q{i}", lambda q: DOCS, boom,
                                      observer=obs)
                    raise AssertionError("executor error swallowed")
                except gm.GuardExecutionError:
                    pass
            else:
                r = gm.guarded_answer(f"q{i}", lambda q: DOCS,
                                      lambda q, d: f"a{i} [0]", observer=obs)
                assert r.passed
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    assert obs._active == {}, obs._active
    starts = [r for r in fake.records if r[0] == "start_trace"]
    ends = [r for r in fake.records if r[0] == "end_trace"]
    assert len(starts) == len(ends) == n, (len(starts), len(ends))
    dump = _dump(fake.records)
    assert "secret boom" not in dump, "error_code must be class name only"
    assert "error_code" in dump
    for r in fake.records:
        if r[0] == "start_span":
            parent = fake.spans.get(r[1].parent_id)
            assert parent is not None
            assert parent.trace_id == r[1].trace_id
    pass
def test_exception_closes_trace_once_and_idempotent():
    obs, fake = _make_observer()

    def boom(question, documents):
        raise RuntimeError("model exploded")
    try:
        gm.guarded_answer(SECRET_QUESTION, lambda q: DOCS, boom, observer=obs)
        raise AssertionError("executor error swallowed")
    except gm.GuardExecutionError:
        pass
    assert obs._active == {}
    ends = [r for r in fake.records if r[0] == "end_trace"]
    assert len(ends) == 1
    assert ends[0][2] == {"action": "error", "error_code": "RuntimeError"}
    # idempotent close: an on_error for an unknown/closed ref is a no-op
    obs.on_error("unknown-ref", "RuntimeError")
    assert len([r for r in fake.records if r[0] == "end_trace"]) == 1
    pass
# ------------------------------------------------------------------
# Zero-dependency runner
# ------------------------------------------------------------------

def main():
    tests = [
        test_optional_tracing_imports_with_mlflow,
        test_observer_records_no_raw_payloads,
        test_observer_failure_is_non_authoritative,
        test_interleaved_requests_never_cross_wires,
        test_concurrent_requests_close_all_traces,
        test_exception_closes_trace_once_and_idempotent,
    ]
    failures = 0
    for t in tests:
        try:
            note = t()
            print(f"PASS  {t.__name__}: {note}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL  {t.__name__}: {e}")
        except Exception as e:
            failures += 1
            print(f"ERROR {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    print("(fake recorder only: no UC traces, no experiment access)")
    return failures


if __name__ == "__main__":
    import sys

    sys.exit(main())
