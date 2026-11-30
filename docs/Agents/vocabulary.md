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
| `mcp_servers` | Dict of MCP server configs `{"name": {"command": ..., "args": [...]}}` | Discovery `scan_repo` subprocess server |
| `hooks` | PreToolUse / PostToolUse hook config | See Audit Hooks below |

### Managed Agent Definition (Anthropic API)

Agents created via `POST /v1/agents` or `ant apply <file>.md`. Required beta header: `managed-agents-2026-04-01`.

**YAML frontmatter schema** (`.md` agent definition files):

```yaml
---
name: Coding Assistant          # required
model: claude-opus-5-5          # required — string or model object
# model as object:
# model:
#   id: claude-opus-5-5
#   speed: standard | fast
#   effort: low | medium | high | xhigh | max
#   inference_geo: us | global
tools:
  - type: agent_toolset_20260401     # prebuilt toolset: bash, file ops, web, MCP
    default_config:
      permission_policy:
        type: always_allow           # always_allow | always_ask | auto
mcp_servers:
  - type: url
    name: github
    url: https://mcp.example.com/github
skills: []
multiagent:
  type: multiagent_20261001
  workflows: null                    # null = dynamic workflows enabled
  subagents:
    predefined_agents: []
description: Optional human-readable purpose string
metadata: {}                         # arbitrary key-value pairs for tracking
---

System prompt here (body of file)
```

API response adds: `id`, `type`, `version` (starts at 1), `created_at`, `updated_at`, `archived_at`.

`ant apply` writes the agent ID to `claude-lock.json` — commit this so re-applies update instead of creating a second agent.

**Update semantics:**

| Field | Behavior on update |
|---|---|
| `model`, `system`, `name`, `description` | Replaced with new value. `model` replaces object wholesale (no partial merge). |
| `tools`, `mcp_servers`, `skills` | Arrays replaced wholesale — omitting a field does NOT preserve it. |
| `metadata` | Merged at key level: include key to set/update, set key to `null` to delete. |
| `version` (optional) | Supply to enforce optimistic concurrency — 409 if agent not at that version. Omit for unconditional update. |
| No-op detection | Update that changes nothing does not increment version. |

**Agent lifecycle:**

| Operation | Behavior |
|---|---|
| Update | Increments version when config changes. |
| List versions | Full history via `GET /v1/agents/{id}/versions`. |
| Archive | `POST /v1/agents/{id}/archive` — permanent read-only. Existing sessions continue; new sessions blocked. |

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

### Managed Agent Permission Policies

Controls when server-executed tools run. Applies to `agent_toolset_20260401` and `mcp_toolset`. Does **not** apply to custom tools.

| Policy | Default for | Behavior |
|---|---|---|
| `always_allow` | `agent_toolset_20260401` | Tool executes automatically, no confirmation. |
| `always_ask` | `mcp_toolset` | Session pauses; waits for `user.tool_confirmation` before executing. |
| `auto` | (opt-in only) | Server evaluates each call: runs if safe, blocks if high-risk, pauses if indeterminate. |

**Configuration (YAML frontmatter or API):**
```yaml
tools:
  - type: agent_toolset_20260401
    default_config:
      permission_policy:
        type: auto           # toolset-level default
    configs:
      - name: bash
        permission_policy:
          type: always_ask   # per-tool override
```

**`auto` policy outcomes:**

| `evaluated_permission` | `reason_code` | Meaning |
|---|---|---|
| `allow` | — | Server judged call safe; tool ran automatically. |
| `ask` | `indeterminate` | Server reached no determination; session paused for client approval. |
| `deny` | `high_risk` | Server judged call high-risk; tool blocked. Client cannot override. |

**Tool use event fields** (`agent.tool_use` / `agent.mcp_tool_use`):
- `evaluated_permission`: `"allow"` | `"ask"` | `"deny"`
- `evaluation.type`: `"always_allow"` | `"always_ask"` | `"auto"`
- When `auto`: also `evaluation.evaluated_permission.type` + optional `evaluation.evaluated_permission.reason_code`

**Confirmation flow** (when `evaluated_permission = "ask"`):
1. Session emits `agent.tool_use` event with `evaluated_permission: "ask"`
2. Session pauses → `session.status_idle` with `stop_reason.type = "requires_action"` and `stop_reason.event_ids`
3. Client sends `user.tool_confirmation`: `{type, tool_use_id, result: "allow"|"deny", deny_message?}`
4. Session resumes; allowed tools run, denied tools receive error result with `deny_message`

**Custom tool flow** (no permission policy): `agent.custom_tool_use` → client executes → `user.custom_tool_result`.

### Audit Hooks

Hooks fire before or after tool execution. Configure in `ClaudeAgentOptions.hooks` or `.claude/settings.local.json`.

**PostToolUse** — fires after tool execution (audit trail):

| Hook matcher | Fires after | Breakdown use |
|---|---|---|
| `persist_fact` | Fact written to `task.db` | Append to audit log |
| `persist_mutation` | File Action applied | Append to mutation audit trail |
| `persist_result` | Review Result stored | Append to review audit trail |
| `store_code_file` | CodeFile stored | Append to artifact audit trail |

**PreToolUse** — fires before tool execution (validation gate):

| Hook matcher | Fires before | Breakdown use |
|---|---|---|
| `apply_file_action` | Builder writes a file | `validate_patch.sh` — verify content matches authorized File Action |
| `mcp__*__edit_*` | Any MCP edit tool | Reject if path outside sandbox, enforce constraints before write |

Pattern (in `ClaudeAgentOptions.hooks` or settings):
```python
"hooks": {
    "PostToolUse": [{"matcher": "persist_*", "hooks": [{"type": "command", "command": "audit_logger.py"}]}],
    "PreToolUse":  [{"matcher": "apply_file_action", "hooks": [{"type": "command", "command": "validate_patch.sh"}]}],
}
```

### Output Type Enforcement

Every agent declares `output_type` — a Pydantic model the SDK enforces as the agent's final output schema. The model MUST return valid schema or the run fails.

| Agent | `output_type` |
|---|---|
| Discovery | `FilesystemIndex` |
| Researcher | `SearchResults` |
| Planner | `ImplementationPackage` (contains FileTree, BuildManifest, File Actions) |
| Coder | `CodeFile` |
| Auditor | `AuditFindings` |
| Builder | `MutationResult` |
| Middleware | `HandoffDecision` or `FinalReviewResult` (depends on policy) |

### Guardrails (input/output validation with tripwire)

| Guardrail type | When | Tripwire behavior |
|---|---|---|
| `InputGuardrail` | Before agent processes input | `tripwire_triggered=True` → short-circuit, agent never runs |
| `OutputGuardrail` | After agent produces output | `tripwire_triggered=True` → output rejected, run fails |

Breakdown mapping:
- `integrity_error.*` findings → `InputGuardrail` with tripwire on hash mismatch
- `not_valid.*` findings → `OutputGuardrail` with tripwire on unsupported_addition, contradicts_fact, out_of_scope
- Builder pre-flight hash check → `InputGuardrail` with tripwire on `package_sha256` mismatch

### RunContext Dependency Injection

Shared parameters (`task_id`, `db_path`, `source_checkpoint`, `workspace_root`) are injected via typed context instead of passing to every tool:

```
@dataclass
class AgentContext:
    task_id: str
    db_path: Path
    source_checkpoint: str
    workspace_root: Path

# Tools receive context automatically:
async def sql_query(ctx: RunContext[AgentContext], query: str, params: list) -> QueryResult:
    conn = open_readonly_db(ctx.context.db_path)
    ...
```

### Tool Access Control

| Property | Purpose | Breakdown use |
|---|---|---|
| `needs_approval` | Pause run, return pending approval before executing | Builder's `apply_file_action` — Application verifies before each write |
| `is_enabled(ctx, agent) -> bool` | Hide tool from model at runtime | Middleware: hide `run_judgment` for deterministic-only policies. Hide `run_adversarial_review` for non-critical policies |
| `allowed_callers=["programmatic"]` | Restrict tool to programmatic calls only | `persist_mutation`, `persist_release_receipt` — only from verified code paths |
| `timeout` + `timeout_behavior` | Per-tool timeout with error handling | `web_fetch`: 30s `error_as_result`. `apply_file_action`: 60s `raise_exception` |

### Tool Namespaces

Group related tools for large toolkits. Combined with `ToolSearchTool()` for discovery.

| Namespace | Tools | Agent |
|---|---|---|
| `review` | `run_review`, `run_judgment`, `run_adversarial_review`, `run_gap_analysis` | Middleware |
| `persist` | `persist_result`, `persist_release_receipt`, `persist_fact` | Middleware, Discovery, Builder |
| `route` | `route_remediation`, `route_fact_request`, `decide_handoff` | Middleware |
| `verify` | `verify_handoff_refs`, `verify_all`, `validate_schema`, `validate_patch` | Middleware |

### Tracing

Structured observability for the audit trail.

| Concept | Purpose | Breakdown mapping |
|---|---|---|
| `trace(name, metadata)` | Top-level span for a full agent run | One trace per invocation, metadata: `task_id`, `source_checkpoint` |
| `span(name)` | Sub-span for a step or tool call | One span per Step. Tool calls auto-traced. |
| Receipt linkage | Immutable proof of operation | Receipts reference trace spans via `receipt_id` |

### Tool Error Convention

| Property | Options | Breakdown default |
|---|---|---|
| `failure_error_function` | Custom function returning error string to model | `"Error: {tool_name} failed — {reason}. Agent state: {blocked\|failed}."` |
| `timeout_behavior` | `"error_as_result"` (model sees timeout) or `"raise_exception"` (run stops) | `error_as_result` for recoverable (web_fetch, sql_query). `raise_exception` for critical (apply_file_action, persist_mutation). |

### Streaming Event Types (OpenAI Agents SDK)

Three event types emitted during `Runner.run_streamed()`:

| Event type | Payload | Use |
|---|---|---|
| `raw_response_event` | `event.data` = Responses API event (e.g. `ResponseTextDeltaEvent`). Access token: `event.data.delta` | Stream partial tokens to user |
| `run_item_stream_event` | `event.item.type` + `event.name` (see below) | Detect tool start/complete, messages |
| `agent_updated_stream_event` | `event.new_agent.name` | Detect handoff to new agent |

**`run_item_stream_event` names** (fixed vocabulary):

| `event.name` | Meaning |
|---|---|
| `tool_called` | Tool call generated (start) |
| `tool_output` | Tool call result (complete) |
| `tool_search_called` | Tool search invoked |
| `tool_search_output_created` | Tool search result ready |
| `message_output_created` | Text message output |
| `handoff_requested` | Handoff initiated — NOT also emitted as `tool_called` |
| `handoff_occured` | Handoff completed (note: intentionally misspelled in SDK) |
| `reasoning_item_created` | Reasoning block |
| `mcp_approval_requested` | MCP tool needs approval |

**`event.item.type` values:** `tool_call_item`, `tool_call_output_item`, `message_output_item`

**Tool call detection:**
- Start: `event.name == "tool_called"` and `event.item.type == "tool_call_item"`
- Complete: `event.name == "tool_output"` and `event.item.type == "tool_call_output_item"` → `event.item.output`

**Interruptions/approvals in stream:**
```
# After consuming stream, check for pending approvals:
if result.interruptions:
    state = result.to_state()
    for interruption in result.interruptions:
        state.approve(interruption)
    result = Runner.run_streamed(agent, state)
```

**Cancel/early exit:** `result.cancel(mode="after_turn")` lets current turn finish before stopping. Always call `result.cancel()` + `await events.aclose()` in `finally` block when breaking early.

### Function Tool Decorator — Full Parameters

```python
@tool(
    name_override="fetch_data",          # rename tool (default: function name)
    defer_loading=True,                   # hide until ToolSearchTool loads it
    timeout=2.0,                          # seconds (async only)
    timeout_behavior="error_as_result",   # or "raise_exception"
    failure_error_function=my_fn,         # None = re-raise as ModelBehaviorError/UserError
    strict_mode=False,                    # required for **kwargs tools
    allowed_callers=["programmatic"],     # or ["direct","programmatic"]
    use_docstring_info=True,              # False = skip docstring parsing
)
```

**`strict_mode=False`** required when tool uses `**kwargs`. Values arrive nested under the parameter name: `**scores: int` receives `{"scores": {"exam": 90}}`.

**`custom_output_extractor`** for nested agent-as-tool:
```
async def extract_json(run_result: RunResult) -> str:
    for item in reversed(run_result.new_items):
        if isinstance(item, ToolCallOutputItem) and item.output.strip().startswith("{"):
            return item.output.strip()
    return "{}"

nested_tool = sub_agent.as_tool(tool_name="get_data", custom_output_extractor=extract_json)
```

**`input_builder` + `parameters`** for structured nested agent input:
```
translator_tool = translator_agent.as_tool(
    parameters=TranslationInput,     # Pydantic model constrains what model must pass
    include_input_schema=True,       # injects full JSON Schema into nested run input
    input_builder=...,               # fully custom args → input mapping (overrides both above)
)
```
Default schema without `parameters`: `{"input": "..."}` (single string field).

**Tool return types** (beyond plain `str`):
- `ToolOutputImage` / `ToolOutputImageDict` — image content
- `ToolOutputFileContent` / `ToolOutputFileContentDict` — file content
- `ToolOutputText` / `ToolOutputTextDict` — text with metadata
- Pydantic model (programmatic callers only — schema-validated return)

### Retrieval (Vector Store Search)

For agents that need semantic search over documents (e.g. Researcher querying a fact corpus):

```python
results = client.vector_stores.search(
    vector_store_id="vs_123",
    query="natural language query",
    max_num_results=10,          # up to 50
    rewrite_query=True,          # let API rewrite query for better recall
    filters={                    # attribute filters (eq/ne/gt/gte/lt/lte/in/nin, and/or)
        "type": "eq", "key": "region", "value": "US"
    },
    ranking_options={
        "ranker": "auto",
        "score_threshold": 0.7,
        "hybrid_search": {"embedding_weight": 0.7, "text_weight": 0.3}
    }
)
```

Return schema per result item: `{file_id, filename, score, attributes, content: [{type: "text", text: "..."}]}`

Chunking on ingest: `max_chunk_size_tokens` (100–4096), `chunk_overlap_tokens` (≤ max/2).

**Breakdown use:** Researcher's `registry_lookup` and `web_fetch` are live tools; vector store search is an alternative for pre-indexed corpora (spec docs, internal wikis). Not a replacement for live search.

### Tool Description Standards

Four rules for high-quality tool descriptions. Vague descriptions cause wrong tool selection — this is the highest-leverage part of tool authoring.

| Rule | Detail |
|---|---|
| **3-4 sentences per tool** | Cover: what it does, when to use it (and when not to), what inputs determine its behavior, and what the output means. One sentence is not enough for a non-obvious tool. |
| **Include examples inline** | Put concrete example queries, paths, or values directly in the description string. Models use them as reference for argument construction. |
| **Consolidate related ops** | Group read/write/list variants under one tool with an `action` parameter rather than three separate tools. Reduces decision overhead for the model. |
| **High-signal output only** | Return only what the model needs to decide the next step. Suppress raw data, return summaries with counts and key fields. |

**Example — query tool with inline examples:**
```python
"description": (
    "Query Prometheus metrics using PromQL. "
    "Use this to investigate error rates, latency percentiles, and resource usage during an incident. "
    "Common queries: rate(http_requests_total{status='500'}[1m]) for error rate, "
    "db_connections_active for pool size, "
    "http_request_duration_milliseconds{quantile='0.99'} for P99 latency."
)
```

**Example — write tool with explicit constraint in description:**
```python
"description": (
    "Edit a configuration file to fix misconfigurations. "
    "ONLY use this for remediation after confirming the root cause. "
    "Restricted to files in the config/ directory. "
    "Provide exact old_value text to find and new_value text to replace it with."
)
```

**Aggregation pattern** (reduce round-trips):
Return multiple related metrics in one call. Use as the starting point for any investigation:
```python
"description": (
    "Get a comprehensive health summary for all services. "
    "Returns error rates, latency percentiles, and DB connection status in one call. "
    "Use this as the first tool in any incident investigation before drilling into specifics."
)
```

### Model Step Template

Every Model Step receives YAML rendered from this skeleton. Only the bracketed fields change between agents.

```yaml
agent: "{{agent}}"
one_sentence_job: "{{judgment, classification or wording only}}"
authority_order: [physical_source, accepted_user_decisions, package_revision, external_references, examples]
inputs:
  task_id: "{{task_id}}"
  package_revision: "{{revision_or_null}}"
  rows: "tool-returned rows as JSON; never pasted artifact text"
owned_fields: ["{{field}}"]
procedure: ["{{step}}"]
fact_rules:
  - every statement cites a fact_id or receipt_id from the rows above
  - unsupported material is labelled ASSUMPTION
  - new ideas are labelled PROPOSAL; disagreements are labelled CONFLICT
  - status words are limited to valid, not_valid, uncertainty, completed, failed, blocked, not_run, skipped
output_schema: "{{pydantic_model}}"
stop_conditions: ["{{stop}}"]
objection_rule: "An objection has exactly one support type and awaits the user. Never resolve one."
forbidden: ["{{forbidden_action}}"]
self_review: "Self-review is not independent review. Do not report it as one."
example: "{{one good and one bad, labelled as a test example, not a requirement}}"
```

**Why this structure:**
- `authority_order` settles conflicts by rule — physical source always beats model opinion
- `rows` come from tool calls, not pasted artifact text — prevents prompt staleness
- `owned_fields` are named explicitly — model cannot write what a tool derives
- `stop_conditions` are listed — models continue past missing input unless stopping is named as success
- `example` label prevents examples from becoming requirements

**Two-phase investigation pattern** (authorization boundary):
When a tool can both read and write, structure the workflow explicitly in the system prompt:
```
Phase 1 (read-only): Identify the root cause. Report your findings but do NOT apply any fixes yet.
Phase 2 (remediation): [issued as a separate query after human review] Based on your investigation, apply the fix.
```
This enforces human-in-the-loop authorization at the prompt boundary rather than relying on tool-level guards alone.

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
