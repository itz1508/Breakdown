"""Guard policy engine: what happens when a post-model guard trips.

Policies (GuardConfig.policy, default fail_safe):
  fail_safe            - substitute the configured safe fallback text
  pass_through_flagged - return the tripped response unchanged, flagged
  retry_once           - ONE more executor call with the SAME immutable
                          documents (NO re-retrieval); re-sampling only and
                          may not improve the answer. Every attempt is
                          recorded in GuardedAnswer.attempts - a successful
                          retry never erases the first attempt's failed
                          checks. An executor error on the retry (or on the
                          initial attempt in the pipeline) is recorded as an
                          "error" attempt and re-raised as
                          GuardExecutionError with the full history on
                          .attempts; executor errors are NEVER retried.

Retry limit (explicit): MAX_ATTEMPTS = 2 (initial + at most one retry).

No imports from integrations or adapters.
"""

from ..core.contracts import (
    POLICY_PASS_THROUGH_FLAGGED,
    POLICY_RETRY_ONCE,
    AttemptRecord,
)
from ..core.errors import GuardExecutionError
from ..core.guards import run_post_model_checks
from ..core.results import GuardedAnswer
from ..middleware.observer import NoopObserver, safe_hook, sanitized_checks


def apply_guard_policy(policy, question, documents, config, attempts, executor,
                       observer=None, question_ref=""):
    """Apply the configured policy after a trip; returns GuardedAnswer.

    Called by middleware.pipeline.guarded_answer with the tripped attempt-1
    record; ``attempts`` is the full history so far (a retry appends to it,
    never replaces it). The retry executes with the SAME documents tuple
    the first attempt and the guards saw.
    """
    obs = observer if observer is not None else NoopObserver()
    first = attempts[-1]

    if policy == POLICY_PASS_THROUGH_FLAGGED:
        safe_hook(obs.on_action, question_ref, "pass_through_flagged",
                  len(attempts))
        return GuardedAnswer(question, first.response, False, False,
                             attempts, "pass_through_flagged")

    if policy == POLICY_RETRY_ONCE:
        # Attempt 2: same immutable documents - NO re-retrieval.
        safe_hook(obs.on_attempt, question_ref, 2, len(documents))
        try:
            response2 = executor(question, documents)
        except Exception as e:
            # Preserve the retry failure in history, then fail loudly;
            # the original exception stays chained as __cause__ and the
            # wrapper message carries the class name only (privacy).
            attempts.append(AttemptRecord(2, None, (), "error"))
            raise GuardExecutionError(
                f"executor failed on attempt 2: {type(e).__name__}",
                attempts) from e
        checks2 = run_post_model_checks(response2, documents, config, 2)
        safe_hook(obs.on_checks, question_ref, 2, sanitized_checks(checks2))
        outcome2 = "pass" if all(c.passed for c in checks2) else "trip"
        attempts.append(AttemptRecord(2, response2, checks2, outcome2))
        if outcome2 == "pass":
            safe_hook(obs.on_action, question_ref, "retry_once_recovered",
                      len(attempts))
            return GuardedAnswer(question, response2, True, False,
                                 attempts, "retry_once_recovered")
        safe_hook(obs.on_action, question_ref, "retry_once_failed_safe",
                  len(attempts))
        return GuardedAnswer(question, config.safe_fallback_text, False,
                             False, attempts, "retry_once_failed_safe")

    # fail_safe (default)
    safe_hook(obs.on_action, question_ref, "fail_safe_substitution",
              len(attempts))
    return GuardedAnswer(question, config.safe_fallback_text, False, False,
                         attempts, "fail_safe_substitution")
