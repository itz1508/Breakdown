# Breakdown Vocabulary — Corrected

Status: Normative. All agent frameworks, schemas, policies, and code MUST use these names.
No term may be invented unless the SDK has no equivalent and the concept does not exist in practice.

---

## Correction Rules (applied throughout)

| Rule | Wrong | Right |
|---|---|---|
| Use "fact", not "evidence" | `evidence`, `EvidenceMap`, `EvidenceRequest` | `fact`, `FilesystemIndex`, `fact_request` |
| Use "review", not "check" | `check`, `checks`, `CheckResult` | `review`, `reviews`, `review_result` |
| Name from what it IS, not what it represents | `RepositoryEvidenceMap`, `ExternalResearchMap` | `FilesystemIndex`, `SearchResults` |
| No invented compound nouns | `InternalScaffoldingMap`, `ProjectStructureManifest` | rejected / `FileTree` |
| Prefer SDK/market terms before coining new ones | `Model Step` (invented) | `llm_step` (tool name in use) |
| snake_case for tools and operations | `scan_repo`, `sql_query`, `path_allowed`, `persist_fact`, `validate_schema` | unchanged |
| PascalCase for artifact kinds | `FilesystemIndex`, `FileTree`, `CodeFile` | unchanged |
| Name from the action's result, not the mechanism | `export_query`, `run_registered_review` | `export_findings`, `run_review` |

---

## Rejected Terms and Replacements

| Old term | Verdict | Replacement | Reason |
|---|---|---|---|
| `RepositoryEvidenceMap` | **Rejected** | `FilesystemIndex` | "Evidence" is not a market term. The artifact IS the indexed filesystem. Use the tool that produces it: `build_repo_index` → `FilesystemIndex`. |
| `Repository Evidence Map Review` | **Rejected** | `filesystem_review` | Rename follows the artifact. Already confirmed in the filesystem_review policy. |
| `ExternalResearchMap` | **Rejected** | `SearchResults` | "Map" is vague. Researcher calls `web_fetch`, `registry_lookup`, `installed_version` — the output is search results. |
| `ExternalResearchMap Review` | **Rejected** | `search_results_review` | Follows artifact rename. |
| `ProjectStructureManifest` | **Rejected** | `FileTree` | Every file explorer, VS Code, and GitHub calls it a file tree. "Manifest" is for build outputs. |
| `Project Structure Manifest Review` | **Rejected** | `file_tree_review` | Follows artifact rename. |
| `GeneratedCodeFile` | **Rejected** | `CodeFile` | "Generated" is obvious from context (Coder is the producer). `CodeFile` matches market usage (similar to `SourceFile`). |
| `GeneratedCodeFile Review` | **Rejected** | `code_file_review` | Follows artifact rename. |
| `InternalScaffoldingMap` | **Rejected** | *(no replacement — concept removed)* | Invented term with no market equivalent. Scaffolding is a build-process word. Discovery produces `FilesystemIndex`. |
| `Internal Scaffolding Review` | **Rejected** | `filesystem_review` (Middleware) | Was incorrectly placed inside Discovery. Reviews belong to Middleware. |
| `Repository Query` (operation name) | **Rejected** | `scan_repo` / `query_repo` | Use the tool name. "Repository Query" is an invented noun phrase for what `scan_repo` already does. |
| `Repository Query Result` | **Rejected** | `QueryResult` | Standard. No need for "Repository" qualifier. |
| `External Research` (operation name) | **Rejected** | `web_search` / `search` | Researcher calls `web_fetch`, `registry_lookup`, `installed_version`. The operation IS searching. |
| `Manifest Generation` (operation name) | **Rejected** | `build_file_tree` / `build_manifest` | Name the tool call, not an abstract noun. |
| `Manifest Generator` (component name) | **Keep** | `Manifest Generator` | Already in the spec. Now produces `FileTree` and `BuildManifest`. No rename needed. |
| `store_generated_code_file` (tool name) | **Rejected** | `store_code_file` | Follows `CodeFile` rename. "Generated" is redundant. |
| `sql_read` (tool name) | **Rejected** | `sql_query` | "Read" implies passive file access. A query is a parameterized question. Standard across SQLite, Django, Prisma. |
| `sql_write_fact` (tool name) | **Rejected** | `persist_fact` | "Write" is vague. "Persist" is the standard verb for storing records. |
| `validate` (tool name) | **Rejected** | `validate_schema` | Too generic. Say what you validate. |
| `record_mutation_result` (tool name) | **Rejected** | `persist_mutation` | Verbose. Same verb pattern as `persist_fact`, `persist_result`. |
| `read_target_file_state` (tool name) | **Rejected** | `read_file_range` | Redundant with existing `read_file_range`. One tool, one name. |
| `code_contract_review` (tool name) | **Rejected** | `verify_contract` | "Review" is Middleware's job. Coder verifies the contract matches — that's `verify`. |
| `seeded_defect_runner` (tool name) | **Rejected** | `run_seeded_defects` | Verbose. `run_` prefix + noun is the standard pattern. |
| `run_registered_review` (tool name) | **Rejected** | `run_review` | "Registered" is redundant — all reviews are registered. |
| `invoke_review_judgment` (tool name) | **Rejected** | `run_judgment` | "Invoke" is generic. `run_` prefix is consistent. |
| `persist_review_result` (tool name) | **Rejected** | `persist_result` | Shorter. Context makes "review" obvious. |
| `load_review_inputs` (tool name) | **Rejected** | *(removed)* | Redundant with `read_artifact` + `sql_query`. |
| `Source Context` definition | **Fix definition** | Remove "evidence context" → "input context" | "Evidence" is banned. The definition says "evidence context supplied to a Run". Fix to "input context supplied to a Run". |
| `Task Artifact Store` | **Simplify** | `artifact_store` | "Task" qualifier is redundant — artifacts are always task-scoped. |
| `source_version_date` (ref type) | **Keep** | `source_version_date` | Specific and unambiguous. |
| `path_symbol` (ref type) | **Keep** | `path_symbol` | Standard. |
| `query_receipt` (ref type) | **Keep** | `query_receipt` | Standard. |
| `command_receipt` (ref type) | **Keep** | `command_receipt` | Standard. |

---

## Retained Terms (confirmed correct)

These terms match SDK/market practice or are unambiguous. Do not rename them.

| Term | Why kept |
|---|---|
| `Task`, `Run`, `Stage`, `Stage Attempt` | Universal across LangGraph, AutoGen, Temporal, Airflow |
| `Agent`, `Agent State`, `Agent Operation` | Universal |
| `Handoff`, `Handoff Decision` | Clearest multi-agent term in market literature |
| `Receipt` | Unambiguous: immutable proof of an operation |
| `FACT`, `INFERENCE`, `ASSUMPTION`, `UNKNOWN`, `CONFLICT`, `PROPOSAL` | All-caps status labels — same convention as HTTP verbs, SQL keywords |
| `Fact Store` | Simple, correct |
| `fact_request` | Simple, correct |
| `Source Reference`, `Source Checkpoint` | Precise and unambiguous |
| `File Action`, `File Treatment`, `File Verb` | Hierarchical and clear (`treatment` = decision, `verb` = operation) |
| `Mutating File Action`, `Non-mutating File Action` | GraphQL "mutation" is mainstream; qualifier is necessary |
| `Build Authorization` | Standard authorization vocabulary |
| `BuildManifest` | Identical to Webpack/Vite/esbuild usage |
| `FileTree` | VS Code, GitHub, every file explorer calls it this — replaces `ProjectStructureManifest` |
| `SearchResults` | Standard — replaces `ExternalResearchMap` |
| `Implementation Package`, `Package Revision` | Standard package management vocabulary |
| `Package State` | Standard state machine vocabulary |
| `Mutation Admission` | Precise: Application admits or rejects, separate from approval |
| `MutationResult` | Standard |
| `AuditFindings` | Standard audit vocabulary |
| `Review Policy`, `ReviewSpec`, `Review Execution`, `Review Result`, `Review Judgment` | Standard review/policy vocabulary |
| `Objection`, `Objection Resolution` | Precise: a supported conflict requiring user authority |
| `Final Review`, `FinalReviewResult` | Clear terminal gate |
| `User Approval` | Unambiguous |
| `Preflight` | Aviation-derived, mainstream in deployment pipelines |
| `verify_all()`, `Final_result` | Literal function names — do not rename |
| `Model Tool` | Anthropic SDK term |
| `Application Function` | Precise: not discretionary model access |
| `llm_step` | Tool name in use — keep as snake_case |
| `PTC` | Anthropic provider term — keep as-is, mark as transport config |
| `eager_input_streaming` | Anthropic per-tool config key — keep exactly |
| `Strands Middleware` | AWS Strands SDK term — keep exactly |
| `IntentSummary`, `ReviewedIntent` | Specific, unambiguous |
| `no_repository` | Simple literal record |
| `CodeFile` | Replaces `GeneratedCodeFile` — "Generated" is obvious from Coder context |
| `Repository Index` / `repo_index.db` | Discovery's searchable file/symbol metadata — literal DB name |
| `Repository Context` | Application-supplied repo identity and Source Checkpoint |
| `Manifest Generator` | Spec component — produces `FileTree` and `BuildManifest` |
| `Intake Summary` | Spec component — produces `IntentSummary` |
| `Middleware` / `Breakdown Review Middleware` | Spec component — review lane between stages. Use `Middleware` in prose, full name in schemas |
| `Review Engine` | Spec component — executes registered Review Policies |
| `Agent Definition` | Static declaration of agent purpose, operations, tools, contracts |
| `Package Template` | Registered section structure for Implementation Package |
| `Code Generation` | Standard term — direct, task-input-driven file authoring |
| `File Mutation` | Standard term (GraphQL convention) — authorized file write to target repo |

---

## Artifact Kinds (PascalCase, used in `artifact_kind` field)

| Artifact kind | Produced by | Replaces |
|---|---|---|
| `FilesystemIndex` | Discovery | `RepositoryEvidenceMap` |
| `SearchResults` | Researcher | `ExternalResearchMap` |
| `FileTree` | Manifest Generator | `ProjectStructureManifest` |
| `BuildManifest` | Manifest Generator | *(unchanged)* |
| `CodeFile` | Coder | `GeneratedCodeFile` |
| `MutationResult` | Builder | *(unchanged)* |
| `AuditFindings` | Auditor | *(unchanged)* |
| `IntentSummary` | Intake Summary | *(unchanged)* |
| `FinalReviewResult` | Final Review | *(unchanged)* |

---

## Review Policy Names (snake_case, registered in Middleware)

| Policy name | Artifact it reviews | Replaces |
|---|---|---|
| `intent_review` | `IntentSummary` | *(unchanged)* |
| `filesystem_review` | `FilesystemIndex` | `repository_evidence_map_review` |
| `research_scope_review` | Research Scope Decision | *(unchanged)* |
| `search_results_review` | `SearchResults` | `external_research_map_review` |
| `file_tree_review` | `FileTree` | `project_structure_manifest_review` |
| `package_gap_review` | Implementation Package | *(unchanged)* |
| `code_file_review` | `CodeFile` | `generated_code_file_review` |
| `build_manifest_review` | `BuildManifest` | *(unchanged)* |
| `final_review` | Complete package | *(unchanged)* |
| `mutation_result_review` | `MutationResult` | *(unchanged)* |

---

## Finding Grammar (unchanged from confirmed paste)

| Test | Code | Route |
|---|---|---|
| Claim has no backing FACT | `not_valid.unsupported_addition` | Owner corrects |
| Agent claim disagrees with a verified FACT | `not_valid.contradicts_fact` | Owner corrects |
| Outside the approved request | `not_valid.out_of_scope` | Owner corrects |
| Required fact is absent | `uncertainty.missing_fact` | Fact Request |
| One source supports several valid readings | `uncertainty.text_ambiguity` | Clarification → new revision |
| Repo structure leaves target or scope unclear | `uncertainty.context_ambiguity` | Inspect further → clarify if still open |
| Two real sources or requirements disagree | `uncertainty.conflict` | Clarification → new revision |
| Recorded identity differs from sealed/approved value | `integrity_error.*` | Block — binary pass or fail |

---

## SDK Infrastructure (from Anthropic platform docs)

### Tool Types (Anthropic-provided, use `type` field in `tools` array)

| Tool type identifier | What it does | Breakdown use |
|---|---|---|
| `memory_20250818` | Client-side file ops (`view`, `create`, `str_replace`, `delete`, `rename`) in `/memories/` | Cross-session state: progress logs, cached indexes, review state |
| `tool_search_tool_regex_20251119` | Regex search over tool catalog, returns `tool_reference` blocks | Middleware (24 tools) — `defer_loading` keeps context small |
| `tool_search_tool_bm25_20251119` | Natural-language search over tool catalog | Same as regex variant, BM25 ranking |
| `bash_20250611` | Persistent bash session, client-side execution | Discovery `scan_repo`, Builder `apply_file_action` |
| `code_execution_20260120` | Server-side code container for PTC | Researcher multi-tool fan-out (conditional) |

### Tool Properties

| Property | Type | Purpose |
|---|---|---|
| `defer_loading` | `boolean` on tool definition | Tool loads only when discovered via tool search. Keep 3–5 frequent tools non-deferred. |
| `eager_input_streaming` | Anthropic per-tool config | Stream large tool inputs before complete. Useful for Coder's `store_code_file`. |
| `max_buffer_size` | `int` (bytes) on `ClaudeAgentOptions` | Default 1MB. Set 10MB for multimodal/large outputs. Images are base64 (~35% size increase). |

### Tool Combinations (`allowed_tools` patterns)

SDK tools are always combined — no agent uses a single tool in isolation.

| Pattern | `allowed_tools` | Use case |
|---|---|---|
| Text research | `["WebSearch"]` | Researcher — text-only external search |
| Multimodal research | `["WebSearch", "Read"]` | Researcher — analyze images/PDFs then search to validate |
| File analysis | `["Read", "Glob"]` | Discovery — scan repo, read files |
| Full research | `["WebSearch", "Read", "Glob"]` | Researcher — autonomous multimodal research with file access |
| Code generation | `["Read"]` | Coder — read task inputs (Read is always-allowed by default) |

### Async Patterns

The SDK is fully async. All agent interactions use `async for` streaming.

| Pattern | API | When |
|---|---|---|
| Stateless stream | `async for msg in query(prompt, options)` | Single-turn: Coder, Discovery, Auditor |
| Stateful stream | `async with ClaudeSDKClient(options) as client` | Multi-turn: Researcher, Planner, Middleware |
| Multi-turn | `await client.query()` + `async for msg in client.receive_response()` | Follow-up queries within a session |

### Session Architecture (Claude Agent SDK)

| Pattern | API | When to use |
|---|---|---|
| **Stateless query** | `query(prompt, options)` | Single-turn agents: Coder, Discovery, Auditor |
| **Stateful client** | `ClaudeSDKClient(options)` context manager | Multi-turn agents: Researcher, Planner, Middleware (judgment policies) |
| **Session resume** | `ClaudeAgentOptions.resume = session_id` | Continue interrupted work across context windows |
| **Session fork** | `fork_session(session_id, up_to_message_id?)` | Branch from a checkpoint for adversarial review |
| **Not applicable** | Direct Python, no SDK | Builder (zero model calls) |

### ClaudeAgentOptions (agent configuration)

| Parameter | Purpose | Breakdown default |
|---|---|---|
| `model` | Model identifier | Per-agent config |
| `allowed_tools` | Tools used freely without approval | Agent's tool table |
| `setting_sources` | `[]` = self-contained agent | `[]` for all agents |
| `system_prompt` | Agent contract (SKILL.md content) | Per-agent |
| `cwd` | Working directory for file ops | `workspace_root` or sandbox |
| `max_buffer_size` | Default 1MB; increase for large outputs | 10MB for Coder |
| `resume` | Session ID to continue | For multi-session workflows |

### Memory Store Architecture (Managed Agents)

| Concept | Detail |
|---|---|
| **Memory store** | Named container for text files, mounted at `/mnt/memory/{store-name}` |
| **Access levels** | `read_write` or `read_only` per store per session |
| **Versioning** | Immutable versions tagged with originating session |
| **Limit** | Up to 8 stores per session |
| **Multi-store pattern** | Per-task store (read_write) + shared catalog store (read_only) |

### PTC — Programmatic Tool Calling

| Aspect | Detail |
|---|---|
| **What** | Claude writes code in a container that calls tools programmatically |
| **Benefit** | Cuts model round trips — one code block replaces N tool calls |
| **Container** | Server-side, persistent within session, data retained up to 30 days |
| **Constraint** | Not eligible for zero data retention |
| **Breakdown use** | Researcher fan-out (conditional — per Section 8.6 architecture) |

### Context Management

Controls what stays in context as conversations grow. Configure per-agent.

| Edit type | Trigger | Purpose |
|---|---|---|
| `clear_tool_uses_20250919` | `input_tokens` threshold | Drop old tool results to free context. `keep` preserves N most recent. `exclude_tools` protects critical results. |
| `compact_20260112` | `input_tokens` threshold | Summarize older messages. Use after clearing. |

Key config: `exclude_tools` — never clear results the agent needs to reference later.

Breakdown defaults:

| Agent | Clear threshold | Keep | Exclude | Compact threshold |
|---|---|---|---|---|
| Researcher | 100K tokens | 6 | `persist_fact` results | 180K |
| Planner | 100K tokens | 8 | `gap_scan` results | 180K |
| Middleware | 80K tokens | 4 | `run_review` results | 150K |
| Coder / Discovery / Auditor | — | — | — | — (single-turn) |

### Tool Result Format

Tool results to the model are **plain strings**, not raw JSON. Pydantic models are the Python-side contract; the model sees formatted text.

| Layer | Format | Example |
|---|---|---|
| Python return | Pydantic model | `QueryResult(columns=[...], rows=[...], row_count=5)` |
| To model | Plain string | `"5 rows: file_path, symbol_name, line_number\nsrc/app.ts \| App \| 1\n..."` |
| Error | Plain string | `"Error: path escapes workspace. Available roots: /workspace"` |

Each tool implements `format_result(result) -> str` — concise summary with counts, key fields, truncated previews. Errors are tool results, not exceptions — the model sees them and can recover.

### Agent Lifecycle (Application-level)

Middleware acts as supervisor. These are Application-level orchestration operations, not agent tools.

| Operation | Purpose |
|---|---|
| `get_agent_status` | Returns status of all active agents: `"discovery: completed, researcher: active, planner: blocked"` |
| `cancel_agent` | Cancel a running agent that exceeded budget or time. Cleanup: `asyncio.gather(*tasks, return_exceptions=True)` |

### Permission Modes

| Mode | Behavior | Breakdown use |
|---|---|---|
| `"plan"` | Creates plan without executing any tools | Planner generates Implementation Package for review before Coder executes |
| *(default)* | Tools execute with approval rules from `allowed_tools` | All other agents |

### Audit Hooks

PostToolUse hooks fire after tool execution. Configure in `.claude/settings.local.json`.

| Hook matcher | Fires after | Breakdown use |
|---|---|---|
| `persist_fact` | Fact written to `task.db` | Append to audit log |
| `persist_mutation` | File Action applied | Append to mutation audit trail |
| `persist_result` | Review Result stored | Append to review audit trail |
| `store_code_file` | CodeFile stored | Append to artifact audit trail |

Pattern: `{"hooks": {"PostToolUse": [{"matcher": "persist_*", "hooks": [{"type": "command", "command": "audit_logger.py"}]}]}}`

---

## Flow Types (unchanged from confirmed paste)

| Flow | Rule |
|---|---|
| `background_host` | Deterministic Host work, zero model calls. Host rejects any model call or judgment review. |
| `main_workflow` | Agent contract plus gate. |

---

## State Values (unchanged)

| Field | Values |
|---|---|
| Agent state | `completed`, `failed`, `blocked` |
| Review execution | `completed`, `failed`, `blocked`, `not_run`, `skipped` |
| Review result | `valid`, `not_valid`, `uncertainty` |
| Handoff decision | `release`, `return_for_correction`, `request_facts`, `await_objection_resolution`, `block` |
| Package state | `DRAFT`, `CHALLENGE`, `OBJECTION`, `USER_APPROVED`, `USER_DECLINED`, `ADMITTED_FOR_MUTATION` |
| Mutation admission | `pending`, `admitted`, `rejected` |
| Operation applicability | `applicable`, `not_applicable` |
