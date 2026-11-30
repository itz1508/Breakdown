# Host Utilities

## Purpose

Cross-OS deterministic helpers shared by multiple agents. These are **not** agent tools — they are host-level implementation functions that agent tools call internally. All run in the `background_host` flow with zero model calls. Host rejects any model call or judgment review.

These functions solve one problem: identical behavior on Windows, macOS, and Linux. Without normalization, `sha256` produces different digests for the same file on different OSes, `path_allowed` accepts different path forms, and `sql_query` opens connections differently.

---

## Functions

### `normalize_line_endings`

Normalize CRLF to LF so all downstream hashing produces identical digests regardless of OS.

- **Parameters:**
  - `raw` (`bytes`): Raw file content read in binary mode. REQUIRED
- **Returns:** `bytes` — content with all `\r\n` sequences replaced by `\n`
- **Constraints:**
  - Pure function — no I/O, no side effects
  - Does NOT modify files on disk — operates on in-memory bytes only
  - Applied before every `sha256` hash computation on file content
  - Applied before writing `repo_index.db` content hashes
  - Lone `\r` (old Mac line endings) is left unchanged — only `\r\n` is normalized
- **Errors:**
  - None — this function cannot fail on valid `bytes` input

### `compute_workspace_sha256`

Content-addressed workspace hash. Produces identical SHA-256 on Windows, macOS, and Linux for the same file tree.

- **Parameters:**
  - `workspace_dir` (`Path`): Root directory of the workspace to hash. REQUIRED
  - `exclude_files` (`set[Path] | None`): Specific file paths to skip (absolute or relative to `workspace_dir`). OPTIONAL — defaults to `None`
- **Returns:** `str` — lowercase hex-encoded SHA-256 digest (64 characters)
- **Constraints:**
  - Traverses `workspace_dir` recursively with `Path.rglob("*")`
  - Sorts entries by `relative_to(workspace_dir).as_posix()` — POSIX path sorting ensures identical order across OSes
  - Skips directories in `EXCLUDED_DIRECTORIES` (see below)
  - Resolves `exclude_files` with `Path.resolve(strict=False)` before comparison
  - Directories hashed as: `b"DIR\x00" + posix_path.encode("utf-8") + b"\x00"`
  - Files hashed as: `b"FILE\x00" + posix_path.encode("utf-8") + b"\x00" + normalize_line_endings(content) + b"\x00"`
  - Returns the empty-input digest (`e3b0c44...`) if `workspace_dir` does not exist
  - Idempotent — same workspace state always produces the same digest
- **Errors:**
  - `PermissionError` if any file is unreadable — propagates to caller (do not silently skip)

### `EXCLUDED_DIRECTORIES`

Constant set of directory names skipped during workspace traversal and indexing.

```python
EXCLUDED_DIRECTORIES: frozenset[str] = frozenset({
    ".git",
    ".breakdown",
    "__pycache__",
    ".venv",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
    "dist",
    "build",
})
```

- Matched by directory name only (not full path) — any directory at any depth with a matching name is skipped
- Used by `compute_workspace_sha256` and `build_repo_index`
- Extensible per-project via `ignore_rules` parameter on `build_repo_index`

### `open_readonly_db`

Open a SQLite database in strict read-only URI mode. This is the implementation behind every `sql_query` tool's read-only enforcement.

- **Parameters:**
  - `db_path` (`Path`): Absolute path to the SQLite database file (e.g., `task.db`, `repo_index.db`). REQUIRED
- **Returns:** `sqlite3.Connection` — connection with `row_factory = sqlite3.Row`
- **Constraints:**
  - Opens via `Path.as_uri() + "?mode=ro"` — read-only enforced at the SQLite VFS level, not by application convention
  - Works identically on Windows (`file:///C:/...`), macOS, and Linux (`file:///home/...`)
  - Sets `row_factory = sqlite3.Row` for column-name access
  - Does NOT set journal mode or WAL — read-only connections inherit the existing journal
  - Caller is responsible for closing the connection
- **Errors:**
  - `sqlite3.OperationalError` if `db_path` does not exist or is not a valid SQLite database
  - `sqlite3.OperationalError` on any write attempt (INSERT/UPDATE/DELETE) — SQLite itself rejects it
  - `PermissionError` if the OS denies read access to the file

### `open_readwrite_db`

Open a SQLite database with write access. Used by `persist_fact`, `persist_mutation`, `persist_result`, and other write tools.

- **Parameters:**
  - `db_path` (`Path`): Absolute path to the SQLite database file. REQUIRED
  - `wal_mode` (`bool`): Enable WAL journal mode for concurrent readers. OPTIONAL — defaults to `True`
- **Returns:** `sqlite3.Connection` — connection with `row_factory = sqlite3.Row`
- **Constraints:**
  - Standard `sqlite3.connect(str(db_path))` — no URI mode restriction
  - Sets WAL mode by default (`PRAGMA journal_mode=WAL`) for concurrent read access during writes
  - Sets `PRAGMA foreign_keys=ON` for referential integrity
  - Caller is responsible for `commit()` and `close()`
- **Errors:**
  - `sqlite3.OperationalError` if `db_path` does not exist or is not a valid SQLite database
  - `sqlite3.IntegrityError` on constraint violations (foreign key, unique, NOT NULL)

### `resolve_safe_path`

Resolve a path to its real filesystem location, checking sandbox containment. This is the implementation behind every `path_allowed` tool call.

- **Parameters:**
  - `path` (`str`): Relative or absolute path to resolve. REQUIRED
  - `sandbox_root` (`Path`): The boundary directory (e.g., `repo_root`, `workspace_root`). REQUIRED
  - `must_exist` (`bool`): If `True`, the resolved path must exist on disk. OPTIONAL — defaults to `False`
- **Returns:** `SafePath` — `{"resolved": Path, "exists": bool, "is_file": bool, "is_dir": bool, "relative": str}`
  - `resolved`: absolute path after symlink resolution
  - `relative`: POSIX-normalized path relative to `sandbox_root`
- **Constraints:**
  - Resolves symlinks to their real target via `Path.resolve(strict=False)`
  - All path comparison uses resolved absolute paths — no string prefix matching
  - Rejects `..` traversal sequences that escape `sandbox_root`
  - Rejects absolute paths not under `sandbox_root`
  - Normalizes to forward slashes in `relative` field for cross-OS consistency
  - Case-sensitive comparison on all platforms (Windows included) — paths are normalized, not case-folded
- **Errors:**
  - `PathEscapeError`: resolved path is outside `sandbox_root`
  - `PathTraversalError`: contains `..` that would exit sandbox
  - `SymlinkEscapeError`: symlink target resolves outside `sandbox_root`
  - `PathNotFoundError`: `must_exist=True` but path does not exist

### `atomic_write_file`

Write a file atomically via temp file + rename. Prevents partial writes from corrupting `repo_index.db` or artifact files.

- **Parameters:**
  - `target_path` (`Path`): Final destination path. REQUIRED
  - `content` (`bytes`): Content to write. REQUIRED
  - `mode` (`int`): File permissions (octal). OPTIONAL — defaults to `0o644`
- **Returns:** `None`
- **Constraints:**
  - Writes to a temp file in the same directory as `target_path` (via `tempfile.NamedTemporaryFile(dir=target_path.parent, delete=False)`)
  - Renames via `os.replace()` — atomic on POSIX; on Windows, atomic only if same volume (guaranteed because temp is in same directory)
  - If the write or rename fails, the temp file is cleaned up
  - Does NOT normalize line endings — caller decides encoding
- **Errors:**
  - `PermissionError`: cannot write to the target directory
  - `OSError`: disk full or filesystem error during write

---

## Consumers

| Host function | Agent tools that call it | Agents |
|---|---|---|
| `normalize_line_endings` | `sha256`, `build_repo_index` | Discovery, Auditor, Builder, Middleware |
| `compute_workspace_sha256` | `build_repo_index` | Discovery |
| `EXCLUDED_DIRECTORIES` | `build_repo_index`, `compute_workspace_sha256` | Discovery |
| `open_readonly_db` | `sql_query` (all read-only instances) | Discovery, Researcher, Planner, Auditor, Builder, Middleware |
| `open_readwrite_db` | `persist_fact`, `persist_mutation`, `persist_result`, `persist_release_receipt` | Discovery, Builder, Middleware |
| `resolve_safe_path` | `path_allowed` | Discovery, Auditor, Builder |
| `atomic_write_file` | `build_repo_index`, `store_code_file`, `apply_file_action` | Discovery, Coder, Builder |

---

## Cross-OS Guarantees

| Concern | Normalization | Why |
|---|---|---|
| Line endings | CRLF → LF via `normalize_line_endings` before hashing | Windows creates CRLF; macOS/Linux create LF. Without normalization, `sha256` returns different digests for identical logical content. |
| Path separators | `Path.as_posix()` for all stored paths and sort keys | Windows uses `\`; POSIX uses `/`. Stored paths must be `/`-separated for identical index hashes. |
| Path comparison | `Path.resolve()` then absolute comparison | Symlinks, `..`, and relative paths differ across OS. Resolve first, compare resolved. |
| SQLite URI | `Path.as_uri() + "?mode=ro"` | `Path.as_uri()` produces `file:///C:/...` on Windows and `file:///home/...` on Linux — both are valid SQLite URIs. |
| File sort order | Sort by POSIX relative path (UTF-8) | Filesystem enumeration order varies by OS and filesystem. Explicit sort guarantees deterministic traversal. |
| Atomic writes | `tempfile` + `os.replace()` in same directory | `os.replace()` is atomic on POSIX. Same-directory temp guarantees same-volume on Windows. |
| Directory exclusion | Match by name, not path | `.git` at any depth is excluded. No OS-specific path matching needed. |

---

## Idempotency and Caching

`build_repo_index` uses `compute_workspace_sha256` as a cache key:

1. Compute `workspace_sha256` for the current workspace state
2. If `repo_index.db` exists and its stored `workspace_sha256` matches → reuse (skip rebuild)
3. If mismatch → rebuild atomically:
   - Write new index to temp file via `atomic_write_file`
   - `os.replace()` swaps it into place
   - Old index is gone; new index is immediately available
4. Source Checkpoint binds the index to a specific point in time — checkpoint change forces reindex regardless of `workspace_sha256`

This means:
- Repeated runs with no workspace changes are free (cache hit)
- Interrupted builds never leave a corrupt `repo_index.db` (atomic swap)
- Two agents cannot race on the same index (single-writer, `os.replace` is atomic)
