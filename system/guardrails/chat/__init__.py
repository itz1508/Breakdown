"""Breakdown chat guardrails: deterministic guard middleware for chat AI.

Sits between retrieval, model execution, and response delivery. Guards are
regex/logic-only (milliseconds, zero extra model calls); the citation and
refusal rules are lifted from the demo project's code-based eval scorers
(M2/M4) so inline checks and offline evaluation measure the same rules.

v0.2 contract highlights:
  * The retriever is called EXACTLY ONCE per request; the same immutable
    documents go to the model, every guard, and any retry.
  * Attempt history is complete: a successful retry never erases the first
    attempt's failed checks (GuardedAnswer.attempts).
  * The CORE imports WITHOUT MLflow installed (stdlib-only import graph).
    Production traced execution is routed through ``execute_chat_request(...)``
    and ``observability`` helpers; compatibility integrations remain optional.
  * Observability is payload-safe by default: observers receive sanitized
    metadata only (guard names, decisions, counts, opaque random request ids)
    - never the question, response, or document contents.
  * Synchronous execution only in v0.2.

Quick start:
    import sys
    sys.path.insert(0, "/path/to/Breakdown")
    from system.guardrails.chat import GuardConfig, RetrievedDocument, guarded_answer

    retriever = lambda question: [RetrievedDocument(content="...")]
    executor = lambda question, documents: "... [0]"
    result = guarded_answer("How do I enable MLflow tracing in Python?",
                            retriever, executor)
    print(result.text, result.passed, result.action_taken, result.attempts)

Preferred application entrypoint:
    from system.guardrails.chat import GuardConfig, execute_chat_request
    from system.integration.databricks.chat_inference import ChatInferenceClient

    result = execute_chat_request(
        "How do I enable MLflow tracing in Python?",
        retriever=retriever,
        client=ChatInferenceClient(...),
        guard_config=GuardConfig(),
    )
    print(result.text, result.guards_active, result.guard_action, result.trace_id)

Demo app adapter (couples to the MLflow demo project; NOT imported by this
package - import explicitly):
    from system.guardrails.chat.adapters import demo
"""

from .core.contracts import (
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
from .core.errors import GuardExecutionError, RetrievalContractError
from .core.guards import (
    guard_citation_completeness,
    guard_citation_validity,
    guard_fabrication_block,
    guard_refusal_language,
    run_post_model_checks,
)
from .core.results import GuardedAnswer
from .middleware.observer import GuardObserver, NoopObserver, new_request_id
from .middleware.pipeline import guarded_answer
from .orchestration import (
    ChatRequestContext,
    ChatRequestResult,
    TracingConfig,
    execute_chat_request,
)
from .policies.engine import apply_guard_policy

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
    "ChatRequestContext",
    "ChatRequestResult",
    "Executor",
    "GuardCheck",
    "GuardConfig",
    "GuardExecutionError",
    "GuardObserver",
    "GuardedAnswer",
    "NoopObserver",
    "RetrievalContractError",
    "RetrievedDocument",
    "Retriever",
    "TracingConfig",
    "apply_guard_policy",
    "execute_chat_request",
    "guard_citation_completeness",
    "guard_citation_validity",
    "guard_fabrication_block",
    "guard_refusal_language",
    "guarded_answer",
    "new_request_id",
    "run_post_model_checks",
]

__version__ = "0.2.0"
