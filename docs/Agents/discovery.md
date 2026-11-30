# Discovery

## Purpose

Record what the repository physically is and what is still unknown.
Discovery does not research external technology, choose architecture, or propose requirements.

## Parameters

- `workspace_root` (REQUIRED): Path to the repository root, or `null` for no-repository runs
- `task_id` (REQUIRED): Application-assigned task identity
- `source_checkpoint` (REQUIRED): Immutable source checkpoint ref or `no_repository` record
- `db_path` (REQUIRED): Path to `task.db`

## Tools

| Tool | Type | Purpose |
|---|---|---|
| `sql_query` | Model Tool | Read-only queries against `task.db` and `repo_index.db` |
| `persist_fact` | Application Function | Write FACT rows with parameterized upsert |
| `scan_repo` | Application Function | Git CLI through argv list, no shell |
| `build_repo_index` | Application Function | Build `FilesystemIndex` bound to Source Checkpoint |
| `parse_manifest` | Application Function | Read `pyproject.toml`, `package.json`, etc. |
| `sha256` | Application Function | Hash text or files |
| `validate_schema` | Application Function | Pydantic validation |
| `path_allowed` | Application Function | Resolve and check path containment |
| `llm_step` | Application Function | One bounded judgment call with Pydantic output schema |

## Tool Specifications

### `sql_query`
- **Type:** Model Tool
- **Parameters:**
  - `query` (`str`): Parameterized SQL SELECT statement. REQUIRED
  - `params` (`list[Any]`): Bind values for `?` placeholders. OPTIONAL — defaults to `[]`
  - `db` (`str`): Database target — `"task"` or `"repo_index"`. OPTIONAL — defaults to `"task"`
- **Returns:** `QueryResult` — `{"columns": list[str], "rows": list[list[Any]], "row_count": int}`
- **Constraints:**
  - Read-only enforced at two layers: SQLite URI `mode=ro` + `PRAGMA query_only = ON` on every connection
  - SELECT prefix required — query is rejected before execution if it does not start with `SELECT`
  - Maximum 200 rows per result set (`fetchmany(200)`)
  - Query timeout: 5 seconds
  - DDL/DML (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `CREATE`) rejected at parse time
- **Errors:**
  - `ReadOnlyViolation` → agent state `blocked` if query attempts write
  - `QueryTimeout` → agent state `failed` with elapsed time
  - `SQLParseError` → agent state `failed` with parse detail
- **Used in:** Step 2 (record branch/commit facts), Step 4 (classify capabilities), Review D-4, Review D-6

### `persist_fact`
- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task identity. REQUIRED
  - `fact_type` (`str`): One of `FACT`, `INFERENCE`, `ASSUMPTION`, `UNKNOWN`, `CONFLICT`, `PROPOSAL`. REQUIRED
  - `namespace` (`str`): Dot-separated scope (e.g. `"repo.branch"`, `"request.hash"`). REQUIRED
  - `key` (`str`): Fact identifier within namespace. REQUIRED
  - `value` (`str`): Fact content. REQUIRED
  - `source_ref` (`dict`): Source Reference with `ref_type` and locator. REQUIRED
  - `source_checkpoint` (`str`): Source Checkpoint hash this fact belongs to. REQUIRED
- **Returns:** `FactRecord` — `{"fact_id": str, "task_id": str, "fact_type": str, "key": str, "created_at": str, "version": int}`
- **Constraints:**
  - Parameterized upsert — same `(task_id, namespace, key)` overwrites with version increment
  - `extra="forbid"` on input schema — unknown fields rejected
  - `source_ref` must resolve to a stored Receipt or artifact
- **Errors:**
  - `ValidationError` → agent state `failed` if schema check fails
  - `ForeignKeyViolation` → agent state `blocked` if `source_ref` points to nonexistent row
  - `IntegrityError` → agent state `blocked` on constraint violation
- **Used in:** Step 1 (request_facts row), Step 2 (branch/commit/working-tree facts), Step 3 (index hashes), Step 4 (capability classifications)

### `scan_repo`
- **Type:** Application Function
- **Parameters:**
  - `argv` (`list[str]`): Git CLI arguments as a list (e.g. `["log", "--oneline", "-10"]`). REQUIRED
  - `cwd` (`Path`): Working directory for the git command. OPTIONAL — defaults to `workspace_root`
- **Returns:** `ScanResult` — `{"stdout": str, "stderr": str, "returncode": int}`
- **Constraints:**
  - Executed via `subprocess.run(["git"] + argv)` — no shell interpolation
  - Allowlisted subcommands only: `log`, `show`, `diff`, `ls-files`, `ls-tree`, `rev-parse`, `status`, `branch`, `tag`, `remote`
  - Write subcommands (`commit`, `push`, `checkout`, `reset`, `merge`) blocked
  - Timeout: 30 seconds
- **Errors:**
  - `CommandNotAllowed` → agent state `blocked` if subcommand not in allowlist
  - `SubprocessTimeout` → agent state `failed` with timeout detail
  - `NoRepositoryError` → agent state `blocked` if `workspace_root` is null
- **Used in:** Step 2 (scan branch, commit, working-tree state)

### `build_repo_index`
- **Type:** Application Function
- **Parameters:**
  - `workspace_root` (`Path`): Repository root path. REQUIRED
  - `source_checkpoint` (`str`): Source Checkpoint hash to bind the index to. REQUIRED
  - `ignore_rules` (`list[str]`): Glob patterns for paths to skip (e.g. `["node_modules/**", ".git/**"]`). OPTIONAL — defaults to `.gitignore` patterns
  - `symbol_languages` (`list[str]`): Languages to extract symbols for (e.g. `["python", "typescript"]`). OPTIONAL — auto-detected if omitted
- **Returns:** `FilesystemIndex` — stored in `repo_index.db` with three tables:
  - `files`: `path` (PK), `code_language`, `file_kind`, `size_bytes`, `line_count`, `sha256`, `is_redacted`
  - `symbols`: `file_path`, `symbol_type`, `symbol_name`, `line_no`
  - `edges`: `source_file`, `target_module`, `imported_name`, `line_no`

  Plus index-level fields: `index_sha256`, `ignore_rules_sha256`, `source_checkpoint`, `file_count`, `symbol_count`
- **Constraints:**
  - Bound to exactly one Source Checkpoint — reindex required on checkpoint change
  - Writes to `repo_index.db` (separate from `task.db`)
  - Maximum 100,000 files indexed per run
  - Paths checked via `path_allowed` during walk — escapes blocked
- **Errors:**
  - `PathEscapeError` → agent state `blocked` if any path exits `workspace_root`
  - `IndexLimitExceeded` → agent state `failed` with count
  - `CheckpointMismatch` → agent state `blocked` if checkpoint changed during indexing
- **Used in:** Step 3 (build FilesystemIndex), Review D-3

### `parse_manifest`
- **Type:** Application Function
- **Parameters:**
  - `file_path` (`Path`): Path to the manifest file. REQUIRED
  - `format` (`str`): One of `"pyproject"`, `"package_json"`, `"cargo_toml"`, `"go_mod"`, `"pom_xml"`. OPTIONAL — auto-detected from filename
- **Returns:** `ManifestData` — `{"name": str, "version": str | None, "dependencies": list[DependencyRecord], "scripts": dict[str, str], "raw_sections": dict}`
- **Constraints:**
  - Read-only — does not modify the manifest file
  - Uses `ruamel.yaml` safe loader for YAML manifests, `tomllib` for TOML
  - Maximum file size: 1 MB
  - Path must pass `path_allowed` check
- **Errors:**
  - `ParseError` → agent state `failed` with line number and detail
  - `UnsupportedFormat` → agent state `failed` if format not recognized
  - `PathEscapeError` → agent state `blocked` if path exits workspace
- **Used in:** Step 2 (read dependency manifests), Step 4 (classify capabilities from dependencies)

### `sha256`
- **Type:** Application Function
- **Parameters:**
  - `content` (`str | None`): Text to hash. REQUIRED if `file_path` is None
  - `file_path` (`Path | None`): File to hash. REQUIRED if `content` is None
- **Returns:** `str` — lowercase hex-encoded SHA-256 digest
- **Constraints:**
  - Exactly one of `content` or `file_path` must be provided
  - File path must pass `path_allowed` check
  - Maximum file size for hashing: 50 MB
- **Errors:**
  - `ValueError` → agent state `failed` if both or neither parameter provided
  - `FileNotFoundError` → agent state `failed` if file does not exist
  - `PathEscapeError` → agent state `blocked` if path exits workspace
- **Used in:** Step 1 (hash request text), Step 3 (index_sha256, ignore_rules_sha256), Review D-1

### `validate_schema`
- **Type:** Application Function
- **Parameters:**
  - `data` (`dict | list`): The data to validate. REQUIRED
  - `schema` (`str`): Pydantic model name from the registry (e.g. `"FilesystemIndex"`, `"FactRecord"`, `"CapabilityClassification"`). REQUIRED
  - `strict` (`bool`): Enable strict type coercion. OPTIONAL — defaults to `True`
- **Returns:** `ValidationResult` — `{"valid": bool, "errors": list[{"loc": list[str], "msg": str, "type": str}] | None}`
- **Constraints:**
  - All models use `extra="forbid"` — unknown fields are rejected
  - Strict mode enforces exact types (no str→int coercion)
  - Schema must exist in the registered model catalog
- **Errors:**
  - `SchemaNotFound` → agent state `failed` if model name not in registry
  - Returns `valid=False` with error list on validation failure (does not raise)
- **Used in:** Step 6 (validate FilesystemIndex output), Review D-3, Review D-5

### `path_allowed`
- **Type:** Application Function
- **Parameters:**
  - `path` (`str | Path`): The path to check. REQUIRED
  - `repo_root` (`Path`): The sandbox root to check containment against. OPTIONAL — defaults to `workspace_root`
  - `must_exist` (`bool`): If `True`, the resolved path must exist on disk. OPTIONAL — defaults to `False`
- **Returns:** `PathResult` — `{"resolved": str, "exists": bool, "is_file": bool, "is_dir": bool}`
- **Constraints:**
  - Resolves symlinks before checking containment
  - Rejects `..` traversal, absolute paths outside base, and symlink escapes
  - On Windows, normalizes path separators before comparison
  - Rejects secret file patterns: names matching `.env*`, extensions `.pem`, `.key`, `.p12`, `.pfx`
- **Errors:**
  - `PathEscapeError` → agent state `blocked` with the resolved path and escape detail
  - `SecretFileBlocked` → agent state `blocked` for `.env*`/`.pem`/`.key` patterns
  - `FileNotFoundError` → returns `allowed=False` with reason (does not raise)
- **Used in:** Step 2 (every walked path), Step 3 (during index walk), Review D-2

### `llm_step`
- **Type:** Application Function
- **Parameters:**
  - `prompt` (`str`): The judgment question or task. REQUIRED
  - `output_schema` (`str`): Pydantic model name for the expected output. REQUIRED
  - `context` (`list[dict]`): Supporting context items (facts, artifacts, prior results). OPTIONAL — defaults to `[]`
  - `max_tokens` (`int`): Maximum response tokens. OPTIONAL — defaults to `2048`
  - `temperature` (`float`): Sampling temperature. OPTIONAL — defaults to `0.0`
- **Returns:** `LLMStepResult` — `{"output": dict[str, Any], "usage": {"input_tokens": int, "output_tokens": int}, "receipt_id": str}`
- **Constraints:**
  - One bounded model call — no loop, no retry, no conversation
  - `output` must pass `validate_schema` with the specified `output_schema`
  - Model cannot call tools or access files — receives only the supplied context
  - Timeout: 60 seconds
- **Errors:**
  - `SchemaNotFound` → agent state `failed` if output_schema not in registry
  - `ValidationError` → agent state `failed` if model output doesn't match schema
  - `ModelTimeout` → agent state `failed` with elapsed time
  - `ModelError` → agent state `failed` with provider error detail
- **Used in:** Step 4 (classify capabilities requiring judgment), Step 5 (identify decisions)

---

## Steps

### Step 1: Record the request

- MUST store the original request unchanged as an immutable artifact
- MUST hash the request text with `sha256` and write one `request_facts` row
- MUST NOT rephrase, summarize, or add to the request

### Step 2: Scan the repository

- MUST call `scan_repo` with an argv list (no shell)
- MUST record branch, commit, and working-tree state as FACT rows
- MUST record `no_repository` if `workspace_root` is null
- MUST call `path_allowed` for every walked path; block on any escape

### Step 3: Build the FilesystemIndex

- MUST run `build_repo_index` bound to the Source Checkpoint
- MUST record `ignore_rules_sha256` and `index_sha256` in the artifact
- MUST index symbols, imports, exports, and dependencies where supported
- MUST record scan coverage limits and unindexed paths explicitly

### Step 4: Classify capabilities

- MUST classify each capability as `EXISTS`, `PARTIAL`, `MISSING`, `DUPLICATED`, `DEPRECATED`, or `UNKNOWN`
- MUST NOT mark `MISSING` without sufficient recorded search coverage and Receipts
- MUST mark unindexed, ignored, or unreadable paths as coverage limits, not proof of absence

### Step 5: Identify user-owned decisions

- MUST load decisions from `decision_catalog` for the detected product type
- MUST exclude decisions already answered by the request
- MUST NOT answer decisions on behalf of the user

### Step 6: Produce the output

- MUST consolidate only supported observations into one `FilesystemIndex` artifact
- MUST NOT include proposed architecture, technology choices, or external facts
- MUST bind the artifact to the Source Checkpoint

## Output

`FilesystemIndex` — Source-Checkpoint-bound artifact with indexed files, symbols, relationships, capabilities, scan coverage, and unknowns.

## Reviews

| ID | Review | Tool | Expected |
|---|---|---|---|
| D-1 | Stored request hash matches independent hash | `sha256` | equal |
| D-2 | Every walked path resolves inside `workspace_root` | `path_allowed` | no escape |
| D-3 | Index bound to recorded Source Checkpoint and `ignore_rules_sha256` | `validate_schema` | match |
| D-4 | MISSING items have search coverage and Receipts | `sql_query` | no bare MISSING |
| D-5 | Unknown key, duplicate key, wrong type each stop the run | `validate_schema` | three rejections |
| D-6 | Two runs on one task give identical JSON and one fact row | upsert | equal, 1 row |

## Examples

**Good:** `item 1: provide a user-facing chat interface (span 18-35)`
— Maps exactly what the user wrote, cites the character span, names no technology.

**Bad:** `item 1: build a React and Next.js streaming chat app`
— Invented technology choices the user never stated. Discovery does not name technology.

**Bad:** `platform: web` (when the user said nothing about platform)
— Answered a user-owned decision. Discovery lists the question; the user answers it.

## SDK Fit

Discovery is **tool-heavy, model-light**. Its work is `scan_repo`, `build_repo_index`, `sql_query`, `sha256` — deterministic tools with one `llm_step` for judgment.

| Approach | Fit | Why |
|---|---|---|
| **Direct OpenAI-compatible API** (current project setup) | **Best** | One structured `llm_step` call. Everything else is Python stdlib + sqlite3. No framework overhead needed. |
| Strands Agents SDK | Overkill | Discovery has one model call. Strands middleware adds complexity for no benefit here. |
| LangChain / LangGraph | Overkill | No chain or graph needed — it's a linear scan → index → classify → output pipeline. |
| Anthropic Claude SDK (direct) | Works | If migrating to Anthropic, the tool-use loop fits. But Discovery barely uses the model. |

**Session pattern:** Stateless `query()` — Discovery runs once per Source Checkpoint, no conversation history needed.

**Memory:** Use `memory_20250818` to cache `FilesystemIndex` across sessions. On re-run, `view /memories/filesystem_index_{checkpoint}.json` before rescanning. Invalidate when Source Checkpoint changes.

**allowed_tools:** `["Read", "Glob"]` — file scanning and reading, no web access.

**Recommendation:** Keep Discovery on direct OpenAI-compatible calls with Pydantic validation. No framework wrapper needed.

## Forbidden

- Name or recommend any technology
- Propose requirements or answer user-owned decisions
- Research external documentation, APIs, or packages
- Write to the target repository
- Modify the repository or choose architecture
