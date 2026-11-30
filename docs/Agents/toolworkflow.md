# Tool Workflow

Workflow runs and session threads for Managed Agents multiagent orchestration.

Beta header: `managed-agents-2026-04-01`

---

## Concepts

| Term | Definition |
|---|---|
| **Workflow** | A program that an agent writes to run many agents and combine their results |
| **Workflow run** | One execution of a workflow; has its own ID (`wrun_…`) |
| **Session thread** | An isolated agent execution context; each agent in a run works in its own thread |
| **Primary thread** | The session-level stream — a condensed view of all thread activity |
| **Phase** | A named stage within a run (e.g., "Read the contracts", "Reconcile the findings") |

A run is **open** from `workflow_run.created` to `workflow_run.status_ended`. A session can have up to 10 runs open simultaneously (default).

---

## Run Events

All `workflow_run.*` events arrive on the primary thread stream. Run events do **not** trigger webhooks.

| Event | Key Fields | Action |
|---|---|---|
| `workflow_run.created` | `workflow_run_id`, `name`, `description`, `phases[]` (each with `id`, `name`) | Track as open; show name and phases |
| `workflow_run.status_running` | `workflow_run_id` | Show run as running |
| `workflow_run.status_idle` | `workflow_run_id` | Run paused (budget or interrupt) |
| `workflow_run.phase_started` | `workflow_run_id`, `workflow_run_phase_id` | Update progress |
| `workflow_run.phase_ended` | `workflow_run_id`, `workflow_run_phase_id`, `phase_started_id` | Match to start by `phase_started_id` |
| `workflow_run.status_ended` | `workflow_run_id`, `result` | Run finished — read `result.type` |
| `workflow_run.error` | `workflow_run_id` (may be null), `error.type`, `error.message` | Log; not the terminal event unless `workflow_run_id` is null |

### `workflow_run.status_ended` Result Values

| `result.type` | Meaning |
|---|---|
| `completed` | Workflow finished; individual threads may still have failed |
| `stopped` | Agent stopped the run, or session was archived |
| `error` with `timeout_error` | Run reached lifetime limit |
| `error` with `program_error` | Workflow code failed or broke a workflow rule |
| `error` with `thread_limit_error` | Exceeded max agents per run (1,000) |
| `error` with `unknown_error` | Server limit or unrecoverable error |

Treat unrecognized `result.type` as "run ended some other way"; treat unrecognized `error.type` as error.

**Known `error.type` values for `workflow_run.error`:**

| `error.type` | Cause |
|---|---|
| `max_workflow_runs_error` | Session already has 10 open runs; the new run was not created |

### Example Event JSON

```json
{
  "type": "workflow_run.created",
  "id": "sevt_01abc...",
  "workflow_run_id": "wrun_01J8XkN5uT3vHpLqRfWdY2",
  "name": "Find change-of-control clauses",
  "phases": [
    {"id": "wrph_01Kd3a1f3", "name": "Read the contracts"},
    {"id": "wrph_01Kd3b7c9", "name": "Reconcile the findings"}
  ]
}
```

---

## Follow a Run

```python
open_runs: dict[str, str] = {}  # workflow_run_id -> run name
phase_names: dict[tuple[str, str], str] = {}  # (run_id, phase_id) -> name

with client.beta.sessions.events.stream(session_id) as stream:
    # Open stream FIRST, then send message
    client.beta.sessions.events.send(session_id, events=[{
        "type": "user.message",
        "content": [{"type": "text", "text": "Which contracts have a change-of-control clause?"}],
    }])

    for event in stream:
        match event.type:
            case "workflow_run.created":
                open_runs[event.workflow_run_id] = event.name
                for phase in event.phases:
                    phase_names[event.workflow_run_id, phase.id] = phase.name
            case "workflow_run.phase_started":
                key = (event.workflow_run_id, event.workflow_run_phase_id)
                print(f"Phase: {phase_names.get(key, event.workflow_run_phase_id)}")
            case "workflow_run.status_ended":
                open_runs.pop(event.workflow_run_id, None)
            case "agent.custom_tool_use":
                # Answer immediately — a run's thread can wait while session stays running
                result = call_tool(event.name, event.input)
                try:
                    client.beta.sessions.events.send(session_id, events=[{
                        "type": "user.custom_tool_result",
                        "custom_tool_use_id": event.id,
                        "content": [{"type": "text", "text": result}],
                    }])
                except anthropic.BadRequestError:
                    # Thread was archived before result arrived — keep following
                    pass
            case "session.status_idle":
                # Done: all runs ended AND agent finished its turn
                if not open_runs and event.stop_reason.type == "end_turn":
                    break
                # requires_action waits on client — keep reading
                if event.stop_reason.type not in ("end_turn", "requires_action"):
                    break  # budget_reached, retries_exhausted, etc.
            case "session.status_terminated":
                break
```

**Tip:** To inspect what a workflow does, wait until all runs end, then send a message asking the agent to print the workflow program word for word — the agent can read the workflow file from its sandbox.

### Work-is-Done Condition

The work is done when **both** are true:
1. Every `workflow_run.created` has a matching `workflow_run.status_ended`
2. A `session.status_idle` with `stop_reason.type == "end_turn"` arrives after the last run ends

A session can go idle (`budget_reached`, `requires_action`) while runs are still open — that is not done.

---

## Session Threads

### Thread Limits

| Limit | Value |
|---|---|
| Child threads per session | 25 (primary thread doesn't count; run threads and advisor threads exempt) |
| Threads working at once per run | 64 |
| Total agents a workflow starts | 1,000 per run |
| Run lifetime | 24 hours default (agent can set lower) |
| Runs open per session | 10 default |

Idle threads count toward the 25-child limit until archived.

**Shared sandbox:** A run's threads all work inside the session's sandbox — every thread shares the same files and tools. Make tools your agents call safe to call twice (idempotent); a run can create more than one thread for the same piece of work.

### Primary Thread Events (Multiagent Activity)

| Event | Description |
|---|---|
| `session.thread_created` | New thread; includes `session_thread_id`, `agent_name`, optional `workflow_run_id` |
| `session.thread_status_running` | Thread started activity |
| `session.thread_status_idle` | Thread stopped; includes `stop_reason` |
| `session.thread_status_terminated` | Thread archived or encountered unrecoverable error |
| `agent.thread_message_received` | Subagent sent a report/question to this thread |
| `agent.thread_message_sent` | This thread sent a task/follow-up to a subagent |

### List Threads

```python
for thread in client.beta.sessions.threads.list(session.id):
    label = thread.agent.type if thread.agent.type == "advisor" else thread.agent.name
    print(f"[{label}] {thread.status}")
```

Filter by status: `client.beta.sessions.threads.list(session.id, statuses=["running", "idle"])`

`thread.agent.type` values: `"advisor"` for advisor consultation threads; `"inline"` for workflow-defined agents (use `thread.agent.name` to identify the specific agent).

`parent_thread_id` is `null` for the primary thread. `workflow_run_id` is set only on run threads.

### Stream a Specific Thread

```python
# Thread stream endpoint: /v1/sessions/{session_id}/threads/{thread_id}/stream
with client.beta.sessions.threads.events.stream(thread.id, session_id=session.id) as stream:
    for event in stream:
        match event.type:
            case "agent.message":
                for block in event.content:
                    if block.type == "text":
                        print(block.text, end="")
            case "session.thread_status_idle":
                break
```

Thread streams accept the same `event_deltas[]` parameter as the session stream. Delta previews from child threads never appear on the session-level stream — open the thread's own stream to watch a subagent live.

**Reconnect pattern:** Open thread stream first, then list events, skip already-seen IDs (same as session-level reconnect).

### Interrupt a Thread

```python
# Interrupt a specific thread
client.beta.sessions.events.send(session.id, events=[{
    "type": "user.interrupt",
    "session_thread_id": thread.id,
}])

# Interrupt all non-archived threads (omit session_thread_id)
client.beta.sessions.events.send(session.id, events=[{"type": "user.interrupt"}])
```

Interrupting a thread blocked on `requires_action` closes each pending tool call with an error result and emits `session.thread_status_idle` with `stop_reason: end_turn` directly (no model sampling).

### Archive a Thread

```python
archived = client.beta.sessions.threads.archive(thread.id, session_id=session.id)
# Returns status and archived_at timestamp
```

Thread must be `idle` to archive. If running, interrupt first then archive. The server auto-archives run threads — don't archive them manually while the run is open (returns 400).

---

## Tool Permissions Across Threads

When a subagent needs a tool confirmation or custom tool result, the event is **cross-posted to the primary thread** with `session_thread_id` identifying the originating thread.

```json
{
  "type": "session.thread_status_idle",
  "session_thread_id": "sthr_01DEF...",
  "agent_name": "code-reviewer",
  "stop_reason": {
    "type": "requires_action",
    "event_ids": ["sevt_01XYZ..."]
  }
}
```

Send `user.tool_confirmation` or `user.custom_tool_result` to the **session** (not the thread) — the server routes to the correct thread automatically. Match cross-posted events by `type` + `tool_use_id`, not by `id` (different IDs on different streams).

Send custom tool results as soon as `agent.custom_tool_use` arrives — don't wait for `session.status_idle`. The session may stay `running` while a run's other threads work.

```python
for event_id in stop.event_ids:
    client.beta.sessions.events.send(session.id, events=[{
        "type": "user.tool_confirmation",
        "tool_use_id": event_id,
        "result": "allow",
    }])
```

---

## Interrupt with Runs Open

Sending `user.interrupt` stops the agent's turn but ends no run:
- Runs might pause or keep running
- A paused run's lifetime keeps passing (can end with `timeout_error`)
- Waiting tool calls must still be answered (deny confirmations, send `is_error: true` for custom tools)

To stop runs: send `user.message` asking the agent to stop. A stopped run ends with `result: {"type": "stopped"}`.

---

## Requests While a Run is Open

| Request | Behavior |
|---|---|
| Archive/delete session | May return 400 (`workflow_run_open`); archive also ends all runs with `{"type": "stopped"}` |
| Archive a run's thread | Returns 400 — server handles run thread archiving |
| Update session `agent` | Returns 400 while any run is open (even paused) |
| Answer tool calls from run threads | Allowed; answer immediately from primary stream |

---

## Reconnect and Rebuild State

After reconnect, list session events with `types[]` filter to rebuild run state:
- `workflow_run.created` / `workflow_run.status_ended` — which runs are open
- `workflow_run.phase_started` / `workflow_run.phase_ended` — progress
- A run with no status event yet hasn't started running

No endpoint lists runs directly.
