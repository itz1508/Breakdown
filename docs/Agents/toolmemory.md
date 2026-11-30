# Tool Memory

Memory stores and dream jobs for Managed Agents.

---

## Memory Stores

Beta header: `agent-memory-2026-07-22`

**Important:** Memory store API calls use `agent-memory-2026-07-22`. Session API calls use `managed-agents-2026-04-01`. Do not combine these headers on the same request.

### Concept

A memory store is a workspace-scoped collection of text documents addressed by path. The agent reads and writes the store using standard file tools; the store is mounted as a directory inside the session sandbox under `/mnt/memory/<store-slug>/`.

Mount path is returned in the `mount_path` field on the session's memory-store resource — read it from there, do not construct it manually. Store display name is sanitized to a slug (lowercased, non-alphanumeric runs → single hyphen): "Demo Memory" mounts at `/mnt/memory/demo-memory/`.

### Limits

| Limit | Value |
|---|---|
| Memory size | 100 kB per document |
| Memories per store | 10,000 |
| Stores per session | 8 |

### List and Retrieve Stores

```
GET /v1/memory_stores           # list all stores in workspace
GET /v1/memory_stores/{id}      # retrieve one store
```

```python
for store in client.beta.memory_stores.list():
    print(store.id, store.name)

store = client.beta.memory_stores.retrieve(store_id)
```

### Create a Store

```
POST /v1/memory_stores
```

```python
store = client.beta.memory_stores.create(
    name="User Preferences",
    description="Per-user preferences and project context.",
)
# store.id → "memstore_01Hx..."
```

### Seed Memories

```
POST /v1/memory_stores/{memory_store_id}/memories
```

```python
client.beta.memory_stores.memories.create(
    store.id,
    path="/preferences/formatting.md",
    content="Always use tabs, not spaces.",
)
```

Create does not overwrite. To update: `POST /v1/memory_stores/{id}/memories/{mem_id}`.

### Attach to a Session

```python
session = client.beta.sessions.create(
    agent=agent.id,
    environment_id=environment.id,
    resources=[{
        "type": "memory_store",
        "memory_store_id": store.id,
        "access": "read_write",         # or "read_only"
        "instructions": "User preferences. Check before starting any task.",
    }],
)
```

| `access` | Enforcement |
|---|---|
| `read_write` | Writes persisted back to store; writes attributed to the session |
| `read_only` | Filesystem rejects writes; use for shared reference material |

A short description of each mount (display name, mount path, access mode, store description, and `instructions`) is automatically added to the session system prompt.

**Security:** If the agent processes untrusted input (user prompts, fetched content, third-party tool output), a prompt injection could write malicious content into a `read_write` store. Use `read_only` for shared lookups and reference material.

### Manage Memories via API

List memories in a store:
```python
page = client.beta.memory_stores.memories.list(store.id, path_prefix="/")
# path_prefix must end with /
# depth: omit or 0 = full subtree; 1 = immediate children only; any other value returns 400
```

Read a single memory:
```python
mem = client.beta.memory_stores.memories.retrieve(mem_id, memory_store_id=store.id)
print(mem.content)
```

Delete a memory:
```python
client.beta.memory_stores.memories.delete(mem.id, memory_store_id=store.id)
```

Update (rename or change content):
```python
client.beta.memory_stores.memories.update(
    mem.id,
    memory_store_id=store.id,
    path="/archive/2026_q1_formatting.md",  # rename
)
```

### Versioning

Every write creates an immutable version. Writes under the mount path are persisted to the store and synced across sessions that share it. Writes to any other path under `/mnt/memory/` fail — the parent directory is mounted read-only.

The agent's reads and writes appear in the event stream as ordinary `agent.tool_use` and `agent.tool_result` events.

**Self-hosted sandbox:** On a self-hosted environment, the mount directory is a **local copy** that the worker syncs to the store periodically — it is not a live mount. Changes written by the agent only reach the store (and become visible to other sessions) after a sync. Plan for eventual consistency; do not read back a fresh write and expect to see it immediately in another session.

### Archive a Store

```
POST /v1/memory_stores/{id}/archive
```

```python
archived = client.beta.memory_stores.archive(store.id)
# archived.archived_at → ISO 8601 timestamp
```

Archived stores become read-only and can no longer be attached to new sessions.

---

## Dreams

Async job that distills sessions and memory stores into a new memory store.

Beta headers: `managed-agents-2026-04-01,dreaming-2026-04-21` (research preview)

### Create a Dream Job

```
POST /v1/dreams
```

```python
dream = client.beta.dreams.create(
    inputs=[
        {"type": "memory_store", "memory_store_id": store.id},
        {"type": "sessions", "session_ids": [s1.id, s2.id, s3.id]},
    ],
    model="claude-opus-5-5",
    instructions="Summarize recurring user preferences and patterns.",  # optional
)
# dream.id → "drm_01..."
```

Inputs: at least one memory store (no stated maximum) plus 1–100 sessions; sessions are optional — omit if you only want to distill memory store content.

### Lifecycle

| Status | Meaning |
|---|---|
| `pending` | Job queued |
| `running` | Job executing; `dream.session_id` points to underlying pipeline session |
| `completed` | Output memory store available in `outputs[]` |
| `failed` | See `error` field |
| `canceled` | Canceled before completion |

### Output

`dream.outputs[]` contains the output memory store once the job reaches `running`. Poll `GET /v1/dreams/{id}` to track progress.

```python
import time

while dream.status in ("pending", "running"):
    time.sleep(10)
    dream = client.beta.dreams.retrieve(dream.id)

if dream.status == "completed":
    output_store_id = dream.outputs[0].memory_store_id
```

### Control

```python
# Cancel a running job
client.beta.dreams.cancel(dream.id)

# Archive a completed job
client.beta.dreams.archive(dream.id)
```

### Error Codes

| Code | Cause |
|---|---|
| `timeout` | Job exceeded time limit |
| `internal_error` | Platform error |
| `memory_store_org_limit_exceeded` | Org has too many memory stores |
| `input_memory_store_too_large` | Input store exceeds size limit |
| `input_memory_store_unavailable` | Input store deleted or inaccessible |
| `input_session_unavailable` | One or more sessions deleted or inaccessible |

### Constraints

- Do not modify the input memory store while the dream job is running — concurrent writes produce undefined output
- Billed at standard token rates
- Cannot combine `dreaming-2026-04-21` with other beta features on the same call
