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

## Tool Specifications

### `sql_query`

- **Type:** Application Function
- **Parameters:**
  - `query` (`str`): SQL SELECT statement. Parameterized placeholders only — no string interpolation. REQUIRED
  - `params` (`list[Any]`): Bind values for parameterized placeholders, positional order. OPTIONAL — defaults to `[]`
  - `max_rows` (`int`): Maximum rows to return. OPTIONAL — defaults to `1000`
- **Returns:** `QueryResult` — `{"columns": list[str], "rows": list[list[Any]], "row_count": int, "truncated": bool}`
- **Constraints:**
  - Read-only connection (`PRAGMA query_only = ON`) — INSERT/UPDATE/DELETE/DROP raise immediately
  - Queries execute against `task.db` only — no ATTACH, no cross-database access
  - Statement timeout: 5 seconds
  - Maximum result size: 1000 rows (configurable via `max_rows`, hard cap 10000)
  - Only SELECT and WITH (CTE) statements allowed — DDL and DML rejected at parse time
- **Errors:**
  - `ReadOnlyViolation`: Query contains a write statement
  - `QueryTimeout`: Execution exceeds 5 seconds
  - `ParameterBindError`: Param count does not match placeholder count
  - `ResultTruncated`: Row count exceeds `max_rows` — `truncated: true` in result, no error raised
- **Used in:** Step 1, Step 2, Step 5, Reviews M-2, M-9

---

### `read_artifact`

- **Type:** Application Function
- **Parameters:**
  - `artifact_ref` (`str`): Unique artifact reference (format: `{task_id}/{artifact_kind}/{revision}`). REQUIRED
  - `expected_hash` (`str`): SHA-256 hex digest to verify content integrity. REQUIRED
- **Returns:** `ArtifactContent` — `{"ref": str, "kind": str, "content": str | dict, "hash": str, "byte_size": int, "created_at": str}`
- **Constraints:**
  - Immutable read — artifact_store content is append-only, never modified
  - Hash verification is mandatory — cannot skip `expected_hash`
  - Maximum artifact size: 10 MB
  - Returns the full artifact content in `content` field (string for text artifacts, dict for structured)
- **Errors:**
  - `ArtifactNotFound`: No artifact exists for the given `artifact_ref`
  - `HashMismatch`: Computed SHA-256 of stored content does not match `expected_hash`
  - `ArtifactTooLarge`: Artifact exceeds 10 MB read limit
- **Used in:** Step 1, Review M-2

---

### `read_file_range`

- **Type:** Application Function
- **Parameters:**
  - `path` (`str`): Relative path from `repo_root` to the source file. REQUIRED
  - `start_line` (`int`): First line to read (1-indexed). REQUIRED
  - `end_line` (`int`): Last line to read (inclusive). REQUIRED
- **Returns:** `FileRangeResult` — `{"path": str, "start_line": int, "end_line": int, "lines": list[str], "total_lines": int, "hash": str}`
- **Constraints:**
  - Read-only — cannot modify the file
  - Maximum range: 500 lines per call
  - Path must resolve inside `repo_root` — traversal sequences rejected
  - Returns the SHA-256 of the full file (not just the range) in `hash`
- **Errors:**
  - `PathEscapeError`: Resolved path is outside `repo_root`
  - `FileNotFound`: File does not exist at the resolved path
  - `RangeExceeded`: `end_line - start_line + 1 > 500`
  - `InvalidRange`: `start_line < 1`, `end_line < start_line`, or `end_line > total_lines`
- **Used in:** Step 1 (path/symbol verification)

---

### `resolve_review_policy`

- **Type:** Application Function
- **Parameters:**
  - `policy_id` (`str`): Registered policy name (e.g., `filesystem_review`, `code_file_review`). REQUIRED
  - `version` (`int | None`): Specific version number. OPTIONAL — defaults to latest registered version
- **Returns:** `ReviewPolicySpec` — `{"policy_id": str, "version": int, "hash": str, "rules": list[ReviewRule], "requires_judgment": bool, "max_correction_cycles": int, "allowed_correction_owners": list[str]}`
- **Constraints:**
  - Policy must be registered in the policy catalog — unregistered IDs rejected
  - Returns the policy hash for integrity verification in subsequent calls
  - `rules` contains the ordered list of deterministic checks and judgment criteria
  - `requires_judgment` indicates whether this policy needs `run_judgment`
- **Errors:**
  - `PolicyNotFound`: No policy registered with this `policy_id`
  - `VersionNotFound`: Requested `version` does not exist for this policy
- **Used in:** Step 1, Review M-1

---

### `create_handoff_record`

- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task identity. REQUIRED
  - `producer_agent` (`str`): Agent that produced the artifact (e.g., `discovery`, `researcher`). REQUIRED
  - `consumer_agent` (`str`): Agent that will consume the artifact (e.g., `planner`, `auditor`). REQUIRED
  - `artifact_ref` (`str`): Reference to the artifact being handed off. REQUIRED
  - `artifact_hash` (`str`): SHA-256 of the artifact content. REQUIRED
  - `policy_id` (`str`): Review Policy that governs this handoff. REQUIRED
  - `source_checkpoint` (`str`): Source Checkpoint binding this handoff to a repo state. REQUIRED
- **Returns:** `HandoffRecord` — `{"handoff_id": str, "task_id": str, "producer_agent": str, "consumer_agent": str, "artifact_ref": str, "artifact_hash": str, "policy_id": str, "source_checkpoint": str, "created_at": str}`
- **Constraints:**
  - Immutable — once created, a Handoff record cannot be modified or deleted
  - `producer_agent` and `consumer_agent` must be registered agent names
  - `artifact_hash` must match the actual hash of the artifact at `artifact_ref`
  - One Handoff record per (task_id, artifact_ref, policy_id) — duplicates rejected
- **Errors:**
  - `DuplicateHandoff`: A Handoff already exists for this (task_id, artifact_ref, policy_id) tuple
  - `InvalidAgent`: `producer_agent` or `consumer_agent` is not a registered agent name
  - `HashMismatch`: `artifact_hash` does not match the stored artifact's computed hash
  - `ArtifactNotFound`: No artifact exists at `artifact_ref`
- **Used in:** Step 1, Review M-8

---

### `verify_handoff_refs`

- **Type:** Application Function
- **Parameters:**
  - `handoff_id` (`str`): The Handoff record to verify. REQUIRED
  - `task_id` (`str`): Expected task identity. REQUIRED
  - `source_checkpoint` (`str`): Expected Source Checkpoint. REQUIRED
  - `package_revision` (`int | None`): Expected package revision, if applicable. OPTIONAL
- **Returns:** `RefVerification` — `{"verified": bool, "mismatches": list[{"field": str, "expected": str, "actual": str}]}`
- **Constraints:**
  - All referenced artifacts, facts, and receipts must belong to the same `task_id`
  - All must share the same `source_checkpoint`
  - If `package_revision` is provided, all must share that revision
  - Does not modify any records — pure verification
- **Errors:**
  - `HandoffNotFound`: No Handoff record with this `handoff_id`
  - `OrphanRef`: A referenced artifact, fact, or receipt does not exist in `task.db`
- **Used in:** Step 1, Review M-2

---

### `run_review`

- **Type:** Application Function
- **Parameters:**
  - `policy_id` (`str`): Review Policy governing this review. REQUIRED
  - `rule_id` (`str`): Specific rule within the policy to execute. REQUIRED
  - `artifact_ref` (`str`): Artifact to review. REQUIRED
  - `context` (`dict`): Additional context — FACT rows, supplemental refs, path list. OPTIONAL — defaults to `{}`
- **Returns:** `ReviewExecution` — `{"rule_id": str, "result": Literal["valid", "not_valid", "uncertainty"], "findings": list[Finding], "receipt_id": str, "execution": Literal["completed", "failed", "blocked"]}`
- **Constraints:**
  - Deterministic only — executes SQL queries, hash checks, schema validation, path verification
  - MUST NOT invoke any model or `llm_step` — that is `run_judgment`'s role
  - Each execution creates an immutable Receipt in `task.db`
  - `findings` uses the Finding Grammar codes (e.g., `not_valid.contradicts_fact`)
  - A `failed` execution means the check could not complete (missing data, DB error)
- **Errors:**
  - `PolicyNotFound`: `policy_id` is not registered
  - `RuleNotFound`: `rule_id` does not exist in this policy
  - `ArtifactNotFound`: `artifact_ref` does not resolve
  - `ExecutionError`: Deterministic check raised an unexpected exception — returns `execution: "failed"`
- **Used in:** Step 2, Review M-3

---

### `run_judgment`

- **Type:** Application Function
- **Parameters:**
  - `policy_id` (`str`): Review Policy requiring model judgment. REQUIRED
  - `rule_id` (`str`): Specific rule that needs interpretation. REQUIRED
  - `artifact_ref` (`str`): Artifact to judge. REQUIRED
  - `context` (`dict`): FACT rows, deterministic review results, supplemental refs. REQUIRED
  - `prompt_template` (`str | None`): Override prompt template for this judgment. OPTIONAL — defaults to policy template
- **Returns:** `ReviewJudgment` — `{"rule_id": str, "result": Literal["valid", "not_valid", "uncertainty"], "findings": list[Finding], "fact_refs": list[str], "reasoning": str, "model_id": str}`
- **Constraints:**
  - The ONLY Middleware tool that calls `llm_step` — one bounded call per invocation
  - Read-only — cannot set release state, cannot write to `task.db` directly
  - Must be called AFTER all deterministic `run_review` checks for this policy
  - `findings` must use Finding Grammar codes — freeform text rejected
  - `fact_refs` must resolve to existing FACT rows — unbound refs rejected
  - Application validates the returned `ReviewJudgment` before accepting it
- **Errors:**
  - `PrematureJudgment`: Deterministic reviews for this policy have not all completed
  - `InvalidFinding`: A finding code does not match the Finding Grammar
  - `UnboundFactRef`: A `fact_ref` does not resolve to a stored FACT row
  - `JudgmentValidationError`: Returned judgment violates schema (e.g., `valid` with findings, `not_valid` without findings)
  - `ModelError`: `llm_step` call failed (timeout, rate limit, model error)
- **Used in:** Step 3, Reviews M-4, M-5, M-6

---

### `persist_result`

- **Type:** Application Function
- **Parameters:**
  - `handoff_id` (`str`): Handoff this result belongs to. REQUIRED
  - `rule_id` (`str`): Rule this result resolves. REQUIRED
  - `result` (`Literal["valid", "not_valid", "uncertainty"]`): Authoritative review result. REQUIRED
  - `findings` (`list[Finding]`): Findings for `not_valid` or `uncertainty`. REQUIRED (may be empty for `valid`)
  - `judgment_ref` (`str | None`): Reference to the `ReviewJudgment` if this came from `run_judgment`. OPTIONAL
  - `receipt_id` (`str | None`): Reference to the `ReviewExecution` receipt if from `run_review`. OPTIONAL
- **Returns:** `ReviewResult` — `{"result_id": str, "handoff_id": str, "rule_id": str, "result": str, "findings": list[Finding], "created_at": str}`
- **Constraints:**
  - Writes to `task.db` — creates an immutable Review Result record
  - Exactly one of `judgment_ref` or `receipt_id` must be provided — a result must trace to either a judgment or a deterministic execution
  - `valid` result must have zero findings
  - `not_valid` result must have at least one finding
  - `uncertainty` result must have at least one finding with `uncertainty.*` code or a missing FACT question
  - Cannot overwrite an existing result for the same (handoff_id, rule_id) — create a new revision instead
- **Errors:**
  - `DuplicateResult`: A result already exists for this (handoff_id, rule_id) at this revision
  - `InvalidResultFindings`: Finding count does not match result (e.g., `valid` with findings)
  - `MissingSource`: Neither `judgment_ref` nor `receipt_id` provided
  - `SourceNotFound`: Referenced judgment or receipt does not exist
- **Used in:** Step 3, Reviews M-4, M-5, M-6, M-13

---

### `decide_handoff`

- **Type:** Application Function
- **Parameters:**
  - `handoff_id` (`str`): Handoff to decide. REQUIRED
  - `review_results` (`list[ReviewResult]`): All Review Results for this handoff. REQUIRED
  - `open_fact_requests` (`list[str]`): IDs of unresolved FACT Requests. OPTIONAL — defaults to `[]`
  - `open_objections` (`list[str]`): IDs of unresolved objections. OPTIONAL — defaults to `[]`
- **Returns:** `HandoffDecision` — `{"handoff_id": str, "decision": Literal["release", "return_for_correction", "request_facts", "await_objection_resolution", "block"], "reason": str, "blocking_items": list[str]}`
- **Constraints:**
  - Strict precedence: `block` → `return_for_correction` → `request_facts` → `await_objection_resolution` → `release`
  - Any `integrity_error.*` finding forces `block`
  - Any `not_valid.*` finding forces `return_for_correction` (unless blocked)
  - Any open FACT Request forces `request_facts` (unless blocked or correction pending)
  - Any open objection forces `await_objection_resolution` (unless higher-priority item exists)
  - `release` only when all results are `valid`, no open requests, no open objections
  - `blocking_items` lists the IDs of all items preventing release
- **Errors:**
  - `HandoffNotFound`: No Handoff record with this `handoff_id`
  - `IncompleteReviews`: Required reviews are missing from `review_results`
  - `InvalidDecision`: Computed decision violates precedence rules (internal consistency check)
- **Used in:** Step 6, Review M-7

---

### `route_remediation`

- **Type:** Application Function
- **Parameters:**
  - `handoff_id` (`str`): Handoff the finding belongs to. REQUIRED
  - `finding` (`Finding`): The finding to route. REQUIRED
  - `policy_id` (`str`): Policy that produced this finding. REQUIRED
- **Returns:** `RemediationRoute` — `{"finding_code": str, "owner_agent": str, "correction_type": Literal["revise_artifact", "add_fact", "clarify"], "max_correction_cycles": int, "cycles_used": int}`
- **Constraints:**
  - Owner must be in the policy's `allowed_correction_owners` list
  - Route is determined by finding code prefix: `not_valid.*` → artifact owner, `uncertainty.missing_fact` → Discovery/Researcher
  - Cannot route to self (Middleware is never a correction owner)
  - Cannot route to Builder (Builder does not correct)
- **Errors:**
  - `NoAllowedOwner`: Finding code has no matching owner in the policy's correction owner list
  - `SelfRouteViolation`: Attempted to route a finding to Middleware
  - `BuilderRouteViolation`: Attempted to route a correction to Builder
- **Used in:** Step 6

---

### `create_fact_request`

- **Type:** Application Function
- **Parameters:**
  - `handoff_id` (`str`): Handoff this request belongs to. REQUIRED
  - `question` (`str`): The specific factual question to answer. REQUIRED
  - `domain` (`Literal["repo", "external"]`): Source domain — `repo` for Discovery, `external` for Researcher. REQUIRED
  - `context_refs` (`list[str]`): References to artifacts or facts that motivate this question. OPTIONAL — defaults to `[]`
- **Returns:** `FactRequest` — `{"request_id": str, "handoff_id": str, "question": str, "domain": str, "round": int, "created_at": str}`
- **Constraints:**
  - Maximum 2 rounds per unique (handoff_id, question, domain) triple
  - `round` is auto-incremented — Application tracks the count
  - Question must be specific and answerable — not a restatement of the finding
  - FACT responses are supplemental input — they do not replace the primary artifact
- **Errors:**
  - `RoundLimitExceeded`: Already 2 rounds for this (handoff_id, question, domain)
  - `DuplicateQuestion`: Identical question already open for this handoff and domain
  - `HandoffNotFound`: No Handoff record with this `handoff_id`
- **Used in:** Step 6, Review M-9

---

### `route_fact_request`

- **Type:** Application Function
- **Parameters:**
  - `request_id` (`str`): The FACT Request to route. REQUIRED
- **Returns:** `FactRoute` — `{"request_id": str, "target_agent": Literal["discovery", "researcher"], "domain": str, "status": Literal["routed", "pending"]}`
- **Constraints:**
  - `domain: "repo"` routes to Discovery; `domain: "external"` routes to Researcher
  - Routing is deterministic — no model involvement
  - Request must exist and not already be resolved
- **Errors:**
  - `RequestNotFound`: No FACT Request with this `request_id`
  - `AlreadyResolved`: This FACT Request already has a response
- **Used in:** Step 6

---

### `await_fact_response`

- **Type:** Application Function
- **Parameters:**
  - `request_id` (`str`): The FACT Request to await. REQUIRED
  - `timeout_seconds` (`int`): Maximum wait time. OPTIONAL — defaults to `300`
- **Returns:** `FactResponse` — `{"request_id": str, "response": str | None, "facts": list[str], "status": Literal["responded", "timeout", "not_found"], "responded_by": str | None}`
- **Constraints:**
  - Blocking call — waits until response arrives or timeout
  - Response is supplemental — does not replace the primary artifact
  - New facts from the response are stored as FACT rows with `source: "fact_request"`
  - If the response agent cannot answer, `status: "responded"` with empty `facts`
- **Errors:**
  - `RequestNotFound`: No FACT Request with this `request_id`
  - `Timeout`: No response within `timeout_seconds`
- **Used in:** Step 6, Step 7

---

### `create_objection_batch`

- **Type:** Application Function
- **Parameters:**
  - `handoff_id` (`str`): Handoff these objections belong to. REQUIRED
  - `objections` (`list[Objection]`): List of objections to bundle. Each has `finding_code` (`str`), `summary` (`str`), `support_type` (`Literal["error", "failure_analysis", "compatible_evaluation", "supported_fact_reference"]`), `support_ref` (`str`). REQUIRED
- **Returns:** `ObjectionBatch` — `{"batch_id": str, "handoff_id": str, "objections": list[{"objection_id": str, "finding_code": str, "state": Literal["await_user_approval"]}], "created_at": str}`
- **Constraints:**
  - Every objection must have exactly one `support_type` and one `support_ref`
  - `support_ref` must resolve to an existing row in `task.db` (Receipt, FACT, or evaluation result)
  - All objections in a batch start in state `await_user_approval`
  - Only the user can resolve or withdraw objections — not Middleware, not any agent
  - Batch is bundled for one user interaction — avoids N separate approval requests
- **Errors:**
  - `EmptyBatch`: `objections` list is empty
  - `InvalidSupport`: `support_type` is not one of the four allowed values
  - `SupportRefNotFound`: `support_ref` does not resolve to a stored row
  - `DuplicateObjection`: An objection with the same `finding_code` already exists for this handoff
- **Used in:** Step 6

---

### `persist_release_receipt`

- **Type:** Application Function
- **Parameters:**
  - `handoff_id` (`str`): Handoff to release. REQUIRED
  - `review_result_ids` (`list[str]`): IDs of all Review Results that must be `valid`. REQUIRED
  - `package_revision` (`int`): Package revision being released. REQUIRED
  - `package_sha256` (`str`): Digest of the released package. REQUIRED
- **Returns:** `ReleaseReceipt` — `{"receipt_id": str, "handoff_id": str, "package_revision": int, "package_sha256": str, "review_result_ids": list[str], "created_at": str}`
- **Constraints:**
  - MUST NOT be called until every required review for this handoff is `valid`
  - Every ID in `review_result_ids` must exist and have `result: "valid"`
  - `package_sha256` must match the digest from `calculate_digest`
  - Immutable — once created, a Release Receipt cannot be modified or deleted
  - Creates the authoritative proof that the handoff passed all reviews
- **Errors:**
  - `IncompleteReviews`: One or more required reviews are not `valid`
  - `ResultNotFound`: A `review_result_id` does not exist
  - `ResultNotValid`: A referenced Review Result has `result` other than `valid`
  - `HashMismatch`: `package_sha256` does not match the computed digest
  - `PrematureRelease`: Open FACT Requests, objections, or corrections still pending
- **Used in:** Step 8, Review M-13

---

### `verify_all`

- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task to verify. REQUIRED
  - `package_revision` (`int`): Package revision to verify. REQUIRED
  - `package_sha256` (`str`): Expected package digest. REQUIRED
- **Returns:** `VerificationResult` — `{"verified": bool, "checks": list[{"check": str, "passed": bool, "detail": str}], "missing": list[str]}`
- **Constraints:**
  - Pre-approval validation — runs before `persist_release_receipt`
  - Checks all required reviews completed and `valid`
  - Checks all action artifacts present and hashes match
  - Checks no orphan refs, no unresolved findings, no open FACT Requests
  - Checks package hash matches `package_sha256`
  - Read-only — does not modify any records
- **Errors:**
  - `TaskNotFound`: No task with this `task_id`
  - `PackageNotFound`: No package at this `revision` for the task
  - `HashMismatch`: `package_sha256` does not match the stored package
- **Used in:** Step 8

---

### `calculate_digest`

- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task owning the package. REQUIRED
  - `package_revision` (`int`): Revision to digest. REQUIRED
- **Returns:** `DigestResult` — `{"package_sha256": str, "canonical_json": str, "byte_size": int}`
- **Constraints:**
  - Computes SHA-256 from canonical JSON serialization (sorted keys, no whitespace variance)
  - Deterministic — same package content always produces the same digest
  - `canonical_json` is the exact string that was hashed (for auditability)
- **Errors:**
  - `TaskNotFound`: No task with this `task_id`
  - `PackageNotFound`: No package at this `revision`
  - `SerializationError`: Package content cannot be serialized to canonical JSON
- **Used in:** Step 8

---

### `run_preflight`

- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task to preflight. REQUIRED
  - `package_revision` (`int`): Revision to check. REQUIRED
  - `package_sha256` (`str`): Expected digest. REQUIRED
  - `source_checkpoint` (`str`): Expected Source Checkpoint. REQUIRED
- **Returns:** `PreflightResult` — `{"ready": bool, "checks": list[{"check": str, "passed": bool, "detail": str}], "blockers": list[str]}`
- **Constraints:**
  - Final gate before User Approval — runs after `verify_all` and `calculate_digest`
  - Verifies: package exists, hash matches, checkpoint matches, all paths valid, all actions present, attempt/timeout limits not exceeded
  - Read-only — does not modify any records
  - `blockers` lists human-readable reasons if `ready: false`
- **Errors:**
  - `TaskNotFound`: No task with this `task_id`
  - `PackageNotFound`: No package at this `revision`
  - `HashMismatch`: `package_sha256` does not match
  - `CheckpointMismatch`: `source_checkpoint` does not match the package's bound checkpoint
- **Used in:** Step 8

---

### `validate_patch`

- **Type:** Application Function
- **Parameters:**
  - `patch_id` (`str`): Identifier of the Host patch to validate. REQUIRED
  - `patch_type` (`str`): Patch type from the allowlist (e.g., `rebuild_index`, `reformat_json`). REQUIRED
  - `patch_content` (`dict`): The patch payload. REQUIRED
- **Returns:** `PatchValidation` — `{"valid": bool, "patch_id": str, "patch_type": str, "reason": str | None}`
- **Constraints:**
  - `patch_type` must be on the registered allowlist — custom or unknown types rejected
  - Patches are Host-only and deterministic — never model-written text
  - Validates that `patch_content` matches the expected schema for `patch_type`
  - Does not apply the patch — only validates it
- **Errors:**
  - `UnknownPatchType`: `patch_type` is not on the registered allowlist
  - `PatchSchemaError`: `patch_content` does not match the schema for this `patch_type`
  - `PatchNotDeterministic`: Patch contains non-deterministic elements (e.g., timestamps, random values)
- **Used in:** Step 7, Review M-12

---

### `run_gap_analysis`

- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task to analyze. REQUIRED
  - `handoff_id` (`str | None`): Specific handoff to analyze. OPTIONAL — defaults to all handoffs for the task
  - `include_orphans` (`bool`): Check for orphan refs (refs to nonexistent rows). OPTIONAL — defaults to `true`
- **Returns:** `GapAnalysis` — `{"gaps": list[{"type": Literal["missing_review", "unresolved_finding", "orphan_ref", "open_fact_request", "incomplete_coverage"], "detail": str, "ref": str}], "gap_count": int}`
- **Constraints:**
  - Cross-artifact scan — checks reviews, findings, refs, FACT Requests across all artifacts
  - Read-only — does not create or modify any records
  - `gap_count: 0` means the handoff/task is gap-free
  - Orphan ref detection checks both directions: refs pointing to missing rows and rows with no inbound refs
- **Errors:**
  - `TaskNotFound`: No task with this `task_id`
  - `HandoffNotFound`: Specified `handoff_id` does not exist
- **Used in:** Step 5, Review M-11

---

### `run_adversarial_review`

- **Type:** Application Function
- **Parameters:**
  - `policy_id` (`str`): Review Policy to test. REQUIRED
  - `seeded_defects` (`list[SeededDefect]`): Defects to inject. Each has `defect_id` (`str`), `severity` (`Literal["critical", "major", "minor"]`), `location` (`str`), `description` (`str`). REQUIRED
  - `clean_artifact_ref` (`str`): Reference to a known-good artifact for false-positive check. REQUIRED
- **Returns:** `AdversarialResult` — `{"defects_caught": list[str], "defects_missed": list[str], "false_positives": list[str], "clean_result": Literal["valid", "not_valid", "uncertainty"], "passed": bool}`
- **Constraints:**
  - Every seeded defect with `severity: "critical"` MUST be caught — `passed: false` otherwise
  - Clean artifact must return `valid` — any finding on clean artifact is a false positive
  - `passed: true` only when all critical defects caught AND clean artifact is `valid`
  - Results recorded as Receipts in `task.db`
  - Does not modify the original artifact — works on copies with injected defects
- **Errors:**
  - `PolicyNotFound`: `policy_id` is not registered
  - `EmptyDefectList`: `seeded_defects` is empty
  - `ArtifactNotFound`: `clean_artifact_ref` does not resolve
  - `DefectInjectionError`: A seeded defect cannot be injected at the specified location
- **Used in:** Step 4, Review M-10

---

### `sha256`

- **Type:** Application Function
- **Parameters:**
  - `content` (`str | None`): Text to hash. REQUIRED if `file_path` is None
  - `file_path` (`str | None`): File to hash. REQUIRED if `content` is None
- **Returns:** `str` — lowercase hex-encoded SHA-256 digest
- **Constraints:**
  - Exactly one of `content` or `file_path` must be provided
  - File path must resolve inside `repo_root` — traversal sequences rejected
  - Uses `hashlib.sha256` — deterministic, no salt
  - File reads use binary mode (`rb`) for deterministic hashing
  - Maximum input size: 50 MB
- **Errors:**
  - `ValueError`: Neither or both of `content`/`file_path` provided
  - `PathEscapeError`: `file_path` resolves outside `repo_root`
  - `FileNotFoundError`: `file_path` does not exist
  - `PermissionError`: Insufficient permissions to read file
- **Used in:** Step 1, Step 2, Step 8, Reviews M-1, M-2

---

### `validate_schema`

- **Type:** Application Function
- **Parameters:**
  - `data` (`dict | list`): Data to validate. REQUIRED
  - `schema` (`str`): Pydantic model name (e.g., `ReviewJudgment`, `HandoffRecord`, `Finding`). REQUIRED
  - `strict` (`bool`): Enable strict type coercion. OPTIONAL — defaults to `True`
- **Returns:** `ValidationResult` — `{"valid": bool, "errors": list[{"loc": list[str], "msg": str, "type": str}] | None}`
- **Constraints:**
  - `schema` must be a registered Pydantic model name — arbitrary class names rejected
  - When `strict: true` (default), extra fields cause validation failure (`extra="forbid"`)
  - Uses Pydantic v2 strict type coercion — `"123"` does not pass as `int`
  - Returns structured errors with field path, message, and error type
- **Errors:**
  - `SchemaNotFound`: `schema` does not match any registered Pydantic model
  - `SerializationError`: `data` cannot be deserialized for validation
- **Used in:** Step 1, Step 2, Step 3, Reviews M-4, M-5, M-6

---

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

## Review Policy Contracts

### ReviewSpec fields

Every registered review check declares these fields (in this order):

| Field | Type | Description |
|---|---|---|
| `review_id` | `str` | Unique check identifier within the policy |
| `version` | `str` | Semver — bump on any criteria change |
| `artifact_kind` | `str` | Artifact kind the check applies to |
| `execution_kind` | `"sql_query"` \| `"application_function"` \| `"model_judgment"` | How the check runs |
| `execution_ref` | `str` | Query ID, function name, or judgment config ref |
| `input_schema_ref` | `str` | Reference to the input Pydantic model |
| `output_schema_ref` | `str` | Reference to the output Pydantic model |
| `expected_result_ref` | `str` | Reference to the expected result spec |
| `applicability_ref` | `str \| null` | Condition under which the check is applicable |
| `severity` | `"critical"` \| `"high"` \| `"medium"` \| `"low"` \| `"info"` | Finding severity if check fails |
| `blocking` | `bool` | Whether a `not_valid` result blocks release |
| `correction_owner` | `str` | Agent or component responsible for fixing |
| `repair_id` | `str \| null` | Registered deterministic repair from allowlist; `null` = no auto-repair |
| `timeout_seconds` | `int` | 1–300 |
| `max_output_bytes` | `int` | Up to 2,000,000 |

### ReviewPolicy fields

| Field | Type | Description |
|---|---|---|
| `policy_id` | `str` | Registered policy name (snake_case) |
| `version` | `str` | Semver |
| `producer` | `str` | Agent or component that produced the artifact |
| `consumer` | `str` | Agent or component receiving the artifact |
| `artifact_kind` | `str` | Artifact kind this policy governs |
| `required_review_ids` | `list[str]` | Checks that MUST run |
| `optional_review_ids` | `list[str]` | Checks that run when applicable |
| `allowed_correction_owners` | `list[str]` | Valid routing targets for corrections |
| `allowed_repair_ids` | `list[str]` | Deterministic repairs this policy may use |
| `max_correction_cycles` | `int` | 0–5; exhaustion → `block` |
| `policy_artifact_ref` | `str` | Content-addressed ref to the policy definition |

Valid correction owners: `discovery`, `researcher`, `manifest_generator`, `planner`, `coder`, `auditor`, `builder`, `application`.

### ReviewJudgment fields and Application validation

A ReviewJudgment is model output — it is read-only and **cannot set release state**. Application validates the judgment before it becomes a Review Result.

| Field | Type | Required |
|---|---|---|
| `judgment_result` | `"valid"` \| `"not_valid"` \| `"uncertainty"` | Yes |
| `rule_ids` | `list[str]` | Yes — at least one; unknown rule IDs → rejected |
| `target_refs` | `list[str]` | Yes — must be from refs supplied to the review |
| `fact_refs` | `list[str]` | Yes — must be from FACTs supplied to the review |
| `finding_summaries` | `list[str]` | Conditional (see below) |
| `rationale` | `str` | Yes — 1–2000 characters |
| `missing_fact_questions` | `list[str]` | Conditional (see below) |

**Application validation rules (all checked before the judgment becomes a Review Result):**

| `judgment_result` | Constraint |
|---|---|
| `valid` | MUST have no findings and no `missing_fact_questions` |
| `not_valid` | MUST have at least one finding |
| `uncertainty` | MUST have at least one `missing_fact_questions` entry OR at least one unresolved `target_refs` entry |

Application also rejects: unknown `rule_ids`, FACT references not supplied to the review, unbound targets, and invalid result combinations.

---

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

**allowed_tools:** `["Read"]` for deterministic policies; `["Read", "WebSearch"]` conditional for judgment policies that need external validation.

**Supervisor lifecycle:** Middleware tracks agent status (`completed`/`failed`/`blocked`) and can cancel agents that exceed budgets or time limits. Implementation: `asyncio.create_task` per agent + `task.cancel()` + `asyncio.gather(return_exceptions=True)` for cleanup.

**Permission mode:** When reviewing Planner output, Middleware can invoke Planner in `"plan"` mode — Planner produces the Implementation Package structure without executing any file operations. Middleware reviews the plan before authorizing Coder.

**Context management:** Clear tool results at 80K input tokens (`keep: 4`, `exclude_tools: ["run_review"]`). Compact at 150K. Middleware's 24-tool toolkit generates large result payloads — context management prevents overflow during complex multi-review handoffs.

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
