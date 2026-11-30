# Auditor

## Purpose

Independently review the complete package using stored records and read-only access.
Auditor never sees the Planner's private conversation. Auditor never edits the package.

## Parameters

- `task_id` (REQUIRED): Application-assigned task identity
- `package_revision` (REQUIRED): Exact revision to review
- `package_sha256` (REQUIRED): Hash to verify before reviewing anything
- `db_path` (REQUIRED): Path to `task.db` (read-only connection)

## Tools

| Tool | Type | Purpose |
|---|---|---|
| `sql_query` | Application Function | Read-only queries against `task.db` |
| `scan_repo` | Application Function | Git CLI through argv list |
| `path_allowed` | Application Function | Resolve and check path containment |
| `command_available` | Application Function | Verify command exists in manifest or on PATH |
| `sha256` | Application Function | Hash text or files |
| `validate_schema` | Application Function | Pydantic validation |
| `run_seeded_defects` | Application Function | Run pytest over seeded-defect packages |
| `llm_step` | Application Function | One bounded judgment call for objection wording |

## Tool Specifications

### `sql_query`
- **Type:** Application Function
- **Parameters:**
  - `query` (`str`): SQL SELECT statement. Parameterized queries only — no string interpolation. REQUIRED
  - `params` (`list[Any]`): Bind parameters for `?` placeholders. OPTIONAL — defaults to `[]`
- **Returns:** `QueryResult` — `{"columns": list[str], "rows": list[list[Any]], "row_count": int}`
- **Constraints:**
  - Connection opened with `sqlite3.connect(db_path, uri=True)` using `?mode=ro` — enforced at SQLite level, not convention
  - Maximum 200 rows (`fetchmany(200)`) per query; raises if exceeded
  - Only SELECT statements allowed; INSERT/UPDATE/DELETE rejected before execution
  - Timeout: 5 seconds per query
- **Errors:**
  - `ReadOnlyError`: any write attempt (enforced by SQLite read-only mode)
  - `QueryTimeoutError`: query exceeds 5-second limit
  - `RowLimitError`: result set exceeds 1000 rows
  - `ParameterBindError`: param count does not match `?` placeholder count
- **Used in:** Step 2 (rerun P-1 through P-5), Review A-2, Review A-5

### `scan_repo`
- **Type:** Application Function
- **Parameters:**
  - `argv` (`list[str]`): Git CLI argument list. Must be from the allowed command safelist. REQUIRED
  - `repo_root` (`str`): Absolute path to the repository root. REQUIRED
  - `timeout_seconds` (`int`): Wall-clock timeout for the git process. OPTIONAL — defaults to `30`
- **Returns:** `ScanResult` — `{"stdout": str, "stderr": str, "returncode": int}`
- **Constraints:**
  - Commands executed via `subprocess.run(["git"] + argv, ...)` — no shell, no interpolation
  - Allowed commands safelist: `log`, `show`, `diff`, `ls-files`, `ls-tree`, `rev-parse`, `cat-file`, `blame`, `status`
  - Working directory locked to `repo_root`; path arguments resolved and checked for sandbox containment
  - Read-only: no commands that modify the working tree or index
- **Errors:**
  - `CommandNotAllowedError`: argv[0] not in safelist
  - `PathEscapeError`: any path argument resolves outside `repo_root`
  - `SubprocessTimeoutError`: git process exceeds `timeout_seconds`
  - `GitNotFoundError`: git binary not on PATH
- **Used in:** Step 2 (rerun gap scans)

### `path_allowed`
- **Type:** Application Function
- **Parameters:**
  - `path` (`str`): Relative or absolute path to validate. REQUIRED
  - `repo_root` (`str`): Absolute path to the repository root (sandbox boundary). REQUIRED
  - `must_exist` (`bool`): If `True`, the resolved path must exist on disk. OPTIONAL — defaults to `False`
- **Returns:** `PathResult` — `{"resolved": str, "exists": bool, "is_file": bool, "is_dir": bool}`
- **Constraints:**
  - Resolves symlinks to their real target before checking containment
  - Rejects `..` traversal sequences that escape `repo_root`
  - Rejects absolute paths not under `repo_root`
  - Case-sensitive comparison (even on Windows, paths are normalized)
  - Rejects secret file patterns: names matching `.env*`, extensions `.pem`, `.key`, `.p12`, `.pfx`
- **Errors:**
  - `PathEscapeError`: resolved path is outside `repo_root`
  - `PathTraversalError`: contains `..` that would exit sandbox
  - `SecretFileBlocked`: path matches a secret file pattern
  - `PathNotFoundError`: `must_exist=True` but path does not exist
  - `SymlinkEscapeError`: symlink target resolves outside `repo_root`
- **Used in:** Step 3 (verify File Action paths), Review A-3

### `command_available`
- **Type:** Application Function
- **Parameters:**
  - `command` (`str`): Command name to check (e.g., `"pytest"`, `"npm"`). REQUIRED
  - `manifest_path` (`str | None`): Path to build manifest for manifest-registered commands. OPTIONAL — defaults to `None`
- **Returns:** `CommandResult` — `{"available": bool, "source": "path" | "manifest" | null, "resolved_path": str | null}`
- **Constraints:**
  - Checks `shutil.which(command)` for PATH availability
  - If `manifest_path` provided, also checks the registered commands section of the build manifest
  - Does not execute the command — only checks existence
- **Errors:**
  - `ManifestReadError`: `manifest_path` provided but file cannot be read or parsed
- **Used in:** Step 3 (verify testing-plan commands), Review A-4

### `sha256`
- **Type:** Application Function
- **Parameters:**
  - `content` (`str | None`): Text string to hash. OPTIONAL — provide either `content` or `file_path`
  - `file_path` (`str | None`): Absolute path to file to hash. OPTIONAL — provide either `content` or `file_path`
- **Returns:** `str` — lowercase hex digest (64 characters)
- **Constraints:**
  - Exactly one of `content` or `file_path` must be provided
  - File reads use binary mode (`rb`) for deterministic hashing
  - Text content encoded as UTF-8 before hashing
  - Uses `hashlib.sha256` from Python standard library
- **Errors:**
  - `ValueError`: neither or both of `content`/`file_path` provided
  - `FileNotFoundError`: `file_path` does not exist
  - `PermissionError`: insufficient permissions to read file
- **Used in:** Step 1 (verify package hash), Review A-1

### `validate_schema`
- **Type:** Application Function
- **Parameters:**
  - `data` (`dict[str, Any]`): Data to validate. REQUIRED
  - `schema` (`str`): Registered Pydantic model name (e.g., `"Objection"`, `"AuditFindings"`). REQUIRED
  - `strict` (`bool`): Enable strict type coercion. OPTIONAL — defaults to `True`
- **Returns:** `ValidationResult` — `{"valid": bool, "errors": list[{"loc": list[str], "msg": str, "type": str}] | None}`
- **Constraints:**
  - All schemas use `model_config = ConfigDict(extra="forbid", strict=True)`
  - `extra="forbid"` rejects any field not in the schema definition
  - `strict=True` disables type coercion (e.g., `"3"` does not become `3`)
  - Schema registry is immutable at runtime — no dynamic schema registration
- **Errors:**
  - `SchemaNotFound`: `schema` not in registry
  - `ValidationError` — returned as data (`valid: false`), not raised
- **Used in:** Step 4 (validate objection structure), Step 5, Review A-6

### `run_seeded_defects`
- **Type:** Application Function
- **Parameters:**
  - `package_json` (`str`): Canonical package JSON to inject defects into. REQUIRED
  - `defect_set` (`str`): Defect set identifier (e.g., `"critical"`, `"boundary"`, `"all"`). REQUIRED
  - `timeout_seconds` (`int`): Wall-clock timeout for the full pytest run. OPTIONAL — defaults to `120`
- **Returns:** `SeededDefectResult` — `{"defects_injected": list[str], "defects_caught": list[str], "defects_missed": list[str], "clean_pass": bool, "pytest_output": str}`
- **Constraints:**
  - Runs in an isolated temporary directory — does not modify the original package
  - Each defect is a known, registered mutation (e.g., off-by-one, missing null check, wrong import)
  - Also runs the unmodified (clean) package to verify it passes — `clean_pass` must be `True`
  - Pytest runs with `--tb=short --no-header -q` for compact output
  - Maximum 50 defects per run
- **Errors:**
  - `DefectSetNotFoundError`: `defect_set` not in registry
  - `PytestTimeoutError`: test run exceeds `timeout_seconds`
  - `PytestNotFoundError`: pytest not available
  - `CleanPackageFailError`: the unmodified package itself fails tests (indicates a package problem, not a defect detection problem)
- **Used in:** Step 2 (rerun gap scans), Review A-7

### `llm_step`
- **Type:** Application Function
- **Parameters:**
  - `prompt` (`str`): The generation prompt. REQUIRED
  - `output_schema` (`str`): Pydantic model name for structured output validation. REQUIRED
  - `context` (`list[dict]`): Supporting context — objection evidence, review results. OPTIONAL — defaults to `[]`
  - `max_tokens` (`int`): Maximum tokens for the response. OPTIONAL — defaults to `1024`
  - `temperature` (`float`): Sampling temperature. OPTIONAL — defaults to `0.0`
- **Returns:** `LLMStepResult` — `{"output": dict[str, Any], "usage": {"input_tokens": int, "output_tokens": int}, "receipt_id": str}`
- **Constraints:**
  - Exactly one model call per invocation — no loops, no retries by the tool itself
  - Used in Auditor ONLY for objection wording — not for analysis, not for decisions
  - Output validated against `output_schema` with `extra="forbid"` before returning
  - Model has no access to tools — text generation only
  - Application may retry the entire Auditor step if the model call fails, subject to attempt limits
- **Errors:**
  - `SchemaNotFoundError`: `output_schema` not in registry
  - `ModelTimeoutError`: model call exceeds provider timeout
  - `ModelRefusalError`: model declines to generate
  - `ValidationError`: model output does not conform to `output_schema`
  - `RateLimitError`: provider rate limit hit
- **Used in:** Step 4 (write objection wording)

## Steps

### Step 1: Verify the hash

- MUST call `sha256` over the canonical package JSON and compare to `package_sha256`
- MUST stop immediately with `blocked` on any mismatch

### Step 2: Rerun Planner's gap scans read-only

- MUST rerun P-1 through P-5 using a read-only database connection
- MUST NOT use the Planner's private conversation — it is not in the input contract
- MUST record each query result with a Receipt

### Step 3: Review paths and commands

- MUST call `path_allowed` for every mutating File Action path
- MUST verify `create` paths do not already exist
- MUST verify `modify` paths exist with the recorded base hash
- MUST call `command_available` for every command in the testing plan

### Step 4: Write an objection for every failure

- MUST write exactly one objection per failing review
- MUST give every objection exactly one support: `error`, `failure_analysis`, `compatible_evaluation`, or `supported_fact_reference`
- MUST set every objection's state to `await_user_approval`
- MUST NOT resolve, withdraw, or work around any objection

### Step 5: Recommend only what the reviews support

- MUST recommend `ACCEPTED_FOR_BUILD` only when every review is `valid` and there are no objections
- MUST NOT write a positive recommendation when any review has findings

## Output

`AuditFindings` — list of objections and review results. Not a terminal workflow state. Final Review consumes this alongside the package.

## Reviews

| ID | Review | Tool | Expected |
|---|---|---|---|
| A-1 | Package hash matches the authorization record | `sha256` | equal |
| A-2 | P-1 through P-5 on read-only connection | `sql_query` | empty |
| A-3 | Path claims hold for every File Action | `path_allowed` | no mismatch |
| A-4 | Every testing-plan command exists | `command_available` | all found |
| A-5 | Every objection `support_ref` resolves to a stored row | `sql_query` | row found |
| A-6 | Objection without support or wrong state is rejected | `validate_schema` | rejected |
| A-7 | Seeded-defect package: every critical defect raises an objection | `run_seeded_defects` | all found |

## Examples

**Good:** `O-3: §14 lists src/chat.ts under create; the path exists (receipt R-12). failure_analysis FA-3.`
— Specific objection with one support type, one support_ref, citing a Receipt.

**Bad:** `Overall the package looks solid.`
— No review results cited. No objection support. Auditor reports review outcomes, not opinions.

**Bad:** Fixing a requirement statement to resolve an objection — Auditor never edits the package. Findings go to the owner.

## SDK Fit

Auditor is **tool-heavy, model-light, read-only**. It reruns SQL reviews, checks paths, verifies hashes. One `llm_step` for objection wording.

| Approach | Fit | Why |
|---|---|---|
| **Direct OpenAI-compatible API** (current project setup) | **Best** | SQL queries + `path_allowed` + `sha256` + one structured `llm_step` for objection text. No framework needed. |
| Strands Agents SDK | No benefit | No tool fan-out. Read-only linear checks. |
| LangChain / LangGraph | Overkill | No chain or graph — it's a checklist of SQL queries and path checks. |
| Anthropic Claude SDK (direct) | Works | Simple tool-use mapping. But Auditor barely uses the model. |

**Session pattern:** Stateless `query()` — Auditor reviews one package revision per run. No conversation state to maintain.

**Adversarial fork:** Use `fork_session(session_id, up_to_message_id)` to branch a session for seeded-defect evaluation — Auditor reviews the forked package independently, ensuring no context leakage from the original.

**allowed_tools:** `["Read", "Glob"]` — read-only file and DB access.

**Recommendation:** Keep on direct OpenAI-compatible calls. Auditor's independence is enforced by `extra='forbid'` on the input model and read-only DB connections — this is Pydantic + sqlite3, not a framework concern.

## Forbidden

- Edit the package, requirements, tests, or acceptance items
- Resolve or withdraw an objection
- Recommend `ACCEPTED_FOR_BUILD` while findings remain
- Use the Planner's private conversation history
- Write to the database (connection is read-only)
