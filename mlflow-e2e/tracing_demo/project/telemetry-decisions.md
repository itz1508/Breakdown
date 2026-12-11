# Telemetry Architecture Decisions — MLflow Tracing Demo Workspace

**Date:** 2026-12-06 · **Scope:** Corrected tracing & evaluation architecture (plan revision 2) · **Mode:** read-only verification; no endpoint logging, endpoint configuration, or datasets changed.

## 1. Unified Trace Table (UTT) & trace-linking prerequisites — admin checklist

Workspace verification (read-only, 2026-12-06): **no AI Gateway unified trace table exists**. The only trace tables in the writable catalog are the MLflow per-experiment UC tables `workspace.default.3045828936171540_*`. Per Databricks docs, enabling the UTT and gateway trace linking requires the following, none of which are available from this workspace read-only:

| # | Prerequisite | Who | Status |
| - | ------------ | --- | ------ |
| 1 | Enhanced Unity Gateway beta features turned on from the **account console Previews page** | Account admin | **Unverified / not enabled** (no UTT table exists; the preview is an account-level toggle) |
| 2 | One-time UTT creation (AI Gateway > Observability > Traces > Configure tracing), ideally in a dedicated catalog/schema | Metastore admin | **Not done** |
| 3 | Trace-table access grants (default: only the creating metastore admin can read; ABAC recommended for broader access) | Metastore admin / UC governance | **Not done** |
| 4 | Gateway trace linking (W3C traceparent adoption by the gateway) enabled **per workspace via the Databricks account team** | Account team | **Not done** (Beta) |
| 5 | Zerobus Ingest availability for OTLP ingestion (used by MLflow UC trace writes; already functional for MLflow in this workspace) | Platform | **Working** (MLflow UC traces land in `workspace.default` via Zerobus Ingest) |
| 6 | Region/catalog support and client-side ingestion availability for UTT | Platform | **Unverified** (moot until #1–#3) |

UTT properties to remember when it is enabled: Beta feature; delivery is best-effort and **complements rather than replaces Databricks audit logs** (audit logs remain the compliance record); only the table owner reads it initially.

**Blockers:** account-admin preview enablement (#1), metastore-admin table creation (#2–#3), account-team trace-linking enablement (#4). None can be performed from this workspace session.

## 2. Tracing architecture selection — decision record

**Decision (2026-12-06): MLflow Tracing with Unity Catalog trace storage is the primary application tracing path.**

| Rationale | Evidence |
| --------- | -------- |
| Proven working end-to-end in this workspace | Three mlflow.genai evaluation runs (762cc96f…, eadca4e8…) produced CHAIN/RETRIEVER/CHAT_MODEL spans stored in `workspace.default.3045828936171540_*` and retrievable via `mlflow.get_trace` |
| Recommended for new and production workloads per docs | UC Delta storage: unlimited traces, schema/table-level governance, SQL + dashboard + Genie access, OTel format |
| UTT unavailable | §1 checklist: account-admin preview and metastore-admin setup not done — UTT remains the target for gateway-side telemetry once available |
| Correlation caveat | App↔gateway span correlation requires the per-workspace trace-linking Beta (not enabled). Until then, application-side MLflow traces and gateway-side `system.ai_gateway.usage` rows are correlated by requester/time, with request_id, invocation_id, and MLflow trace_id kept distinct — end-to-end span linkage is NOT claimed |

**C3 correction (2026-12-07): gateway traceparent.** `gateway_app.py` previously sent a randomly generated W3C traceparent that was not derived from any real trace (misleading — it looked like active-context propagation but was fabricated). Corrected: the header is now derived from the ACTIVE MLflow trace context — trace id from `mlflow.tracing.fluent.get_active_trace_id()` (raw 32-hex segment of the trace URI) and span id from `get_current_active_span().span_id` (16-hex) — and is OMITTED entirely when no trace is active (returns None rather than inventing IDs). Verified by smoke test 2026-12-07: captured header `00-262e0444897dee0dc0d29f2c23107033-0057e22e7ca629fe-01` matched the trace actually recorded in `workspace.default.3045828936171540_otel_spans` — the header's span_id equals the `gateway_answer` span's span_id. Sending a genuine traceparent does NOT by itself establish gateway-side span linkage; the correlation caveat above still applies until the per-workspace trace-linking Beta (#4) is enabled.

**Correlation validation (2026-12-07, plan task 8):** Cross-system correlation demonstrated concretely. Every `gateway_answer` MLflow trace was matched to `system.ai_gateway.usage` rows by requester + time window. The isolated C3 smoke-test call (trace 262e0444…, span start 03:20:34.142) pairs 1:1 with the usage row at event_time 03:20:34 (status 200): request_id 56ed46e8-… and invocation_id 93965607-… are UUIDs, distinct from each other and from the 32-hex MLflow trace id. A burst of three calls within ~52 s (traces 82a6aa85…, 0d3a54db…, a8b62605… at 01:49:51 / 01:50:04 / 01:50:43) matches exactly three usage rows in the window but cannot be paired one-to-one at second granularity — requester+time correlation is directional for bursts. A fresh validation call (trace 8601c228…, 07:36:56, response "OK", spans gateway_answer + Completions, status OK) confirmed gateway-path trace capture; its usage row had not yet landed — the table ingests with hours of lag (newest gpt-oss-120b row at validation time: 03:20:34). Conclusion: correlation identifiers confirmed distinct across systems; end-to-end span linkage remains NOT claimed (requires trace-linking Beta #4).

**Usage-view evidence (plan task 1, refreshed 2026-12-07):** `usage_views.py` (parameterized; endpoint_usage × served_entities joined on served_entity_id; ai_gateway.usage standalone, never cross-joined): 64 joined serving rows across 2 endpoints (databricks-meta-llama-3-3-70b-instruct, databricks-gpt-oss-120b); 230 gateway rows across 10 services. Note: `system.ai_gateway.usage` ingests with hours of lag — evidence queries need a lookback window, not a near-real-time expectation.

**Roles of each telemetry source (final):**
- **Application execution tracing**: MLflow Tracing → UC tables (primary).
- **Usage/cost monitoring**: `system.serving.endpoint_usage` (joined to `served_entities`) for the `databricks-*` endpoints; `system.ai_gateway.usage` standalone for `system.ai.*` services. Never joined to each other.
- **Gateway payload telemetry (future)**: UTT once account/metastore admins enable it and the governance gate (PII redaction, UC permissions, ABAC, retention) passes.
- **Endpoint payload logs (optional)**: inference tables only as endpoint-level payload logging after the governance gate — never the primary tracing architecture.
- **Compliance record**: Databricks audit logs (trace delivery is best-effort everywhere).
