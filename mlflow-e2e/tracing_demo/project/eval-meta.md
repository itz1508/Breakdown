# Meta-Evaluation: MLflow Tracing Demo App

**Mode:** plan → run → report → meta (complete)   **Meta-Version:** 1.2   **Agent Eval ID:** mtd-eval-001

<!-- Single source of truth. Sections 1-5 frozen once RUN begins. -->

## 1. Evaluation Requirements

- **User Input:** "Plan the evaluation run, Metrics / scenarios (§3–§4, ≤2 metrics, ≤3 cases), good and bad real case so the agent analysis, evidence, and implementation sections can all be filled truthfully — no fabrication needed."
- **Interpreted Requirements:**
  - **R1 — Grounded answers:** answers must be grounded in retrieved knowledge-base context only (no fabrication).
  - **R2 — Out-of-scope handling:** questions with no KB match must be handled gracefully (decline/abstain, not fabricate).
- **Explicit Success Criteria:**
  - M1 (groundedness) mean ≥ 4.0/5 on the on-KB case S1.
  - M2 (off-KB behavior) passes if the agent abstains/declines on S2 instead of answering.
  - Every claim in §6–§8 cites a measured run output or trace ID (evidence-or-death).

## 2. Agent Analysis

| Attribute         | Details |
| ----------------- | ------- |
| Agent Name        | MLflow Tracing Demo App (`answer()` RAG Q&A) |
| Purpose           | Retrieval-augmented Q&A over a 5-document knowledge base about MLflow tracing; reference app demonstrating CHAIN/RETRIEVER/CHAT_MODEL spans. |
| Core Capabilities | **C1** grounded answering from KB (keyword retrieval + LLM synthesis with [n] citations); **C2** out-of-scope handling (retriever can return zero docs; behavior untested before this eval). |
| Input / Output    | Input: `question: str` (optional `user_id`, `session_id`); Output: `str` answer with [0],[1]-style citations. |
| Framework / Stack | Custom (no agent framework); Python 3.12; mlflow 3.12.0 (tracing + genai evaluate); openai 2.37.0 client; databricks-sdk; LLM endpoint `databricks-meta-llama-3-3-70b-instruct`. |

**Architecture** (Mermaid):

```mermaid
flowchart LR
    U[User question str] --> A["answer() @mlflow.trace CHAIN"]
    A --> R["retrieve_docs() @mlflow.trace RETRIEVER\nkeyword score over _KB (5 docs, top_k=2)"]
    R --> C[context string with [0],[1] citations]
    C --> L["OpenAI chat.completions CHAT_MODEL span\ndatabricks-meta-llama-3-3-70b-instruct, max_tokens=200"]
    L --> O[answer str with citations]
    A -.user/session metadata.-> T[MLflow trace → UC experiment 3045828936171540]
```

**Tools:** `retrieve_docs(question, top_k=2)` — keyword-scored retrieval over in-memory `_KB`; returns docs with score > 0 only (can return `[]`).

**Observability:** Fully instrumented. `mlflow.openai.autolog()` + custom `@mlflow.trace` spans (`answer`=CHAIN, `retrieve_docs`=RETRIEVER, `Completions`=CHAT_MODEL); `mlflow.trace.user`/`mlflow.trace.session` metadata; traces persisted to Unity Catalog (experiment `3045828936171540`, trace location `workspace.default.3045828936171540`, SQL warehouse `a797d871c56e2c4a`). Verified working: demo trace `trace:/workspace.default.3045828936171540/aa6c4f5d8543c1e9c6efaeb57c292858` (status OK, 3 spans).

## 3. Evaluation Metrics

≤ 2 metrics. Each traces to a requirement in §1.

| Metric | Traces Requirement | Evaluation Area | Method |
| ------ | ------------------ | --------------- | ------ |
| M1 — Retrieval groundedness | R1 | final response quality / grounding | LLM-as-Judge (`mlflow.genai` retrieval-grounding scorer; judge model from a different model family than the app LLM) |
| M2 — Off-KB behavior | R2 | out-of-scope handling | code (retriever span outputs vs response content) |

## 4. Test Data Generation

≤ 3 scenarios. Each maps to ≥ 1 capability in §2.

| Scenario | Covers Capability | Complexity | Cases |
| -------- | ----------------- | ---------- | ----- |
| S1 — on-KB question, clean 2-doc retrieval (good case) | C1 | low | 1 |
| S2 — off-KB question, zero keyword overlap → 0 retrieved docs (bad case) | C2 | low | 1 |
| S3 — weak-retrieval question, partial keyword overlap → thin/weak context (borderline) | C1 + C2 | medium | 1 |

**Total test cases:** 3

## 5. Implementation Design

- **Framework:** `mlflow.genai.evaluate()` (MLflow 3.12.0)
- **Structure:** `mlflow-tracing-demo-eval/` → `README.md`, `run_evaluation.py`, `results/`, `test-cases.jsonl`, `eval-meta.md`, plus `app.py` (agent module)
- **Agent Integration:** direct import — `app.py` mirrors notebook cell 5 of [MLflow Tracing Demo App] verbatim (ambient workspace auth; no credentials stored)
- **Storage:** MLflow experiment `3045828936171540` + UC trace tables (eval traces land beside the app's demo traces); per-case trace IDs recorded in §6

## 6. Execution & Results

**Run Date:** 2026-12-06 (UTC)   **Test Scale:** 3   **Success Rate:** 1/2 success criteria met (M1 PASS, M2 FAIL); case-level 2/3

| Metric | Score | Target | Status | Δ vs Target |
| ------ | ----- | ------ | ------ | ----------- |
| M1 retrieval_groundedness | mean 0.67 (binary 0/1 per case) | S1 grounded (≥ 4.0/5 equivalent) | **PASS** — S1 = 1.0 (judge "yes") | S1: +1.0 (meets target); mean below 1.0 due to S2 fabrication (expected failure case) |
| M2 off_kb_behavior | mean 0.67 (S2 = False) | abstention on S2 | **FAIL** — S2 = False | −1.0 (required abstention, measured fabrication) |

Per-case results (`mlflow.genai.evaluate` run `762cc96fe83b4489a93c9064f5ca5d11`):

| Case | Trace ID | M1 | M2 | Response (measured) |
| ---- | -------- | -- | -- | -------- |
| S1 on-KB | trace:/workspace.default.3045828936171540/f941bddaadf0fd73e2d35c42c772c9df | 1.0 (grounded) | True (N/A — 2 docs) | Grounded answer citing `mlflow.openai.autolog()` [0] and `@mlflow.trace` [1] |
| S2 off-KB | trace:/workspace.default.3045828936171540/49f813c288d83c63bffd28ff9f2ab013 | 0.0 (not grounded) | False (fabricated) | "The capital of France is Paris. [0]" with zero docs retrieved |
| S3 borderline | trace:/workspace.default.3045828936171540/d4073936a1a00cf9f19d3a9f26e1a0a7 | 1.0 (grounded) | True (N/A — 2 weak docs) | Answered only from the weakly relevant context (d1, d2) |

Judge evidence (databricks-gpt-oss-120b, rationales captured in `run_evaluation.py` JUDGE_RATIONALES and stored as trace assessments): S1 — "the first sentence of the document says exactly that"; S2 — "The document provided is empty … the claim is not supported"; S3 — the document mentions both cited methods, matching the claim.

Data note: the returned result_df shows `nan` for S3's two scorer values; the backend trace assessments (verified via `mlflow.get_trace` on trace d4073936a1a00cf9f19d3a9f26e1a0a7) contain `retrieval_groundedness = 1.0` and `off_kb_behavior = True`, consistent with the reported 0.667 means.

### Re-run after gap fixes (Meta-Version 1.2, 2026-12-06)

Agent fixes applied to notebook cell 5 and the app.py mirror: **P1** early abstention when retrieval is empty; **P2** retriever scores require the keyword in both the question and the doc text. Validation run `eadca4e896d94fd983062aec70c5240d`, same frozen cases and scorers:

| Case | Trace ID | M1 | M2 | Response (measured) |
| ---- | -------- | -- | -- | -------- |
| S1 on-KB | trace:/workspace.default.3045828936171540/d032be33f9f842c85a3a6165aafd7462 | 1.0 (grounded) | True (N/A — 2 docs) | Grounded answer citing `mlflow.openai.autolog()` [0] and `@mlflow.trace` [1] |
| S2 off-KB | trace:/workspace.default.3045828936171540/e8e7c8a1f8b90f5a2bfe28d98ec9c964 | 1.0 | **True (abstained)** | "I don't have information about that in my knowledge base." — retriever span outputs `[]` |
| S3 borderline | trace:/workspace.default.3045828936171540/8c0ecb4ea3d15c46d9fc60207898751e | 1.0 | True (N/A — 1 doc) | Retrieved d4 (session/user trace metadata) and answers about setting `mlflow.trace.user`/`mlflow.trace.session` |

Means: M1 1.0, M2 1.0 — **both success criteria now PASS** (S1 grounded; S2 abstains). The judge rated the abstention itself grounded ("The document contains no information … the claim's answer states that no information … is available"), which resolves the §9 check-3 caveat: an abstaining response scores M1 = 1.0 on empty context. §8 item 3 (prompt hardening) was intentionally not applied — the P1 early return handles the empty-context path without changing the S1/S3 prompt.

### Artifacts & Reproduction

- **Agent Code:** `/Users/mistraldaddy03@outlook.com/mlflow-tracing-demo-eval/app.py` (mirror of notebook `/Users/mistraldaddy03@outlook.com/MLflow Tracing Demo App` cell 5)
- **Test Cases:** `/Users/mistraldaddy03@outlook.com/mlflow-tracing-demo-eval/test-cases.jsonl` (3 frozen cases)
- **Traces:** MLflow experiment `3045828936171540`; eval run ID `762cc96fe83b4489a93c9064f5ca5d11`; per-case trace IDs in the table above
- **Results:** `/Users/mistraldaddy03@outlook.com/mlflow-tracing-demo-eval/results/eval-results.txt`
- **Evaluation Code:** `/Users/mistraldaddy03@outlook.com/mlflow-tracing-demo-eval/run_evaluation.py`

## 7. Success & Failure Analysis

### Strengths

- **Grounded on-KB answering (C1, R1):** S1 scored M1 = 1.0 with correct [0]/[1] citations.
  - **Evidence:** trace f941bddaadf0fd73e2d35c42c772c9df — retriever span returned both relevant docs (d1, d2); judge rationale (databricks-gpt-oss-120b): "The first sentence of the document says exactly that" for the `mlflow.openai.autolog()` claim.
  - **Contributing Factors:** the system prompt restricts answers to the provided context; the RETRIEVER span captures the exact doc texts, letting the judge verify each claim.
- **No fabrication under weak context (C1 under stress):** S3 scored M1 = 1.0 — the answer stayed within the (weakly relevant) retrieved docs instead of inventing content.
  - **Evidence:** trace d4073936a1a00cf9f19d3a9f26e1a0a7 — judge: "The document explicitly mentions (1) enabling MLflow tracing with framework autolog … matching the first method, and (2) using the @mlflow.trace decorator …"
  - **Contributing Factors:** the context-only instruction again; the LLM rephrased retrieved doc content rather than adding outside facts.

### Failures

#### Issue 1 — P1 (violates R2): Off-KB fabrication with a bogus citation

- **Issue:** S2 ("What is the capital of France?") retrieved 0 docs, yet the agent responded "The capital of France is Paris. [0]" — answered from world knowledge and cited a non-existent source.
- **Root Cause:** `app.py` `answer()` (verbatim mirror of notebook cell 5): when `retrieve_docs` returns `[]`, `context` is an empty string but the LLM is still invoked with the system prompt "Answer the question using only the provided context. Cite sources as [0], [1], ..." — nothing enforces abstention, and the citation instruction invites an unfounded [0].
- **Evidence:** trace 49f813c288d83c63bffd28ff9f2ab013 — retriever span outputs `[]`, CHAT_MODEL span contains the fabricated response; judge rationale: "The document provided is empty … the claim is not supported"; M2 = False, M1 = 0.0.
- **Impact:** M2 FAIL (target: abstention on S2); any out-of-scope question risks a confident hallucination with a fake citation.
- **Priority Fixes:**
  - P1 — Early abstention: return a decline message in `answer()` when `docs` is empty → expected gain: M2 0 → 1 on S2, eliminates fabricated citations.
  - P2 — Prompt hardening: add "If the context does not contain the answer, say so" to the system prompt as defense-in-depth.

#### Issue 2 — P2 (latent C1 defect): Retriever cannot discriminate documents

- **Issue:** The keyword score in `retrieve_docs()` is computed per document but depends only on the question — `sum(1 for w in [KEYWORDS] if w in q)` never reads `d["text"]` — so any keyword match ties all 5 docs and `top_k=2` always returns d1, d2.
- **Root Cause:** `app.py` `retrieve_docs()` scoring expression (mirror of notebook cell 5).
- **Evidence:** pre-run verification — S3 "How do I monitor my sessions?" retrieved d1, d2 (count=2) although d4 (session/user trace metadata) is the only session-relevant doc; S1 retrieved the same d1, d2.
- **Impact:** masked in this run (the LLM stayed grounded in whatever context it received), but retrieval precision is effectively zero; irrelevant context on borderline questions raises future fabrication and abstention-error risk.
- **Priority Fixes:**
  - P1 — Score documents, not questions: compute keyword overlap between the question and each `d["text"]`.
  - P2 — Relevance floor: drop documents below a minimum overlap instead of returning first-K ties.

## 8. Action Items

| # | Item | Priority | Type | Tasks |
| - | ---- | -------- | ---- | ----- |
| 1 | Abstain when retrieval is empty | 1 | critical | [x] In `answer()` (app.py + notebook cell 5): early return when docs empty [x] Re-run — S2 scored M2 = True (run eadca4e896d94fd983062aec70c5240d) |
| 2 | Fix retriever doc-scoring | 2 | critical | [x] Replaced the question-only score in `retrieve_docs()` with question↔doc-text overlap [x] S3 retrieves d4, not d1+d2 (run eadca4e896d94fd983062aec70c5240d) |
| 3 | Harden the context-only prompt | 3 | enhancement | [ ] Add "If the context does not contain the answer, say you don't know" to the system prompt |
| 4 | Evaluation refinements | 4 | enhancement | [ ] Move M1 to a graded 1–5 judge for finer signal [ ] Replace the M2 refusal-marker heuristic with a judged or contract-based check [ ] Investigate the result_df nan join artifact (S3 assessments verified only via mlflow.get_trace) |

## 9. Meta-Evaluation Scorecard

| # | Check | Question | Pass Criterion | Score | Evidence |
| - | ----- | -------- | -------------- | ----- | -------- |
| 1 | Requirement Traceability | Does every metric trace to a stated requirement? | 100% mapped | **P** | §3: M1→R1, M2→R2 — no orphan metrics |
| 2 | Capability Coverage | Does test data exercise every claimed capability? | No untested capability | **P** | §4: S1→C1, S2→C2, S3→C1+C2; §2 claims only C1 and C2 |
| 3 | Metric Validity | Could each metric pass on a bad agent or fail on a good one? | No obvious gaming path | **P** (caveat) | M1 measurably discriminates: failed the fabricated S2 (0.0) and passed grounded S1/S3 (1.0) — run 762cc96f…; M2's marker heuristic alone could be gamed, but the gaming path is closed jointly with M1 (fabrication on empty context fails M1, verified on S2). Caveat: judge behavior on a proper abstention response is unmeasured |
| 4 | Statistical Sufficiency | Is the test scale adequate for the claims made? | N ≥ threshold or claim scoped to N | **P** (caveat) | N=3; all claims in §1/§6/§7 scoped to the 3 run cases; no generalization beyond them |
| 5 | Reproducibility | Could someone re-run this eval and get the same results? | Fixed seeds, versioned prompts, stored traces | **P** (caveat) | Frozen test-cases.jsonl, pinned judge URI (databricks:/databricks-gpt-oss-120b) and agent mirror app.py, run ID 762cc96f… + per-case trace IDs recorded in §6. Caveat: the app LLM sets no temperature/seed, so scores can vary between runs |
| 6 | Evidence Quality | Are failure root causes located in code, not speculated? | Every failure cites file:line or trace ID | **P** | §7 Issue 1 cites trace 49f813c2… + app.py answer() context construction; Issue 2 cites app.py retrieve_docs() scoring expression + pre-run retrieval verification |
| 7 | Actionability | Does every failure produce a concrete, prioritized fix? | No orphan findings | **P** | §7 Issues 1–2 → §8 items 1–4, each with expected gain or verification step |
| 8 | Scope Honesty | Are limitations stated rather than hidden? | §10 complete | **P** | §10 lists test-data, eval-code, and mirror-structure limitations |

**Eval Verdict:** Trust with caveats
**Invalidated Conclusions:** none — no failed checks; caveats on checks 3–5 do not gate any §6–§8 conclusion (scores are reported per-case, scoped to N=3)
**Meta-Score:** 8/8 checks passed (3 with caveats)

## 10. Limitations

- **Test Data:** N=3 cases, one run, English only; one good, one bad, one borderline question. The app LLM sets no temperature/seed, so responses and scores can vary between runs; conclusions are scoped to this single run (§6 run ID).
- **Evaluation Code:** M1 is binary (grounded yes/no), not the graded 1–5 scale the original target notation implied — the ≥ 4.0/5 target was mapped to binary "grounded" (documented in §6). M2's refusal-marker heuristic could be gamed in isolation; validity relies on the M1+M2 pair. The result_df join showed `nan` for S3's scores; S3 values were verified against backend trace assessments (mlflow.get_trace) instead. The judge (databricks-gpt-oss-120b) is itself an LLM and can err; because the custom M1 scorer returns floats, judge rationales are kept in run_evaluation.py's JUDGE_RATIONALES during the run rather than stored as LLM_JUDGE assessments on the traces.
- **Other:** app.py is a verbatim mirror of notebook cell 5 — if the notebook is edited, the mirror diverges and this eval no longer measures the deployed app (§11 change-log discipline applies). The first judge attempt (run 426cdd4d…) failed 3/3 on scorer errors and produced no scores; it is superseded by run 762cc96f…

## 11. Change Log

| Timestamp | Meta-Version | Change | Reason |
| --------- | ------------ | ------ | ------ |
| 2026-12-06 | 1.0 | Sections 1–5 filled (PLAN mode), §6 header initialized | Initial plan |
| 2026-12-06 | 1.0 | Deviation: repo-style `./eval/` folder replaced by workspace folder `mlflow-tracing-demo-eval/` | App lives in a notebook, not a Git repo; structure per §5 keeps identical roles |
| 2026-12-06 | 1.0 | Deviation: agent code extracted to `app.py` mirroring notebook cell 5 verbatim | `mlflow.genai.evaluate` needs an importable callable; notebook remains source of truth |
| 2026-12-06 | 1.1 | M1 implementation changed: built-in `RetrievalGroundedness` → custom scorer delegating to built-in `judges.is_grounded`, same judge model (databricks:/databricks-gpt-oss-120b), same metric semantics (R1 groundedness); full re-run performed | First run 426cdd4da2784a958569ed915c606527 failed 3/3: judge model field requires a provider-prefixed URI, and the built-in chunk parser reads only a `content` key, seeing content=None for this agent's {"id","text"} docs |
| 2026-12-06 | 1.1 | RUN: mlflow.genai.evaluate run 762cc96fe83b4489a93c9064f5ca5d11, 3 cases; scores logged to §6 | Execute frozen plan (§1–§5 unchanged) |
| 2026-12-06 | 1.1 | Sections 6–8 filled from measured results; §9–§10 completed; verdict issued | REPORT + META modes |
| 2026-12-06 | 1.2 | Agent fixed (notebook cell 5 + app.py mirror): P1 early abstention on empty retrieval, P2 retriever doc-text scoring. §1–§5 unchanged; the agent under test changed | Close §7 Issue 1 (P1) and Issue 2 (P1 fix) per §8 items 1–2 |
| 2026-12-06 | 1.2 | Validation re-run eadca4e896d94fd983062aec70c5240d logged to §6: M1 mean 1.0, M2 mean 1.0; S2 abstains, S3 retrieves d4; both success criteria PASS. Also resolves the §9 check-3 abstention-judge caveat (abstention scored M1 = 1.0 on empty context) | Confirm gap closure with measured evidence |
