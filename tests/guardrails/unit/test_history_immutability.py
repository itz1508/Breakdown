"""Attempt-history immutability tests (audit contract).

Contract under test: completed attempt history is IMMUTABLE after
execution. GuardedAnswer.attempts and GuardExecutionError.attempts are
tuples; every AttemptRecord.checks is a tuple matching its annotation
(coerced at construction even when a working list is passed); AttemptRecord
and GuardCheck are frozen dataclasses whose fields cannot be reassigned.

Pure: no mlflow, no app import, no traces, no LLM calls.
Run standalone:  python tests/unit/test_history_immutability.py
main() returns the failure count (0 = all pass).
"""

import sys

from system.guardrails import chat as gm  # noqa: E402

DOCS = (gm.RetrievedDocument(content="doc one", doc_id="kb://d1"),)


def _expect_immutable(seq, what):
    assert isinstance(seq, tuple), f"{what} must be a tuple, got {type(seq).__name__}"
    try:
        seq.append("tamper")
        raise AssertionError(f"{what}.append succeeded -- history is mutable")
    except AttributeError:
        pass
    try:
        seq[0] = "tamper"  # type: ignore[index]
        raise AssertionError(f"{what} item assignment succeeded -- history is mutable")
    except TypeError:
        pass


def test_pass_path_attempts_are_frozen():
    r = gm.guarded_answer("q", lambda q: DOCS, lambda q, d: "cites [0]")
    _expect_immutable(r.attempts, "GuardedAnswer.attempts")
    for a in r.attempts:
        _expect_immutable(a.checks, "AttemptRecord.checks")
    # deep immutability: record and check fields cannot be reassigned
    try:
        r.attempts[0].number = 99
        raise AssertionError("AttemptRecord field assignment succeeded")
    except Exception as e:
        assert isinstance(e, (AttributeError, TypeError)), e
    try:
        r.attempts[0].checks[0].passed = False
        raise AssertionError("GuardCheck field assignment succeeded")
    except Exception as e:
        assert isinstance(e, (AttributeError, TypeError)), e
    pass
def test_error_path_attempts_are_frozen():
    def boom(q, d):
        raise RuntimeError("model exploded")
    try:
        gm.guarded_answer("q", lambda q: DOCS, boom)
        raise AssertionError("GuardExecutionError not raised")
    except gm.GuardExecutionError as e:
        _expect_immutable(e.attempts, "GuardExecutionError.attempts")
        err = e.attempts[0]
        assert err.outcome == "error" and err.response is None and err.checks == ()
        _expect_immutable(err.checks, "error AttemptRecord.checks")
    pass
def test_attempt_record_coerces_working_list():
    checks = [gm.GuardCheck("citation_validity", True, "ok", 1)]
    rec = gm.AttemptRecord(1, "resp", checks, "pass")
    assert isinstance(rec.checks, tuple)
    # mutating the caller's list AFTER construction cannot reach the record
    checks.append("tamper")
    checks[0] = "tamper"
    assert len(rec.checks) == 1 and rec.checks[0].guard == "citation_validity"
    # a sequence input is coerced too
    rec2 = gm.AttemptRecord(2, None, (gm.GuardCheck("g", False, "r", 2),), "trip")
    assert isinstance(rec2.checks, tuple) and len(rec2.checks) == 1
    pass
def test_retry_history_frozen_after_recovery():
    calls = []

    def flaky(q, d):
        calls.append(1)
        return "bad [x]" if len(calls) == 1 else "good [0]"

    r = gm.guarded_answer("q", lambda q: DOCS, flaky,
                          config=gm.GuardConfig(policy="retry_once"))
    assert r.action_taken == "retry_once_recovered"
    assert tuple(a.outcome for a in r.attempts) == ("trip", "pass")
    _expect_immutable(r.attempts, "retried GuardedAnswer.attempts")
    for a in r.attempts:
        _expect_immutable(a.checks, "retried AttemptRecord.checks")
    pass
# ------------------------------------------------------------------
# Zero-dependency runner
# ------------------------------------------------------------------

def main():
    tests = [
        test_pass_path_attempts_are_frozen,
        test_error_path_attempts_are_frozen,
        test_attempt_record_coerces_working_list,
        test_retry_history_frozen_after_recovery,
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
