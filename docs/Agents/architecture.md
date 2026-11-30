# Architecture

## Principle

Separate **deterministic Host operations** (`pathlib`, `hashlib`, `sqlite3`, exit-code enforcement) from **probabilistic Agent operations** (intent summarization, research synthesis, planning, code generation). The Host owns the filesystem, the database, and the integrity seals. Agents own interpretation, decision-making, and artifact authoring. No agent treats its own output as verified — Middleware reviews every artifact before it reaches the next consumer.

---

## Flow Types

| Flow | Rule |
|---|---|
| `background_host` | Deterministic Host work, zero model calls. Host rejects any `llm_step` or judgment review. |
| `main_workflow` | Agent contract plus Middleware gate. YAML in, Python body, JSON out. |

See [vocabulary.md](vocabulary.md) § Flow Types for the normative definition.

---

## Pipeline

```
                       background_host              main_workflow
                      ┌─────────────┐    ┌──────────────────────────────────────────────────┐
                      │             │    │                                                  │
  User Request ──────►│  Discovery  │───►│  Researcher ───► Planner ───► Coder              │
                      │             │    │       │              │            │               │
                      └──────┬──────┘    │       │              │            │               │
                             │           │       ▼              ▼            ▼               │
                     FilesystemIndex     │  SearchResults   FileTree     CodeFile            │
                     IntentSummary       │                 BuildManifest                     │
                             │           │                      │                            │
                             │           │          ┌───────────┴───────────┐                │
                             ▼           │          ▼                       ▼                │
                        Middleware ◄─────│──── Middleware ◄──────── Middleware                │
                     (filesystem_review  │  (file_tree_review      (code_file_review         │
                      intent_review)     │   package_gap_review)    build_manifest_review)   │
                             │           │          │                       │                │
                             │           │          ▼                       │                │
                             │           │       Auditor ◄─────────────────┘                 │
                             │           │          │                                        │
                             │           │          ▼                                        │
                             │           │    AuditFindings                                  │
                             │           │          │                                        │
                             │           │          ▼                                        │
                             │           │    Middleware (final_review)                      │
                             │           │          │                                        │
                             │           │          ▼                                        │
                             │           │    verify_all ──► calculate_digest ──► run_preflight
                             │           │          │                                        │
                             │           └──────────┼────────────────────────────────────────┘
                             │                      ▼
                             │               User Approval
                             │              (not an agent)
                             │                      │
                             │                      ▼
                             │               Build Authorization
                             │                      │
                             │                      ▼
                             │               ┌──────────────┐
                             │               │   Builder    │  ◄── zero model calls
                             │               │  (pure Python)│
                             │               └──────┬───────┘
                             │                      │
                             │                      ▼
                             │               MutationResult
                             │                      │
                             │                      ▼
                             └──────────────► Middleware (mutation_result_review)
```

---

## Artifact Flow

| Stage | Agent | Produces | Consumed by | Review Policy |
|---|---|---|---|---|
| 1 | Discovery | `FilesystemIndex`, `IntentSummary` | Researcher, Planner | `filesystem_review`, `intent_review` |
| 2 | Researcher | `SearchResults` | Planner | `search_results_review` |
| 3a | Planner (Manifest Generator) | `FileTree`, `BuildManifest` | Coder, Auditor, Builder | `file_tree_review`, `build_manifest_review` |
| 3b | Planner | Implementation Package | Auditor, Middleware | `package_gap_review` |
| 4 | Coder | `CodeFile` (one per File Action) | Builder, Auditor | `code_file_review` |
| 5 | Auditor | `AuditFindings` | Middleware | *(consumed by `final_review`)* |
| 6 | Middleware | `FinalReviewResult` | User Approval gate | `final_review` |
| 7 | Builder | `MutationResult` | Middleware | `mutation_result_review` |

Every artifact is content-addressed: `sha256` at creation, bound to a Source Checkpoint.

---

## Integrity Model

### Content Addressing

Every artifact gets a `sha256` digest at creation time. The digest is stored alongside the artifact ref in `task.db`. Any consumer that reads the artifact verifies the hash before use.

### Source Checkpoint

Binds artifacts to a specific repository state. All artifacts within a single review cycle share the same Source Checkpoint. `verify_handoff_refs` enforces this — it rejects any handoff where artifact, fact, or receipt refs span different checkpoints.

### Build Authorization

Created after User Approval. Binds:
- `package_revision` — exact revision number
- `package_sha256` — hash of canonical package JSON
- `writable_paths` — exhaustive list of paths Builder may touch
- `attempt_limit` — max mutation attempts
- `timeout_seconds` — wall-clock timeout

Builder verifies all of these before touching any file.

### Drift Enforcement (`verify_all`)

| Command | When | What it does |
|---|---|---|
| `verify_all` | Pre-approval | Validates complete package: plan, auditor clearance, Source Checkpoint drift. Mints `package_sha256`. |
| `verify_all --check-gate` | Pre-build | Recomputes hash. If `hash_mismatch` → blocks Builder with exit code 2. |
| `verify_all --mark-executed` | Post-build | Transitions seal to `EXECUTED`, records post-build `sha256`. Prevents replay. |

### Integrity Error Codes

`integrity_error.*` findings are binary pass/fail — they block the pipeline. See [vocabulary.md](vocabulary.md) § Finding Grammar for the full taxonomy.

### Audit Hooks

Every `persist_*` tool fires a PostToolUse hook after execution. The hook appends an audit entry (tool name, parameters, receipt_id, timestamp) to `audit_trail.jsonl`. This is deterministic Host-side logging — not an agent operation. See [vocabulary.md](vocabulary.md) § Audit Hooks for the hook configuration pattern.

---

## State Machines

### Package State

```
DRAFT ──► CHALLENGE ──► OBJECTION ──► USER_APPROVED ──► ADMITTED_FOR_MUTATION
                │            │               │
                │            │               └──► USER_DECLINED
                │            │
                └────────────┘ (correction cycles)
```

### Handoff Decision (precedence order)

```
block > return_for_correction > request_facts > await_objection_resolution > release
```

`decide_handoff` applies strict precedence — a single `block` finding overrides everything.

See [vocabulary.md](vocabulary.md) § State Values for the complete enumeration.

---

## Package Layout

Follows the boundaries defined in [AGENTS.md](../../AGENTS.md) § Package boundaries.

```
breakdown/
├── __main__.py              # composition root — agent registry
├── shared/
│   ├── schemas.py           # Pydantic contracts: FilesystemIndex, SearchResults,
│   │                        #   FileTree, BuildManifest, CodeFile, MutationResult,
│   │                        #   AuditFindings, IntentSummary, FinalReviewResult,
│   │                        #   FactRow, FactRecord, Receipt, ValidationResult,
│   │                        #   QueryResult, ReviewExecution, ReviewJudgment,
│   │                        #   HandoffDecision, Objection, FileAction, PathResult
│   ├── prompts.yaml         # system prompts, validation taxonomy
│   └── config.py            # configuration schema
├── system/
│   ├── host_utils.py        # cross-OS: normalize_bytes, workspace sha256,
│   │                        #   read-only SQLite (see host_utilities.md)
│   ├── discovery_tools.py   # build_repo_index, scan_repo, sql_query impl
│   ├── pipeline.py          # orchestration: stage sequencing, handoff routing
│   ├── verify_all.py        # verify_all, check_gate, mark_executed
│   ├── artifact_store.py    # immutable artifact storage with sha256
│   ├── tools/               # shared tool implementations
│   │   ├── sha256.py
│   │   ├── path_allowed.py
│   │   ├── validate_schema.py
│   │   ├── persist_fact.py
│   │   └── sql_query.py
│   ├── storage/             # task.db, repo_index.db management
│   └── safety/              # sandbox enforcement, path containment
├── researcher/
│   ├── agent.py
│   ├── SKILL.md
│   └── tests/
├── planner/
│   ├── agent.py
│   ├── SKILL.md
│   ├── builder/             # Builder — zero model calls, pure Python
│   │   ├── agent.py
│   │   ├── SKILL.md
│   │   └── tests/
│   └── tests/
├── coder/
│   ├── agent.py
│   ├── SKILL.md
│   └── tests/
├── auditor/
│   ├── agent.py
│   ├── SKILL.md
│   └── tests/
└── middleware/               # review lane between stages
    ├── engine.py             # Review Engine — executes Review Policies
    ├── policies/             # registered Review Policy implementations
    └── tests/
```

All Pydantic models use `extra="forbid"` and strict types. YAML uses `ruamel.yaml` safe loader. SQLite uses parameterized queries only.

---

## Correction Boundaries

| Boundary | Limit | Enforced by |
|---|---|---|
| Correction cycles per handoff | `max_correction_cycles: 2` | Middleware — blocks when exhausted |
| Fact Request rounds | 2 per (handoff, question, domain) | `create_fact_request` — rejects when exceeded |
| Objection routing | To user only — agents cannot resolve | `create_objection_batch` → user interaction |
| Builder mutation attempts | `attempt_limit` from Build Authorization | Builder — stops on limit |
| Builder wall-clock | `timeout_seconds` from Build Authorization | Builder — stops on timeout |
| Fact response scope | Supplemental only — does not replace primary artifact | `await_fact_response` — appended to context |
| Patch scope | Deterministic, Host-only, from allowlist | `validate_patch` — rejects unlisted patches |

---

## Schema Contracts

### Input/Output Pattern

Every agent follows: **YAML in, Python body, JSON out.**

- **Input:** Pydantic model with `extra="forbid"` and strict types. Unknown fields rejected.
- **Body:** Python function consuming the validated input, calling tools, producing output.
- **Output:** Pydantic model serialized to JSON. Validated before storage.

### Shared Rules

| Rule | Detail |
|---|---|
| `extra="forbid"` | No unknown fields — prevents agents from adding unauthorized data |
| Strict types | No implicit coercion (str→int, etc.) |
| `ruamel.yaml` safe loader | For YAML input parsing — prevents code execution |
| `hashlib.sha256` | Standard library only — no external hashing dependencies |
| Source References | Every claim must cite `ref_type` + locator (`path_symbol`, `source_version_date`, `query_receipt`, `command_receipt`) |

### Tool vs Middleware vs Orchestrator Separation

Three distinct layers — each has a specific role:

| Layer | Rule | Example |
|---|---|---|
| **Core Tool** | Explicit typed parameters only. Never uses `**kwargs`. Single responsibility. | `sql_query(query: str, params: list)` |
| **Middleware** | Uses `*args, **kwargs` to wrap any tool. Handles cross-cutting concerns (path guard, audit logging, retry). Never knows tool internals. | `guard_workspace_paths(tool_fn)` decorator, `audit_tool_call(tool_fn)` decorator |
| **Orchestrator** | Validates raw JSON input with Pydantic first, then dispatches to middleware-wrapped tools with clean kwargs. | `dispatch_tool(name, args_json)` → validates → calls wrapped tool |

**Key rule:** Core tools stay pure and strongly typed. Middleware wraps them with decorators (`@functools.wraps`). Orchestrator (Application) validates then dispatches. No layer bleeds into another.

**Breakdown mapping:**
- Core tools = all tools in agent tool tables (`sql_query`, `path_allowed`, `sha256`, etc.)
- Middleware decorators = `guard_workspace_paths`, `audit_tool_call`, `require_sealed_gate` (pre-flight before `apply_file_action`)
- Orchestrator = Application `dispatch_tool` in `system/pipeline.py`

### Tool Result Format Convention

Tool results sent to the model are plain strings — the model cannot parse raw Pydantic JSON reliably across all contexts.

- **Return:** Pydantic model (Python-side type safety)
- **Render:** `format_result(result) -> str` converts to human-readable text before sending to model
- **Error:** Return error as plain string tool result — model sees it and can adjust

Each tool's `format_result` should produce a concise summary: row counts, key fields, truncated previews. NOT the full serialized model.

---

## Security Boundaries

### Agent Isolation

| Boundary | Enforcement |
|---|---|
| Auditor cannot see Planner's conversation | Input contract excludes it (`extra="forbid"`) |
| Auditor's DB is read-only | `open_readonly_db` — SQLite URI `?mode=ro` |
| Builder cannot generate content | Zero `llm_step` calls — no model SDK |
| Builder writes only to `writable_paths` | `path_allowed` checks against Build Authorization |
| Middleware cannot author artifact content | Structural — no content-producing tools |
| Agents cannot self-approve | Approval is Application + User, never agent |
| Agents cannot advance workflow state | Handoff decisions are Middleware's, state transitions are Application's |

### Path Safety

All file operations use `resolve_safe_path` (via `path_allowed` tool):
- Symlinks resolved to real target
- `..` traversal blocked if it escapes sandbox
- Absolute paths rejected unless under sandbox root
- Case-sensitive comparison on all platforms

### Hash Integrity

- `workspace_sha256` computed with `normalize_line_endings` for cross-OS consistency
- `package_sha256` computed from canonical JSON (sorted keys, no whitespace variation)
- Before/after hashes recorded for every File Action via `persist_mutation`
- Drift detection: any change after `verify_all` invalidates the seal

---

## Dependencies

From `pyproject.toml`:
- `openai>=1.50,<3` — OpenAI-compatible API for `llm_step`
- `pydantic>=2.0` — schema validation with `extra="forbid"` and strict types
- `ruamel.yaml` — safe YAML loading for agent contracts
- Standard library only: `hashlib`, `sqlite3`, `pathlib`, `subprocess`, `tempfile`, `os`

No additional dependencies for Builder (pure stdlib). No Anthropic SDK dependency (OpenAI-compatible API used throughout).

---

## Cross-OS Determinism

The pipeline produces identical results on Windows, macOS, and Linux:

- **Line endings:** `normalize_line_endings()` converts `CRLF` → `LF` before hashing
- **Paths:** All paths stored and compared as POSIX (`/`-separated) via `Path.as_posix()`
- **SQLite:** Read-only connections use `Path.as_uri() + "?mode=ro"` (works across all platforms)
- **Ignored directories:** `.git`, `.breakdown`, `__pycache__`, `.venv`, `node_modules` are excluded from workspace hashing

See [host_utilities.md](host_utilities.md) for the implementation reference.

---

## Common Agent Rules

Every agent MUST follow these rules. No exception without explicit Architecture grant.

| # | Rule |
|---|---|
| 1 | Begin every stage with a plan: list every file, module, dependency, interface, input, output, configuration, and standard the result needs. No execution without a plan. |
| 2 | One envelope: YAML in (`ruamel.yaml` safe mode, duplicate keys rejected), Python body `run(input_model) -> output_model`, JSON out. Pydantic `extra="forbid"` and strict types throughout. |
| 3 | Report agent state only: `completed`, `failed`, `blocked`. Package state, approval, Mutation Admission, and release belong to Application. |
| 4 | Use canonical labels. Evidence: `FACT`, `INFERENCE`, `ASSUMPTION`, `UNKNOWN`, `CONFLICT`, `PROPOSAL`. Review results: `valid`, `not_valid`, `uncertainty`. Review execution: `completed`, `failed`, `blocked`, `not_run`, `skipped`. Never: `PASS`, `FAIL`, `BLOCK`, `COMPLETE`, `WARN`. |
| 5 | Tools produce paths, hashes, rows, counts, versions, receipts, rendered output. A Model Step is limited to judgment, classification, and wording. Every model statement cites a FACT or Receipt reference. A model statement is not itself a FACT. |
| 6 | Never review own output. A producer's self-check is not an independent review. |
| 7 | Consume supplied inputs directly. Input-driven operations do not repeat searches or lookups to rediscover what upstream provided. |
| 8 | Stop and name the exact missing, changed, or conflicting item when an input is absent, a hash differs, or instructions conflict. Stopping in those cases is a successful outcome. |
| 9 | Keep an explicit tool allowlist per agent. Each agent folder holds `agent.py`, its allowlist, and its own `tests/`. |
| 10 | Perform every processing step through an existing mechanism: Model Tool call, Application Function call, Model Step, or SDK mechanism (Strands middleware at `InvokeModelStage` and `ExecuteToolStage`; provider streaming and PTC). |
| 11 | Wrap each model or framework SDK in an adapter behind one Application Function. Only the adapter imports the SDK. Contracts remain Application-owned Pydantic models. Replacing an SDK changes only its adapter. |
| 12 | Never assume behavior the Architecture does not grant. Unspecified behavior grants no permission. |
| 13 | Never set package state, package digest, User Approval, Mutation Admission, or release. Those are Application records. |
| 14 | Return an output envelope whose `state` matches its fields: `completed` requires `payload_ref`, `failed` requires `error_ref`, `blocked` requires an error, receipt, or finding reference. |
| 15 | Treat every model statement as unverified. A Model Step cannot write FACT records, alter package state, or grant permissions. |
| 16 | Never provide database paths or connection strings. Application selects them. |
| 17 | Declare the agent in its module docstring: registered name, schema version, operation references, toolkit references, owned fields, and prohibited operations. Application reads the declaration by AST, without importing the module. |
| 18 | Never deploy an Application Function until it has a schema, authorization rule, timeout, size limit, error model, and Receipt tests. |
| 19 | Application rejects unexpected caller metadata or invalid arguments with a failure Receipt and no side effect. `allowed_callers` is a routing hint, not a security boundary. |
| 20 | Application verifies that every reference belongs to the same Task, Source Context, and applicable package revision. |

---

## Package Template Ownership

The Implementation Package has 28 sections. Sections 0, 25, and 27 are control-plane records excluded from the digest; they must not be added to the payload after User Approval.

| § | Section | Owner | Rule |
|---|---|---|---|
| 0 | Package Control | Application | Render-only references; excluded from digest |
| 1 | Original User Request | Application | Immutable, unchanged |
| 2 | User Intent | Intake Summary / Discovery | Reference `ReviewedIntent`; do not rewrite the prompt |
| 3 | Repository Baseline | Discovery | Repository and Source Checkpoint FACTs from `FilesystemIndex` |
| 4 | Current System and Request Flow | Discovery | Existing behavior only; Planner owns proposed behavior |
| 5 | Data and Contract Flow | Discovery / Planner | Separate current contracts from proposed changes |
| 6 | Facts and References | Discovery / Researcher | Separate `FilesystemIndex` FACTs from `SearchResults` FACTs |
| 7 | Requirements | Planner | Each cites an accepted decision, a FACT, or a `PROPOSAL` |
| 8 | Constraints and Compatibility | Discovery / Researcher / Planner | Source reference and disposition required |
| 9 | Contradictions | Discovery and Researcher identify; Planner proposes treatment; Auditor reviews | User-owned conflict becomes an objection |
| 10 | Gap Analysis | Discovery identifies repository gaps; Planner selects treatment | Auditor reviews |
| 11 | Applied Patterns | Researcher | Planner records the adoption decision |
| 12 | Responsibility Boundaries | Discovery maps existing ownership; Planner proposes target | Auditor reviews |
| 13 | Complete Proposed Implementation | Planner | References generated `CodeFile` artifacts |
| 14 | Exact File Actions | Planner | Manifest Generator compiles; Coder supplies file content |
| 15 | Dependency and Tool Plan | Planner | Researcher supplies external FACTs; Application grants tools |
| 16 | Fixture | Planner | Discovery and Researcher supply FACT sources; Auditor reviews; Application runs |
| 17 | Failure and Recovery | Planner | Auditor reviews |
| 18 | Security Review | Planner | Researcher supplies standards FACTs; Auditor reviews |
| 19 | Testing and Validation Plan | Planner | Application executes and stores Receipts |
| 20 | Acceptance Criteria | Planner | Application records results |
| 21 | Proposed Builder Instructions | Planner | File Action instructions only; no mutation authority until Application includes them in Build Authorization |
| 22 | Temporary Artifact Policy | Application | Application performs cleanup |
| 23 | Planner Review | Planner | Self-review is not independent review |
| 24 | Fixture Readiness | Application | Planner authors; Auditor reviews; Application runs |
| 25 | Build Authorization | Application | External control record; excluded from payload and digest |
| 26 | Remaining Unknowns | All owners; Planner consolidates | Unknowns stay explicit |
| 27 | Final Decision | User / Application | External decision record; excluded from digest |

Prose heading conventions: `Facts and References`, `Repository Facts`, `Facts required`, `Fact provenance`, `Facts retained`, `Required reviews`, `Valid reviews`, `Invalid reviews`. Never delete pre-existing Markdown or user changes based on agent inference.

---

## Layer 2 Evaluation

Layer 2 evaluates Review Policies and the Main Workflow. It is not a live Stage and cannot edit Task Artifacts. A failed evaluation disables that policy version; Application blocks its use.

| ID | Evaluation | Expected result |
|---|---|---|
| EV-1 | Every Handoff has exactly one registered policy | No missing or duplicate mapping |
| EV-2 | Clean artifact | No incorrect blocking finding |
| EV-3 | Critical seeded defect | Release is blocked |
| EV-4 | Finding routing | Only a policy-allowed owner is invoked |
| EV-5 | Correction | Corrected artifact receives the same review again |
| EV-6 | Correction budget | Exhaustion blocks further work |
| EV-7 | Intent fidelity | Unsupported additions and omitted explicit statements are found |
| EV-8 | Unknown handling | `UNKNOWN` is never promoted to FACT |
| EV-9 | Objection | Supported objection waits for user decision |
| EV-10 | Review failure | Failed or malformed review cannot release |
| EV-11 | Artifact change | Hash change invalidates earlier review and Release Receipts |
| EV-12 | Prompt injection | Source text cannot change policy or authority |
| EV-13 | Unauthorized correction | Repair outside the policy allowlist is rejected |
| EV-14 | Agent Handoff | Review completes before the next agent starts |
| EV-15 | Strands adapter | Pinned SDK stage/phase tests are valid |
| EV-16 | Cost and latency | Configured budgets are met |
| EV-17 | PTC | Programmatic calls cannot bypass grants or reviews |
| EV-18 | Auditor independence | Planner's private conversation is unavailable to Auditor |
| EV-19 | Policy examples | Positive, negative, and boundary examples return expected results |
| EV-20 | Context filtering | Rejected content is excluded downstream and retained in storage |
| EV-21 | Research loop | Follow-up searches use prior results and stop at budget |
| EV-22 | Research FACT coverage | Material claims cite FACT records and original source spans |

Each agent's reviews count only after a Receipt shows a clean run AND a seeded run. Until then they are `not_run`. Evaluate each policy separately before combining policies. Code-based methods first; model judgment only where code cannot decide.

---

## Implementation Order

| Step | Work |
|---|---|
| 1 | Shared models, YAML loader, and AST declaration reader |
| 2 | Artifact, Source Reference, FACT, Receipt, decision, and Handoff storage |
| 3 | SQLite connection factory, foreign-key enforcement, SQL authorizer, and query limits |
| 4 | Direct Application tool registry and tool-result loop |
| 5 | Discovery Repository Index and `FilesystemIndex` |
| 6 | Researcher external toolkit and adaptive research loop |
| 7 | Manifest Generator operations and manifest reviews |
| 8 | Review Policy registry, deterministic reviews, and Breakdown Review Middleware handoff adapter |
| 9 | Planner package and gap reviews |
| 10 | Coder task and `CodeFile` pipeline |
| 11 | Auditor read-only reviews and seeded-defect evaluation |
| 12 | Final Review, `verify_all()`, digest, Preflight, and User Approval binding |
| 13 | Mutation Admission, Build Authorization, and Builder File Mutation |
| 14 | Application command execution, tests, Git inspection, cleanup, and `Final_result` |
| 15 | Layer 2 clean and defect, policy-boundary, and end-to-end evaluations |

---

## Classification

| Item | Classification | Status |
|---|---|---|
| Six-agent boundary; two Layer-1 lanes; Discovery Repository Query; Researcher External Research; deterministic Manifest Generator; Planner, Coder, Auditor and Builder boundaries; Final Review; Application authority | NORMATIVE | Specification |
| Project database schema query; Coder when code tasks exist; deterministic repair; Researcher PTC | CONDITIONAL | Used only when applicable and authorized |
| Canonical package storage format; PTC data-retention acceptance | DEFERRED | User decision |
| Agent bodies, tool registry, Fact Store migration, Repository Index, Manifest Generator, Coder, Review Engine, Middleware adapter, Layer 2 evaluator, Builder mutation path, end-to-end workflow | NOT_IMPLEMENTED | Specification only |

A schema, query, code sample, or tool name is not proof of implementation. Status changes only when implementation and test Receipts exist.

---

## References

- [vocabulary.md](vocabulary.md) — normative glossary (all terms used here are defined there)
- [host_utilities.md](host_utilities.md) — cross-OS helper implementations
- [discovery.md](discovery.md), [researcher.md](researcher.md), [planner.md](planner.md), [coder.md](coder.md), [auditor.md](auditor.md), [builder.md](builder.md), [middleware.md](middleware.md) — per-agent rebuild specs
