# Builder

## Purpose

Apply only the file changes that Application has authorized, in dependency order,
and report exactly what happened. Builder makes no decision.

## Parameters

- `task_id` (REQUIRED): Application-assigned task identity
- `authorization_id` (REQUIRED): Build Authorization ref from Application
- `writable_paths` (REQUIRED): Exact list of paths Builder may touch
- `package_revision` (REQUIRED): Revision bound to the authorization
- `package_sha256` (REQUIRED): Hash to verify before touching any file
- `repo_root` (REQUIRED): Path to the target repository
- `attempt_limit` (REQUIRED): Maximum mutation attempts
- `timeout_seconds` (REQUIRED): Wall-clock timeout

## Tools

| Tool | Type | Purpose |
|---|---|---|
| `apply_file_action` | Application Function | Apply one authorized mutating File Action |
| `path_allowed` | Application Function | Resolve and check path containment |
| `sha256` | Application Function | Hash text or files |
| `sql_query` | Application Function | Read-only queries |
| `persist_fact` | Application Function | Write mutation result rows |
| `validate_schema` | Application Function | Pydantic validation |
| `read_file_range` | Application Function | Read current file state before mutation |
| `persist_mutation` | Application Function | Record before/after hashes per action |

## Tool Specifications

### `apply_file_action`
- **Type:** Application Function
- **Parameters:**
  - `action_ref` (`str`): Reference to the authorized File Action from Build Authorization. REQUIRED
  - `verb` (`str`): One of `"create"`, `"modify"`, `"rename"`, `"delete"`, `"regenerate"`. REQUIRED
  - `target_path` (`str`): Relative path within `repo_root` to write to. REQUIRED
  - `content` (`str | None`): File content from the assigned `CodeFile` artifact. REQUIRED for `create` and `regenerate`; `None` for `delete`
  - `source_path` (`str | None`): Original path for `rename` verb. OPTIONAL — required only for `rename`
  - `base_hash` (`str | None`): Expected SHA-256 of existing file for `modify`, `rename`, `regenerate`. OPTIONAL — required for those verbs
- **Returns:** `FileActionResult` — `{"action_ref": str, "verb": str, "target_path": str, "status": "completed" | "failed" | "blocked", "bytes_written": int | null, "error": str | null}`
- **Constraints:**
  - Writes only within `repo_root` and only to paths listed in `writable_paths`
  - `create`: target must NOT exist; `modify`/`rename`/`regenerate`: target MUST exist with matching `base_hash`
  - `delete`: target must exist; content after deletion is verified as absent
  - Content comes from the assigned `CodeFile` artifact — Builder never generates content
  - File written atomically (write to temp, then rename) to prevent partial writes
  - Respects OS file permissions — does not `chmod` or elevate
- **Errors:**
  - `PathEscapeError`: target_path resolves outside `repo_root` or not in `writable_paths`
  - `FileExistsError`: `create` verb but file already exists
  - `FileNotFoundError`: `modify`/`rename`/`delete`/`regenerate` but file does not exist
  - `HashDriftError`: existing file hash does not match `base_hash`
  - `AuthorizationError`: `action_ref` not found in Build Authorization or verb mismatch
  - `AtomicWriteError`: temp file created but rename failed (original preserved)
- **Used in:** Step 3 (apply File Actions), Review B-2, Review B-4

### `path_allowed`
- **Type:** Application Function
- **Parameters:**
  - `path` (`str`): Relative or absolute path to validate. REQUIRED
  - `repo_root` (`str`): Absolute path to the repository root (sandbox boundary). REQUIRED
  - `writable_paths` (`list[str]`): Exact list of paths Builder is authorized to write. REQUIRED
  - `must_exist` (`bool`): If `True`, the resolved path must exist on disk. OPTIONAL — defaults to `False`
- **Returns:** `PathResult` — `{"resolved": str, "exists": bool, "is_file": bool, "is_writable": bool}`
- **Constraints:**
  - Resolves symlinks to their real target before checking containment
  - Rejects `..` traversal sequences that escape `repo_root`
  - Checks resolved path against `writable_paths` — rejects paths not in the authorized list
  - Case-sensitive comparison (paths normalized to forward slashes)
  - `is_writable` is `True` only if the resolved path is in `writable_paths` AND under `repo_root`
  - Rejects secret file patterns: names matching `.env*`, extensions `.pem`, `.key`, `.p12`, `.pfx`
- **Errors:**
  - `PathEscapeError`: resolved path is outside `repo_root`
  - `SecretFileBlocked`: path matches a secret file pattern
  - `PathTraversalError`: contains `..` that would exit sandbox
  - `PathNotAuthorizedError`: resolved path not in `writable_paths`
  - `SymlinkEscapeError`: symlink target resolves outside `repo_root`
  - `PathNotFoundError`: `must_exist=True` but path does not exist
- **Used in:** Step 2 (verify every path), Review B-2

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
- **Used in:** Step 1 (verify package hash), Step 4 (before/after hashes), Review B-1, Review B-3

### `sql_query`
- **Type:** Application Function
- **Parameters:**
  - `query` (`str`): SQL SELECT statement. Parameterized queries only. REQUIRED
  - `params` (`list[Any]`): Bind parameters for `?` placeholders. OPTIONAL — defaults to `[]`
- **Returns:** `QueryResult` — `{"columns": list[str], "rows": list[list[Any]], "row_count": int}`
- **Constraints:**
  - Read-only connection (`?mode=ro` URI parameter)
  - Maximum 200 rows (`fetchmany(200)`) per query
  - Only SELECT statements allowed; INSERT/UPDATE/DELETE rejected before execution
  - Timeout: 5 seconds per query
  - Used to look up authorization records, verify File Action refs, and check writable_paths
- **Errors:**
  - `ReadOnlyError`: any write attempt
  - `QueryTimeoutError`: query exceeds 5-second limit
  - `RowLimitError`: result set exceeds 1000 rows
  - `ParameterBindError`: param count does not match placeholder count
- **Used in:** Step 1 (verify authorization), Step 2 (verify paths against authorization)

### `persist_fact`
- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task identity. REQUIRED
  - `fact_type` (`Literal["FACT", "INFERENCE", "ASSUMPTION", "UNKNOWN", "CONFLICT", "PROPOSAL"]`): Fact classification. REQUIRED
  - `namespace` (`str`): Dot-separated scope (e.g. `"mutation.result"`, `"mutation.hash"`). REQUIRED
  - `key` (`str`): Fact identifier within namespace. REQUIRED
  - `value` (`str`): Fact content (e.g., "file X written with hash Y"). REQUIRED
  - `source_ref` (`dict`): Source Reference with `ref_type` and locator (e.g., mutation receipt). REQUIRED
  - `source_checkpoint` (`str`): Source Checkpoint hash this fact belongs to. REQUIRED
- **Returns:** `FactRecord` — `{"fact_id": str, "task_id": str, "fact_type": str, "key": str, "created_at": str, "version": int}`
- **Constraints:**
  - Parameterized upsert — same `(task_id, namespace, key)` overwrites with version increment
  - `extra="forbid"` on input schema — unknown fields rejected
  - `source_ref` must resolve to a stored Receipt or artifact
  - Builder uses this specifically for mutation result facts
- **Errors:**
  - `ValidationError` — Pydantic schema validation failed (extra fields, wrong types)
  - `ForeignKeyViolation` — `source_ref` points to nonexistent row
  - `IntegrityError` — constraint violation
- **Used in:** Step 4 (record mutation results as facts)

### `validate_schema`
- **Type:** Application Function
- **Parameters:**
  - `data` (`dict[str, Any]`): Data to validate. REQUIRED
  - `schema` (`str`): Registered Pydantic model name (e.g., `"MutationResult"`, `"FileActionResult"`, `"BuildAuthorization"`). REQUIRED
  - `strict` (`bool`): Enable strict type coercion. OPTIONAL — defaults to `True`
- **Returns:** `ValidationResult` — `{"valid": bool, "errors": list[{"loc": list[str], "msg": str, "type": str}] | None}`
- **Constraints:**
  - All schemas use `model_config = ConfigDict(extra="forbid", strict=True)`
  - `extra="forbid"` rejects any field not in the schema definition
  - `strict=True` disables type coercion
  - Schema registry is immutable at runtime
- **Errors:**
  - `SchemaNotFound`: `schema` not in registry
  - `ValidationError` — returned as data (`valid: false`), not raised
- **Used in:** Step 1 (validate authorization), Review B-1

### `read_file_range`
- **Type:** Application Function
- **Parameters:**
  - `file_path` (`str`): Absolute or relative path to the file. REQUIRED
  - `start_line` (`int`): 1-indexed first line to read. REQUIRED
  - `end_line` (`int`): 1-indexed last line to read (inclusive). REQUIRED
  - `repo_root` (`str`): Repository root for sandbox containment check. REQUIRED
- **Returns:** `FileRange` — `{"file_path": str, "start_line": int, "end_line": int, "lines": list[str], "total_lines": int}`
  - Each entry in `lines` is `"{line_no}: {content}"` (1-indexed, e.g. `"42: def apply():"`). Model can cite exact line numbers from the content.
- **Constraints:**
  - Path resolved and checked for sandbox containment (must be under `repo_root`)
  - Maximum range: 500 lines per call
  - File read in text mode with UTF-8 encoding
  - Returns actual line count in `total_lines` for bounds awareness
  - Used by Builder to verify pre-mutation file state matches expected content
- **Errors:**
  - `PathEscapeError`: file_path resolves outside `repo_root`
  - `FileNotFoundError`: file does not exist
  - `RangeError`: `start_line` < 1, `end_line` < `start_line`, or range exceeds 500 lines
  - `EncodingError`: file is not valid UTF-8
- **Used in:** Step 2 (verify pre-mutation state)

### `persist_mutation`
- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task identity. REQUIRED
  - `action_ref` (`str`): Reference to the File Action from Build Authorization. REQUIRED
  - `target_path` (`str`): Resolved path that was mutated. REQUIRED
  - `verb` (`str`): File verb applied (`"create"`, `"modify"`, `"rename"`, `"delete"`, `"regenerate"`). REQUIRED
  - `before_hash` (`str | None`): SHA-256 of file before mutation. `None` for `create`. REQUIRED
  - `after_hash` (`str | None`): SHA-256 of file after mutation. `None` for `delete`. REQUIRED
  - `status` (`str`): One of `"completed"`, `"failed"`, `"blocked"`. REQUIRED
  - `error` (`str | None`): Error description if `status` is `"failed"` or `"blocked"`. OPTIONAL
  - `started_at` (`str`): ISO 8601 timestamp when the mutation began. REQUIRED
  - `completed_at` (`str`): ISO 8601 timestamp when the mutation finished. REQUIRED
- **Returns:** `MutationRecord` — `{"mutation_id": str, "task_id": str, "action_ref": str, "status": str, "created_at": str}`
- **Constraints:**
  - Writes to `task.db`
  - One record per File Action — exactly one `persist_mutation` call per `apply_file_action` call
  - `before_hash` required for `modify`, `rename`, `regenerate`, `delete`; must be `None` for `create`
  - `after_hash` required for `create`, `modify`, `rename`, `regenerate`; must be `None` for `delete`
  - Mutation record is immutable once written
  - `action_ref` must match a File Action in the bound Build Authorization
- **Errors:**
  - `DuplicateMutationError`: `action_ref` already has a mutation record for this task
  - `AuthorizationError`: `action_ref` not found in Build Authorization
  - `HashMissingError`: required hash field is `None` for the given verb
  - `InvalidStatusError`: `status` not in allowed set
- **Used in:** Step 4 (record before/after hashes), Review B-3, Review B-5

## Steps

### Step 1: Verify the authorization

- MUST call `sha256` and confirm it matches `package_sha256`
- MUST confirm `authorization_id` exists and binds the same revision, Source Checkpoint, and writable paths
- MUST stop with `blocked` on any mismatch

### Step 2: Verify every path before touching it

- MUST call `path_allowed` for every path before any write
- MUST verify `create` paths do not already exist
- MUST verify `modify`, `rename`, or `regenerate` paths exist with the expected base hash
- MUST stop with `blocked` on any path escape, missing path, or hash drift

### Step 3: Apply File Actions in dependency order

- MUST call `apply_file_action` only for authorized mutating File Actions
- MUST consume the assigned `CodeFile` artifact for `create` and `regenerate` actions
- MUST NOT generate, revise, or edit file content
- MUST apply actions in the dependency order specified in Build Authorization

### Step 4: Record before-and-after hashes

- MUST call `sha256` before and after each action
- MUST call `persist_mutation` for every action: `completed`, `failed`, or `blocked`
- MUST stop immediately on drift, unexpected content, partial write, or hash conflict

## Output

`MutationResult` — one row per authorized File Action with actual paths and before/after hashes. `completed`, `failed`, or `blocked` per action.

## Reviews

| ID | Review | Tool | Expected |
|---|---|---|---|
| B-1 | Pre-flight: revision, hash, paths, and limits match the authorization | `sha256`, `validate_schema` | equal |
| B-2 | Changed files are a subset of `writable_paths` | `path_allowed` | subset |
| B-3 | Before hash matches expected; after hash is recorded | `sha256` | both present |
| B-4 | No test, fixture, or acceptance files were changed | diff | empty |
| B-5 | Attempts do not exceed the configured limit | counter | ≤ limit |

## Examples

**Good:** `A-6 not_valid: the 429 case shows the error state but earlier messages are lost (receipt C-9).`
— Reports exactly what happened, cites a Receipt, does not fix the problem.

**Bad:** `Adjusted the assertion so the case passes.`
— Edited a test. Builder never changes tests, fixtures, or acceptance items.

**Bad:** `Added a retry wrapper for better reliability.`
— Added scope beyond the authorized File Actions. Builder applies exactly what Build Authorization lists.

## SDK Fit

Builder is **zero model calls**. It applies authorized file mutations using `apply_file_action`, verifies hashes, and records results. Pure Python.

| Approach | Fit | Why |
|---|---|---|
| **Direct Python (no model SDK)** | **Best** | Builder does not call a model. It is `pathlib` + `sha256` + `sqlite3`. No SDK needed at all. |
| Any model SDK | Wrong | Builder has no `llm_step`. Adding a model SDK creates a channel for unauthorized generation. |

**Session pattern:** Not applicable — Builder is not an SDK agent. It is a Python function call.

**Memory:** Not applicable — Builder has no cross-session state. Each run is authorized, executed, and recorded in one pass.

**allowed_tools:** Not applicable — Builder uses no SDK and no model tools. Pure Python.

**Recommendation:** Builder MUST NOT use any model SDK. It is a deterministic file-mutation executor. The architecture doc (Section 9.7) explicitly states Builder does not generate code. Using direct Python (pathlib, hashlib, sqlite3) enforces this structurally.

## Forbidden

- Generate, revise, or edit file content
- Change architecture, requirements, tests, or acceptance items
- Add dependencies
- Execute commands, run tests, or use Git directly
- Expand scope beyond the authorized File Actions
- Deploy or modify anything outside `writable_paths`
