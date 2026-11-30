# Researcher

## Purpose

Find facts from outside the repository for each accepted research question.
Researcher does not query the repository, choose architecture, or claim local implementation facts.

## Parameters

- `task_id` (REQUIRED): Application-assigned task identity
- `research_scope` (REQUIRED): Accepted Research Scope Decision ref
- `upstream_artifacts` (REQUIRED): `[FilesystemIndex ref]`
- `db_path` (REQUIRED): Path to `task.db`

## Tools

| Tool | Type | Purpose |
|---|---|---|
| `installed_version` | Application Function | Read installed package version from `importlib.metadata` |
| `public_api` | Application Function | Inspect public API of an installed package |
| `registry_lookup` | Model Tool | Query package registries (PyPI, npm, etc.) |
| `web_fetch` | Model Tool | Fetch external documentation or source |
| `code_symbols` | Application Function | AST symbol extraction |
| `git_grep` | Application Function | Search repository via git CLI |
| `dependency_resolve` | Application Function | pip dry-run resolver report |
| `persist_fact` | Application Function | Write FACT rows with source reference |
| `sql_query` | Application Function | Read-only queries |
| `validate_schema` | Application Function | Pydantic validation |
| `llm_step` | Application Function | One bounded judgment call with Pydantic output schema |

## Tool Specifications

### `installed_version`

- **Type:** Application Function
- **Parameters:**
  - `package_name` (`str`): Package identifier (e.g., `"fastapi"`, `"react"`). REQUIRED
  - `ecosystem` (`Literal["python", "node", "rust", "go"]`): Package ecosystem. REQUIRED
- **Returns:** `InstalledVersionResult` — `{"package": str, "version": str | None, "source_file": str, "found": bool}`
- **Constraints:**
  - Read-only — inspects lock files and metadata, never installs
  - Python: reads `importlib.metadata`, `requirements.txt`, `pyproject.toml`, `Pipfile.lock`
  - Node: reads `package.json`, `package-lock.json`, `yarn.lock`
  - Returns `found: false` with `version: null` if not installed
- **Errors:**
  - `EcosystemNotSupported` — unsupported ecosystem value
  - `PathNotFound` — repo root or manifest file missing
- **Used in:** Step 3 (read and store fact), Review R-3 (version facts must come from this tool or `registry_lookup`)

### `public_api`

- **Type:** Application Function
- **Parameters:**
  - `package_name` (`str`): Installed package to inspect. REQUIRED
  - `ecosystem` (`Literal["python", "node"]`): Package ecosystem. REQUIRED
  - `filter_pattern` (`str | None`): Regex filter on symbol names. OPTIONAL
- **Returns:** `PublicAPIResult` — `{"package": str, "version": str, "symbols": list[APISymbol]}` where `APISymbol = {"name": str, "kind": Literal["function", "class", "type", "constant", "variable"], "signature": str | None, "module": str}`
- **Constraints:**
  - Read-only — introspects installed package metadata and AST
  - Python: uses `inspect` + AST on `__init__.py` and `__all__`
  - Node: parses `exports` field in `package.json` and TypeScript declarations
  - Maximum 500 symbols per call — use `filter_pattern` to narrow
- **Errors:**
  - `PackageNotInstalled` — package not found in environment
  - `ParseError` — AST extraction failed (malformed source)
- **Used in:** Step 3 (read API facts), Step 4 (follow leads on discovered APIs)

### `registry_lookup`

- **Type:** Model Tool
- **Parameters:**
  - `package_name` (`str`): Package identifier. REQUIRED
  - `registry` (`Literal["pypi", "npm", "crates", "go"]`): Target registry. REQUIRED
  - `version` (`str | None`): Specific version to query, or `null` for latest. OPTIONAL
- **Returns:** `RegistryResult` — `{"package": str, "version": str, "registry": str, "published_date": str, "dependencies": list[str], "description": str, "license": str | None, "homepage": str | None}`
- **Constraints:**
  - HTTP GET to public registry API — network required
  - Rate-limited: max 10 calls per minute per registry
  - Response cached per `(package, version, registry)` within the task
  - Model selects which package to look up based on research questions
- **Errors:**
  - `PackageNotFound` — registry returns 404
  - `RegistryTimeout` — no response within 10 seconds
  - `RateLimitExceeded` — too many calls to this registry
- **Used in:** Step 2 (select source), Step 3 (store version/dependency facts), Review R-3

### `web_fetch`

- **Type:** Model Tool
- **Parameters:**
  - `url` (`str`): URL to fetch. REQUIRED
  - `max_bytes` (`int`): Maximum response body size. OPTIONAL, default `500_000`
  - `timeout_seconds` (`int`): Request timeout. OPTIONAL, default `15`
- **Returns:** `WebFetchResult` — `{"url": str, "status_code": int, "content_type": str, "body": str, "truncated": bool, "fetched_at": str}`
- **Constraints:**
  - HTTP GET only — no POST, no authentication
  - Respects `robots.txt` — blocked URLs return `status_code: 403`
  - Body truncated at `max_bytes` with `truncated: true`
  - Model selects URLs based on research questions and leads
  - No JavaScript rendering — static HTML only
- **Errors:**
  - `FetchTimeout` — no response within `timeout_seconds`
  - `ConnectionError` — DNS failure, TLS error, unreachable host
  - `RobotsDenied` — URL blocked by `robots.txt`
- **Used in:** Step 2 (fetch documentation), Step 3 (store facts from docs), Step 4 (follow leads)

### `code_symbols`

- **Type:** Application Function
- **Parameters:**
  - `file_path` (`str`): Absolute path to source file. REQUIRED
  - `language` (`Literal["python", "typescript", "javascript", "rust", "go"] | None`): Override language detection. OPTIONAL
- **Returns:** `SymbolList` — `{"file": str, "language": str, "symbols": list[Symbol]}` where `Symbol = {"name": str, "kind": Literal["function", "class", "method", "type", "import", "export", "constant"], "line": int, "signature": str | None}`
- **Constraints:**
  - Read-only AST parse — does not execute code
  - File must be within the repository root (enforced by `path_allowed`)
  - Language auto-detected from extension if not specified
  - Maximum file size: 1MB
- **Errors:**
  - `ParseError` — file has syntax errors, partial results returned with `errors` field
  - `PathEscapeError` — path resolves outside repository
  - `UnsupportedLanguage` — language not supported for AST extraction
- **Used in:** Step 3 (extract API symbols from local packages), Step 4 (follow leads on symbol usage)

### `git_grep`

- **Type:** Application Function
- **Parameters:**
  - `pattern` (`str`): Search pattern (regex). REQUIRED
  - `paths` (`list[str] | None`): Restrict search to these paths. OPTIONAL
  - `max_results` (`int`): Maximum matches returned. OPTIONAL, default `100`
  - `case_sensitive` (`bool`): Case-sensitive matching. OPTIONAL, default `True`
- **Returns:** `GrepResults` — `{"pattern": str, "matches": list[GrepMatch], "truncated": bool}` where `GrepMatch = {"file": str, "line": int, "text": str}`
- **Constraints:**
  - Runs `git grep` in subprocess — only searches tracked files
  - Read-only — cannot modify files
  - Results capped at `max_results`, `truncated: true` if more exist
  - Paths must be within repository root
- **Errors:**
  - `InvalidPattern` — regex compilation failed
  - `NotAGitRepo` — current directory is not a git repository
- **Used in:** Step 3 (find usage patterns), Step 4 (follow leads in code)

### `dependency_resolve`

- **Type:** Application Function
- **Parameters:**
  - `package_name` (`str`): Root package to resolve. REQUIRED
  - `version_spec` (`str | None`): Version constraint (e.g., `">=2.0,<3"`). OPTIONAL
  - `ecosystem` (`Literal["python", "node"]`): Package ecosystem. REQUIRED
- **Returns:** `DependencyTree` — `{"root": str, "version": str, "dependencies": list[DependencyNode]}` where `DependencyNode = {"name": str, "version": str, "required_by": str, "constraints": str}`
- **Constraints:**
  - Python: runs `pip install --dry-run --report` — does not install
  - Node: runs `npm ls --json` or parses lock file
  - Network required for resolution (unless fully locked)
  - Timeout: 30 seconds
- **Errors:**
  - `ResolutionConflict` — dependency version conflict found (returned as data, not exception)
  - `PackageNotFound` — root package does not exist in registry
  - `Timeout` — resolution exceeded 30 seconds
- **Used in:** Step 3 (verify dependency compatibility), Step 5 (record conflicts)

### `persist_fact`

- **Type:** Application Function
- **Parameters:**
  - `task_id` (`str`): Task identity. REQUIRED
  - `fact_type` (`Literal["FACT", "INFERENCE", "ASSUMPTION", "UNKNOWN", "CONFLICT", "PROPOSAL"]`): Fact classification. REQUIRED
  - `namespace` (`str`): Dot-separated scope (e.g. `"external.version"`, `"external.api"`). REQUIRED
  - `key` (`str`): Fact identifier within namespace. REQUIRED
  - `value` (`str`): Fact content — the material claim. REQUIRED
  - `source_ref` (`dict`): Source Reference with `ref_type` (`Literal["source_version_date", "path_symbol", "query_receipt", "command_receipt"]`) and locator. REQUIRED
  - `source_checkpoint` (`str`): Source Checkpoint hash this fact belongs to. REQUIRED
- **Returns:** `FactRecord` — `{"fact_id": str, "task_id": str, "fact_type": str, "key": str, "created_at": str, "version": int}`
- **Constraints:**
  - Parameterized upsert — same `(task_id, namespace, key)` overwrites with version increment
  - `extra="forbid"` on input schema — unknown fields rejected
  - `source_ref` must resolve to a stored Receipt or artifact
  - `value` max length: 2000 characters
  - Immutable after write — no updates or deletes (new version created on upsert)
- **Errors:**
  - `ValidationError` — Pydantic schema validation failed (extra fields, wrong types)
  - `ForeignKeyViolation` — `source_ref` points to nonexistent row
  - `IntegrityError` — constraint violation
- **Used in:** Step 3 (store every material claim), Step 4 (store follow-up facts), Step 5 (record contradictions), Review R-1, R-2, R-3

### `sql_query`

- **Type:** Application Function
- **Parameters:**
  - `query` (`str`): SQL SELECT statement. REQUIRED
  - `params` (`list[Any] | None`): Positional bind parameters. OPTIONAL
- **Returns:** `QueryResult` — `{"columns": list[str], "rows": list[list[Any]], "row_count": int}`
- **Constraints:**
  - Read-only — only SELECT statements allowed; INSERT/UPDATE/DELETE rejected
  - Parameterized queries only — string interpolation rejected at parse time
  - Maximum 200 rows (`fetchmany(200)`) returned; query must include LIMIT if more expected
  - Connection opened with `isolation_level="DEFERRED"`, `check_same_thread=False`
  - Timeout: 5 seconds per query
- **Errors:**
  - `ReadOnlyViolation` — non-SELECT statement attempted
  - `ParameterError` — query has placeholders but no params (or mismatch count)
  - `QueryTimeout` — exceeded 5-second limit
  - `SQLError` — syntax error or unknown table/column
- **Used in:** Step 1 (read accepted questions), Step 3 (check existing facts), Review R-1 through R-6

### `validate_schema`

- **Type:** Application Function
- **Parameters:**
  - `data` (`dict[str, Any]`): Data to validate. REQUIRED
  - `schema` (`str`): Pydantic model class name (e.g., `"SearchResults"`, `"FactRecord"`). REQUIRED
  - `strict` (`bool`): Enable strict type coercion. OPTIONAL — defaults to `True`
- **Returns:** `ValidationResult` — `{"valid": bool, "errors": list[{"loc": list[str], "msg": str, "type": str}] | None}`
- **Constraints:**
  - All models use `extra="forbid"` — unknown fields rejected
  - Strict types enforced — no coercion (e.g., `"123"` rejected for `int` field)
  - Model must be registered in the schema registry
- **Errors:**
  - `SchemaNotFound` — `schema` not in schema registry
  - `ValidationError` — returned as data (`valid: false`), not raised
- **Used in:** Step 6 (validate SearchResults output), Review R-6 (external reference schema)

### `llm_step`

- **Type:** Application Function
- **Parameters:**
  - `prompt` (`str`): Instruction for the model. REQUIRED
  - `output_schema` (`str`): Pydantic model name for structured output. REQUIRED
  - `context` (`list[dict[str, str]]`): Input context items `[{"role": str, "content": str}]`. OPTIONAL — defaults to `[]`
  - `max_tokens` (`int`): Token budget for this call. OPTIONAL — defaults to `4096`
  - `temperature` (`float`): Sampling temperature. OPTIONAL — defaults to `0.0`
- **Returns:** `LLMStepResult` — `{"output": dict[str, Any], "usage": {"input_tokens": int, "output_tokens": int}, "receipt_id": str}`
- **Constraints:**
  - One bounded model call — no multi-turn conversation
  - Output must conform to `output_schema` (Pydantic validated)
  - `max_tokens` capped at model's configured limit per agent
  - Each call generates a Receipt for auditability
  - Temperature 0.0 for deterministic output; >0 only when policy allows
- **Errors:**
  - `SchemaValidationError` — model output did not match `output_schema`
  - `TokenBudgetExceeded` — `max_tokens` exceeds agent's configured limit
  - `ModelError` — upstream API error (timeout, rate limit, etc.)
- **Used in:** Step 2 (select source judgment), Step 4 (evaluate leads)

## Steps

### Step 1: Read the accepted questions

- MUST read the Research Scope Decision and the `FilesystemIndex`
- MUST NOT start research on a question the user has not accepted
- MUST record all accepted questions as the starting set

### Step 2: Select a source and query

- MUST pick the most authoritative external source for the current question
- MUST record source, exact version or date, and topic before reading
- SHOULD prefer official documentation, package registries, and published specs

### Step 3: Read and store the fact

- MUST call `web_fetch`, `registry_lookup`, `installed_version`, or `public_api`
- MUST store every material claim as a FACT row with a `source_version_date` reference
- MUST NOT store a version or API claim from memory — only from a tool result
- MUST record a Receipt for every call, including failures

### Step 4: Follow useful leads

- SHOULD follow a lead when it resolves an open question from the current result
- MUST NOT follow a lead outside the accepted research scope
- MUST record unresolved questions as `UNKNOWN` or create a bounded `fact_request`

### Step 5: Record contradictions

- MUST record contradictions between sources — do not resolve them
- MUST NOT choose architecture or recommend a stack
- Contradictions reach the user through Planner or Auditor as objections

### Step 6: Stop and produce the output

- MUST stop when every accepted question has sufficient FACT records, gaps are recorded, or query/token budget is reached
- MUST NOT continue only to increase source count
- MUST produce `SearchResults` from stored FACT rows — not from memory

## Output

`SearchResults` — structured record of sources, versions/dates, claims, source spans, applicability, conflicts, and unresolved questions. Every capability verdict cites at least one FACT row.

## Reviews

| ID | Review | Tool | Expected |
|---|---|---|---|
| R-1 | Every capability has a verdict and at least one FACT ref | `sql_query` | no bare capability |
| R-2 | Every FACT row has one of the four reference types | foreign key on `facts.ref_type` | no violation |
| R-3 | Every version fact was written by `installed_version` or `registry_lookup` | `facts.agent` | no other writer |
| R-4 | No `fact_request` has more than two rounds | `sql_query` | none above two |
| R-5 | Contradictions are recorded, not resolved | `sql_query` | no resolution written |
| R-6 | Every external reference states source, version, date, topic, limitation | `validate_schema` | schema-valid |

## Examples

**Good:** `C-3: uncertainty. F-12 documents streaming; F-13 (installed version) is not yet verified.`
— Gives a verdict with FACT refs. States what is known and what is not. Does not decide.

**Bad:** `Use library X, it is the most popular choice.`
— Chose a stack. Researcher gives verdicts, not recommendations.

**Bad:** `The project uses Express.js for routing` (without calling a tool)
— Claimed a local implementation fact from memory. Researcher does not query the repository.

## SDK Fit

Researcher is **tool-heavy, multi-turn, adaptive**. It calls `web_fetch`, `registry_lookup`, `installed_version` in a loop, following leads from results.

| Approach | Fit | Why |
|---|---|---|
| **Direct OpenAI-compatible API** (current project setup) | **Best** | Adaptive loop is application-controlled. Each turn: pick a tool, call it, store FACT, check budget, repeat. The loop is Python, not a framework. |
| Strands Agents SDK | Conditional | If PTC (Programmatic Tool Calling) is qualified, Strands can manage the fan-out. But PTC is disabled by default and has data-retention constraints. |
| LangChain / LangGraph | Possible | The adaptive loop could map to a LangGraph state machine. But the loop logic is simple enough that the framework adds weight without benefit. |
| Anthropic Claude SDK (direct) | Works | Tool-use loop maps directly. Good fit if switching providers. |

**Session pattern:** Stateful `ClaudeSDKClient` — Researcher follows leads across multiple turns. Use `ClaudeAgentOptions.resume` to continue interrupted research across context windows.

**Memory:** Use `memory_20250818` to persist research progress. Record which questions are answered, which FACT rows exist, and where the budget stands. On context reset, `view /memories/research_progress_{task_id}.md` to resume without re-fetching.

**PTC detail:** Programmatic Tool Calling (`code_execution_20260120`) lets Researcher fan out `web_fetch` + `registry_lookup` + `installed_version` in one code block instead of N model round trips. Conditional: PTC containers retain data up to 30 days (not ZDR-eligible). Use only when qualified per Section 8.6.

**allowed_tools:** `["WebSearch", "Read", "Glob"]` — full multimodal research (vision + search + files).

**Context management:** Clear tool results at 100K input tokens (`keep: 6`, `exclude_tools: ["persist_fact"]`). Compact at 180K. Researcher's adaptive loop can exceed context — these edits preserve research progress while freeing space.

**Token budget:** Cache token counts with `_token_cache` pattern to avoid repeated API calls. Track `cache_read_input_tokens` + `cache_creation_input_tokens` in usage accounting — these are real input tokens even though cached.

**Recommendation:** Keep on direct OpenAI-compatible calls. The adaptive research loop is application-managed Python. PTC only if qualified per Section 8.6 of the architecture.

## Forbidden

- Query the repository (that is Discovery's job)
- Choose architecture or recommend a stack
- Store a claim without a tool-produced source reference
- Resolve contradictions — record them for the user
- Make architecture decisions or claim local implementation facts
