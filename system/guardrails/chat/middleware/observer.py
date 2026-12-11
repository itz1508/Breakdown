"""Optional observability hook for the guarded pipeline (stdlib-only).

Observers receive ONLY sanitized metadata: an opaque random request
identifier (new_request_id - carries no information about the question),
guard names and decisions, document counts, attempt numbers, actions,
and sanitized reasons (index/count messages and exception CLASS names,
never exception messages or payload text). They NEVER receive the question,
the response, or document contents.

Observability is non-authoritative: the pipeline swallows every observer
exception, so a tracing failure can never change a guard decision. The
default observer is a no-op.
"""

import secrets
from contextlib import suppress


def new_request_id():
    """Opaque random request identifier (16 hex chars).

    Generated fresh per request with a CSPRNG; it is NOT derived from the
    question (unlike a digest, it cannot be brute-forced against a list of
    candidate questions) and carries no information about request content.
    """
    return secrets.token_hex(8)


def safe_hook(fn, *args):
    """Call an observer hook; observability is non-authoritative.

    A raising (or even crashing) observer never changes a guard decision.
    Shared by the pipeline and the policy engine.
    """
    with suppress(Exception):
        fn(*args)


def sanitized_checks(checks):
    """Sanitize guard checks for observer payloads.

    Returns dicts of guard name, pass decision, reason, and attempt number
    ONLY - never payloads. Shared by the pipeline and the policy engine so
    both emit the exact same observer shape.
    """
    return [{"guard": c.guard, "passed": c.passed, "reason": c.reason,
             "attempt": c.attempt} for c in checks]


class GuardObserver:
    """Observer interface; override what you need, ignore the rest."""

    def on_request(self, question_ref, doc_count):
        """Request started (after the single retrieval)."""

    def on_block(self, question_ref):
        """Pre-model block: empty retrieval, no model call made."""

    def on_attempt(self, question_ref, attempt_number, doc_count):
        """A model-execution attempt is starting."""

    def on_checks(self, question_ref, attempt_number, checks):
        """Guard checks finished for an attempt.

        checks: list of sanitized dicts {guard, passed, reason, attempt} -
        reasons carry index/count details and exception CLASS names only,
        never payloads or exception messages.
        """

    def on_error(self, question_ref, error_code):
        """The request failed with an exception after it started.

        error_code: the exception CLASS name (e.g. "RuntimeError") - never
        the exception message. Called once, just before the exception is
        re-raised to the caller; implementations should close any request-
        scoped state and must be idempotent (a second call for the same
        request_ref is a no-op). Retriever failures raise before on_request,
        so they do NOT trigger this hook.
        """

    def on_action(self, question_ref, action, attempts_total):
        """Final action for the request (see GuardedAnswer.action_taken)."""


class NoopObserver(GuardObserver):
    """Default observer: records nothing."""
