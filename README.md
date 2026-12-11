# Breakdown

Evidence-first building blocks for a planning-only Breakdown runtime. The current
phase ends at a validated `PlanningBundle`; it does not generate code or mutate a
repository.

## Current planning core

- **Planning contracts:** `workflow.planning` defines `PlanningRequest`,
  `PlanningRun`, `PlanProposal`, `SelectionDecision`, `Plan`, `Feature`,
  `ProjectStructure`, `ValidationReport`, and `PlanningBundle`.
- **Planning orchestration:** `workflow.planning.PlanningEngine` runs the two-step
  flow: generate a proposal first, then resume with an exact user decision.
- **Planning state:** `InMemoryPlanningRunStore` and `SQLitePlanningRunStore`
  persist exact proposal revisions for multi-turn continuation.
- **Planning summarization:** `agents.capabilities.planning.PlanningConversationSummarizer`
  produces planning-oriented summaries and rejects citations outside the selected
  snapshot.
- **Evaluation and research policy:** `StaticEvaluationSourceAdapter` retrieves
  existing evaluation context only, and `GapAwareResearchPolicy` skips or blocks
  research without executing external lookups.
- **Target-project inspection:** `FilesystemTargetProjectInspector` provides a
  read-only target snapshot when an explicit target root, identity, and revision are
  supplied.

## Reusable infrastructure

- **Repository reads:** `SQLReadFile` and `discovery.explorer.FilesExplorer` provide
  bounded, index-backed reads only.
- **Document extraction:** `extract_text` remains opt-in and bounded; document
  parsing never runs during indexing.
- **Verification:** `workflow.verification.CommandResult` captures measured command
  evidence; text like `pass` is not proof.
- **Session journaling:** `EventStore` and `SessionRunner` remain reusable provider
  plumbing. `provider_completed` is a provider-turn state, not proof of planning
  success.
- **Guarded chat runtime:** `system.guardrails.chat.execute_chat_request(...)`
  remains the endorsed application-facing runtime path for guarded or traced chat
  execution outside the planning flow.
- **Memory:** `system.memory.MemoryStore` remains an application-owned derived-data
  store with optimistic concurrency.

For the compact traced-runtime ownership split, see `observability/index.md`.
The MLflow tracing bridge for separate-root behavior remains available as a
legacy compatibility observer when a request explicitly needs that mode.

## Not in scope for this phase

- Repository mutation, patching, or code generation
- Task CRUD, task queues, or a runtime task-master model
- Fresh evaluator execution as part of planning
- Automatic external research without an explicit authorized adapter

Legacy task and mutation utilities may remain in the repository for compatibility,
but they are not part of the planning flow described here.

## Development

Requires Python 3.11+.

```powershell
# Windows PowerShell
& 'D:\Breakdown\scripts\setup_dev.ps1'

# Cross-platform Python
& 'D:\Breakdown\.venv\Scripts\python.exe' 'D:\Breakdown\scripts\setup_dev.py'
```

To run checks directly:

```powershell
& 'D:\Breakdown\.venv\Scripts\python.exe' -m pytest -q
& 'D:\Breakdown\.venv\Scripts\python.exe' -m ruff check 'D:\Breakdown'
& 'D:\Breakdown\.venv\Scripts\python.exe' -m pip check
```

Pytest uses the workspace-local `.test-tmp` fallback when the host temporary
directory is restricted.
