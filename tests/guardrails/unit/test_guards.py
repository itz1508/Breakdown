"""Acceptance tests for chat_ai_guard v0.2 (core, middleware, policies).

Pure: NO MLflow anywhere (the core never imports it - no trace stub needed
anymore), no app import, no traces, no LLM calls. test_core_imports_without_
mlflow re-verifies the mlflow-free import graph in a blocked subprocess.

Run standalone:  python tests/unit/test_guards.py
main() returns the failure count (0 = all pass).
"""

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]

from system.guardrails import chat as gm  # noqa: E402  (no mlflow stub: core imports none)


DOCS = (
    gm.RetrievedDocument(
        content="Enable MLflow tracing with mlflow.openai.autolog() before constructing the client.",
        doc_id="kb://d1"),
    gm.RetrievedDocument(
        content="Use the @mlflow.trace decorator to create custom spans for operations.",
        doc_id="kb://d2"),
)
ONE_DOC = (gm.RetrievedDocument(content="the only doc", doc_id="kb://d0"),)

CLEAN = ("Use mlflow.openai.autolog() before constructing the client [0], "
         "or the @mlflow.trace decorator for custom spans [1].")
HALLUC = "The answer involves the Unity Catalog warehouse setup [2]."
MISSING = "Use autolog to enable tracing [0]."   # cites d1 only


@dataclass
class Recorder:
    """Counting retriever/executor pair with queued canned responses."""

    responses: list
    retriever_calls: int = 0
    executor_calls: int = 0
    last_documents: tuple = ()

    def retrieve(self, question):
        self.retriever_calls += 1
        return DOCS

    def execute(self, question, documents):
        self.executor_calls += 1
        self.last_documents = documents
        return self.responses.pop(0)


def _run(rec, config=None):
    return gm.guarded_answer("How do I enable tracing?", rec.retrieve,
                             rec.execute, config=config)


def _config(**kw):
    return gm.GuardConfig(**kw)


# ------------------------------------------------------------------
# Retrieval contract: exactly once, same documents everywhere
# ------------------------------------------------------------------

def test_retrieval_called_exactly_once_on_success():
    rec = Recorder([CLEAN])
    r = _run(rec)
    assert rec.retriever_calls == 1 and rec.executor_calls == 1, (rec.retriever_calls, rec.executor_calls)
    assert r.passed and r.action_taken == "pass_through" and r.text == CLEAN
    pass
def test_retrieval_once_when_guard_trips():
    rec = Recorder([HALLUC])
    r = _run(rec)
    assert rec.retriever_calls == 1 and rec.executor_calls == 1
    assert not r.passed and "citation_validity" in r.tripped_guards
    assert r.text == gm.SAFE_FALLBACK and r.action_taken == "fail_safe_substitution"
    pass
def test_retrieval_once_across_retry():
    rec = Recorder([HALLUC, CLEAN])
    r = _run(rec, _config(policy=gm.POLICY_RETRY_ONCE))
    assert rec.retriever_calls == 1, f"retriever ran {rec.retriever_calls}x"
    assert rec.executor_calls == 2
    assert r.passed and r.action_taken == "retry_once_recovered"
    pass
def test_model_receives_exact_guard_documents():
    """The executor and BOTH guard invocations see the same document tuple."""
    captured = {}
    # Attempt-1 checks are invoked from middleware.pipeline; the retry's
    # checks are invoked from policies.engine - patch BOTH call sites.
    original_pipeline = gm.middleware.pipeline.run_post_model_checks
    original_engine = gm.policies.engine.run_post_model_checks

    def spy(response, documents, config=None, attempt=1):
        captured.setdefault("documents", []).append(documents)
        return original_pipeline(response, documents, config, attempt)

    gm.middleware.pipeline.run_post_model_checks = spy
    gm.policies.engine.run_post_model_checks = spy
    try:
        rec = Recorder([HALLUC, CLEAN])
        r = _run(rec, _config(policy=gm.POLICY_RETRY_ONCE))
    finally:
        gm.middleware.pipeline.run_post_model_checks = original_pipeline
        gm.policies.engine.run_post_model_checks = original_engine
    assert len(captured["documents"]) == 2
    assert rec.last_documents is captured["documents"][0] is captured["documents"][1]
    assert r.action_taken == "retry_once_recovered"
    pass
# ------------------------------------------------------------------
# Attempt history
# ------------------------------------------------------------------

def test_first_attempt_verdicts_preserved_on_retry_recovery():
    rec = Recorder([HALLUC, CLEAN])
    r = _run(rec, _config(policy=gm.POLICY_RETRY_ONCE))
    assert len(r.attempts) == 2
    a1, a2 = r.attempts
    assert a1.number == 1 and a1.outcome == "trip" and a1.response == HALLUC
    assert any(c.guard == "citation_validity" and not c.passed for c in a1.checks)
    assert a2.number == 2 and a2.outcome == "pass" and a2.response == CLEAN
    assert all(c.attempt == 1 for c in a1.checks) and all(c.attempt == 2 for c in a2.checks)
    pass
def test_retry_exhaustion_preserves_both_attempts():
    rec = Recorder([HALLUC, HALLUC])
    r = _run(rec, _config(policy=gm.POLICY_RETRY_ONCE))
    assert len(r.attempts) == 2 and all(a.outcome == "trip" for a in r.attempts)
    assert not r.passed and r.text == gm.SAFE_FALLBACK
    assert r.action_taken == "retry_once_failed_safe" and rec.executor_calls == 2
    assert gm.MAX_ATTEMPTS == 2
    pass
# ------------------------------------------------------------------
# Dependency boundary: core imports without MLflow
# ------------------------------------------------------------------

def test_core_imports_without_mlflow():
    code = f'''
import sys
class _BlockMLflow:
    def find_spec(self, name, path=None, target=None):
        if name == "mlflow" or name.startswith("mlflow."):
            raise ModuleNotFoundError("mlflow is blocked for this test")
        return None
sys.meta_path.insert(0, _BlockMLflow())
sys.path.insert(0, {str(_ROOT)!r})
from system.guardrails import chat as gm
assert not any(m == "mlflow" or m.startswith("mlflow.") for m in sys.modules)
docs = [gm.RetrievedDocument(content="a")]
r = gm.guarded_answer("q", lambda q: docs, lambda q, d: "x [0]")
assert r.passed and r.action_taken == "pass_through"
print("OK")
'''
    result = subprocess.run([sys.executable, "-c", code],
                            capture_output=True, text=True)
    assert result.returncode == 0, (result.stdout + result.stderr)
    pass
# ------------------------------------------------------------------
# Failure and error semantics
# ------------------------------------------------------------------

def test_guard_exception_is_trip():
    original = gm.core.guards.guard_citation_validity

    def boom(*a, **k):
        raise RuntimeError("guard crashed")

    gm.core.guards.guard_citation_validity = boom
    try:
        rec = Recorder([CLEAN])
        r = _run(rec)
    finally:
        gm.core.guards.guard_citation_validity = original
    assert not r.passed and "citation_validity" in r.tripped_guards
    assert r.action_taken == "fail_safe_substitution"
    assert any("guard_error" in c.reason for a in r.attempts for c in a.checks)
    pass
def test_retrieval_contract_violation_raises():
    for bad in (None, "a string", [42], [{"page_content": "no attr access"}]):
        try:
            gm.guarded_answer("q", lambda q: bad, lambda q, d: "x")
        except gm.RetrievalContractError:
            continue
        raise AssertionError(f"malformed retrieval {bad!r} did not raise")
    pass
def test_unknown_policy_rejected_before_retrieval():
    rec = Recorder([CLEAN])
    try:
        gm.guarded_answer("q", rec.retrieve, rec.execute,
                          config=_config(policy="explode"))
    except ValueError:
        assert rec.retriever_calls == 0, "policy validation must precede retrieval"
        return
    raise AssertionError("policy validation missing")


def test_config_rejects_markerless_refusal_texts():
    try:
        gm.guarded_answer("q", lambda q: DOCS, lambda q, d: CLEAN,
                          config=_config(abstention_text="Here you go:"))
    except ValueError:
        return
    raise AssertionError("config text validation missing")


def test_empty_retrieval_blocks_without_execution():
    rec = Recorder(["The capital of France is Paris."])  # must NEVER run
    r = gm.guarded_answer("What is the capital of France?",
                          lambda q: (), rec.execute)
    assert r.blocked_pre_model and r.passed
    assert r.text == gm.ABSTENTION_MESSAGE and r.action_taken == "blocked_pre_model"
    assert rec.executor_calls == 0
    assert len(r.attempts) == 1 and r.attempts[0].outcome == "blocked"
    assert r.attempts[0].response is None
    names = [c.guard for c in r.attempts[0].checks]
    assert "pre_model_block" in names and "refusal_language" in names
    pass
# ------------------------------------------------------------------
# Guard semantics (G2-G4; G1's citation contract lives in test_citations.py,
# and executor/retriever exception paths in test_failure_history.py)
# ------------------------------------------------------------------

def test_g2_configurable_completeness():
    relaxed = gm.guard_citation_completeness(MISSING, DOCS)          # default
    strict = gm.guard_citation_completeness(MISSING, DOCS,
                                            gm.GuardConfig(require_full_citation=True))
    assert relaxed.passed, "default must NOT require every doc cited"
    assert not strict.passed, "strict mode must require [0] AND [1]"
    both = gm.guard_citation_completeness(CLEAN, DOCS,
                                          gm.GuardConfig(require_full_citation=True))
    assert both.passed
    pass
def test_citation_numbering_convention():
    zero_based_default = gm.guard_citation_validity("See [1] for details.", ONE_DOC)
    assert not zero_based_default.passed, "zero-based: [1] with 1 doc is out of range"
    one_based = gm.guard_citation_validity("See [1] for details.", ONE_DOC,
                                           gm.GuardConfig(citation_start_index=1))
    assert one_based.passed, "one-based config: [1] with 1 doc is valid"
    pass
def test_g3_defensive_direct_semantics():
    ok = gm.guard_fabrication_block("I don't have information about that.", ())
    bad = gm.guard_fabrication_block("The capital of France is Paris.", ())
    na = gm.guard_fabrication_block("anything", DOCS)
    assert ok.passed and not bad.passed and na.passed
    pass
def test_g4_refusal_heuristic_points():
    for text in (gm.ABSTENTION_MESSAGE, gm.SAFE_FALLBACK):
        assert gm.guard_refusal_language(text).passed, text
    assert not gm.guard_refusal_language("Here is the answer you asked for.").passed
    pass
def test_core_public_surface_is_complete():
    # Guards against __all__/import drift: every exported name must resolve
    # on its module (GuardExecutionError once went missing from core).
    import system.guardrails.chat.core as core
    for name in core.__all__:
        assert getattr(core, name, None) is not None, \
            f"core.__all__ lists {name!r} but it is not importable"
    assert issubclass(core.GuardExecutionError, RuntimeError)
    assert issubclass(core.RetrievalContractError, ValueError)
    from system.guardrails import chat as pkg
    for name in pkg.__all__:
        assert getattr(pkg, name, None) is not None, \
            f"package __all__ lists {name!r} but it is not importable"
    assert pkg.GuardExecutionError is core.GuardExecutionError
    pass
# ------------------------------------------------------------------
# Migrated legacy behavior (v0.1 unit cases on the v0.2 API)
# ------------------------------------------------------------------

def test_pass_through_flagged_policy_keeps_text():
    rec = Recorder([HALLUC])
    r = _run(rec, _config(policy=gm.POLICY_PASS_THROUGH_FLAGGED))
    assert not r.passed and r.text == HALLUC
    assert r.action_taken == "pass_through_flagged"
    assert "citation_validity" in r.tripped_guards
    pass
def test_legacy_missing_citation_trips_g2_only_in_strict_mode():
    rec = Recorder([MISSING])
    r = _run(rec, _config(require_full_citation=True))
    assert not r.passed and "citation_completeness" in r.tripped_guards
    assert r.text == gm.SAFE_FALLBACK
    pass
# ------------------------------------------------------------------
# Zero-dependency runner
# ------------------------------------------------------------------

def main():
    tests = [
        test_retrieval_called_exactly_once_on_success,
        test_retrieval_once_when_guard_trips,
        test_retrieval_once_across_retry,
        test_model_receives_exact_guard_documents,
        test_first_attempt_verdicts_preserved_on_retry_recovery,
        test_retry_exhaustion_preserves_both_attempts,
        test_core_imports_without_mlflow,
        test_guard_exception_is_trip,
        test_retrieval_contract_violation_raises,
        test_unknown_policy_rejected_before_retrieval,
        test_config_rejects_markerless_refusal_texts,
        test_empty_retrieval_blocks_without_execution,
        test_g2_configurable_completeness,
        test_citation_numbering_convention,
        test_g3_defensive_direct_semantics,
        test_g4_refusal_heuristic_points,
        test_core_public_surface_is_complete,
        test_pass_through_flagged_policy_keeps_text,
        test_legacy_missing_citation_trips_g2_only_in_strict_mode,
    ]
    failures = 0
    for t in tests:
        try:
            note = t()
            print(f"PASS  {t.__name__}: {note}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL  {t.__name__}: {e}")
        except Exception as e:  # unexpected error = failure too
            failures += 1
            print(f"ERROR {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    return failures


if __name__ == "__main__":
    sys.exit(main())
