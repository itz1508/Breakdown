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

## References

- [vocabulary.md](vocabulary.md) — normative glossary (all terms used here are defined there)
- [host_utilities.md](host_utilities.md) — cross-OS helper implementations
- [discovery.md](discovery.md), [researcher.md](researcher.md), [planner.md](planner.md), [coder.md](coder.md), [auditor.md](auditor.md), [builder.md](builder.md), [middleware.md](middleware.md) — per-agent rebuild specs
