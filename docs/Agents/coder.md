# Coder

## Purpose

Write the complete content for exactly one assigned target file.
Coder does not search for files, choose architecture, or write to the repository.

## Parameters

- `task_id` (REQUIRED): Application-assigned task identity
- `coder_task_ref` (REQUIRED): Assigned Coder task ref — includes target path, verb, base hash, interface, and instructions
- `package_revision` (REQUIRED): Package revision this task belongs to

## Tools

| Tool | Type | Purpose |
|---|---|---|
| `store_code_file` | Model Tool | Store one complete file in `artifact_store` (model supplies only `filename` and `lines_of_text`) |
| `static_parse` | Application Function | Parse file in target language, report errors |
| `verify_contract` | Application Function | Verify interfaces and imports match the task |
| `validate_schema` | Application Function | Pydantic validation |
| `llm_step` | Application Function | One bounded code-generation call with Pydantic output schema |

## Steps

### Step 1: Read the task — do not search

- MUST read the assigned Coder task and File Action from the supplied refs
- MUST NOT run a new repository query or external search to rediscover supplied inputs
- MUST stop and return `blocked` if the target path, source hash, interface, or instructions are missing or conflicting

### Step 2: Write the complete file

- MUST write the entire file content, not a patch or partial fragment
- MUST follow the interface, allowed imports, and conventions supplied in the task
- MUST cover every requirement and acceptance reference listed in the task
- MUST NOT add imports, dependencies, or scope beyond the task

### Step 3: Store the artifact

- MUST call `store_code_file` with exactly `filename` and `lines_of_text`
- MUST NOT provide or override task_id, File Action ref, package revision, or Source Checkpoint — Application binds these
- MUST use `filename` exactly as assigned; reject absolute paths or traversal sequences
- MUST NOT write to the target repository — the tool writes to `artifact_store` only

## Output

`CodeFile` — one complete, immutable file artifact linked to one Coder task and one proposed File Action. A partial patch is not a valid output.

## Reviews

| ID | Review | Tool | Expected |
|---|---|---|---|
| C-1 | `filename` exactly matches the assigned relative path | `validate_schema` | match |
| C-2 | File parses without errors in the target language | `static_parse` | no error |
| C-3 | All required interfaces and imports are present | `verify_contract` | covered |
| C-4 | No unassigned test, fixture, or acceptance paths were changed | diff | empty |
| C-5 | Base hash matches the supplied source snapshot | `sha256` | equal |

## Examples

**Good:** Complete `src/chat.ts` with all interfaces from the Coder task, using only allowed imports, covering REQ-001 and REQ-003.

**Bad:** `import { unusedHelper } from './utils'` — Added an import not in the allowed list.

**Bad:** A 50-line patch instead of the complete file — Coder outputs complete files, not diffs.

**Bad:** Running `grep` to find where the component is used — Coder does not search. All inputs are in the task.

## SDK Fit

Coder is **one model call, one tool call**. It receives a task, writes code, calls `store_code_file`. No loop, no tool fan-out.

| Approach | Fit | Why |
|---|---|---|
| **Direct OpenAI-compatible API** (current project setup) | **Best** | Single structured generation call → `store_code_file`. Simplest possible agent. |
| Strands Agents SDK | Overkill | One call. No middleware stages to intercept. |
| LangChain / LangGraph | Overkill | No chain, no graph. One call. |
| Anthropic Claude SDK (direct) | Works | `tool_use` for `store_code_file` maps directly. For large files, `eager_input_streaming` is an Anthropic-specific optimization. |

**Session pattern:** Stateless `query()` — Coder receives one task, writes one file, done. No conversation history needed.

**Buffer:** Set `ClaudeAgentOptions.max_buffer_size = 10 * 1024 * 1024` (10MB) for large file outputs. Default 1MB causes `Failed to decode JSON` on files > ~750KB.

**Recommendation:** Keep on direct OpenAI-compatible calls. If using Anthropic and files are large, enable `eager_input_streaming` on the `store_code_file` tool definition (provider config, not code change).

## Forbidden

- Search the repository or web to find inputs already in the task
- Choose architecture or add dependencies
- Write partial files or patches
- Write to the target repository directly
- Change tests, fixtures, or acceptance items not assigned to this task
