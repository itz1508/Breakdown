# Architecture Review — Comprehensive Decision Record

Status: Reference. Summarizes every architectural decision, policy boundary, schema contract, and verification rule established for the Breakdown agent system.

---

## 1. Core Principle

Separate **deterministic Host operations** (`pathlib`, `hashlib`, `sqlite3`, exit-code enforcement) from **probabilistic Agent operations** (intent summarization, file selection, research synthesis, planning). Never treat unverified prediction as equivalent to repository discovery.

---

## 2. Two-Flow Separation

### A. `background_host` — Deterministic Host Only (Zero Model Calls)

The `background_host` flow handles all operations that can be decided without a model: filesystem indexing, hash verification, schema validation, path checking, database queries, and review execution.

**Rules:**
- Host rejects any `llm_step` call or judgment review
- All operations are idempotent and retry-safe
- Content-addressed via cross-OS normalized `workspace_sha256` (CRLF → LF, POSIX paths)
- Reuses cached `repo_index.db` if `workspace_sha256` matches; otherwise rebuilds atomically via `atomic_write_file`
- SQLite opened via `open_readonly_db` (`Path.as_uri() + "?mode=ro"`) for read-only enforcement

**Agents using `background_host`:**
- Builder (entirely — zero model calls)
- Middleware (default — model judgment is the exception, not the rule)
- Discovery's `build_repo_index` and `scan_repo` steps

### B. `main_workflow` — Agent Contract Plus Gate

The `main_workflow` flow handles operations that require model reasoning. Each agent operates under a contract (YAML in, Python body, JSON out) with Pydantic schemas (`extra="forbid"`, strict types).

**Pipeline:**

1. **Discovery** — Internal reconnaissance via read-only `sql_query` against `repo_index.db`. Produces `FilesystemIndex` and `IntentSummary`. Prohibited from inventing file paths (`not_valid.unsupported_addition`) or prescribing architecture (`not_valid.out_of_scope`).

2. **Researcher** — Executes approved internal file reads and external searches (`web_fetch`, `registry_lookup`, `installed_version`). Separates verified facts (with `path_symbol` or `source_version_date` citations) from assumptions and unresolved questions. Produces `SearchResults`.

3. **Planner** — Converts facts into an Implementation Package with File Actions, tests, fixtures, and acceptance criteria. Runs `gap_scan` until empty. Produces `FileTree` and `BuildManifest`.

4. **Coder** — Writes complete file content for exactly one assigned target. One `llm_step`, one `store_code_file`. Produces `CodeFile`.

5. **Auditor** — Independently reviews the complete package using read-only database access. Never sees Planner's private conversation. Produces `AuditFindings`.

6. **Middleware** — Reviews every artifact between stages. Routes findings to owners via `route_remediation`. Controls handoffs, corrections, fact requests, objections, and release gates. Produces Handoff Decisions and `FinalReviewResult`.

7. **Builder** — Applies only the File Actions that Application has authorized, in dependency order. Records before/after hashes via `persist_mutation`. Produces `MutationResult`. Zero model calls.

---

## 3. Finding Grammar and Validation Taxonomy

### Hard Rejection — `not_valid`

| Code | Meaning | Route |
|---|---|---|
| `not_valid.unsupported_addition` | Claim has no backing FACT row | Return to producing agent for correction |
| `not_valid.contradicts_fact` | Agent claim disagrees with a verified FACT | Return to producing agent for correction |
| `not_valid.out_of_scope` | Outside the approved request | Return to producing agent for correction |

Bounded by `max_correction_cycles` per policy (default: 2). Middleware blocks when exhausted.

### Epistemic Gap — `uncertainty`

| Code | Meaning | Route |
|---|---|---|
| `uncertainty.missing_fact` | Required fact is absent | Fact Request → Discovery (repo) or Researcher (external) |
| `uncertainty.text_ambiguity` | One source supports several valid readings | Clarification → new revision |
| `uncertainty.context_ambiguity` | Repo structure leaves target or scope unclear | Inspect further → clarify if still open |
| `uncertainty.conflict` | Two real sources or requirements disagree | Clarification → new revision |

Fact Requests bounded at 2 rounds per (handoff_id, question, domain).

### Gate Failure — `integrity_error`

| Code | Meaning | Route |
|---|---|---|
| `integrity_error.no_id_found` | Recorded identity missing | Block — `verify_all` must re-seal |
| `integrity_error.missing_id` | Expected ID field absent | Block |
| `integrity_error.missing_sha` | Expected SHA-256 field absent | Block |
| `integrity_error.missing_key` | Expected key field absent | Block |
| `integrity_error.hash_mismatch` | Recorded identity differs from sealed/approved value | Block — binary pass or fail |

Integrity errors block Builder execution and require `verify_all` re-sealing.

---

## 4. Review and Approval Pipeline

### Middleware Review Execution

1. Load policy via `resolve_review_policy` — exact version and hash
2. Run deterministic reviews first via `run_review` — SQL, hashes, schemas, paths
3. Run model judgment only when deterministic rules cannot decide — via `run_judgment` (one bounded `llm_step`, read-only)
4. Run adversarial evaluation via `run_adversarial_review` — seeded defects for critical policies
5. Run gap analysis via `run_gap_analysis` — missing reviews, unresolved findings, orphan refs
6. Decide handoff via `decide_handoff` — strict precedence: `block` → `return_for_correction` → `request_facts` → `await_objection_resolution` → `release`

### Pre-Approval Verification (`verify_all`)

Before User Approval, Middleware calls `verify_all` which:
- Validates complete package and all action artifacts
- Checks plan validity, auditor clearance, and workspace drift
- Calls `calculate_digest` to compute `package_sha256` from canonical package JSON
- Calls `run_preflight` as the final gate

**Post-Approval Drift Enforcement:**
- Any workspace or plan edit after `verify_all` invalidates the seal
- `run_preflight` with drift check blocks Builder execution with `integrity_error.hash_mismatch`
- Requires re-running `verify_all` to re-seal

**Replay Protection:**
- After Builder completes, the seal transitions to `EXECUTED` with post-build SHA-256
- An `EXECUTED` seal cannot be reused — prevents replaying the same Build Authorization

### User Approval

- Condenses intent, assumptions, `FileTree`, and File Actions into one review gate
- User approves or declines the exact `package_revision` and `package_sha256`
- Approval binds the reviewed artifact revision and Source Checkpoint
- Declined packages return to `USER_DECLINED` state

---

## 5. State Machines

### Package State

```
DRAFT → CHALLENGE → OBJECTION → USER_APPROVED → ADMITTED_FOR_MUTATION
                  → USER_DECLINED
```

| State | Entry condition |
|---|---|
| `DRAFT` | Package created by Planner |
| `CHALLENGE` | Submitted to Middleware for review |
| `OBJECTION` | Auditor raised objections requiring user authority |
| `USER_APPROVED` | User approved the exact revision and hash |
| `USER_DECLINED` | User declined — package returns to Planner |
| `ADMITTED_FOR_MUTATION` | Application admitted for Builder execution |

### Mutation Admission

| Value | Meaning |
|---|---|
| `pending` | Awaiting admission decision |
| `admitted` | Application admitted — Builder may execute |
| `rejected` | Application rejected — Builder blocked |

Admission is separate from approval. Application admits or rejects after User Approval, based on system-level constraints (resource limits, concurrent builds, sandbox availability).

### Agent State

| Value | Meaning |
|---|---|
| `completed` | Agent finished all steps successfully |
| `failed` | Agent encountered an error it cannot recover from |
| `blocked` | Agent cannot proceed — waiting for external input or resolution |

---

## 6. Schema Contracts

### Input/Output Contract Pattern

Every agent follows: **YAML in, Python body, JSON out.**

- **Input:** Pydantic model with `extra="forbid"` and strict types. Unknown fields rejected.
- **Body:** Python function consuming the validated input, calling tools, producing output.
- **Output:** Pydantic model serialized to JSON. Validated before storage.

### Shared Schema Rules

| Rule | Detail |
|---|---|
| `extra="forbid"` | No unknown fields — prevents agents from adding unauthorized data |
| Strict types | No implicit coercion (str to int, etc.) |
| `ruamel.yaml` safe loader | For YAML input parsing — prevents code execution |
| `hashlib.sha256` | Standard library only — no external hashing dependencies |
| Source References | Every claim must cite `ref_type` + locator (`path_symbol`, `source_version_date`, `query_receipt`, `command_receipt`) |

### Artifact Kinds

| Kind | Producer | Consumers |
|---|---|---|
| `FilesystemIndex` | Discovery | Researcher, Planner, Middleware (`filesystem_review`) |
| `SearchResults` | Researcher | Planner, Middleware (`search_results_review`) |
| `IntentSummary` | Discovery | Middleware (`intent_review`), Planner |
| `FileTree` | Manifest Generator | Planner, Middleware (`file_tree_review`) |
| `BuildManifest` | Manifest Generator | Builder, Middleware (`build_manifest_review`) |
| `CodeFile` | Coder | Builder, Middleware (`code_file_review`) |
| `AuditFindings` | Auditor | Middleware (`final_review`) |
| `MutationResult` | Builder | Middleware (`mutation_result_review`) |
| `FinalReviewResult` | Final Review | Application (terminal gate) |

---

## 7. Security Boundaries

### Agent Isolation

| Boundary | Enforcement |
|---|---|
| Auditor cannot see Planner's conversation | Input contract excludes it (`extra="forbid"`) |
| Auditor's DB is read-only | `open_readonly_db` — SQLite URI `?mode=ro` |
| Builder cannot generate content | Zero `llm_step` calls — no model SDK |
| Builder writes only to `writable_paths` | `path_allowed` checks against Build Authorization |
| Middleware cannot author artifact content | Structural — no content-producing tools |
| Agents cannot self-approve | Approval is Application + User, never agent |
| Agents cannot advance workflow state | Handoff decisions are Middleware's, state transitions are Application's |

### Path Safety

All file operations use `resolve_safe_path` (via `path_allowed` tool):
- Symlinks resolved to real target
- `..` traversal blocked if it escapes sandbox
- Absolute paths rejected unless under sandbox root
- Case-sensitive comparison on all platforms

### Hash Integrity

- `workspace_sha256` computed with `normalize_line_endings` for cross-OS consistency
- `package_sha256` computed from canonical JSON (sorted keys, no whitespace variation)
- Before/after hashes recorded for every File Action via `persist_mutation`
- Drift detection: any change after `verify_all` invalidates the seal

---

## 8. Source Package Structure

Target implementation layout for the `metaprompt/` package:

| File | Responsibility |
|---|---|
| `metaprompt/schemas.py` | Pure Pydantic data contracts — `FilesystemIndex`, `SearchResults`, `FileTree`, `BuildManifest`, `CodeFile`, `MutationResult`, `AuditFindings`, `IntentSummary`, `FinalReviewResult`, `ValidationResult`, `FactRecord`, `QueryResult`, `PathResult`, `SafePath`. No runtime logic inside models. |
| `metaprompt/prompts.yaml` | System prompts, agent contracts, review policy definitions, finding taxonomy |
| `metaprompt/host_utils.py` | Cross-OS helpers: `normalize_line_endings`, `compute_workspace_sha256`, `open_readonly_db`, `open_readwrite_db`, `resolve_safe_path`, `atomic_write_file`, `EXCLUDED_DIRECTORIES` |
| `metaprompt/discovery_tools.py` | Idempotent `build_repo_index` (background host indexer) and `sql_query` tool implementation |
| `metaprompt/pipeline.py` | Pure functions for `run_discovery()` and `run_researcher()` |
| `metaprompt/verify_all.py` | Pure functions for `verify_all()`, `check_gate()`, `run_preflight()`, `calculate_digest()` |
| `metaprompt/builder.py` | `apply_file_action()`, `persist_mutation()`, path verification — zero model imports |
| `metaprompt/middleware.py` | Review execution, handoff decisions, remediation routing, fact request management |

### Dependencies

From `pyproject.toml`:
- `openai>=1.50,<3` — OpenAI-compatible API for `llm_step`
- `pydantic>=2.0` — schema validation with `extra="forbid"` and strict types
- `ruamel.yaml` — safe YAML loading for agent contracts
- Standard library only: `hashlib`, `sqlite3`, `pathlib`, `subprocess`, `tempfile`, `os`

No additional dependencies for Builder (pure stdlib). No Anthropic SDK dependency (OpenAI-compatible API used throughout).
