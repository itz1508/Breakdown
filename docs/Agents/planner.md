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
| `sql_read` | Application Function | Read-only queries against `task.db` |
| `gap_scan` | Application Function | SQL review queries that find missing provenance, orphans, unaccepted proposals |
| `dependency_resolve` | Application Function | pip dry-run resolver report |
| `render_package` | Application Function | Render package Markdown from rows |
| `validate` | Application Function | Pydantic validation |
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
| P-6 | Scan, fix, recheck Receipts exist; recheck is empty | `sql_read` | empty recheck |
| P-7 | Reader test: fresh agent answers 10 questions from the package alone | `llm_step` | 10 of 10 |
| P-8 | Acceptance statements are falsifiable by a command | `validate` | each names a command and expected result |

## Forbidden

- Execute commands or modify repository files
- Allocate canonical IDs or set package state
- Authorize Builder or calculate the approval digest
- Write vague acceptance wording ("should feel responsive")
- Add scope beyond accepted decisions and FACT records
