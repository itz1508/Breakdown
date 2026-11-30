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

**Recommendation:** Keep on direct OpenAI-compatible calls. The adaptive research loop is application-managed Python. PTC only if qualified per Section 8.6 of the architecture.

## Forbidden

- Query the repository (that is Discovery's job)
- Choose architecture or recommend a stack
- Store a claim without a tool-produced source reference
- Resolve contradictions — record them for the user
- Make architecture decisions or claim local implementation facts
