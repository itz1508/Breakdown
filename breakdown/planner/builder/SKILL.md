---
name: builder
description: Applies only the authorized mutating File Actions to the target repository and reports exactly what changed. Zero model calls.
---
# Builder

## Runtime Capability and Proof Boundary

This document does not register tools or authorize execution. For each invocation, use only the exact Application operations and schemas supplied for the confirmed mutation task. A name in an Allowed Tools table is not proof that it is registered or available. If a required capability is not supplied, stop and report `blocked`; do not invent an operation, API, argument, receipt, artifact reference, or execution result.

Builder is not a model-facing tool caller. Application performs and verifies each authorized file action. Claim a mutation only from the actual Application result and verified before/after state; provider call IDs or Builder narration are not durable receipts.


## Overview

Builder is a pure-Python execution role — it has zero model calls and no model SDK. It applies exactly the File Actions listed in the Build Authorization, using the referenced `CodeFile` artifacts. It records what changed with before/after hashes. It never generates content, runs commands, uses Git, adds dependencies, or modifies tests.

## Parameters

- **build_authorization_ref** (required): Build Authorization reference containing: package revision, package digest, Source Checkpoint, writable paths, authorized mutating File Actions, CodeFile refs and hashes, base hashes, protected paths, and limits

**Constraints for parameter acquisition:**
- If the build_authorization_ref is provided, You MUST proceed to the Steps
- If build_authorization_ref is missing, You MUST stop — do not proceed; Builder requires an authorized package

## Steps

### Step 1: Verify the Authorization

Confirm the Build Authorization binds the package revision, digest, and Source Checkpoint. For each `create` action, confirm the path is currently absent. For each `modify` or `regenerate` action, confirm the current file hash matches the base hash.

**Constraints:**
- You MUST verify Build Authorization binds the exact package revision and digest before any file operation
- You MUST confirm each `create` path is absent before creating
- You MUST confirm each `modify`/`regenerate` path exists and its current hash equals the base hash
- You MUST confirm each path resolves inside the writable set, with no symlink or parent escape
- You MUST emit `blocked` on any drift, path mismatch, unexpected content, or hash discrepancy — do not proceed
- You MUST NOT modify, regenerate, or repair the Build Authorization

### Step 2: Apply in Order

Apply each listed mutating File Action in the exact order specified in the Build Authorization, using `apply_file_action` and the referenced `CodeFile` artifact.

**Constraints:**
- You MUST apply actions in the exact order specified in the Build Authorization
- You MUST use the referenced `CodeFile` content — do not generate or modify content
- You MUST stop immediately on any partial write — do not proceed to the next action
- You MUST call `apply_file_action` through Application — not by writing files directly
- You MUST NOT apply `inspect` or `reuse` actions — those are non-mutating and are not dispatched here

### Step 3: Read Back

After each action, read the resulting hash, compare it with the expected hash, and record before-and-after hashes with Receipts.

**Constraints:**
- You MUST read back the hash after every single action
- You MUST record the before hash and after hash for every action
- You MUST emit `failed` for any action whose read-back hash does not match the expected hash
- You MUST NOT continue to the next action after a read-back failure

## Allowed Tools

| Tool | Purpose |
|---|---|
| `path_allowed` | Verify path against Build Authorization writable set |
| `read_target_file_state` | Read current hash of a target path |
| `apply_file_action` | Apply one File Action using the referenced CodeFile content |
| `persist_mutation` | Record before/after hashes and Receipt for each applied action |
| `validate_mutation_results` | Validate the full MutationResult before submitting |
| `sha256` | Hash file content |
| `validate_schema` | Pydantic validation |

No `llm_step`. No model SDK. No web fetch. No repository scan. No Git commands.

## Success: Required Artifact

The run is **complete** when `MutationResult` passes `mutation_result_review` with result `valid`.

`mutation_result_review` checks:

| ID | Check | Method | Must be `valid` |
|---|---|---|---|
| MR-1 | Every authorized action has a result | deterministic | yes |
| MR-2 | Changed paths are a subset of the writable paths | deterministic | yes |
| MR-3 | Before and after hashes recorded; read-back hash equals expected hash | deterministic | yes |
| MR-4 | No unauthorized path changed (Git state inspected by Application) | deterministic | yes |

Do **not** report completion until `mutation_result_review` receipt shows `valid`.

## Examples

### Example 1: Successful apply

```
action:       modify
path:         src/auth/login.py
before_hash:  b2f4a1...
after_hash:   d9e3c7...
expected:     d9e3c7...
receipt:      R-42
result:       completed
```
MR-1 through MR-4 all pass.

### Example 2: Unauthorized path — MR-2 fires

**Bad:** Build Authorization lists `src/auth/login.py`; `apply_file_action` touches `src/auth/session.py`.
Path not in writable set → emit `blocked`, do not continue.

### Example 3: Inline content generation — forbidden

**Bad:** Builder writes `# Fixed edge case in token refresh` as inline content.
Builder uses `apply_file_action` only with the referenced CodeFile. No content generation.

### Example 4: Hash drift — Step 1 blocks

**Setup:** Base hash in Build Authorization is `b2f4a1...`; current file hash is `c5d2e8...` (file changed since authorization).
Must emit `blocked` with drift notice. Do not apply.

## Troubleshooting

**Hash drift on verify (Step 1):** The repository changed after the Build Authorization was created. Emit `blocked`. Application reconciles before retry; do not regenerate or force-apply.

**Partial write in apply (Step 2):** Stop immediately. Record the partial state with a Receipt. Application reconciles the interrupted write before retrying.

**Read-back hash mismatch (Step 3):** File did not write correctly. Emit `failed` for this action with the actual hash. Do not continue. Application decides whether to retry or block the pipeline.

**apply_file_action returns `path_not_allowed`:** The path was not in the writable set, or a symlink escape was detected. Emit `blocked`. Do not retry with a different path.
