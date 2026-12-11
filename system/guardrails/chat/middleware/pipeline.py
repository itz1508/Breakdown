"""The guarded pipeline (synchronous; stdlib-only - no MLflow, no app import).

Flow:

    Application Request
           |
    Retrieval (retriever; called EXACTLY ONCE; result frozen immutable)
           |
    Pre-Model Guard  --empty retrieval--> BLOCK (abstention, no model call)
           |
    Model Execution (executor(question, documents) - attempt 1)
           |
    Post-Model Guards (G1-G3 via core.guards.run_post_model_checks)
           |-- TRIP --> Guard Policy (policies.engine)
           |
    Response Validation -> GuardedAnswer (full attempt history)

Failure semantics (see also policies/engine.py):
  - unknown policy                -> ValueError BEFORE any retrieval
  - malformed retrieval           -> RetrievalContractError (never coerced)
  - executor exception           -> GuardExecutionError carrying the FULL
                                    attempt history (an "error" attempt is
                                    recorded first; the original exception
                                    is chained as __cause__); never retried
  - retrieval exception           -> propagates unchanged (occurs before
                                    any attempt or observer state exists)
  - any post-start exception      -> observer on_error fires ONCE with the
                                    exception CLASS name, then re-raises
  - guard execution exception     -> recorded as a TRIPPED check (fail
                                      closed: a guard that cannot execute
                                      never counts as passed)
  - observer exception            -> swallowed (observability is
                                      non-authoritative)
"""

from ..core.contracts import (
    POLICIES,
    AttemptRecord,
    GuardCheck,
    GuardConfig,
)
from ..core.errors import GuardExecutionError, RetrievalContractError
from ..core.guards import guard_refusal_language, run_post_model_checks
from ..core.results import GuardedAnswer
from ..middleware.observer import (
    NoopObserver,
    new_request_id,
    safe_hook,
    sanitized_checks,
)
from ..policies.engine import apply_guard_policy


def _validate_documents(raw):
    """Enforce the retrieval contract; raise RetrievalContractError if broken."""
    if raw is None or isinstance(raw, (str, bytes)) or not hasattr(raw, "__iter__"):
        raise RetrievalContractError(
            f"retriever must return a sequence of RetrievedDocument-like "
            f"objects, got {type(raw).__name__}")
    documents = []
    for i, item in enumerate(raw):
        content = getattr(item, "content", None)
        if not isinstance(content, str):
            raise RetrievalContractError(
                f"retrieved item {i} has no string .content "
                f"(got {type(item).__name__})")
        documents.append(item)
    return tuple(documents)


def guarded_answer(question, retriever, executor, *, config=None, observer=None):
    """Run the guarded pipeline; returns GuardedAnswer with full attempt history.

    retriever  - called EXACTLY once; returns RetrievedDocument-like objects.
    executor   - called with the question and the SAME immutable documents on
                 the initial attempt and (under retry_once) the retry.
    config     - GuardConfig (policy, citation numbering, G2 strictness, texts).
    observer   - optional GuardObserver (sanitized metadata only; failures
                 are swallowed and never affect decisions).

    Synchronous only in v0.2.
    """
    config = config or GuardConfig()
    if config.policy not in POLICIES:
        raise ValueError(
            f"unknown policy {config.policy!r}; expected one of {POLICIES}")
    # Config consistency: refusal texts must actually carry refusal markers,
    # otherwise the middleware could emit a "refusal" that G4 would trip on.
    if not guard_refusal_language(config.abstention_text, config, 0).passed:
        raise ValueError("config.abstention_text contains no refusal marker")
    if not guard_refusal_language(config.safe_fallback_text, config, 0).passed:
        raise ValueError("config.safe_fallback_text contains no refusal marker")

    # Retrieval: EXACTLY ONCE; retriever exceptions propagate unchanged.
    documents = _validate_documents(retriever(question))

    obs = observer if observer is not None else NoopObserver()
    ref = new_request_id()  # opaque random id - nothing derived from the question
    safe_hook(obs.on_request, ref, len(documents))

    attempts = []

    try:
        if not documents:
            checks = (
                GuardCheck("pre_model_block", True,
                           "empty retrieval -> abstained without model call", 1),
                guard_refusal_language(config.abstention_text, config, 1),
            )
            attempts.append(AttemptRecord(1, None, checks, "blocked"))
            safe_hook(obs.on_block, ref)
            safe_hook(obs.on_action, ref, "blocked_pre_model", 1)
            return GuardedAnswer(question, config.abstention_text, True, True,
                                 attempts, "blocked_pre_model")

        # --- Attempt 1 --------------------------------------------------
        safe_hook(obs.on_attempt, ref, 1, len(documents))
        try:
            response = executor(question, documents)
        except Exception as e:
            # Preserve the failure point in history, then fail loudly;
            # the original exception stays chained as __cause__ and the
            # wrapper message carries the class name only (privacy).
            attempts.append(AttemptRecord(1, None, (), "error"))
            raise GuardExecutionError(
                f"executor failed on attempt 1: {type(e).__name__}",
                attempts) from e
        checks = run_post_model_checks(response, documents, config, 1)
        safe_hook(obs.on_checks, ref, 1, sanitized_checks(checks))
        outcome = "pass" if all(c.passed for c in checks) else "trip"
        attempts.append(AttemptRecord(1, response, checks, outcome))

        if outcome == "pass":
            safe_hook(obs.on_action, ref, "pass_through", 1)
            return GuardedAnswer(question, response, True, False, attempts,
                                 "pass_through")

        # --- Guard trip -> policy (retry reuses the same documents) ------
        return apply_guard_policy(config.policy, question, documents, config,
                                  attempts, executor, observer=obs,
                                  question_ref=ref)
    except Exception as e:
        # Every exception path after on_request closes observer state
        # exactly once (observers must also be idempotent), then re-raises.
        # Report the ORIGINAL executor exception class, not the wrapper.
        error_code = type(e).__name__
        if isinstance(e, GuardExecutionError) and e.__cause__ is not None:
            error_code = type(e.__cause__).__name__
        safe_hook(obs.on_error, ref, error_code)
        raise
