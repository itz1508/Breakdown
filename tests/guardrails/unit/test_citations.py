"""Citation-syntax contract tests (see core/guards.py module docstring).

import sys
Explicit contract under test: a citation is a STANDALONE bracketed token
whose content is digits only. Excluded (never counted, never trip): code
fences, inline code, Markdown link labels (even numeric ones), and
index/subscript positions. Every other bracketed token is malformed and
trips G1 (fail closed). G2 uses the same scanner, so uniformity is
asserted as well.

Pure: no mlflow, no app import, no traces, no LLM calls.
Run standalone:  python tests/unit/test_citations.py
main() returns the failure count (0 = all pass).
"""

from system.guardrails import chat as gm  # noqa: E402

DOCS = (
    gm.RetrievedDocument(content="doc one", doc_id="kb://d1"),
    gm.RetrievedDocument(content="doc two", doc_id="kb://d2"),
)
G1 = gm.guard_citation_validity
G2 = gm.guard_citation_completeness


def test_technical_index_brackets_do_not_trip():
    cases = (
        "Use arr[0] to index and matrix[1][2] for cells. See [0].",
        "The matrix[3] entry (cf. data[10]) is set. See [1].",
        "Access list[k] or table[i][j] freely. Cites [0] and [1].",
    )
    for text in cases:
        ok = G1(text, DOCS)
        assert ok.passed, f"{text!r} -> {ok.reason}"
    pass
def test_markdown_links_are_not_citations():
    ok = G1("See the [docs](https://databricks.com) page. Cites [0].", DOCS)
    assert ok.passed, ok.reason
    # numeric label: a link, NOT a citation
    ok = G1("Read [1](http://example.com) first, then [0].", DOCS)
    assert ok.passed, ok.reason
    # G2 does not count the numeric label as citing document 1
    strict = G2("Read [1](http://example.com).", DOCS,
                gm.GuardConfig(require_full_citation=True))
    assert not strict.passed, strict.reason
    pass
def test_code_regions_are_exempt():
    text = ("Setup:\n```python\narr[5] = x[9][2]\n```\n"
            "Also inline `seq[7]` and `bad [x]` stay code. Cites [1].")
    ok = G1(text, DOCS)
    assert ok.passed, ok.reason
    # same scanner in G2: only [1] counts, so strict mode trips on [0]
    strict = G2(text, DOCS, gm.GuardConfig(require_full_citation=True))
    assert not strict.passed, strict.reason
    pass
def test_malformed_brackets_trip_g1():
    cases = ("See [x].", "Empty [] here.", "Blank [ ] check.", "See [3.2].")
    for text in cases:
        v = G1(text, DOCS)
        assert not v.passed, f"{text!r} must trip: {v.reason}"
    pass
def test_out_of_range_trips():
    v = G1("The answer is [5].", DOCS)
    assert not v.passed and "unretrieved" in v.reason
    v = G1("Answer [2].", DOCS)  # zero-based, 2 docs: [2] is out of range
    assert not v.passed
    pass
def test_backticks_exempt_prose_brackets():
    v = G1("Store `matrix[3]` and `the [x] token` in backticks. See [1].", DOCS)
    assert v.passed, v.reason
    pass
def test_prose_labels_trip_in_strict_default():
    # Ambiguity: a non-digit bracket may be prose ([API], [Note 1]) or a
    # typo'd citation ([x] meant [0]); syntax alone cannot tell. Strict is
    # the documented default: BOTH kinds trip (fail closed).
    for text in ("Set the [API] value. See [0].",
                 "Rename the [key] field. See [1].",
                 "Fill the [placeholder] in. See [0].",
                 "See [Note 1] and [0]."):
        v = G1(text, DOCS)
        assert not v.passed, f"{text!r} must trip in strict mode: {v.reason}"
    pass
def test_lenient_mode_treats_prose_labels_as_prose():
    lenient = gm.GuardConfig(lenient_prose_brackets=True)
    for text in ("Set the [API] value. See [0].",
                 "Rename the [key] field. See [1].",
                 "Fill the [placeholder] in. See [0].",
                 "See [Note 1] and [0].",
                 "Typo'd [x] tolerated too. See [0]."):  # documented trade-off
        v = G1(text, DOCS, lenient)
        assert v.passed, f"{text!r} must pass in lenient mode: {v.reason}"
    # default config is strict: same text trips without the opt-in
    v = G1("Set the [API] value. See [0].", DOCS)
    assert not v.passed
    pass
def test_lenient_mode_still_range_checks():
    lenient = gm.GuardConfig(lenient_prose_brackets=True)
    v = G1("The answer is [5].", DOCS, lenient)
    assert not v.passed and "unretrieved" in v.reason
    v = G1("Answer [2].", DOCS, lenient)  # zero-based, 2 docs
    assert not v.passed
    # G2 uses the same scanner; the mode must not change G2 counting
    full = gm.GuardConfig(require_full_citation=True)
    full_len = gm.GuardConfig(require_full_citation=True, lenient_prose_brackets=True)
    text = "Cites [0] and [1]. Prose [API] aside."
    assert G2(text, DOCS, full).passed and G2(text, DOCS, full_len).passed
    text2 = "Cites [0] only. Prose [API] aside."
    assert not G2(text2, DOCS, full).passed and not G2(text2, DOCS, full_len).passed
    pass
# ------------------------------------------------------------------
# Zero-dependency runner
# ------------------------------------------------------------------

def main():
    tests = [
        test_technical_index_brackets_do_not_trip,
        test_markdown_links_are_not_citations,
        test_code_regions_are_exempt,
        test_malformed_brackets_trip_g1,
        test_out_of_range_trips,
        test_backticks_exempt_prose_brackets,
        test_prose_labels_trip_in_strict_default,
        test_lenient_mode_treats_prose_labels_as_prose,
        test_lenient_mode_still_range_checks,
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
