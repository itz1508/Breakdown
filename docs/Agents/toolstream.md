# Tool Stream

Session event stream, delta previews, webhooks, and outcome evaluation for Managed Agents.

---

## Event Stream

Beta header: `managed-agents-2026-04-01`

### Stream Endpoint

```
GET /v1/sessions/{session_id}/events/stream?beta=true
```

**Critical:** Open the stream BEFORE sending events. The stream buffers server-side; opening after sending creates a race where events are missed.

```python
# Correct order
with client.beta.sessions.events.stream(session.id) as stream:
    client.beta.sessions.events.send(session.id, events=[...])
    for event in stream:
        match event.type:
            case "agent.message":
                for block in event.content:
                    if block.type == "text":
                        print(block.text, end="")
            case "session.status_idle":
                break
```

### Send Events

```
POST /v1/sessions/{session_id}/events?beta=true
```

Body: `{"events": [...]}`

### Agent Event Types (server → client)

| Event Type | Meaning |
|---|---|
| `agent.message` | Agent text/content block output |
| `agent.thinking` | Agent's internal reasoning (if visible) |
| `agent.tool_use` | Agent called a managed tool |
| `agent.mcp_tool_use` | Agent called an MCP tool |
| `agent.custom_tool_use` | Agent called a custom tool — session pauses |
| `agent.tool_result` | Managed tool returned a result |
| `agent.mcp_tool_result` | MCP tool returned a result |
| `session.status_idle` | Session stopped; `stop_reason.type` says why |
| `session.error` | Session encountered an unrecoverable error |
| `session.status_terminated` | Session permanently ended (archived or fatal error) |
| `span.outcome_evaluation_start` | Outcome evaluation began; includes `iteration` (0-indexed) |
| `span.outcome_evaluation_ongoing` | Heartbeat during evaluation |
| `span.outcome_evaluation_end` | Evaluation complete; includes `result`, `explanation`, `usage` |
| `workflow_run.status_running` | A workflow run resumed (e.g., after budget change) |

### User Event Types (client → server)

| Event Type | Purpose |
|---|---|
| `user.message` | Start or continue agent work |
| `user.tool_confirmation` | Confirm or deny a paused tool call |
| `user.custom_tool_result` | Return result for `agent.custom_tool_use` |
| `user.tool_result` | Return result for a managed tool that requires client input |
| `user.define_outcome` | Set outcome rubric and iteration limit |
| `user.interrupt` | Stop current agent turn; does **not** end open workflow runs |
| `system.message` | System-level instruction injection |

### `session.status_idle` Stop Reasons

| `stop_reason.type` | Cause | Action |
|---|---|---|
| `end_turn` | Agent finished or was interrupted | Send `user.message` to continue |
| `requires_action` | Custom tool call or confirmation needed | Answer each `stop_reason.event_ids` entry |
| `budget_reached` | Session cost hit the configured budget | Update or remove budget; session auto-resumes |
| `retries_exhausted` | Server retried after `requires_action` timed out without a client answer | Resume from reconnect or archive session |
| `refusal` | Safety refusal on this turn | Revise the request; session remains usable |

### Answer Blocking Tool Calls

Custom tool call sequence:
1. Stream emits `agent.custom_tool_use` with `name` and `input`.
2. Session emits `session.status_idle` with `stop_reason.type = "requires_action"` and `stop_reason.event_ids`.
3. Send `user.custom_tool_result` with `custom_tool_use_id` = the event ID and `content`.
4. Session transitions back to `running`.

Custom tool results can be sent as soon as the `agent.custom_tool_use` event arrives — no need to wait for `session.status_idle`.

```python
with client.beta.sessions.events.stream(session.id) as stream:
    for event in stream:
        match event.type:
            case "agent.custom_tool_use":
                result = call_tool(event.name, event.input)
                client.beta.sessions.events.send(session.id, events=[{
                    "type": "user.custom_tool_result",
                    "custom_tool_use_id": event.id,
                    "content": [{"type": "text", "text": result}],
                }])
            case "session.status_idle":
                if event.stop_reason and event.stop_reason.type == "end_turn":
                    break
```

### Reconnect Without Missing Events

```python
with client.beta.sessions.events.stream(session.id) as stream:
    # Stream open and buffering — list history BEFORE tailing live
    # list() auto-paginates; for large histories iterate all pages
    seen_event_ids = {e.id for e in client.beta.sessions.events.list(session.id)}

    for event in stream:
        if event.type in ("event_start", "event_delta"):
            continue
        if event.id in seen_event_ids:
            continue
        seen_event_ids.add(event.id)
        match event.type:
            case "agent.message":
                for block in event.content:
                    if block.type == "text":
                        print(block.text, end="")
            case "session.status_idle":
                break
```

### `processed_at` Semantics

Every event has a `processed_at` timestamp set when processing finishes. For events you send, `processed_at` is `null` while queued. Exceptions that are processed on receipt and echoed back with `processed_at` already set: `user.define_outcome`, `user.custom_tool_result`, `user.tool_result`.

---

## Event Deltas

Opt-in streaming previews of `agent.message` content before the full event is committed.

### Enable

Add query param: `?event_deltas[]=agent.message` (also supports `event_deltas[]=agent.thinking`)

### Delta Sequence

```
event_start  →  event_delta (0..N)  →  buffered agent.message
```

- `event_start`: opens a preview window for a future event; carries `event_id` and `index`
- `event_delta`: `{type: "content_delta", event_id, index, content: {text}}`
- Buffered `agent.message` closes the window; it is authoritative — always use it, not the accumulated deltas

### Accumulate Pattern

```python
previews = {}  # keyed by (event_id, index)

for event in stream:
    if event.type == "event_start":
        previews[(event.event_id, event.index)] = ""
    elif event.type == "event_delta":
        key = (event.event_id, event.index)
        if key in previews:
            previews[key] += event.content.text
            print(event.content.text, end="", flush=True)
    elif event.type == "agent.message":
        # Authoritative — discard accumulated preview text
        previews.clear()
```

`span.model_request_end` closes the preview window.

### Limitations

- Best-effort: server may shed deltas under load without warning
- No replay on reconnect: deltas are not stored; reconnect gets only committed events
- Thread-scoped: the session-level stream does not emit another thread's delta previews; open the thread's own stream (`/v1/sessions/{id}/threads/{tid}/stream`) to watch a subagent live
- Never persisted: deltas are fire-and-forget; committed `agent.message` is the record

---

## Webhooks

Major session state changes delivered as HTTP POST to your endpoint.

**Note:** `workflow_run.*` events are NOT delivered as webhooks — monitor them on the event stream only (see [toolworkflow.md](toolworkflow.md)).

### Webhook Event Categories

| Category | Example types |
|---|---|
| `session` | `session.created`, `session.status_idle`, `session.deleted` |
| `vault` | `vault.created`, `vault.updated` |
| `agent` | `agent.created`, `agent.updated` |
| `deployment` | `deployment.created`, `deployment.updated` |
| `deployment_run` | `deployment_run.started`, `deployment_run.completed` |
| `environment` | `environment.created`, `environment.updated` |
| `memory_store` | `memory_store.created`, `memory_store.updated` |

### Payload Shape

```json
{
  "type": "event",
  "id": "evt_01...",
  "created_at": "2026-11-30T12:00:00Z",
  "data": {
    "type": "session.status_idle",
    "id": "ses_01...",
    "organization_id": "org_01...",
    "workspace_id": "wsp_01..."
  }
}
```

### Verification Headers

| Header | Purpose |
|---|---|
| `webhook-id` | Unique delivery ID — use for deduplication |
| `webhook-timestamp` | ISO 8601 send time |
| `webhook-signature` | HMAC-SHA256 signature |

```python
import anthropic

signing_key = os.environ["ANTHROPIC_WEBHOOK_SIGNING_KEY"]
wh = anthropic.Webhook(signing_key)

# Raises on invalid signature or stale payload (> 5 min old)
event = wh.unwrap(payload_bytes, headers)
```

### Delivery Guarantees

- **Deduplication key:** `event.id` — the same event may be delivered more than once
- **Ordering:** not guaranteed; events may arrive out of order
- **Retry:** 3 attempts with jittered exponential backoff (5–120 s)
- **Auto-disable triggers:** 3xx redirect, non-public IP target, sustained failures

---

## Define Outcomes

Send a `user.define_outcome` event to set a success rubric the agent evaluates itself against.

### Event Fields

| Field | Type | Description |
|---|---|---|
| `description` | `str` | What the outcome means in plain language |
| `rubric` | `{type: "text", content: str}` or `{type: "file", file_id: str}` | Evaluation criteria |
| `max_iterations` | `int` | How many evaluation loops before giving up (default: 3, max: 20) |

### Outcome Evaluation Events

| Event | Fields |
|---|---|
| `span.outcome_evaluation_start` | `outcome_id`, `iteration` (0-indexed) |
| `span.outcome_evaluation_ongoing` | Heartbeat — evaluation still running |
| `span.outcome_evaluation_end` | `result`, `explanation`, `usage` |

### Result Values

| `result` | Meaning |
|---|---|
| `satisfied` | Rubric met |
| `needs_revision` | Agent will retry (if iterations remain) |
| `max_iterations_reached` | Exhausted iteration budget without satisfying rubric |
| `failed` | Evaluation process failed |
| `interrupted` | Session interrupted during evaluation |

### Deliverables

The agent writes deliverables to `/mnt/session/outputs/`. Retrieve them via the Files API:

```python
# Requires managed-agents beta header on files list call
files = client.beta.files.list(scope_id=session.id)
```

`GET /v1/sessions/{id}` returns `outcome_evaluations[].result` as `pending`, `running`, or `evaluating` until the evaluation completes.

```python
client.beta.sessions.events.send(session.id, events=[{
    "type": "user.define_outcome",
    "description": "Refactor the sort function to use O(n log n) algorithm",
    "rubric": {
        "type": "text",
        "content": "1. Function renamed to merge_sort\n2. Time complexity is O(n log n)\n3. All existing tests pass"
    },
    "max_iterations": 5,
}])
```
