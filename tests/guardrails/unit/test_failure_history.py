"""Failure-history contract tests (structured error propagation).

import sys
Both executor failure points are covered:
  * attempt 1 fails -> GuardExecutionError with a 1-record history
  * retry (attempt 2) fails after an attempt-1 guard trip -> history is
    [trip, error]
The wrapper message is sanitized (attempt number + exception class
only); the original exception text survives ONLY on __cause__. on_error
receives the exception CLASS name, never the message, and fires once per
failed request.

Pure: no mlflow, no app import, no traces, no LLM calls.
Run standalone:  python tests/unit/test_failure_history.py
main() returns the failure count (0 = all pass).
"""

from system.guardrails import chat as gm  # noqa: E402

DOCS = (gm.RetrievedDocument(content="doc", doc_id="kb://d1"),)
HALLUC = "The answer involves the Unity Catalog warehouse setup [5]."


class _ErrorObserver(gm.GuardObserver):
    def __init__(self):
        self.errors = []
        self.request_refs = []

    def on_request(self, ref, doc_count):
        self.request_refs.append(ref)

    def on_error(self, ref, error_code):
        self.errors.append((ref, error_code))


def test_attempt1_error_history():
    executor = {"calls": 0}

    def boom(question, documents):
        executor["calls"] += 1
        raise RuntimeError("SECRET failure detail")

    obs = _ErrorObserver()
    try:
        gm.guarded_answer("q", lambda q: DOCS, boom,
                          config=gm.GuardConfig(policy=gm.POLICY_RETRY_ONCE),
                          observer=obs)
        raise AssertionError("no raise")
    except gm.GuardExecutionError as e:
        assert executor["calls"] == 1, "executor errors are never retried"
        assert "attempt 1" in str(e) and "RuntimeError" in str(e)
        assert "SECRET failure detail" not in str(e), "message leaked"
        assert type(e.__cause__) is RuntimeError
        assert "SECRET failure detail" in str(e.__cause__)
        hist = e.attempts
        assert len(hist) == 1
        rec = hist[0]
        assert rec.number == 1 and rec.outcome == "error"
        assert rec.response is None and not rec.checks
    # on_error fired once, class name only, same ref as on_request
    assert len(obs.errors) == 1, obs.errors
    assert obs.errors[0][0] == obs.request_refs[-1]
    assert obs.errors[0][1] == "RuntimeError"
    pass
def test_retry_error_history():
    calls = {"n": 0}

    def flaky(question, documents):
        calls["n"] += 1
        if calls["n"] == 1:
            return HALLUC  # trips the guards -> retry_once policy retries
        raise ValueError("SECRET retry detail")

    obs = _ErrorObserver()
    try:
        gm.guarded_answer("q", lambda q: DOCS, flaky,
                          config=gm.GuardConfig(policy=gm.POLICY_RETRY_ONCE),
                          observer=obs)
        raise AssertionError("no raise")
    except gm.GuardExecutionError as e:
        assert calls["n"] == 2
        assert "attempt 2" in str(e) and "ValueError" in str(e)
        assert "SECRET retry detail" not in str(e), "message leaked"
        assert type(e.__cause__) is ValueError
        outcomes = [a.outcome for a in e.attempts]
        assert outcomes == ["trip", "error"], outcomes
        a1, a2 = e.attempts
        assert a1.number == 1 and a1.response == HALLUC
        assert a2.number == 2 and a2.response is None and not a2.checks
    assert len(obs.errors) == 1, obs.errors
    assert obs.errors[0][1] == "ValueError"
    pass
def test_retriever_error_has_no_history_and_no_on_error():
    # retriever failures happen BEFORE any attempt or observer state:
    # raw exception, no GuardExecutionError, no on_error hook
    obs = _ErrorObserver()

    def bad_retriever(question):
        raise KeyError("retrieval exploded")

    try:
        gm.guarded_answer("q", bad_retriever, lambda q, d: "x [0]",
                          observer=obs)
        raise AssertionError("no raise")
    except KeyError as e:
        assert "retrieval exploded" in str(e)
    assert obs.errors == []
    assert obs.request_refs == []  # on_request never fired either
    pass
# ------------------------------------------------------------------
# Zero-dependency runner
# ------------------------------------------------------------------


def main():
    tests = [
        test_attempt1_error_history,
        test_retry_error_history,
        test_retriever_error_has_no_history_and_no_on_error,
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
    return failures


if __name__ == "__main__":
    sys.exit(main())
