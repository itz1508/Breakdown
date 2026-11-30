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

**Recommendation:** Builder MUST NOT use any model SDK. It is a deterministic file-mutation executor. The architecture doc (Section 9.7) explicitly states Builder does not generate code. Using direct Python (pathlib, hashlib, sqlite3) enforces this structurally.

## Forbidden

- Generate, revise, or edit file content
- Change architecture, requirements, tests, or acceptance items
- Add dependencies
- Execute commands, run tests, or use Git directly
- Expand scope beyond the authorized File Actions
- Deploy or modify anything outside `writable_paths`
