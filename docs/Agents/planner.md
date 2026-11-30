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

**Recommendation:** Keep on direct OpenAI-compatible calls. The gap-scan loop is a Python while loop, not a framework graph.

## Forbidden

- Execute commands or modify repository files
- Allocate canonical IDs or set package state
- Authorize Builder or calculate the approval digest
- Write vague acceptance wording ("should feel responsive")
- Add scope beyond accepted decisions and FACT records
