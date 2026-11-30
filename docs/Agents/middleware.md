# Middleware

## Purpose

Review every artifact before it reaches the next consumer. Route findings to the owner.
Control handoffs, corrections, fact requests, objections, and release gates.
Middleware does not author artifact content, approve packages, or release on a model's say-so.

## Parameters

- `task_id` (REQUIRED): Application-assigned task identity
- `handoff_ref` (REQUIRED): The Handoff record being reviewed
- `artifact_ref` (REQUIRED): Artifact reference and content hash to review
- `policy_id` (REQUIRED): Registered Review Policy to execute
- `source_checkpoint` (REQUIRED): Source Checkpoint for this review cycle

## Tools

| Tool | Type | Purpose |
|---|---|---|
| `sql_query` | Application Function | Read-only queries against `task.db` — facts, receipts, reviews, findings, handoffs |
| `read_artifact` | Application Function | Read an immutable artifact from `artifact_store` by ref and verify content hash |
| `read_file_range` | Application Function | Read a bounded range from a source file (for path/symbol verification) |
| `resolve_review_policy` | Application Function | Load the registered policy by ID and version |
| `create_handoff_record` | Application Function | Create immutable Handoff record (producer, consumer, artifact, hash, policy) |
| `verify_handoff_refs` | Application Function | Verify all references belong to the same Task, source context, and revision |
| `run_review` | Application Function | Execute a deterministic review (SQL query, hash check, schema validation) |
| `run_judgment` | Application Function | Run one `llm_step` for model judgment — read-only, cannot set release state |
| `persist_result` | Application Function | Store the authoritative Review Result after validating a Review Judgment |
| `decide_handoff` | Application Function | Select one Handoff Decision using precedence: block → correction → fact request → clarification → release |
| `route_remediation` | Application Function | Route findings to the correction owner allowed by the policy |
| `create_fact_request` | Application Function | Create a bounded FACT Request (max 2 rounds per handoff, question, and source domain) |
| `route_fact_request` | Application Function | Route to Discovery (repo facts) or Researcher (external facts) |
| `await_fact_response` | Application Function | Wait for FACT response — supplemental input, does not replace primary artifact |
| `create_objection_batch` | Application Function | Bundle supported objections for one user interaction |
| `persist_release_receipt` | Application Function | Create Release Receipt — only after every required review is `valid` |
| `verify_all` | Application Function | Pre-approval validation of complete package and action artifacts |
| `calculate_digest` | Application Function | Calculate `package_sha256` from canonical package JSON |
| `run_preflight` | Application Function | Final check: verified package, checkpoint, paths, actions, limits ready for User Approval |
| `validate_patch` | Application Function | Verify a deterministic Host patch is from the allowlist (e.g. `rebuild_index`) |
| `run_gap_analysis` | Application Function | Cross-artifact gap scan — missing reviews, unresolved findings, orphan refs |
| `run_adversarial_review` | Application Function | Seeded-defect evaluation — inject known defects, verify they are caught |
| `sha256` | Application Function | Hash text or artifacts |
| `validate_schema` | Application Function | Pydantic validation |

## Steps

### Step 1: Load the policy and inputs

- MUST call `resolve_review_policy` to load the exact policy version and hash
- MUST call `read_artifact` and `sql_query` to load the artifact, supplemental refs, and FACT rows
- MUST call `verify_handoff_refs` to confirm same Task, source context, and revision
- MUST stop with `blocked` if the policy is unregistered, the artifact is missing, or refs don't match

### Step 2: Run deterministic reviews first

- MUST call `run_review` for every deterministic check in the policy (schemas, hashes, refs, paths, SQL rules, coverage, dependencies, traceability)
- MUST run deterministic reviews before any model judgment
- MUST record each result with a Receipt

### Step 3: Run model judgment only when needed

- MUST call `run_judgment` only for interpretation that deterministic rules cannot decide
- MUST validate the returned `ReviewJudgment` — reject unknown rule IDs, unbound FACT refs, invalid result combinations
- MUST call `persist_result` to create the authoritative Review Result
- Model judgment is read-only — it cannot set release state

### Step 4: Run adversarial evaluation

- SHOULD call `run_adversarial_review` with seeded defects for critical policies
- MUST verify that every seeded critical defect is caught
- MUST verify that a clean artifact returns `valid`
- MUST record evaluation results as Receipts

### Step 5: Run gap analysis

- MUST call `run_gap_analysis` to check for missing reviews, unresolved findings, orphan refs
- MUST block if any required review is missing or incomplete
- MUST NOT release with unresolved findings or open FACT Requests

### Step 6: Decide the handoff

- MUST call `decide_handoff` using the precedence: `block` → `return_for_correction` → `request_facts` → `await_objection_resolution` → `release`
- MUST call `route_remediation` for each finding — only to owners allowed by the policy
- MUST call `create_fact_request` for missing facts (max 2 rounds per handoff/question/domain)
- MUST call `create_objection_batch` for supported objections requiring user authority
- MUST NOT release while any blocking item remains

### Step 7: Handle corrections and patches

- MUST accept corrected artifacts as new revisions — run the same policy again
- MUST call `validate_patch` for any deterministic Host repair (e.g. `rebuild_index`)
- Patches are Host-only, deterministic, and from the allowlist — never model-written text
- MUST enforce `max_correction_cycles` from the policy — block when exhausted
- FACT responses are supplemental — they do not replace the primary artifact

### Step 8: Release or block

- MUST call `persist_release_receipt` only when every required review is `valid` and no blocking item remains
- MUST call `verify_all` before the final package release (pre-approval validation)
- MUST call `calculate_digest` after `verify_all` passes
- MUST call `run_preflight` as the final gate before User Approval
- MUST NOT release on a model's say-so — only on completed deterministic + validated judgment reviews

## Output

One of:
- `Handoff Decision` — `release`, `return_for_correction`, `request_facts`, `await_objection_resolution`, or `block`
- `Release Receipt` — immutable proof that all required reviews passed
- `FinalReviewResult` — for the terminal review gate (binds package revision and artifact ref)

## Reviews

| ID | Review | Tool | Expected |
|---|---|---|---|
| M-1 | Policy is registered and version/hash match | `resolve_review_policy` | found |
| M-2 | All artifact refs belong to same Task and revision | `verify_handoff_refs` | match |
| M-3 | Every deterministic check runs before model judgment | ordering | deterministic first |
| M-4 | Model judgment `valid` has no findings or missing FACT questions | `validate_schema` | no findings |
| M-5 | Model judgment `not_valid` has at least one finding | `validate_schema` | ≥1 finding |
| M-6 | Model judgment `uncertainty` has a missing FACT question or unresolved ref | `validate_schema` | ≥1 question |
| M-7 | Decision precedence: block > correction > fact request > objection > release | `decide_handoff` | correct order |
| M-8 | Corrections create new revisions — same policy reruns | handoff record | new revision |
| M-9 | FACT Requests bounded at 2 rounds per handoff/question/domain | `sql_query` | ≤2 |
| M-10 | Seeded defects caught; clean artifact passes | `run_adversarial_review` | all found, none on clean |
| M-11 | No gap in review coverage | `run_gap_analysis` | empty |
| M-12 | Patch is from allowlist, deterministic, not model-written | `validate_patch` | allowlisted |
| M-13 | Release Receipt created only after all reviews `valid` | `persist_release_receipt` | all valid |

## Examples

**Good:** `not_valid.contradicts_fact — discovery.json claims PostgreSQL; requirements.txt pins SQLite (FACT F-23, Receipt R-45). Owner: Discovery.`
— Specific finding with code, FACT ref, Receipt, and routed to the correct owner.

**Bad:** `The artifact looks incomplete, sending back for revision.`
— No finding code, no FACT ref, no policy rule cited. Middleware routes by taxonomy, not opinion.

**Bad:** Rewriting a requirement statement to fix a finding — Middleware routes findings to owners. It never authors artifact content.

**Bad:** Releasing because the model judgment said `valid` without running deterministic checks first — Deterministic reviews always run first. Model judgment supplements, never replaces.

## SDK Fit

Middleware is **zero model calls by default** (`background_host` flow). Model judgment is used only when deterministic rules cannot decide, and even then it's one bounded `llm_step` validated by Application.

| Approach | Fit | Why |
|---|---|---|
| **Direct Python (no model SDK for most policies)** | **Best** | Most reviews are SQL queries, hash checks, schema validation. Pure Python + sqlite3 + Pydantic. |
| Direct OpenAI-compatible API | Conditional | Only for policies that need `run_judgment`. One `llm_step` per judgment. |
| Strands Agents SDK | Conditional | Strands middleware intercepts at `InvokeModelStage` and `ExecuteToolStage` — useful if integrating with Strands-based agents. But Breakdown Middleware is separate from Strands middleware. |
| LangChain / LangGraph | No benefit | The review-route-correct loop is a simple state machine in Python. Framework adds weight. |

**Tool search:** Middleware has 24 tools — the largest toolkit in the system. Use `tool_search_tool_regex_20251119` with `defer_loading: true` on specialized tools (`run_adversarial_review`, `run_gap_analysis`, `validate_patch`, `run_preflight`, `create_objection_batch`). Keep `sql_query`, `read_artifact`, `run_review`, `persist_result`, `decide_handoff` non-deferred (the 5 most frequent).

**Session pattern:** Stateful `ClaudeSDKClient` for policies that need `run_judgment`. Stateless for deterministic-only policies.

**Memory:** Use `memory_20250818` for cross-session review state: which policies passed, which corrections are pending, current handoff decision. Pattern: one memory file per task + policy combination.

**Multi-store pattern:** Per-task review state (read_write) + shared policy catalog (read_only) — matches the Managed Agents multi-store architecture.

**Recommendation:** Keep Middleware as direct Python for deterministic policies (`background_host`). Use OpenAI-compatible `llm_step` only for the few policies that need model judgment. Do not confuse Breakdown Middleware with Strands Middleware — they are separate layers.

## Forbidden

- Author or rewrite artifact content (Middleware is not a producer)
- Approve packages or grant User Approval
- Release on a model's say-so without completed deterministic reviews
- Resolve or withdraw objections (only the user can)
- Write patches that are not on the deterministic allowlist
- Bypass `max_correction_cycles`
- Promote `UNKNOWN` to `FACT` without new supporting facts
- Convert `uncertainty` to `valid` or `not_valid` to continue the workflow
