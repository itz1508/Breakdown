"""Core: contracts, guards, errors, and results (stdlib-only; no MLflow,
no I/O). Importing ``system.guardrails.chat`` or
``system.guardrails.chat.core`` never imports MLflow."""

from .contracts import (
    ABSTENTION_MESSAGE,
    MAX_ATTEMPTS,
    POLICIES,
    POLICY_FAIL_SAFE,
    POLICY_PASS_THROUGH_FLAGGED,
    POLICY_RETRY_ONCE,
    REFUSAL_MARKERS,
    SAFE_FALLBACK,
    AttemptRecord,
    Executor,
    GuardCheck,
    GuardConfig,
    RetrievedDocument,
    Retriever,
)
from .errors import GuardExecutionError, RetrievalContractError
from .guards import (
    guard_citation_completeness,
    guard_citation_validity,
    guard_fabrication_block,
    guard_refusal_language,
    run_post_model_checks,
)
from .results import GuardedAnswer

__all__ = [
    "ABSTENTION_MESSAGE",
    "MAX_ATTEMPTS",
    "POLICIES",
    "POLICY_FAIL_SAFE",
    "POLICY_PASS_THROUGH_FLAGGED",
    "POLICY_RETRY_ONCE",
    "REFUSAL_MARKERS",
    "SAFE_FALLBACK",
    "AttemptRecord",
    "Executor",
    "GuardCheck",
    "GuardConfig",
    "GuardExecutionError",
    "GuardedAnswer",
    "RetrievalContractError",
    "RetrievedDocument",
    "Retriever",
    "guard_citation_completeness",
    "guard_citation_validity",
    "guard_fabrication_block",
    "guard_refusal_language",
    "run_post_model_checks",
]
