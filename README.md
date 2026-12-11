# Breakdown

Evidence-first summarization primitives for supplied text and selected conversations.

## Active product surface

- **Canonical summarization capability:** `agents.capabilities.summarization` owns the typed
  input contracts, prompt templates, provider-neutral model callable boundary, deterministic
  application-side validation, and result construction.
- **Supported source modes:** `SourceSummaryInput` accepts `selected_conversation` and
  `plain_text` inputs through `SourceSegment` records.
- **Required output behavior:** `SessionSummarizer.summarize_sources(...)` produces a concise
  `SourceSummary` that preserves source attribution, chronology, corrections, constraints,
  decisions, proposals, factual claims, conflicts, and open questions.
- **Source ownership:** the model returns only summary text, categorized items, and cited input
  segment ids. The application derives item ids, source labels (`text`, `chat`, `message`),
  source references, speaker roles, positions, identifiers, timestamps, and hashes from the
  validated input.
- **Structured-generation contract:** the provider-neutral callable receives a
  `StructuredGenerationRequest` containing both the prompt messages and the authoritative full
  JSON Schema for the requested draft contract.
- **Input bounds:** source summarization rejects input before model invocation when it exceeds the
  configured segment-count, per-segment content, or total serialized-input limits. The default
  limits are 64 segments, 8,000 characters per segment, and 40,000 serialized characters total.
- **Repo-local event compaction:** the same summarization capability still supports event-range
  compaction through `SummaryInput` / `SessionSummary` for repository-local continuation flows.
- **Provider boundary:** summarization remains provider-neutral and uses an injected callable;
  Breakdown does not hardcode a model provider or claim live structured-generation proof without
  an authorized provider configuration.

## Distribution boundary

- **Default wheel:** packages only `agents`, `agents.capabilities`, and
  `agents.capabilities.summarization`.
- **Removed from the active product:** the planning lifecycle, planning CLI, planning schema,
  target-project snapshots, planning checkpoints, plan approval workflow, and planning bundle
  contract are no longer part of the shipped distribution.
- **Repo-local only:** `agents.workflow`, `discovery`, `observability`, `research`, `system`,
  and historical/demo material remain in the repository for local tests or reference work, but
  they are excluded from the default summarization wheel.

## Evaluation retrieval

- The inspected planning-era retrieval path read an authorized local JSON registry only; it did
  not read MLflow evaluation artifacts directly.
- No verified live MLflow-backed retrieval path exists in the active summarization product.
- Evaluation retrieval therefore remains outside the shipped core until a supported summarization
  caller and authorized data path are established.

## Repo-local workflow surfaces

- `agents.workflow.session_runner`, `agents.workflow.session_contracts`, and
  `agents.workflow.event_store` retain provider-session execution and journaling for repo-local
  tests.
- `agents.workflow.task_store` retains distinct receipt/token/finding persistence for
  `agents.tools.SQLWriteTool`.
- `agents.session` owns the command-execution evidence contract and bounded argv execution.
- `system.memory.store` remains the canonical revisioned memory store and is not merged with
  workflow receipts, event journals, or execution checkpoints.
- `system.guardrails.chat.execute_chat_request(...)` remains the endorsed repo-local chat runtime
  path outside the shipped summarization wheel.
- `observability/index.md` remains the active tracing reference for that chat runtime, including
  the legacy compatibility observer mode when a request explicitly needs it.

## Not in scope

- Planning proposals, planning bundles, or approval workflows
- Repository mutation, patching, or code generation
- Automatic external research
- MLflow-backed evaluation retrieval claims without a verified data path

## Development

Requires Python 3.11+.

```powershell
$env:UV_PROJECT_ENVIRONMENT = '.venv'
uv sync --locked --all-groups
& 'D:\Breakdown\scripts\setup_dev.ps1'
& 'D:\Breakdown\.venv\Scripts\python.exe' 'D:\Breakdown\scripts\setup_dev.py'
```

Direct checks:

```powershell
uv sync --locked --all-extras --all-groups
uv run --no-sync pytest -q
uv run --no-sync ruff check agents/capabilities/summarization agents/workflow agents discovery tests
```

Pytest uses the workspace-local `.test-tmp` fallback when the host temporary directory is
restricted.
