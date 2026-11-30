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

## Tool Specifications

### `store_code_file`
- **Type:** Model Tool
- **Parameters:**
  - `filename` (`str`): Relative path exactly as assigned in the Coder task (e.g. `"src/chat.ts"`). REQUIRED
  - `lines_of_text` (`list[str]`): Complete file content as a list of lines. REQUIRED
- **Returns:** `CodeFileReceipt` — `{"artifact_ref": str, "content_sha256": str, "line_count": int, "stored_at": str}`
- **Constraints:**
  - Model supplies only `filename` and `lines_of_text` — Application binds `task_id`, File Action ref, `package_revision`, and Source Checkpoint
  - `filename` must match the assigned relative path exactly; absolute paths and traversal sequences (`..`) rejected
  - Writes to `artifact_store` only — never to the target repository
  - `eager_input_streaming` recommended for large files (Anthropic provider config)
  - Maximum file size: 10 MB (matches `ClaudeAgentOptions.max_buffer_size`)
- **Errors:**
  - `PathTraversalError` → agent state `blocked` if filename contains `..` or is absolute
  - `FilenameMismatch` → agent state `blocked` if filename differs from assigned path
  - `StorageError` → agent state `failed` if artifact_store write fails
- **Used in:** Step 3 (store the artifact), Review C-1

### `static_parse`
- **Type:** Application Function
- **Parameters:**
  - `content` (`str`): The file content to parse. REQUIRED
  - `language` (`str`): Target language (e.g. `"python"`, `"typescript"`, `"rust"`, `"go"`). REQUIRED
  - `filename` (`str`): Filename for error reporting context. OPTIONAL
- **Returns:** `ParseResult` — `{"valid": bool, "errors": list[ParseError], "warnings": list[ParseWarning]}`
  - Each `ParseError`: `{"line": int, "column": int, "message": str, "severity": str}`
- **Constraints:**
  - Parse only — does not execute, lint, or type-check
  - Uses language-native parsers: `ast.parse` (Python), `typescript.createSourceFile` (TS), `tree-sitter` (others)
  - Maximum content size: 10 MB
- **Errors:**
  - `UnsupportedLanguage` → returns `valid=False` with error (does not raise)
  - Returns `valid=False` with error list on parse failure (does not raise)
- **Used in:** Step 2 (verify file parses), Review C-2

### `verify_contract`
- **Type:** Application Function
- **Parameters:**
  - `content` (`str`): The generated file content. REQUIRED
  - `task_ref` (`str`): Coder task ref containing the interface and import contracts. REQUIRED
  - `language` (`str`): Target language for symbol extraction. REQUIRED
- **Returns:** `ContractResult` — `{"satisfied": bool, "missing_interfaces": list[str], "missing_imports": list[str], "extra_imports": list[str], "details": list[ContractViolation]}`
  - Each `ContractViolation`: `{"rule": str, "expected": str, "actual": str | None}`
- **Constraints:**
  - Checks interface presence (exported functions, classes, types) against the task contract
  - Checks imports against the allowed import list — extras flagged
  - Does not execute or type-check — symbol-level structural verification
- **Errors:**
  - `TaskRefNotFound` → agent state `blocked` if task_ref does not resolve
  - Returns `satisfied=False` with violation list on failure (does not raise)
- **Used in:** Step 2 (verify interfaces and imports), Review C-3

### `validate_schema`
- **Type:** Application Function
- **Parameters:**
  - `data` (`dict | list`): The data to validate. REQUIRED
  - `schema` (`str`): Pydantic model name from the registry (e.g. `"CodeFile"`, `"CoderTask"`). REQUIRED
  - `strict` (`bool`): Enable strict type coercion. OPTIONAL — defaults to `True`
- **Returns:** `ValidationResult` — `{"valid": bool, "errors": list[{"loc": list[str], "msg": str, "type": str}] | None}`
- **Constraints:**
  - All models use `extra="forbid"` — unknown fields are rejected
  - Strict mode enforces exact types (no str→int coercion)
  - Schema must exist in the registered model catalog
- **Errors:**
  - `SchemaNotFound` → agent state `failed` if model name not in registry
  - Returns `valid=False` with error list on validation failure (does not raise)
- **Used in:** Step 1 (validate task input), Step 3 (validate CodeFile output), Review C-1, Review C-5

### `llm_step`
- **Type:** Application Function
- **Parameters:**
  - `prompt` (`str`): The code-generation task description. REQUIRED
  - `output_schema` (`str`): Pydantic model name for structured output (e.g. `"CodeGenerationOutput"`). REQUIRED
  - `context` (`list[dict]`): Supporting context — task interface, conventions, requirements. OPTIONAL — defaults to `[]`
  - `max_tokens` (`int`): Maximum response tokens. OPTIONAL — defaults to `8192`
  - `temperature` (`float`): Sampling temperature. OPTIONAL — defaults to `0.0`
- **Returns:** `LLMStepResult` — `{"output": dict[str, Any], "usage": {"input_tokens": int, "output_tokens": int}, "receipt_id": str}`
- **Constraints:**
  - One bounded code-generation call — no loop, no retry, no multi-turn conversation
  - `output` must pass `validate_schema` with the specified `output_schema`
  - Model cannot call tools or access files — receives only the supplied context
  - Timeout: 120 seconds (longer than other agents due to code generation)
- **Errors:**
  - `SchemaNotFound` → agent state `failed` if output_schema not in registry
  - `ValidationError` → agent state `failed` if model output doesn't match schema
  - `ModelTimeout` → agent state `failed` with elapsed time
  - `ModelError` → agent state `failed` with provider error detail
- **Used in:** Step 2 (write the complete file)

---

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

**allowed_tools:** `["Read"]` — reads task inputs (Read is always-allowed by default).

**Recommendation:** Keep on direct OpenAI-compatible calls. If using Anthropic and files are large, enable `eager_input_streaming` on the `store_code_file` tool definition (provider config, not code change).

## Forbidden

- Search the repository or web to find inputs already in the task
- Choose architecture or add dependencies
- Write partial files or patches
- Write to the target repository directly
- Change tests, fixtures, or acceptance items not assigned to this task
