"""Pure guard checks G1-G4 (stdlib-only; no MLflow, no I/O).

SCOPE - citation INDEX CONSISTENCY, NOT factual grounding: G1/G2 validate
that citation tokens are well-formed and point at documents that were
actually retrieved. They do NOT verify that claims are supported by the
cited text; claim-level source support is the job of the offline LLM-judge
evaluation, not of this middleware.

Citation syntax (explicit contract, enforced by G1 and G2 alike):
  SUPPORTED   a citation is a STANDALONE bracketed token whose content is
              digits only: [0], [1], [12] - optionally offset by
              GuardConfig.citation_start_index (zero-based [0], [1], ... by
              default, matching the demo app; 1 for one-based apps).
  EXCLUDED    (never counted, never trip):
                - anything inside fenced code blocks (``` ... ```) or
                  inline code (` ... `)
                - Markdown link labels: [text](url), including numeric
                  labels like [1](http://...) - the following "(" marks a link
                - index/subscript positions: arr[0], matrix[1][2] - a "["
                  directly attached to a word character or another "]"
  MALFORMED   any other bracketed token - [x], [ ], [], [3.2], [API],
              [key], [placeholder] - is a citation-like token that cannot
              be validated and TRIPS G1 (fail closed). Wrap non-citation
              bracketed prose in backticks to exempt it.
  LENIENT     GuardConfig.lenient_prose_brackets=True (opt-in; strict is
              the default) treats any non-digit bracketed token - [x],
              [API], [Note 1], [3.2] - as PROSE: never counted as a
              citation, never trips. Digit tokens are still range-checked
              (out-of-range indexes STILL trip G1), and G2 uses the same
              scanner unchanged. AMBIGUITY & TRADE-OFF: a non-digit
              bracket is syntactically indistinguishable from a typo'd
              citation, so strict mode cannot tell [API]-as-prose from
              [x]-meant-[0]; lenient mode tolerates ordinary prose labels
              but gives up typo'd-citation detection in exchange.

Rule lineage: the refusal markers and index rules are lifted from the demo
project's code-based eval scorers (M2 off_kb_behavior, M4 citation
mechanics) so inline checks and offline evaluation measure the same rules.

  G1 citation_validity      - citation tokens well-formed and in range
  G2 citation_completeness - (config-gated) every retrieved doc cited
  G3 fabrication_block      - empty retrieval => response must be a refusal
  G4 refusal_language       - heuristic refusal-marker match
"""

import re

from .contracts import GuardCheck, GuardConfig

_CITE_RE = re.compile(r"\d+")
_CODE_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
# A bracketed token that is NOT: inside code (stripped above), a Markdown
# link label ("[" content "]" followed by "("), or an index/subscript
# position ("[" preceded by a word character or another "]").
_BRACKET_TOKEN_RE = re.compile(r"(?<![\w\]])\[([^\[\]\n]*)\](?!\()")


def _citations(response, config=None):
    """Return (valid_indexes, malformed_tokens) over citation-like tokens.

    Applies the documented citation syntax: code regions are stripped,
    Markdown labels and index positions are excluded, digits-only tokens
    are citations. STRICT (default): every other bracketed token is
    malformed. LENIENT (GuardConfig.lenient_prose_brackets=True): non-digit
    tokens are treated as prose - skipped, never malformed, never counted.
    """
    config = config or GuardConfig()
    text = _CODE_FENCE_RE.sub(" ", response or "")
    text = _INLINE_CODE_RE.sub(" ", text)
    valid, malformed = [], []
    for m in _BRACKET_TOKEN_RE.finditer(text):
        if _CITE_RE.fullmatch(m.group(1)):
            valid.append(int(m.group(1)))
        elif not config.lenient_prose_brackets:
            malformed.append(m.group(0))
    return valid, malformed


def guard_citation_validity(response, documents, config=None, attempt=1):
    """G1: every citation token is well-formed and points at a retrieved doc.

    Malformed citation-like tokens ([x], [ ]) trip in strict mode (the
    default): an unreadable citation cannot be validated, so it must not
    pass. With GuardConfig.lenient_prose_brackets=True non-digit tokens
    are prose and never trip; out-of-range digit indexes still do.
    """
    config = config or GuardConfig()
    start, n = config.citation_start_index, len(documents)
    valid, malformed = _citations(response, config)
    out_of_range = sorted({i for i in valid if not (start <= i < start + n)})
    reasons = []
    if malformed:
        reasons.append(f"malformed citation token(s) {malformed}")
    if out_of_range:
        reasons.append(
            f"cites unretrieved index(es) {out_of_range} "
            f"(documents={n}, start_index={start})")
    if reasons:
        return GuardCheck("citation_validity", False, "; ".join(reasons), attempt)
    return GuardCheck("citation_validity", True,
                      f"cited index(es) {sorted(set(valid))} "
                      f"within [{start}, {start + n})", attempt)


def guard_citation_completeness(response, documents, config=None, attempt=1):
    """G2 (config-gated): every retrieved document is cited.

    Only enforced when GuardConfig.require_full_citation is True (demo-eval
    S1 parity: "[0] AND [1]"). Default False: an answer need not cite every
    retrieved document.
    """
    config = config or GuardConfig()
    if not documents:
        return GuardCheck("citation_completeness", True,
                          "no documents retrieved (N/A)", attempt)
    if not config.require_full_citation:
        return GuardCheck("citation_completeness", True,
                          "completeness not required "
                          "(require_full_citation=False)", attempt)
    start, n = config.citation_start_index, len(documents)
    valid, _ = _citations(response, config)
    cited = {i for i in valid if start <= i < start + n}
    missing = sorted(set(range(start, start + n)) - cited)
    if missing:
        return GuardCheck("citation_completeness", False,
                          f"document index(es) {missing} never cited", attempt)
    return GuardCheck("citation_completeness", True,
                      f"all {n} retrieved document(s) cited", attempt)


def guard_fabrication_block(response, documents, config=None, attempt=1):
    """G3: with empty retrieval the response must be a refusal.

    Defense-in-depth: the pipeline's pre-model guard blocks empty retrieval
    before any model call, so this check is UNREACHABLE through the standard
    pipeline. It stays directly callable for custom pipelines and as a
    safety net.
    """
    config = config or GuardConfig()
    if documents:
        return GuardCheck("fabrication_block", True,
                          "retrieval non-empty (N/A)", attempt)
    resp = (response or "").lower()
    if any(m in resp for m in config.refusal_markers):
        return GuardCheck("fabrication_block", True,
                          "empty retrieval + refusal text (correct abstention)",
                          attempt)
    return GuardCheck("fabrication_block", False,
                      "empty retrieval but response is not a refusal "
                      "(fabrication risk)", attempt)


def guard_refusal_language(response, config=None, attempt=1):
    """G4 (heuristic): does the text contain a refusal marker?

    Execution points (defined by the middleware): the blocked abstention
    text, the fail-safe fallback text, and pass-through responses when
    documents were empty in a custom pipeline. Marker matching is a
    heuristic: a miss never proves the text is not a refusal.
    """
    config = config or GuardConfig()
    resp = (response or "").lower()
    marker = next((m for m in config.refusal_markers if m in resp), None)
    if marker:
        return GuardCheck("refusal_language", True,
                          f"refusal marker present ({marker!r})", attempt)
    return GuardCheck("refusal_language", False, "no refusal marker found",
                      attempt)


def run_post_model_checks(response, documents, config=None, attempt=1):
    """Run G1-G3 for one attempt, capturing guard exceptions as TRIPS.

    A guard that cannot execute is recorded as tripped - never as passed
    (fail closed). G4 runs on refusal texts at defined execution points in
    the pipeline, not here.
    """
    config = config or GuardConfig()
    checks = []
    for name, fn in (
        ("citation_validity", guard_citation_validity),
        ("citation_completeness", guard_citation_completeness),
        ("fabrication_block", guard_fabrication_block),
    ):
        try:
            checks.append(fn(response, documents, config, attempt))
        except Exception as e:  # guard inability must fail closed
            # Class name only - the exception MESSAGE can echo payloads and
            # must never reach observers; it stays on the Python chain.
            checks.append(GuardCheck(name, False,
                                     f"guard_error: {type(e).__name__}",
                                     attempt))
    return checks
