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
| `sql_read` | Application Function | Read-only queries against `task.db` |
| `scan_repo` | Application Function | Git CLI through argv list |
| `path_allowed` | Application Function | Resolve and check path containment |
| `command_available` | Application Function | Verify command exists in manifest or on PATH |
| `sha256` | Application Function | Hash text or files |
| `validate` | Application Function | Pydantic validation |
| `seeded_defect_runner` | Application Function | Run pytest over seeded-defect packages |
| `llm_step` | Application Function | One bounded judgment call for objection wording |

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
| A-2 | P-1 through P-5 on read-only connection | `sql_read` | empty |
| A-3 | Path claims hold for every File Action | `path_allowed` | no mismatch |
| A-4 | Every testing-plan command exists | `command_available` | all found |
| A-5 | Every objection `support_ref` resolves to a stored row | `sql_read` | row found |
| A-6 | Objection without support or wrong state is rejected | `validate` | rejected |
| A-7 | Seeded-defect package: every critical defect raises an objection | `seeded_defect_runner` | all found |

## Forbidden

- Edit the package, requirements, tests, or acceptance items
- Resolve or withdraw an objection
- Recommend `ACCEPTED_FOR_BUILD` while findings remain
- Use the Planner's private conversation history
- Write to the database (connection is read-only)
