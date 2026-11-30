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

## Cross-OS Determinism

The pipeline produces identical results on Windows, macOS, and Linux:

- **Line endings:** `normalize_bytes()` converts `CRLF` → `LF` before hashing
- **Paths:** All paths stored and compared as POSIX (`/`-separated) via `Path.as_posix()`
- **SQLite:** Read-only connections use `Path.as_uri() + "?mode=ro"` (works across all platforms)
- **Ignored directories:** `.git`, `.breakdown`, `__pycache__`, `.venv`, `node_modules` are excluded from workspace hashing

See [host_utilities.md](host_utilities.md) for the implementation reference.

---

## References

- [vocabulary.md](vocabulary.md) — normative glossary (all terms used here are defined there)
- [host_utilities.md](host_utilities.md) — cross-OS helper implementations
- [discovery.md](discovery.md), [researcher.md](researcher.md), [planner.md](planner.md), [coder.md](coder.md), [auditor.md](auditor.md), [builder.md](builder.md), [middleware.md](middleware.md) — per-agent rebuild specs
