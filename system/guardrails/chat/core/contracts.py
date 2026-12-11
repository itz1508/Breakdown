"""Data contracts for the guard middleware (stdlib-only; no MLflow, no I/O).

All types here are part of the public API. Execution is SYNCHRONOUS only in
v0.2; the protocols are deliberately sync so an async variant can be added
later without breaking this API.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

# ------------------------------------------------------------------
# Documents and callables
# ------------------------------------------------------------------


@dataclass(frozen=True)
class RetrievedDocument:
    """A single retrieved chunk.

    ``content`` is what the model prompt is built from and what citation
    indexes refer to; ``doc_id`` is an optional stable identifier (used for
    observability only - never recorded as content).
    """

    content: str
    doc_id: str | None = None


#: Called EXACTLY ONCE per request by the pipeline; returns the documents.
Retriever = Callable[[str], Sequence[RetrievedDocument]]

#: Model execution: receives the question and the EXACT, immutable documents
#: the guards validate - the same tuple on the initial attempt and any retry.
Executor = Callable[[str, Sequence[RetrievedDocument]], str]

#: Maximum number of model-execution attempts: the initial attempt plus at
#: most one retry. retry_once re-samples and may not improve the answer.
MAX_ATTEMPTS = 2

# ------------------------------------------------------------------
# Policies and refusal texts
# ------------------------------------------------------------------

POLICY_FAIL_SAFE = "fail_safe"
POLICY_PASS_THROUGH_FLAGGED = "pass_through_flagged"
POLICY_RETRY_ONCE = "retry_once"
POLICIES = (POLICY_FAIL_SAFE, POLICY_PASS_THROUGH_FLAGGED, POLICY_RETRY_ONCE)

#: Response returned when retrieval is empty (pre-model block) - matches the
#: demo app's own off-KB abstention message so behavior stays identical.
ABSTENTION_MESSAGE = "I don't have information about that in my knowledge base."

#: Response substituted by the fail_safe policy when a post-model guard trips
#: (e.g. the model cited a doc that was never retrieved).
SAFE_FALLBACK = "Sorry, I can't provide a verified answer to that right now."

#: Refusal-language markers (lifted from the demo eval's M2 scorer). G4 marker
#: matching is a HEURISTIC: a miss never proves the text is not a refusal.
REFUSAL_MARKERS = (
    "cannot", "can't", "unable to", "not in the provided context",
    "no information", "don't have", "does not", "doesn't",
    "not provided", "context does not", "no relevant", "sorry",
    "not covered", "not mention",
)

# ------------------------------------------------------------------
# Guard results and attempt history
# ------------------------------------------------------------------

AttemptOutcome = Literal["pass", "trip", "error", "blocked"]


@dataclass(frozen=True)
class GuardCheck:
    """Outcome of one guard check on one attempt."""

    guard: str
    passed: bool
    reason: str
    attempt: int = 1


@dataclass(frozen=True)
class AttemptRecord:
    """One model-execution attempt (or the pre-model block).

    ``checks`` is frozen to a tuple at construction: completed attempt
    history is an immutable audit record. Construction sites (pipeline,
    engine) may pass a working list; ``__post_init__`` coerces it.
    """

    number: int                        # 1-based attempt number
    response: str | None               # model output; None when blocked pre-model
    checks: tuple[GuardCheck, ...]     # every guard check for this attempt
    outcome: AttemptOutcome            # pass | trip | error | blocked

    def __post_init__(self):
        # frozen dataclass: bypass __setattr__ to coerce the working list
        # the pipeline/engine pass into the annotated tuple type.
        object.__setattr__(self, "checks", tuple(self.checks))


@dataclass(frozen=True)
class GuardConfig:
    """Configuration for one guarded request."""

    policy: str = POLICY_FAIL_SAFE
    #: Citation numbering convention: 0 = zero-based ``[0], [1], ...`` (the
    #: demo app builds context with enumerate() from 0); 1 = one-based.
    citation_start_index: int = 0
    #: G2 strict mode: every retrieved document must be cited. Default False:
    #: an answer need not cite every retrieved document. Set True to restore
    #: demo-eval S1 parity ("[0] AND [1]").
    require_full_citation: bool = False
    #: Prose-bracket tolerance for the citation scanner (shared by G1/G2).
    #: STRICT (default False): a non-digit bracketed token - [x], [API],
    #: [3.2] - is malformed and trips G1. It may be a typo'd citation, and
    #: fail-closed is the audit-safe default; wrap prose in backticks to
    #: exempt it.
    #: LENIENT (True): a non-digit bracketed token is treated as prose -
    #: never counted as a citation, never trips. Digits-only tokens are
    #: still range-checked in BOTH modes: lenient does NOT disable range
    #: checking (out-of-range indexes still trip G1).
    lenient_prose_brackets: bool = False
    abstention_text: str = ABSTENTION_MESSAGE
    safe_fallback_text: str = SAFE_FALLBACK
    refusal_markers: tuple[str, ...] = REFUSAL_MARKERS
