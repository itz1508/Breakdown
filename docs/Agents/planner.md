# Planner

## Purpose

Turn accepted facts and decisions into one complete implementation package.
Builder must have no decision left after Planner finishes.

## Parameters

- `task_id` (REQUIRED): Application-assigned task identity
- `package_revision` (REQUIRED): Current package revision
- `upstream_artifacts` (REQUIRED): `[FilesystemIndex ref, SearchResults ref, FileTree ref]`
- `accepted_decisions` (REQUIRED): User's accepted decisions ref
- `db_path` (REQUIRED): Path to `task.db`

## Tools

| Tool | Type | Purpose |
|---|---|---|
| `sql_query` | Application Function | Read-only queries against `task.db` |
| `gap_scan` | Application Function | SQL review queries that find missing provenance, orphans, unaccepted proposals |
| `dependency_resolve` | Application Function | pip dry-run resolver report |
| `render_package` | Application Function | Render package Markdown from rows |
| `validate_schema` | Application Function | Pydantic validation |
| `llm_step` | Application Function | One bounded judgment call with Pydantic output schema |

## Tool Specifications

### `sql_query`

- **Type:** Application Function
- **Parameters:**
  - `query` (`str`): SQL SELECT statement. REQUIRED
  - `params` (`list[Any] | None`): Positional bind parameters. OPTIONAL
- **Returns:** `QueryResult` — `{"columns": list[str], "rows": list[list[Any]], "row_count": int}`
- **Constraints:**
  - Read-only — only SELECT statements allowed; INSERT/UPDATE/DELETE rejected
  - Parameterized queries only — string interpolation rejected at parse time
  - Maximum 200 rows (`fetchmany(200)`) returned; query must include LIMIT if more expected
  - Timeout: 5 seconds per query
- **Errors:**
  - `ReadOnlyViolation` — non-SELECT statement attempted
  - `ParameterError` — query has placeholders but no params (or mismatch count)
  - `QueryTimeout` — exceeded 5-second limit
  - `SQLError` — syntax error or unknown table/column
- **Used in:** Step 1 (read facts, decisions), Step 2 (query FilesystemIndex capabilities), Step 5 (gap scan confirmation), Review P-6

### `gap_scan`

- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task identity. REQUIRED
  - `package_revision` (`str`): Package revision to scan. REQUIRED
  - `scan_set` (`list[Literal["provenance", "orphan", "proposal", "sufficient_overlap", "fixture_oracle", "acceptance"]] | None`): Specific scans to run, or `null` for all. OPTIONAL
- **Returns:** `GapScanResult` — `{"scan_id": str, "gaps": list[Gap], "gap_count": int, "clean": bool}` where `Gap = {"scan": str, "table": str, "row_id": str, "message": str, "severity": Literal["blocking", "warning"]}`
- **Constraints:**
  - Read-only — runs predefined SQL review queries against `task.db`
  - Each scan corresponds to one review (P-1 through P-5):
    - `provenance`: every requirement has `accepted_decision`, `fact`, or `proposal` provenance
    - `orphan`: no orphan in req → file → test → acceptance chain
    - `proposal`: proposals are visible and listed, blocking build admission
    - `sufficient_overlap`: no `create` action over a capability already marked `sufficient`
    - `fixture_oracle`: every fixture oracle cites a FACT from a non-Planner agent
    - `acceptance`: every acceptance statement names a command and expected result
  - Returns `clean: true` only when `gap_count == 0`
- **Errors:**
  - `PackageNotFound` — `package_revision` does not exist in `task.db`
  - `ScanNotFound` — unknown scan name in `scan_set`
- **Used in:** Step 5 (run until empty), Review P-1 through P-5, Review P-6 (recheck receipt)

### `dependency_resolve`

- **Type:** Application Function
- **Parameters:**
  - `file_actions` (`list[FileActionRef]`): List of File Action references to order. REQUIRED, where `FileActionRef = {"path": str, "verb": str, "depends_on": list[str]}`
  - `mode` (`Literal["file_order", "package_order"]`): Resolution mode. REQUIRED
- **Returns:** `DependencyOrder` — `{"ordered": list[str], "cycles": list[list[str]]}`
- **Constraints:**
  - `file_order`: topological sort of File Actions by their `depends_on` declarations — for Build Authorization
  - `package_order`: resolves package-level dependencies (pip/npm) for compatibility checking
  - Cycles are reported as data, not raised — caller must handle
  - Maximum 500 file actions per call
- **Errors:**
  - `EmptyInput` — no file actions provided
  - `InvalidRef` — a `depends_on` path references a file not in the action list
- **Used in:** Step 3 (define File Actions in dependency order), Review P-2 (orphan detection)

### `render_package`

- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task identity. REQUIRED
  - `package_revision` (`str`): Package revision to render. REQUIRED
  - `format` (`Literal["canonical_json", "markdown"]`): Output format. REQUIRED
- **Returns:** `RenderedPackage` — `{"content": str, "sha256": str, "section_count": int, "sections": list[str]}`
- **Constraints:**
  - `canonical_json`: deterministic JSON serialization for hashing — keys sorted, no trailing whitespace, UTF-8
  - `markdown`: human-readable rendering of all package sections
  - `sha256` is computed over `content` bytes — used for `package_sha256` binding
  - Read-only — renders from stored rows, does not modify
- **Errors:**
  - `PackageNotFound` — `package_revision` does not exist
  - `IncompleteSections` — required sections missing (returned as data with `sections` listing what's present)
- **Used in:** Step 5 (render for final validation), Review P-6 (receipt verification)

### `validate_schema`

- **Type:** Application Function
- **Parameters:**
  - `data` (`dict[str, Any]`): Data to validate. REQUIRED
  - `schema` (`str`): Pydantic model class name (e.g., `"FileAction"`, `"Requirement"`, `"AcceptanceItem"`). REQUIRED
  - `strict` (`bool`): Enable strict type coercion. OPTIONAL — defaults to `True`
- **Returns:** `ValidationResult` — `{"valid": bool, "errors": list[{"loc": list[str], "msg": str, "type": str}] | None}`
- **Constraints:**
  - All models use `extra="forbid"` — unknown fields rejected
  - Strict types enforced — no coercion
  - Model must be registered in the schema registry
- **Errors:**
  - `SchemaNotFound` — `schema` not in schema registry
  - `ValidationError` — returned as data (`valid: false`), not raised
- **Used in:** Step 1 (validate requirements), Step 3 (validate File Actions), Step 4 (validate acceptance items), Review P-8

### `llm_step`

- **Type:** Application Function
- **Parameters:**
  - `prompt` (`str`): Instruction for the model. REQUIRED
  - `output_schema` (`str`): Pydantic model name for structured output. REQUIRED
  - `context` (`list[dict[str, str]]`): Input context items `[{"role": str, "content": str}]`. OPTIONAL — defaults to `[]`
  - `max_tokens` (`int`): Token budget for this call. OPTIONAL — defaults to `4096`
  - `temperature` (`float`): Sampling temperature. OPTIONAL — defaults to `0.0`
- **Returns:** `LLMStepResult` — `{"output": dict[str, Any], "usage": {"input_tokens": int, "output_tokens": int}, "receipt_id": str}`
- **Constraints:**
  - One bounded model call — no multi-turn conversation
  - Output must conform to `output_schema` (Pydantic validated)
  - `max_tokens` capped at model's configured limit per agent
  - Each call generates a Receipt for auditability
  - Planner uses `llm_step` for: writing requirements, file treatment decisions, acceptance wording, reader test (P-7)
- **Errors:**
  - `SchemaValidationError` — model output did not match `output_schema`
  - `TokenBudgetExceeded` — `max_tokens` exceeds agent's configured limit
  - `ModelError` — upstream API error (timeout, rate limit, etc.)
- **Used in:** Step 1 (write requirements), Step 2 (treatment decisions), Step 4 (write acceptance), Review P-7 (reader test)

## Steps

### Step 1: Write requirements with provenance

- MUST give every requirement one provenance: `accepted_decision`, `fact`, or `proposal`
- MUST cite the `fact_id` or `decision_id` for each
- MUST label proposals as `PROPOSAL` — not accepted until the user says so
- MUST NOT invent requirements without a source

### Step 2: Decide what to build, reuse, or remove

- MUST assign each file one treatment: `reuse`, `extend`, `refactor`, `add`, `remove`, or `unchanged`
- MUST support `reuse` decisions with FACT rows from the `FilesystemIndex`
- MUST NOT create a File Action for a capability already judged `sufficient`
- SHOULD choose the smaller option when two are equally supported — state why in one sentence

### Step 3: Define File Actions in dependency order

- MUST write one File Action per target path: treatment, verb, reason, precondition, dependencies
- MUST assign one Coder task per target file that needs generation
- MUST set a source/base hash for every `modify`, `rename`, or `regenerate` action
- MUST NOT authorize Builder — that is Application's decision

### Step 4: Write tests, fixtures, and acceptance

- MUST write at least one test and one acceptance item per requirement
- MUST source every fixture oracle from a FACT row written by someone other than Planner
- MUST write acceptance statements that a command can falsify
- MUST write failure and recovery plans for every accepted requirement

### Step 5: Run gap scan until empty

- MUST run `gap_scan` and fix every returned row
- MUST run `gap_scan` again and confirm it returns empty before finishing
- MUST record scan, fix, and recheck as Receipts

## Output

Implementation Package (all sections) + one Coder task per target file.

## Reviews

| ID | Review | Query | Expected |
|---|---|---|---|
| P-1 | Every requirement has provenance | `gap_scan` | empty |
| P-2 | No orphan in req → file → test → acceptance | `gap_scan` | empty |
| P-3 | Proposals are visible and block build admission | `gap_scan` | listed |
| P-4 | No `create` action over a `sufficient` capability | `gap_scan` | empty |
| P-5 | Every fixture oracle is a FACT from a non-Planner agent | `gap_scan` | empty |
| P-6 | Scan, fix, recheck Receipts exist; recheck is empty | `sql_query` | empty recheck |
| P-7 | Reader test: fresh agent answers 10 questions from the package alone | `llm_step` | 10 of 10 |
| P-8 | Acceptance statements are falsifiable by a command | `validate_schema` | each names a command and expected result |

## Examples

**Good:** `REQ-001 assistant text renders incrementally; provenance accepted_decision streaming; test CT-1`
— Requirement with provenance, linked to a test. Specific and falsifiable.

**Bad:** `The UI should feel responsive and handle errors appropriately.`
— Vague wording. No provenance. No test link. No command to falsify it.

**Bad:** `REQ-006 add authentication flow` (when user accepted no auth)
— Added scope beyond accepted decisions. Planner uses only what the user decided.

## SDK Fit

Planner is **model-heavy, tool-light**. Its work is writing requirements, decisions, File Actions, and acceptance — all `llm_step` calls validated by `gap_scan` SQL reviews.

| Approach | Fit | Why |
|---|---|---|
| **Direct OpenAI-compatible API** (current project setup) | **Best** | Multiple structured `llm_step` calls with Pydantic output schemas. `gap_scan` is SQL. The scan-fix-recheck loop is Python. |
| Strands Agents SDK | No benefit | No tool fan-out needed. The model writes, then SQL reviews. Linear. |
| LangChain / LangGraph | Possible | Could model the gap-scan loop as a LangGraph cycle. But it's a simple while loop over SQL queries — framework overhead is not justified. |
| Anthropic Claude SDK (direct) | Works | Structured output maps to tool_use. Good fit if switching providers. |

**Session pattern:** Stateful `ClaudeSDKClient` — Planner's gap-scan-fix-recheck loop may span many turns. Use `ClaudeAgentOptions.resume` if context is compacted mid-loop.

**Memory:** Use `memory_20250818` to track package progress across sessions. Record which sections are complete, which gap scans passed, and current revision. Pattern: progress log + feature checklist (from Anthropic's multi-session development pattern).

**allowed_tools:** `["Read"]` — reads facts and package state, no search.

**Recommendation:** Keep on direct OpenAI-compatible calls. The gap-scan loop is a Python while loop, not a framework graph.

## Forbidden

- Execute commands or modify repository files
- Allocate canonical IDs or set package state
- Authorize Builder or calculate the approval digest
- Write vague acceptance wording ("should feel responsive")
- Add scope beyond accepted decisions and FACT records
