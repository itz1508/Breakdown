# Breakdown — Current Target Architecture

**Target package:** `breakdown/`  
**Agent model:** five independent agent packages, with Builder nested under Planner's package path.

## 1. Operating boundaries

- The user supplies intent and makes the decisions that require user authority.
- `__main__.py` is the sole composition root and constructs the agent registry.
- Agents perform bounded work and return typed results and evidence. They do not own workflow progression, approvals, durable storage, or synchronization authority.
- `shared/` owns common models, base abstractions, configuration schema, and shared model-loop utilities.
- `system/runtime/` owns orchestration and lifecycle; `system/storage/` owns persistence; `system/tools/` owns canonical tools.
- `system/safety.py` owns safety enforcement; `system/memory.py` owns memory behavior.
- Each agent's `SKILL.md` is colocated with its implementation and is the canonical instruction source for that package.

## 2. Basic operation vocabulary

Use simple operation names before introducing implementation-specific identifiers.

| Operation | Meaning |
|---|---|
| `create()` | Construct a new artifact or structured output. |
| `exec()` | Begin or execute work. |
| `plan()` | Define work, steps, dependencies, and expected results; it does not execute the plan. |
| `discovery()` | Inspect available sources and identify existing files, capabilities, constraints, and gaps. |
| `read()` | Retrieve existing content or state without changing it. |
| `write()` | Persist or change content at an authorized destination. |

Keep the pairs distinct: `create()` constructs an artifact while `write()` persists it; `plan()` defines work while `exec()` performs it; `discovery()` investigates while `read()` retrieves specific content. These are conceptual operation names, not claims that six Python functions with these exact signatures already exist.

## 3. Async I/O contract

Use Python `asyncio` for network I/O and for operations that coordinate asynchronous work. Live model calls use `AsyncOpenAI` and are awaited directly; do not wrap an async client call in `asyncio.to_thread()`.

The Application exposes async workflow entrypoints `WorkflowEngine.astart_run()`, `WorkflowEngine.aadvance()`, `WorkflowEngine.arecord_decision()`, and `WorkflowEngine.acancel()`. The bot exposes `BreakdownBot.afrom_settings()`, `BreakdownBot.astream()`, `BreakdownBot.arun()`, `BreakdownBot.adecide()`, and `BreakdownBot.aget_repo_baseline()`. These are the async-first interfaces for callers that already run an event loop. The existing synchronous counterparts remain compatibility boundaries and reject use from an active event loop. Direct `WorkflowEngine.advance()` is restricted to sync-only runtimes; live OpenAI-compatible runtimes must use `aadvance()` so the shared async client stays on one event loop. The synchronous bot adapter reuses one `asyncio.Runner` across calls so auto-approval/resume continuations and async clients keep the same event loop; call synchronous `close()` to close clients on that loop. Do not mix synchronous and asynchronous APIs on one `BreakdownBot` instance. Async use also binds the bot to its first event loop; later async calls and `aclose()` must use that same loop. Async callers must use `aclose()`. CLI run/resume/decision/cancel and bot commands use the async entrypoints and await resource cleanup before returning.

Do not call `asyncio.run()` or create a second event loop from inside a coroutine. Use `await` for async operations. The synchronous entrypoint may own the event-loop boundary; application code already running in an event loop must call the async interfaces instead. A live `Runtime` must be closed with `await Runtime.aclose()`; its synchronous `close()` is restricted to sync-only runtimes.

The SQLite stores, local filesystem operations, checkpoint traversal, and subprocess-based verification remain synchronous libraries. When invoked from an async operation, blocking I/O is delegated with `asyncio.to_thread()` or the cancellation-safe `run_blocking_io()` adapter. For side-effecting worker operations, `run_blocking_io()` waits for the worker to finish before propagating cancellation, so a write or store update is not left running after its caller has moved into failure handling. CPU-only validation and deterministic transformations remain ordinary synchronous functions. Runtime shutdown also offloads synchronous client cleanup and lockfile I/O. Do not convert every function to `async def` without an actual awaitable I/O boundary.

Independent registered read-only tool calls may run concurrently with `asyncio.TaskGroup`. Validate every requested tool against the active grant before dispatch, await every dispatched call, and append results in the model's original call order. Post-build independent verification awaits its verifier backend on the same workflow event loop and reads the sandbox outputs; it must not create a nested event loop. Do not apply tool-call concurrency to Builder file mutations: confirmed mutation remains sequential and within the approved sandbox paths.

Cancellation and stage timeouts must propagate through awaited operations. Cancelling `astart_run()` after run creation terminalizes that run as cancelled instead of leaving an unreachable live run; cancelling `afrom_settings()` waits for bootstrap to finish and closes the resulting runtime so its lock is released. Do not swallow `asyncio.CancelledError`; release resources in `finally` blocks and keep uncompleted work from being reported as successful.

## 4. Agent packages

| Agent | Package path | Responsibility boundary |
|---|---|---|
| Researcher | `breakdown/researcher/` | Investigates accepted research items and preserves provenance, contradictions and unknowns. |
| Auditor | `breakdown/auditor/` | Prepares and checks specifications; compares findings against repository evidence. |
| Coder | `breakdown/coder/` | Independent bounded code-analysis role; not an Auditor-owned sub-role. |
| Planner | `breakdown/planner/` | Owns planning decisions, work decomposition, gap analysis and the confirmed task package. |
| Builder | `breakdown/planner/builder/` | Executes only the confirmed work in the authorized sandbox; does not use the shared model loop. |

Each agent package contains `__init__.py`, `agent.py`, `SKILL.md`, and `tests/`. The Builder package is intentionally located beneath Planner's package path as shown above; its runtime identity remains Builder.

## 5. Workflow target

1. Session start or resume and user input.
2. Auditor prepares the specification as a revisioned `discovery.json`.
3. The user reviews the revision-preserving edit preview. Agent edits, manual edits, and detail additions/removals retain prior revisions.
4. Decline records the decision and completes without Build. Accept & Check asks Auditor to validate the exact accepted specification. Material issues return to clarification/edit; changed content must be reviewed and accepted again.
5. Researcher investigates accepted research items.
6. Auditor compares research findings with repository evidence.
7. Planner prepares the project/phase/task decomposition, resolves planning gaps, and prepares the exact package.
8. User confirmation binds the exact package revision and source checkpoint.
9. Builder verifies the binding, executes the confirmed work in the authorized sandbox, exports the result, and exits.
10. Independent validation evaluates the exported result. Completion retains evidence and the outcome.

A task's To-do is a small guidance sequence for one task, not a deferred scheduler. Dependencies determine ordering; independent tasks may proceed concurrently where the workflow and host permit. Builder remains sequential within its confirmed execution.

## 6. Validation and authority

- Approval binds the exact accepted revision, plan/package digest, source checkpoint, run/session context, user identity and timestamp.
- A changed specification invalidates its prior acceptance. A changed package requires new confirmation.
- Builder cannot add, reorder, or skip confirmed tasks.
- Runtime owns sandbox lifecycle and synchronization authorization.
- Independent validation does not consume Builder's self-reported validation as proof.
- Completion claims are limited to retained, inspectable evidence.

## 7. Repository structure

```text
breakdown/
├── __init__.py
├── __main__.py
├── tests/
├── shared/
│   ├── __init__.py
│   ├── base.py
│   ├── config.py
│   ├── models.py
│   ├── model_loop.py
│   └── tests/
├── researcher/
│   ├── __init__.py
│   ├── agent.py
│   ├── SKILL.md
│   └── tests/
├── auditor/
│   ├── __init__.py
│   ├── agent.py
│   ├── SKILL.md
│   └── tests/
├── coder/
│   ├── __init__.py
│   ├── agent.py
│   ├── SKILL.md
│   └── tests/
├── planner/
│   ├── __init__.py
│   ├── agent.py
│   ├── SKILL.md
│   ├── tests/
│   └── builder/
│       ├── __init__.py
│       ├── agent.py
│       ├── SKILL.md
│       └── tests/
└── system/
    ├── __init__.py
    ├── runtime/
    ├── storage/
    ├── tools/
    ├── memory.py
    ├── safety.py
    └── tests/
```

The repository-level `docs/`, `evals/`, `scripts/`, `breakdown.yaml`, `pyproject.toml`, `AGENTS.md`, and `README.md` remain outside the Python package.
