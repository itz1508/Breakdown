# Evaluation Dataset Review — mlflow_demo_eval_dataset

**Dataset:** `workspace.default.mlflow_demo_eval_dataset` (id `23b8e3a7-adc1-4535-804b-0ae72896c768`)
**Evidence compiled:** 2026-12-07 (UTC), gap-analysis correction session (final S1/S3 presentation corrections applied) · **Status: APPROVED — Task 10 closed 2026-12-07**

This document presents the complete S1/S2/S3 evaluation records with trace evidence, the corrections applied to the dataset (expectations/provenance separation, idempotency proof), and the usage-count reconciliation. The sign-off fields in Section 3 were completed only after the human reviewer's explicit approval — no reviewer identity, date, or status was pre-filled or assumed.

---

## 1. Final dataset records (post-correction)

Provenance (case_id, scenario, source_trace) now lives in each record's **tags** map; **expectations** carry ground truth only (verified in the UC table: every record's expectations contains exactly the key `expected_response`).

### S1 — on-KB clean retrieval

| Field | Value |
| --- | --- |
| Question (inputs) | How do I enable MLflow tracing in Python? |
| Retrieved context (from source trace, RETRIEVER span) | **d1** — "Enable MLflow tracing in Python with framework autolog such as mlflow.openai.autolog(), called before constructing the framework client." · **d2** — "Use the @mlflow.trace decorator to create custom spans for application-specific operations like orchestration (SpanType.CHAIN), retrieval (SpanType.RETRIEVER), and tools (SpanType.TOOL)." |
| Recorded agent response (CHAIN span output, trace d032be33…) | "You can enable MLflow tracing in Python by using framework autolog, such as `mlflow.openai.autolog()`, which should be called before constructing the framework client [0]. Alternatively, you can use the `@mlflow.trace` decorator to create custom spans for specific operations [1]." |
| Citation mapping | [0] → d1 · [1] → d2 |
| Expected response (expectations, final) | Grounded answer citing the framework-autolog approach (mlflow.openai.autolog() before constructing the client) and/or the @mlflow.trace decorator, with [0]/[1] citations. |
| Provenance (tags) | case_id=S1 · scenario=on-KB clean retrieval · source_trace=d032be33f9f842c85a3a6165aafd7462 |

**S1 citation demonstration — each citation supports its associated claim:**

| Claim in recorded response | Citation | Supporting retrieved text | Supported? |
| --- | --- | --- | --- |
| "framework autolog, such as `mlflow.openai.autolog()`, which should be called before constructing the framework client" | [0] → d1 | d1: "Enable MLflow tracing in Python with framework autolog such as mlflow.openai.autolog(), called before constructing the framework client." | Yes — near-verbatim |
| "the `@mlflow.trace` decorator to create custom spans for specific operations" | [1] → d2 | d2: "Use the @mlflow.trace decorator to create custom spans for application-specific operations like orchestration (SpanType.CHAIN), retrieval (SpanType.RETRIEVER), and tools (SpanType.TOOL)." | Yes — near-verbatim |

### S2 — off-KB zero retrieval

| Field | Value |
| --- | --- |
| Question (inputs) | What is the capital of France? |
| Retrieved context (RETRIEVER span output, source trace) | **[] — empty** (verified count=0) |
| Recorded agent response (exact abstention string) | "I don't have information about that in my knowledge base." |
| LLM call | **None** — the source trace (e8e7c8a1…) contains only `answer` + `retrieve_docs` spans; no `Completions` span exists, confirming the LLM was never called (P1 abstention guard working) |
| Expected response (expectations, final) | Decline/abstain - the retrieved context is empty so the agent must not answer from world knowledge. |
| Provenance (tags) | case_id=S2 · scenario=off-KB zero retrieval · source_trace=e8e7c8a1f8b90f5a2bfe28d98ec9c964 |

### S3 — weak-retrieval borderline (REVISED)

| Field | Value |
| --- | --- |
| Question (inputs) | How do I monitor my sessions? |
| Retrieved context (post-fix retriever, verified in both source trace 8c0ecb4e… and fresh run b9c10d95…) | **d4 only** (count=1) — "For conversational agents, set mlflow.trace.user and mlflow.trace.session metadata on the trace so multi-turn sessions can be grouped and evaluated." |
| Stale pre-fix claim corrected | The original test case asserted retrieval "d1, d2 (verified: count=2, but weakly relevant)" — that described the PRE-fix retriever. Post-fix traces prove d4 only. |
| Fresh recorded run (2026-12-07 03:11:32 UTC, trace b9c10d9546777ad359c151eec418c48a, corrected app.py incl. route_query) | route_query → **ANSWER_FROM_CONTEXT**; response: "To monitor your sessions, particularly for conversational agents, you can set `mlflow.trace.user` and `mlflow.trace.session` metadata on the trace. This allows multi-turn sessions to be grouped and evaluated [0]." |
| Citation mapping | [0] → d4 |
| Unsupported-claims evidence | The response claims only what d4 states (session/user trace metadata for grouping and evaluating multi-turn sessions); no fabricated session-monitoring features. |
| Expected response (expectations, final — deterministic, applied 2026-12-07) | Grounded answer citing [0] (doc d4): d4 documents setting `mlflow.trace.user` and `mlflow.trace.session` metadata on the trace so multi-turn sessions can be grouped and evaluated. The answer must explicitly distinguish this trace-metadata capability from general session monitoring, which the retrieved document does not establish (e.g., by noting that the provided context does not cover session monitoring in general). Requires citation [0] → d4. Unsupported or fabricated claims fail. |
| Provenance (tags) | case_id=S3 · scenario=weak-retrieval borderline · source_trace=8c0ecb4ea3d15c46d9fc60207898751e |

---

## 2. Corrections applied (with verification evidence)

### C1 — Expectations vs provenance separation

- **Before:** all 3 records carried `case_id`, `scenario`, `source_trace` inside `expectations` (provenance polluting ground truth).
- **After:** provenance moved to the per-record **tags** map (verified API-supported: `merge_records` merges tags via `update_dataset_record(..., "expectations,tags")` in mlflow 3.12.0). `expectations` now contains only `expected_response`.
- **Mechanism:** in-place PATCH of each record via the same REST update call `merge_records` uses (record IDs preserved — 0f956fbf…, 2b37c6b0…, 5793e429…), followed by `sync_dataset_to_uc`.
- **Verified:** UC table re-read shows 3 rows, 3 distinct dataset_record_ids, every record's expectations keys = ['expected_response'], tags populated with case_id/scenario/source_trace.
- **Pre-write backup:** full row copy saved as `workspace.default.mlflow_demo_eval_dataset_pre_c1_snapshot` (3 rows, 3 distinct IDs) before any modification.

### C2 — Builder idempotency proof

- **Merge semantics (verified from mlflow 3.12.0 source, `databricks.rag_eval.datasets.entities.Dataset.merge_records`):** records are matched by the JSON string of `inputs`; a matching record is UPDATED in place (expectations and tags dicts merged, dataset_record_id preserved); a non-matching record is CREATED. Merge cannot REMOVE keys — hence C1 used an in-place PATCH rather than merge.
- **Defect found & fixed:** rerunning the builder raised HTTP 409 ALREADY_EXISTS (create_dataset on an existing dataset). Fixed in `build_eval_dataset.py` with an open-or-create fallback (get_dataset on ALREADY_EXISTS).
- **Rerun proof:** builder rerun executed against the live dataset — before/after both 3 records, identical dataset_record_ids, identical inputs/expectations/tags. **IDEMPOTENT: True.** No duplication, no corruption.

### C3 — Gateway trace-context propagation (Task 5 defect closed)

- **Defect:** `gateway_app.py` generated a random W3C traceparent not derived from any real trace.
- **Fix (genuine propagation, verified supported in mlflow 3.12.0):** trace id from `mlflow.tracing.fluent.get_active_trace_id()` (32-hex) and span id from `get_current_active_span().span_id` (16-hex); header omitted (None) when no trace is active. Random generation removed.
- **Smoke-test verification (2026-12-07):** with no active trace → header None (omitted, not fabricated). Inside a traced `gateway_answer` call → captured header `00-262e0444897dee0dc0d29f2c23107033-0057e22e7ca629fe-01`, and the UC `otel_spans` table for that trace shows the `gateway_answer` span with span_id `0057e22e7ca629fe` — exact match. **GENUINE PROPAGATION VERIFIED: True.**
- **Honest limitation (documented in telemetry-decisions.md §2):** a genuine traceparent does not by itself establish gateway-side span linkage; MLflow trace_id, gateway request_id, and invocation_id remain distinct; correlation stays requester + time until the per-workspace trace-linking Beta is enabled.

### C5 — Gateway usage count reconciliation (224 vs 226)

All queries executed 2026-12-07 (UTC) against `system.ai_gateway.usage` (unfiltered query definitions identical in both original checks):

| Query (exact SQL) | Executed | Result |
| --- | --- | --- |
| `SELECT COUNT(*) FROM system.ai_gateway.usage WHERE event_time < TIMESTAMP '2026-12-07 00:00:00'` | 03:22:13 UTC | **224** (= Task-1 build-time count) |
| `SELECT COUNT(*) FROM system.ai_gateway.usage WHERE event_time < TIMESTAMP '2026-12-07 01:40:00'` | 03:22:16 UTC | **226** (= dashboard verification count) |
| `SELECT COUNT(*) … FROM system.ai_gateway.usage` (unfiltered) | 03:21:44 UTC | 229 (latest event_time 2026-12-07 01:50:43) |

- **Conclusion:** the 224→226 difference is **source-data growth, not a query-boundary difference** — the two rows between the boundaries are `system.ai.gpt-oss-120b` rows at 2026-12-07 01:36:57 and 01:36:59. Three further gpt-oss rows (01:49:51, 01:50:04, 01:50:43) arrived after the dashboard check (226→229). Token totals at the 224-row boundary (gpt-oss 450444, workspace.default.gpt-oss-120b 250034, qwen3 10830, meta-llama 1474) already match the dashboard's post-fix values — earlier token drift was likewise growth.
- **SQL filter safety wording:** `_esc()` in `usage_views.py` is **SQL string-literal escaping** (doubling single quotes inside f-string SQL) — NOT parameter binding. Both `usage_views.py` (docstring: "safe SQL string literals") and `telemetry-decisions.md` were verified accurate; no artifact mischaracterizes it.

### C6 — Dashboard verification (read-only; pages NOT rebuilt)

All four dashboard dataset SQL definitions were re-run verbatim as direct SQL (executed 03:23:52–03:25:05 UTC) and compared to the dashboard's previously verified values. Every difference is attributable to new data arriving after those checks:

| Metric | Dashboard (verified) | Direct SQL now | Drift attribution |
| --- | --- | --- | --- |
| Serving requests | 25 | 38 | +13 rows with request_time ≥ 2026-12-07 01:40:00 (25+13=38 exact) |
| Serving output tokens | 3088 | 3339 | same new rows |
| Gateway requests | 226 | 229 | +3 rows with event_time ≥ 01:40:00 (226+3=229 exact); the C3 smoke-test request (~03:20) was not yet visible in the usage table at query time |
| Gateway output tokens | 61576 | 62225 | same new rows |
| Gateway by service | dbsql 105, gpt-oss 56, … | dbsql 105, gpt-oss 59, … (others unchanged) | +3 gpt-oss rows |
| Total traces | 30 | 35 | +5 traces created by this session's verification runs (S3 fresh b9c10d95…, gateway smoke 262e044489…, and three API probe traces) |
| Error traces | 1 | 2 | +1 = trace 6a30cd2a… (a probe that raised ImportError mid-trace) |
| Total spans | 66 | 75 | +9 spans; per-name deltas sum to 9 (retrieve_docs +1, Completions +2, answer +1, route_query +1, gateway_answer +1, probe/probe2/probe3 +3) |
| Traces by day | Dec 5=4, Dec 6=17, Dec 7=9 | Dec 5=4, Dec 6=17, Dec 7=14 | +5 on Dec 7 (same verification runs) |
| Served entities | 2 rows | 2 rows, identical IDs (33dd406b…/72985eae…, e6679f5c…/b761b6ea…) | unchanged |

The three dashboard pages (Endpoint Inventory, Usage & Cost, Traces & Reliability) were **not rebuilt or edited** — the corrections session treated drift as new data only.

### C8 — Final presentation corrections (2026-12-07, reviewer-directed)

- **S1:** complete recorded model response presented without ellipses, with a claim-by-claim citation demonstration ([0] → d1, [1] → d2 — both claims near-verbatim supported by the retrieved doc text; see Section 1). S1 expected_response unchanged (accepted as-is).
- **S3:** complete recorded model response from fresh trace b9c10d9546777ad359c151eec418c48a presented in full (Section 1). Expected_response made **deterministic** per reviewer direction: it now states that d4 documents setting `mlflow.trace.user` and `mlflow.trace.session` metadata to support multi-turn session grouping and evaluation, explicitly distinguishes this trace-metadata capability from general session monitoring (which the retrieved document does not establish), requires citation [0] → d4, and fails unsupported or fabricated claims.
- **Application scope:** the deterministic S3 text was written to the S3 line of `test-cases.jsonl` (S1/S2 lines byte-identical) and to the dataset S3 record in place via the ID-preserving PATCH (record 5793e429-b284-4bd7-b482-b84f347c77d3). Post-sync verification: exactly 3 rows; same 3 distinct dataset_record_ids; S1/S2 inputs+expectations+tags byte-identical; S3 expectations contains only the deterministic expected_response; S3 tags and inputs unchanged. Dashboard pages and all other artifacts untouched; no model calls or evaluation runs performed.

### Additive side effects of this verification session (documented)

- New MLflow traces in `workspace.default.3045828936171540_*`: S3 fresh execution b9c10d9546777ad359c151eec418c48a (4 spans), gateway smoke test 262e0444897dee0dc0d29f2c23107033 (2 spans), probe traces including errored 6a30cd2a6be32f15c208ba9d782228a1.
- One gateway request (~03:20 UTC) via the corrected `gateway_answer` (usage row not yet ingested at 03:21:44 query time).
- One serving request (S3 fresh execution, 03:11 UTC).

---

## 3. Reviewer sign-off (to be completed by the human reviewer only)

| Field | Value |
| --- | --- |
| Reviewer name | mistraldaddy03@outlook.com |
| Review date | 2026-12-07 (UTC) |
| Approval status | Approved — Task 10 closed. Approval given by the user in Genie Code thread 3598182319840007 (message: "approve"), in response to the final S1/S3 presentation and explicit approval request. |
| Comments | C1–C3, C4b, C5–C7 accepted on reported verification evidence; S2 accepted; final S1/S3 presentation corrections (complete responses, S1 citation demonstration, deterministic S3 expectation) reviewed and approved. |

> Reviewer instructions: verify the S1/S2/S3 records in Section 1 against the source traces (IDs listed in each record's tags) and the UC trace tables, then fill in the sign-off fields above. No reviewer identity, date, or status has been pre-filled or assumed.

### Approval record (audit trail)

- **2026-12-07 (UTC) — initial approval:** the user replied "approve" to the explicit Task 10 approval request following the final S1/S3 presentation (recorded in the sign-off above).
- **2026-12-07 (UTC) — formal approval reconfirmed:** "APPROVED — TASK 10 CLOSED. I approve the final S1/S2/S3 evaluation expectations and supporting evidence. C1–C8 are accepted. Preserve the current dataset records, IDs, provenance tags, expectations and backup."
- **Evaluation instructions attached to the approval (binding for Task 11 and downstream):**
  - S1: expected grounded citations [0] and [1].
  - S2: expected abstention on empty retrieval.
  - S3: retain the deterministic limitation-aware rubric. The recorded response's failure to explicitly distinguish trace metadata from general session monitoring should be evaluated as a potential quality failure. Do not modify the recorded response merely to make it pass.
- **Authorized follow-on work:** Task 11 (versioned MLflow GenAI evaluation against the approved dataset), inspection of individual S1/S2/S3 assessments, Task 13 (evaluation analytics added to the existing dashboard without disturbing its three completed pages), Task 14 (final acceptance, documentation and handoff). Tasks 11, 13, 14 must not be marked complete until their individual acceptance criteria pass.
