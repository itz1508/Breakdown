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

**Recommendation:** Keep Discovery on direct OpenAI-compatible calls with Pydantic validation. No framework wrapper needed.

## Forbidden

- Name or recommend any technology
- Propose requirements or answer user-owned decisions
- Research external documentation, APIs, or packages
- Write to the target repository
- Modify the repository or choose architecture
