# ENTRY_CATALOG

This document catalogs the smallest useful programming and runtime entry forms available to Breakdown engineers before any larger architecture is proposed.

It follows two constraints:

1. **SDK first, invention last.**
2. **Simple entry first, additive capability second.**

## Scope and evidence

- `Breakdown status: Existing` refers to the current `review/workflow-restructure` tip inspected in this worktree.
- Baseline commit `bfa1a5ad83224e8c21ad32c50bfd1a7b51174af6` was inspected first to ground terminology and avoid inventing history.
- “Existing” means a concrete definition or caller was found in inspected source, not just a filename, README mention, or external doc.
- “External reference” means the concept is documented in an official product or language source but is not proof that Breakdown implements it.

## Status taxonomy

| Status | Meaning |
|---|---|
| `Existing` | Implemented in the inspected Breakdown source. |
| `Language primitive` | Owned by Python, even when Breakdown uses it extensively. |
| `External reference` | Official platform or language feature outside Breakdown’s implementation surface. |
| `Candidate` | Adjacent to current Breakdown code, but not standardized as a public Breakdown abstraction. |
| `Not implemented` | No implementation was found in the inspected Breakdown source. |

## Basic entry taxonomy

| Category | Meaning | Typical owner |
|---|---|---|
| Programming | Python syntax or type-level construct | Python runtime, standard library, your module |
| Application | Stable way another part of the app enters a capability | Breakdown package/module/class/function |
| Tool | Operation exposed to a model, host, or integration boundary | App code, SDK, or provider |
| Hook | Logic invoked by a host lifecycle point | Host runtime or framework |
| Chat | Prompt/message/session/event conversation surface | Chat API or chat runtime |
| Runtime | Execution model, scheduling, streaming, or sandbox behavior | Python runtime or host platform |
| Rule | Validation, permission, contract, or lifecycle constraint | App validators, policies, schemas, guards |
| Capability | Higher-level reusable surface such as agent, skill, provider, or storage | App architecture or external platform |

## Selection guide

- Start with `def` for one independent operation.
- Use `class` when state, configuration, related operations, or resource lifecycle must stay together.
- Use a data model when data must cross a boundary with validation or consistent shape.
- Use `Protocol` when multiple implementations must satisfy one interface without forcing inheritance.
- Use a model-callable tool definition only when a model or external caller must choose and invoke the operation.
- Use a hook only when a host runtime must invoke logic at a defined lifecycle point.
- Use a stable entrypoint when an external caller needs a durable place to enter the capability.
- Use `async` only when the work benefits from non-blocking execution or concurrency.
- Use a Skill only if the runtime actually supports selectively loaded instructions and resources.
- Use MCP only when protocol-level interoperability with external tools or servers is required.

### Smallest-suitable decision table

| Requirement | Smallest suitable construct | Why not larger yet |
|---|---|---|
| One operation with explicit inputs/outputs | `def` | A class adds ceremony without new value. |
| Same operation, but it must await non-blocking work | `async def` | An async wrapper around blocking code adds little unless you also offload or change the I/O layer. |
| Shared mutable state or owned resource lifecycle | `class` | Multiple free functions make state flow harder to reason about. |
| Validated request/response payload | Dataclass or validation model | A class with behavior is unnecessary if the problem is just data shape. |
| Multiple interchangeable implementations | `Protocol` | A base class is heavier when only structural compatibility is needed. |
| External caller needs a stable code entry | Public function, facade class, CLI `main`, or package entry | Internal helpers are too unstable. |
| Model must choose and call an operation | Tool schema + tool handler | A normal function alone is not selectable by the model. |
| Host must run logic at a lifecycle point | Hook or callback registered with that host | Polling or manual calls are the wrong control flow. |
| Need concurrent waiting over many I/O tasks | `asyncio` tasks or `TaskGroup` | Threads or classes do not solve scheduling semantics by themselves. |
| Need cross-system tool interoperability | MCP client/server roles | Ad hoc JSON-over-HTTP is not the MCP protocol. |
| Need reusable, selectively loaded instructions | Skill | A Python class is not a selective instruction-loading mechanism. |

## Section A — Basic programming entries

### Fast distinctions

| Construct | What it is | Not the same as |
|---|---|---|
| `def` | Defines a function | Calling the function or returning from it |
| `return` | Ends the current function and hands back a value | Defining the function |
| Function arguments | Values accepted by a function signature | Stored object state |
| Function call | Execution of a callable with arguments | Definition of the callable |
| `class` | Defines a new type | An instance of that type |
| Instance | One object created from a class | The class definition itself |
| Attribute | Data reachable on an object/module | A method call |
| Method | Function bound on a class/object | Free function or plain data attribute |
| Object state | Data retained on an object across calls | One call’s local variables |
| Dataclass | Convenience decorator for structured Python classes | Validation model with boundary checking |
| Validation model | Model that validates/coerces boundary data | Plain dataclass with no built-in validation |
| Iterator | Object with `__next__()` consumed over time | Generator syntax specifically |
| Generator | Function or expression that yields successive values | Any iterator implementation |
| Type annotation | Type hint on a name/signature | Runtime enforcement by itself |
| `Protocol` | Structural interface contract | Concrete implementation or inheritance requirement |
| `if` / `elif` / `else` | Branch on boolean conditions | Pattern matching on structured shapes |
| `match` | Branch on patterns and structure | General replacement for every `if` |

### Function entry (`def`)

| Field | Value |
|---|---|
| Entry | Function entry (`def`) |
| Category | Programming |
| Form | `def summarize(text: str) -> str: ...` |
| Definition | A named callable defined with `def`. |
| Purpose | Encapsulates one operation with explicit inputs and outputs. |
| Caller | Application code, another function, a method, a framework, or a test. |
| Execution owner | Python runtime in the current process. |
| Inputs | Positional and keyword arguments. |
| Output | `return` value or raised exception. |
| State | No owned state by default. |
| Lifecycle | Not applicable. |
| Sync/async | Synchronous unless declared with `async def`. |
| Use when | One operation is independent and does not need owned lifecycle state. |
| Avoid when | Multiple operations must share mutable state or resource ownership. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “More Control Flow Tools”, Python 3.11 tutorial, https://docs.python.org/3.11/tutorial/controlflow.html, checked 2026-12-11; Breakdown examples: `agents/session.py:56`, `system/guardrails/chat/orchestration.py:121`. |

### Async function (`async def`)

| Field | Value |
|---|---|
| Entry | Async function (`async def`) |
| Category | Programming |
| Form | `async def summarize_sources(...) -> SourceSummary: ...` |
| Definition | A coroutine function declared with `async def`; calling it produces a coroutine object. |
| Purpose | Expresses non-blocking control flow that can await other awaitables. |
| Caller | Other coroutines, task schedulers, or top-level `asyncio.run(...)`. |
| Execution owner | Python event loop after the coroutine is awaited or scheduled. |
| Inputs | Positional and keyword arguments. |
| Output | Awaited result or raised exception. |
| State | No owned state by default. |
| Lifecycle | Not applicable. |
| Sync/async | Asynchronous. |
| Use when | The operation benefits from cooperative waiting, concurrency, or async composition. |
| Avoid when | The code is purely blocking and you have no non-blocking I/O or offloading plan. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks” → “Coroutines”, https://docs.python.org/3.11/library/asyncio-task.html, checked 2026-12-11; Breakdown examples: `agents/capabilities/summarization/summary.py:164`, `agents/capabilities/summarization/summarizer.py:319`, `agents/tools/web_search.py:110`. |

### Class entry (`class`)

| Field | Value |
|---|---|
| Entry | Class entry (`class`) |
| Category | Programming |
| Form | `class ChatInferenceClient: ...` |
| Definition | A class definition that creates a new object type. |
| Purpose | Groups related behavior and state under one type. |
| Caller | Application code instantiating the class or subclassing it. |
| Execution owner | Python runtime. |
| Inputs | Constructor arguments plus later method calls. |
| Output | A type; later, instances of that type. |
| State | Usually yes, through instance attributes. |
| Lifecycle | Constructor plus any explicit cleanup or context-manager protocol. |
| Sync/async | Either; depends on methods. |
| Use when | Shared configuration, resource ownership, or related operations justify an object surface. |
| Avoid when | One independent operation would be simpler as a function. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “Classes”, https://docs.python.org/3.11/tutorial/classes.html, checked 2026-12-11; Breakdown examples: `system/integration/databricks/chat_inference/client.py:24`, `agents/workflow/session_runner.py:24`, `discovery/explorer.py:73`. |

### Object and instance

| Field | Value |
|---|---|
| Entry | Object and instance |
| Category | Programming |
| Form | `client = ChatInferenceClient(settings)` |
| Definition | An instance is one concrete object created from a class; an object is the runtime value carrying attributes and methods. |
| Purpose | Holds state and behavior together across multiple calls. |
| Caller | Code that instantiates the class. |
| Execution owner | Python runtime. |
| Inputs | Constructor arguments and later attribute/method access. |
| Output | A concrete object reference. |
| State | Usually yes. |
| Lifecycle | Determined by constructor, context-manager use, or garbage collection. |
| Sync/async | Depends on the object's methods. |
| Use when | You need a durable handle to configuration, resources, or related operations. |
| Avoid when | The value would only wrap one stateless function call. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, “Classes”; Breakdown examples: `tests/test_chat_inference.py:109`, `tests/test_sessions.py:48`, `tests/test_summary_api.py:29`. |

### Method

| Field | Value |
|---|---|
| Entry | Method |
| Category | Programming |
| Form | `client.ask(prompt)` |
| Definition | A function defined on a class and accessed through a class or instance. |
| Purpose | Operates relative to an object’s state or type-level behavior. |
| Caller | Application code using an object or class. |
| Execution owner | Python runtime. |
| Inputs | The bound object plus declared parameters. |
| Output | Return value or raised exception. |
| State | Usually reads or mutates object state. |
| Lifecycle | Not applicable beyond the owning object’s lifecycle. |
| Sync/async | Depends on the method. |
| Use when | Behavior is naturally attached to an object or type. |
| Avoid when | The function does not need object context. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, “Classes”; Breakdown examples: `system/integration/databricks/chat_inference/client.py:56`, `agents/tools/base.py:19`, `agents/workflow/session_contracts.py:26`. |

### Data model

| Field | Value |
|---|---|
| Entry | Data model |
| Category | Programming |
| Form | `class RetrievedDocument: ...` or `class SourceSummaryInput(BaseModel): ...` |
| Definition | A structured record type whose main job is to hold and communicate data across boundaries. |
| Purpose | Makes payload shape explicit and reusable. |
| Caller | Constructors, validators, deserializers, and boundary adapters. |
| Execution owner | Python runtime and any validation library used by the model. |
| Inputs | Field values. |
| Output | One validated or constructed record value. |
| State | Yes, as field values. |
| Lifecycle | Construction, optional validation, later read/serialization. |
| Sync/async | Synchronous by default. |
| Use when | Request, response, configuration, or event payloads need stable structure. |
| Avoid when | You only need a temporary local variable or one-off tuple. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, “Classes”; Breakdown examples: `system/guardrails/chat/core/contracts.py:18`, `agents/capabilities/summarization/contracts.py:195`, `agents/session.py:25`. |

### Dataclass

| Field | Value |
|---|---|
| Entry | Dataclass |
| Category | Programming |
| Form | `@dataclass(frozen=True)` on a class such as `class GuardConfig: ...` |
| Definition | A class decorated with `@dataclass` to auto-generate boilerplate such as `__init__`, comparisons, and representation. |
| Purpose | Provides lightweight structured objects without hand-writing common methods. |
| Caller | Class constructor callers. |
| Execution owner | Python runtime and `dataclasses`. |
| Inputs | Declared field values. |
| Output | A structured Python object. |
| State | Yes, as fields. |
| Lifecycle | Construction; optional immutability via `frozen=True`. |
| Sync/async | Synchronous. |
| Use when | You want plain structured state without framework-style validation. |
| Avoid when | You need strong input validation/coercion at boundary entry. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, `dataclasses`, https://docs.python.org/3.11/library/dataclasses.html, checked 2026-12-11; Breakdown examples: `system/guardrails/chat/core/contracts.py:18`, `system/guardrails/chat/orchestration.py:28`, `observability/tracing_runtime.py:14`. |

### Validation model

| Field | Value |
|---|---|
| Entry | Validation model |
| Category | Programming |
| Form | `class SourceSummaryInput(Contract): ...` |
| Definition | A model whose constructor validates and often coerces external input into a declared shape. |
| Purpose | Protects boundaries where untrusted or loosely typed data enters the application. |
| Caller | Deserializers, adapters, tests, and boundary constructors. |
| Execution owner | Validation library plus Python runtime. |
| Inputs | Raw boundary payload fields. |
| Output | A validated model or a validation error. |
| State | Yes, as validated fields. |
| Lifecycle | Construction, validation, later serialization or access. |
| Sync/async | Synchronous validation in current Breakdown models. |
| Use when | API input, tool input, configuration, or event payloads need enforcement. |
| Avoid when | Internal data is already trusted and simple dataclasses are enough. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, `typing` and class mechanics; Breakdown examples: `agents/capabilities/summarization/contracts.py:195`, `agents/workflow/session_contracts.py:10`, `agents/session.py:25`. |

### Type contract

| Field | Value |
|---|---|
| Entry | Type contract |
| Category | Programming |
| Form | `Retriever = Callable[[str], Sequence[RetrievedDocument]]` |
| Definition | A declared expected shape for data or callables, expressed with annotations, aliases, models, or protocols. |
| Purpose | States what a caller may provide and what an implementation must satisfy. |
| Caller | Static type checker, reviewers, implementers, and boundary code. |
| Execution owner | Mostly humans and type checkers; runtime only if paired with validation. |
| Inputs | Annotated types or model fields. |
| Output | Not applicable. |
| State | Not applicable. |
| Lifecycle | Not applicable. |
| Sync/async | Depends on the contract. |
| Use when | Multiple parts of the system need a shared meaning for shape or callable behavior. |
| Avoid when | A local variable needs no reusable contract. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, `typing`, https://docs.python.org/3.11/library/typing.html, checked 2026-12-11; Breakdown examples: `system/guardrails/chat/core/contracts.py:31`, `system/guardrails/chat/core/contracts.py:35`, `agents/capabilities/summarization/contracts.py:195`. |

### Type annotation

| Field | Value |
|---|---|
| Entry | Type annotation |
| Category | Programming |
| Form | `question: str`, `-> SourceSummary` |
| Definition | Syntax that attaches type hints to names, parameters, returns, or attributes. |
| Purpose | Documents intent and enables static analysis. |
| Caller | Type checkers, editors, reviewers, and some runtime libraries. |
| Execution owner | Mostly tooling; Python stores the annotation metadata. |
| Inputs | Annotated names and types. |
| Output | Not applicable. |
| State | Not applicable. |
| Lifecycle | Not applicable. |
| Sync/async | Not applicable. |
| Use when | Public or nontrivial internal interfaces benefit from precise shape hints. |
| Avoid when | You expect annotations alone to enforce runtime validation. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, `typing`; Breakdown examples: `agents/session.py:56`, `system/guardrails/chat/orchestration.py:121`, `agents/tools/base.py:14`. |

### Protocol

| Field | Value |
|---|---|
| Entry | Protocol |
| Category | Programming |
| Form | `class TextExtractor(Protocol): ...` |
| Definition | A structural interface contract: any object that matches the required members satisfies it without explicit inheritance. |
| Purpose | Allows multiple interchangeable implementations without a rigid base class. |
| Caller | Implementers, type checkers, and callers expecting the protocol surface. |
| Execution owner | Mostly static tooling; runtime behavior is ordinary Python method dispatch. |
| Inputs | Required attributes and methods. |
| Output | Not applicable. |
| State | Not applicable. |
| Lifecycle | Not applicable. |
| Sync/async | Depends on the required members. |
| Use when | You care about callable shape or method availability, not inheritance lineage. |
| Avoid when | You need shared base-class behavior or explicit lifecycle hooks. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, `typing`; Breakdown examples: `discovery/text_extraction.py:28`, `agents/workflow/session_runner.py:17`. |

### Decorator

| Field | Value |
|---|---|
| Entry | Decorator |
| Category | Programming |
| Form | `@dataclass(frozen=True)` or `@contextmanager` |
| Definition | Syntax that transforms or wraps a function or class definition at definition time. |
| Purpose | Adds behavior declaratively without changing each call site. |
| Caller | Python applies it when the definition is executed. |
| Execution owner | Python runtime and the decorator implementation. |
| Inputs | A function, class, or callable being decorated. |
| Output | A replaced or augmented callable/class object. |
| State | Depends on the decorator. |
| Lifecycle | Runs when the definition executes, not when the function is later called. |
| Sync/async | Depends on what the decorator returns. |
| Use when | Reusable definition-time behavior is clearer than repeating wrapper logic. |
| Avoid when | A plain function call is simpler and the behavior is not definition-wide. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11 glossary “decorator”, https://docs.python.org/3.11/glossary.html, checked 2026-12-11; Python 3.11 `contextlib`, https://docs.python.org/3.11/library/contextlib.html, checked 2026-12-11; Breakdown examples: `observability/tracing_runtime.py:56`, `system/guardrails/chat/core/contracts.py:17`, `agents/capabilities/summarization/contracts.py:10`. |

### Conditional (`if`, `match`)

| Field | Value |
|---|---|
| Entry | Conditional (`if`, `match`) |
| Category | Programming |
| Form | `if x: ... elif y: ... else: ...` or `match value: case ...` |
| Definition | Branching syntax. `if` branches on boolean conditions; `match` branches on patterns and structural shape. |
| Purpose | Selects behavior based on runtime state. |
| Caller | Not applicable. |
| Execution owner | Python runtime. |
| Inputs | Expressions or patterns over current values. |
| Output | Not applicable directly; affects control flow. |
| State | Not applicable. |
| Lifecycle | Not applicable. |
| Sync/async | Not applicable. |
| Use when | `if` for straightforward boolean logic; `match` for structured pattern dispatch. |
| Avoid when | Nested branching hides a simpler data-driven dispatch or table lookup. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “More Control Flow Tools” (`if`, `match`), https://docs.python.org/3.11/tutorial/controlflow.html, checked 2026-12-11; Breakdown examples: `system/guardrails/chat/orchestration.py:121`, `agents/workflow/session_runner.py:137`. |

### Exception handling

| Field | Value |
|---|---|
| Entry | Exception handling |
| Category | Programming |
| Form | `try: ... except Exception as exc: ...` |
| Definition | Python’s mechanism for non-local error signaling and recovery. |
| Purpose | Separates the normal path from failure handling. |
| Caller | Any code that catches or raises exceptions. |
| Execution owner | Python runtime. |
| Inputs | Raised exception objects. |
| Output | Recovery result, re-raised exception, or transformed error. |
| State | Not applicable. |
| Lifecycle | Starts when an exception is raised and unwinds until handled. |
| Sync/async | Applies in both sync and async code. |
| Use when | Failure must be propagated, translated, logged, or bounded. |
| Avoid when | Ordinary expected branching can be expressed more clearly with explicit conditions. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11 tutorial and glossary; Breakdown examples: `agents/session.py:70`, `agents/tools/mcp_tool.py:35`, `system/integration/databricks/structured_generation.py:38`. |

### Context manager

| Field | Value |
|---|---|
| Entry | Context manager |
| Category | Programming |
| Form | `with closing(conn): ...` or `@contextmanager` |
| Definition | An object or factory that defines enter/exit behavior around a block. |
| Purpose | Binds resource setup and cleanup to block scope. |
| Caller | Code using `with` or `async with`. |
| Execution owner | Python runtime plus the context manager implementation. |
| Inputs | A managed resource or context-manager factory. |
| Output | Optional value from `__enter__` or yielded object. |
| State | Often yes, because it manages a resource lifecycle. |
| Lifecycle | Enter before the block; exit after the block, including on exceptions. |
| Sync/async | Either, depending on the protocol used. |
| Use when | Resource lifetime must be deterministic and scoped. |
| Avoid when | There is no setup/cleanup boundary to manage. |
| Breakdown status | `Existing` |
| Source | Python 3.11 `contextlib`; Breakdown examples: `observability/tracing_runtime.py:57`, `agents/workflow/event_store.py:32`, `discovery/explorer.py:150`. |

### Iterator and generator

| Field | Value |
|---|---|
| Entry | Iterator and generator |
| Category | Programming |
| Form | `for token in client.ask_stream(...): ...` |
| Definition | An iterator produces values one at a time via `__next__`; a generator is a concise way to create such an iterator with `yield`. |
| Purpose | Supports incremental production and consumption of values. |
| Caller | Loops, comprehensions, or explicit iteration. |
| Execution owner | Python runtime. |
| Inputs | Consumer requests for the next value. |
| Output | Successive values until exhaustion. |
| State | Yes, implicit iteration position. |
| Lifecycle | Begins at first iteration and ends at exhaustion or close. |
| Sync/async | Either sync iterator/generator or async variants. |
| Use when | You want streaming or incremental delivery instead of one large result. |
| Avoid when | The full materialized result is simpler and already cheap. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, “Classes” → “Iterators” and “Generators”, https://docs.python.org/3.11/tutorial/classes.html, checked 2026-12-11; Breakdown examples: `system/integration/databricks/chat_inference/client.py:102`, `agents/workflow/session_runner.py:17`. |

### Module and package

| Field | Value |
|---|---|
| Entry | Module and package |
| Category | Programming |
| Form | `system.guardrails.chat` or `agents.capabilities.summarization` |
| Definition | A module is a Python file namespace; a package is a directory-based namespace grouping modules. |
| Purpose | Organizes code and controls import boundaries. |
| Caller | Importing code and package loaders. |
| Execution owner | Python import system. |
| Inputs | Import statements and package layout. |
| Output | Imported module objects and package namespaces. |
| State | Module globals can retain state. |
| Lifecycle | Created on import and cached in `sys.modules`. |
| Sync/async | Import itself is synchronous. |
| Use when | Behavior or data belongs in a stable namespace boundary. |
| Avoid when | A new module/package would only mirror a single trivial helper without boundary value. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “Classes” (module namespace discussion) and `__main__`, https://docs.python.org/3.11/tutorial/classes.html and https://docs.python.org/3.11/library/__main__.html, checked 2026-12-11; Breakdown examples: `agents/capabilities/summarization/__init__.py:36`, `system/guardrails/chat/__init__.py:84`. |

### Public import/export

| Field | Value |
|---|---|
| Entry | Public import/export |
| Category | Programming |
| Form | `from ... import Summary`; `__all__ = [...]` |
| Definition | The names a package intentionally exposes to consumers. |
| Purpose | Separates stable public surface from internal helpers. |
| Caller | Importers and package maintainers. |
| Execution owner | Python import system and package code. |
| Inputs | Imported/exported names. |
| Output | Publicly reachable symbols. |
| State | Not applicable. |
| Lifecycle | Determined when the module is imported. |
| Sync/async | Synchronous import behavior. |
| Use when | Consumers need a stable, curated package surface. |
| Avoid when | Every internal helper is re-exported without boundary intent. |
| Breakdown status | `Existing` |
| Source | Python module/package mechanics; Breakdown exports: `agents/capabilities/summarization/__init__.py:36`, `system/guardrails/chat/__init__.py:84`, `system/integration/databricks/chat_inference/__init__.py:11`. |

### Program entry (`main`, `__main__`)

| Field | Value |
|---|---|
| Entry | Program entry (`main`, `__main__`) |
| Category | Programming |
| Form | `def main() -> int: ...` then `if __name__ == "__main__": sys.exit(main())` |
| Definition | Top-level code path used when a module or package is executed as a program rather than imported as a library. |
| Purpose | Keeps CLI/script startup separate from import-time behavior. |
| Caller | Python interpreter, `python -m ...`, or package entry-point wrapper. |
| Execution owner | Python interpreter. |
| Inputs | Command-line arguments, environment, stdin/stdout. |
| Output | Exit status and side effects. |
| State | Often initializes runtime state for the program. |
| Lifecycle | Starts at process entry and ends at process exit. |
| Sync/async | Usually synchronous at the boundary, even if it later drives async work. |
| Use when | You need a script or CLI boundary. |
| Avoid when | Library code should execute on import. |
| Breakdown status | `Existing` |
| Source | Python 3.11 `__main__`, https://docs.python.org/3.11/library/__main__.html, checked 2026-12-11; Breakdown example: `system/integration/databricks/chat_inference/cli.py:20`, `system/integration/databricks/chat_inference/cli.py:123`. |

## Section B — Application entrypoints

### Public library entrypoint

| Field | Value |
|---|---|
| Entry | Public library entrypoint |
| Category | Application |
| Form | `from agents.capabilities.summarization import Summary, SessionSummarizer` |
| Definition | The public symbol or package surface another Python consumer imports to use a capability. |
| Purpose | Gives callers a stable, documented starting point. |
| Caller | Other Python modules, tests, or downstream packages. |
| Execution owner | The imported Breakdown module/package. |
| Inputs | Imported symbol names and later method/function arguments. |
| Output | Reachable public API surface. |
| State | Depends on the imported symbol. |
| Lifecycle | Import-time plus later calls. |
| Sync/async | Depends on the imported symbol. |
| Use when | Another Python caller must use Breakdown as a library. |
| Avoid when | Only an internal helper is needed and stability is not promised. |
| Breakdown status | `Existing` |
| Source | Public export surfaces: `agents/capabilities/summarization/__init__.py:36`, `system/guardrails/chat/__init__.py:84`; public-import verification: `tests/test_environment.py:17`. |

### Function entrypoint

| Field | Value |
|---|---|
| Entry | Function entrypoint |
| Category | Application |
| Form | `execute_chat_request(...)` |
| Definition | A function intentionally used as the stable way to enter an application capability. |
| Purpose | Offers a simple boundary without forcing object ownership on the caller. |
| Caller | Application code, tests, or adapters. |
| Execution owner | The module defining the function. |
| Inputs | Function parameters. |
| Output | Return value or raised exception. |
| State | Usually no owned state beyond parameters and downstream objects. |
| Lifecycle | Per call. |
| Sync/async | Depends on the function. |
| Use when | The caller needs one clear operation boundary. |
| Avoid when | The surface must hold long-lived configuration or resources across multiple calls. |
| Breakdown status | `Existing` |
| Source | `system/guardrails/chat/orchestration.py:121`; endorsed in `README.md:60`, `observability/index.md:32`, exercised in `tests/guardrails/unit/test_chat_orchestration.py:53`. |

### Class constructor or facade entrypoint

| Field | Value |
|---|---|
| Entry | Class constructor or facade entrypoint |
| Category | Application |
| Form | `Summary(generator=...)` or `ChatInferenceClient(settings)` |
| Definition | A class whose constructor establishes the main surface a caller uses afterward. |
| Purpose | Packages configuration plus related operations into one object entry. |
| Caller | Library consumers, adapters, tests. |
| Execution owner | The constructed object. |
| Inputs | Constructor parameters. |
| Output | Configured instance. |
| State | Yes. |
| Lifecycle | Construction, repeated method use, optional cleanup. |
| Sync/async | Depends on methods. |
| Use when | The capability naturally owns configuration or reusable collaborators. |
| Avoid when | A one-shot function call would do. |
| Breakdown status | `Existing` |
| Source | `agents/capabilities/summarization/summary.py:124`, `system/integration/databricks/chat_inference/client.py:24`, `discovery/explorer.py:73`; callers: `tests/test_summary_api.py:29`, `tests/test_chat_inference.py:109`. |

### Program entrypoint

| Field | Value |
|---|---|
| Entry | Program entrypoint |
| Category | Application |
| Form | `python -m system.integration.databricks.chat_inference.cli` |
| Definition | The module-level top of a runnable program. |
| Purpose | Starts a process-oriented workflow rather than a library call. |
| Caller | Python interpreter or shell user. |
| Execution owner | Process entry module. |
| Inputs | CLI args, environment, stdin/stdout. |
| Output | Exit status and terminal output. |
| State | Process-local runtime state. |
| Lifecycle | Whole process run. |
| Sync/async | Usually synchronous at the boundary. |
| Use when | A human or script needs to launch the capability from the command line. |
| Avoid when | Another Python module can call the library API directly. |
| Breakdown status | `Existing` |
| Source | `system/integration/databricks/chat_inference/cli.py:20`, `system/integration/databricks/chat_inference/cli.py:123`. |

### CLI entrypoint

| Field | Value |
|---|---|
| Entry | CLI entrypoint |
| Category | Application |
| Form | `main()` + `argparse` or packaging `console_scripts` entry point |
| Definition | A command-line specific invocation surface. |
| Purpose | Parses arguments and adapts terminal usage into application calls. |
| Caller | Shell user, CI, or script. |
| Execution owner | CLI module or generated entry-point wrapper. |
| Inputs | Command-line args and environment. |
| Output | Exit status and terminal output. |
| State | Process-local. |
| Lifecycle | Process run. |
| Sync/async | Usually synchronous at the boundary. |
| Use when | The capability is meant to be invoked as a command. |
| Avoid when | A packaging entry point or CLI layer would only wrap a trivial internal helper nobody calls externally. |
| Breakdown status | `Existing` for module execution; `Not implemented` for packaging entry-point registration |
| Source | Python packaging “Entry points specification”, https://packaging.python.org/en/latest/specifications/entry-points/, checked 2026-12-11; current Breakdown CLI module: `system/integration/databricks/chat_inference/cli.py:20`; current package metadata has no registered script section in inspected `pyproject.toml:5`, `pyproject.toml:25`. |

### Chat entrypoint

| Field | Value |
|---|---|
| Entry | Chat entrypoint |
| Category | Application |
| Form | `execute_chat_request(question, client=..., documents=..., ...)` |
| Definition | The stable application-facing call that turns a question plus context into a chat result. |
| Purpose | Centralizes plain chat, guarded chat, and traced chat execution. |
| Caller | Application code, tests, or future adapters. |
| Execution owner | Breakdown chat orchestration. |
| Inputs | Question, client, documents or retriever, optional guards/tracing/context. |
| Output | `ChatRequestResult`. |
| State | No owned long-lived state in the function itself; delegates to passed objects. |
| Lifecycle | Per request. |
| Sync/async | Synchronous in current guard runtime. |
| Use when | An application wants the endorsed chat runtime path. |
| Avoid when | A lower-level adapter is enough and you deliberately do not want orchestration. |
| Breakdown status | `Existing` |
| Source | `system/guardrails/chat/orchestration.py:121`, `system/guardrails/chat/__init__.py:36`, `observability/index.md:32`, `tests/guardrails/unit/test_chat_orchestration.py:53`. |

### API endpoint

| Field | Value |
|---|---|
| Entry | API endpoint |
| Category | Application |
| Form | `POST /chat` or similar HTTP route |
| Definition | A network-facing route exposed by a web server or API framework. |
| Purpose | Accepts requests from external processes over HTTP or another network protocol. |
| Caller | External client over the network. |
| Execution owner | Web framework or server process. |
| Inputs | Serialized request payload, path params, headers, auth context. |
| Output | Serialized response payload and status code. |
| State | Depends on the server implementation. |
| Lifecycle | Request/response lifecycle managed by the host framework. |
| Sync/async | Depends on the framework and handler. |
| Use when | The capability must be exposed cross-process or cross-machine. |
| Avoid when | A library call or CLI is sufficient. |
| Breakdown status | `Not implemented` |
| Source | General web-application concept; no API route or server framework entrypoint was found in the inspected Breakdown source tree. |

### Callback entrypoint

| Field | Value |
|---|---|
| Entry | Callback entrypoint |
| Category | Application |
| Form | `retriever(question)` or `search_fn(query, max_results)` |
| Definition | A callable that app code passes into another component so that component can invoke it later. |
| Purpose | Inverts control without requiring a full framework. |
| Caller | The owning host function or object. |
| Execution owner | The callback implementation when the host invokes it. |
| Inputs | Defined by the host contract. |
| Output | Defined by the host contract. |
| State | Depends on the callback. |
| Lifecycle | Registered by passing the callable; invoked later by the host. |
| Sync/async | Depends on the callback contract. |
| Use when | One component needs pluggable behavior at a defined call site. |
| Avoid when | A stable public API or full lifecycle hook is what you really need. |
| Breakdown status | `Existing` |
| Source | `system/guardrails/chat/core/contracts.py:31`, `system/guardrails/chat/core/contracts.py:35`, `research/tools/registry_lookup.py:17`, `agents/capabilities/summarization/summary.py:124`, `system/guardrails/chat/middleware/pipeline.py:71`. |

### Plugin registration entrypoint

| Field | Value |
|---|---|
| Entry | Plugin registration entrypoint |
| Category | Application |
| Form | Packaging entry-point group or explicit plugin registry registration |
| Definition | A stable mechanism for third-party extensions to announce themselves to a host. |
| Purpose | Lets a host discover plugins without hardcoded imports. |
| Caller | Plugin loader or host runtime. |
| Execution owner | Host plugin framework. |
| Inputs | Registered names and importable objects. |
| Output | Loaded plugin object or callable. |
| State | Depends on the plugin system. |
| Lifecycle | Registration, discovery, load, run, optional unload. |
| Sync/async | Depends on the host. |
| Use when | Third-party extension discovery is a real requirement. |
| Avoid when | Only first-party code paths exist and simple imports are enough. |
| Breakdown status | `Not implemented` |
| Source | Python packaging “Entry points specification”; no generic plugin loader or plugin registration surface was found in the inspected Breakdown source. |

## Section C — Tool and integration entries

### Fast distinctions

| Construct | What it is | Not the same as |
|---|---|---|
| Callable tool | A callable app operation | A model-visible tool contract |
| Model-callable tool | A tool definition the model can select | Any random Python function |
| Tool schema | Declared name, description, and input contract | The tool’s implementation |
| Tool invocation | A request to run a tool | The tool result |
| Tool result | The returned outcome of a tool call | The original model request |
| Tool runner | Host loop that dispatches and feeds back tool calls/results | A single tool function |
| Manual tool loop | Application-authored orchestration of the tool cycle | SDK-managed automatic loop |
| MCP client | Code that connects to an MCP server | The MCP server itself |
| Provider adapter | App wrapper around an SDK/provider boundary | A generic business-domain class |

### Callable tool

| Field | Value |
|---|---|
| Entry | Callable tool |
| Category | Tool |
| Form | `class WebSearchTool(Tool): async def execute(...) -> str` |
| Definition | An operation object or callable that the application can execute by name. |
| Purpose | Encapsulates a bounded operation with explicit input and serialized output. |
| Caller | Application code, a session runner, or a host runtime. |
| Execution owner | Breakdown code that implements the tool. |
| Inputs | Arguments validated by the tool or its schema. |
| Output | Serialized text payload, often JSON text in Breakdown. |
| State | Depends on the tool instance. |
| Lifecycle | Construction, optional reuse, invocation. |
| Sync/async | Depends on the tool implementation. |
| Use when | An operation needs a stable callable surface with named semantics. |
| Avoid when | A private helper function with no separate boundary is sufficient. |
| Breakdown status | `Existing` |
| Source | `agents/tools/base.py:12`, `agents/tools/sql_read_file.py:14`, `agents/tools/web_search.py:26`, `agents/tools/code_execution.py:132`. |

### Model-callable tool

| Field | Value |
|---|---|
| Entry | Model-callable tool |
| Category | Tool |
| Form | `tool.to_dict()` returning OpenAI-style function metadata |
| Definition | A tool whose declaration is exposed to a model so the model can decide to call it. |
| Purpose | Lets model planning choose an operation by name with structured inputs. |
| Caller | The model emits the request; the host dispatches it. |
| Execution owner | The application, not the model. |
| Inputs | Tool schema-defined arguments chosen by the model. |
| Output | Tool result fed back to the model or caller. |
| State | Depends on the tool instance. |
| Lifecycle | Declaration, selection, execution, result handoff. |
| Sync/async | Depends on the host loop and tool. |
| Use when | A model must be able to select the operation dynamically. |
| Avoid when | The operation is always called directly by app code. |
| Breakdown status | `Existing` |
| Source | Claude Platform Docs, “Tool use with Claude” and “Define tools”, Messages API tool-use scope, https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview and https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools, checked 2026-12-11; Breakdown: `agents/tools/base.py:19`, `agents/tools/__init__.py:14`, `tests/test_tools.py:175`. |

### Tool schema

| Field | Value |
|---|---|
| Entry | Tool schema |
| Category | Tool |
| Form | `{"name": "...", "description": "...", "parameters": {...}}` |
| Definition | The declared name, description, and input schema that describes a tool to a model or host. |
| Purpose | Constrains and documents how the tool may be called. |
| Caller | Model, SDK helper, or host loop. |
| Execution owner | The host that validates and dispatches the tool call. |
| Inputs | JSON-schema-like parameter definition. |
| Output | Not applicable; this is a declaration. |
| State | Not applicable. |
| Lifecycle | Defined before invocation and reused across turns or requests. |
| Sync/async | Not applicable. |
| Use when | A caller outside ordinary Python dispatch needs structured callable metadata. |
| Avoid when | Internal code can call a function directly without schema mediation. |
| Breakdown status | `Existing` |
| Source | Claude Platform Docs, “Define tools” → “Best practices for tool definitions”, checked 2026-12-11; Breakdown: `agents/tools/base.py:12`, `agents/tools/sql_read_file.py:46`, `research/tools/registry_lookup.py:30`. |

### Tool invocation

| Field | Value |
|---|---|
| Entry | Tool invocation |
| Category | Tool |
| Form | `{"type": "tool_use", "name": "...", "input": {...}}` or repo-local event payload |
| Definition | A specific request to execute one tool with one input payload. |
| Purpose | Separates “tool is available” from “tool should run now.” |
| Caller | Model or host runtime. |
| Execution owner | Application dispatcher or server-side tool host. |
| Inputs | Tool name plus structured arguments. |
| Output | Tool result or error result. |
| State | Not applicable. |
| Lifecycle | Created per call, then matched to a result. |
| Sync/async | Depends on the surrounding loop. |
| Use when | A discrete tool execution must be tracked and correlated. |
| Avoid when | There is no indirect caller and a direct function call suffices. |
| Breakdown status | `Existing` |
| Source | Claude Platform Docs, “Handle tool calls”, checked 2026-12-11; Breakdown repo-local invocations: `agents/workflow/session_runner.py:89`, `agents/workflow/session_runner.py:137`, `tests/test_sessions.py:55`. |

### Tool result

| Field | Value |
|---|---|
| Entry | Tool result |
| Category | Tool |
| Form | `{"type": "tool_result", "tool_use_id": "...", "content": "...", "is_error": true}` |
| Definition | The outcome sent back after a tool invocation completes or fails. |
| Purpose | Gives the caller the tool’s actual output while preserving call/result correlation. |
| Caller | Tool dispatcher or host loop. |
| Execution owner | The host loop that packages the result. |
| Inputs | Invocation identifier, content, optional error flags/status. |
| Output | A serialized result block or event. |
| State | Not applicable. |
| Lifecycle | Ends one invocation or progresses it if the protocol supports that. |
| Sync/async | Depends on the protocol. |
| Use when | Tool output must be handed back through a structured loop. |
| Avoid when | The caller and callee are the same function frame. |
| Breakdown status | `Existing` |
| Source | Claude Platform Docs, “Handle tool calls” → `tool_result` blocks, checked 2026-12-11; Breakdown: `agents/workflow/session_runner.py:98`, `agents/workflow/session_runner.py:115`, `tests/test_sessions.py:68`. |

### Tool runner

| Field | Value |
|---|---|
| Entry | Tool runner |
| Category | Tool |
| Form | SDK-managed auto loop or repo-local dispatch loop |
| Definition | The component that notices tool calls, runs tools, validates results, and continues the conversation/session. |
| Purpose | Centralizes tool execution and result plumbing. |
| Caller | Application code starts the runner; the runner then reacts to model/session output. |
| Execution owner | SDK or application runtime. |
| Inputs | Conversation/session state, tool declarations, and tool implementations. |
| Output | Continued conversation/session state and tool feedback. |
| State | Usually yes, because it tracks history and in-flight calls. |
| Lifecycle | Start loop, process tool calls/results, stop on completion/error. |
| Sync/async | Depends on the runner. |
| Use when | Tool execution must be orchestrated consistently over multiple turns/events. |
| Avoid when | One tool call is direct and no loop is needed. |
| Breakdown status | `Existing` as a repo-local session runner; `External reference` for Anthropic SDK Tool Runner |
| Source | Claude Platform Docs, “Tool runner (SDK)” and “Handle tool calls”, checked 2026-12-11; Breakdown repo-local runner: `agents/workflow/session_runner.py:24`, `agents/workflow/session_runner.py:89`, `agents/workflow/session_runner.py:137`. |

### Manual tool loop

| Field | Value |
|---|---|
| Entry | Manual tool loop |
| Category | Tool |
| Form | Detect `tool_use`, run tool, append result, continue |
| Definition | An application-authored loop that manages tool-call dispatch and message/session continuation itself. |
| Purpose | Preserves custom control over approvals, logging, retries, correlation, or state. |
| Caller | Application code. |
| Execution owner | The application loop. |
| Inputs | Model/session outputs plus available tools. |
| Output | Continued history and structured tool feedback. |
| State | Yes, because the loop holds history/correlation state. |
| Lifecycle | Per conversation/session run. |
| Sync/async | Depends on the loop. |
| Use when | You need human approval, custom authorization, or host-specific control. |
| Avoid when | A stable SDK runner already does exactly what you need. |
| Breakdown status | `Existing` |
| Source | Claude Platform Docs, “Handle tool calls” and “Tool runner (SDK)” → manual-vs-runner guidance, checked 2026-12-11; Breakdown: `agents/workflow/session_runner.py:137`, `agents/workflow/event_store.py:49`, `tests/test_sessions.py:48`. |

### MCP tool

| Field | Value |
|---|---|
| Entry | MCP tool |
| Category | Tool |
| Form | `MCPTool(name=..., description=..., input_schema=..., connection=...)` |
| Definition | A tool surface backed by an MCP server operation rather than local app logic. |
| Purpose | Reuses external tools exposed over the Model Context Protocol. |
| Caller | Model or application host. |
| Execution owner | External MCP server, mediated by the MCP client/connection. |
| Inputs | Tool name and structured MCP arguments. |
| Output | Structured MCP result content mapped into the host’s tool-result format. |
| State | Depends on connection and server behavior. |
| Lifecycle | Discovery, authorization, execution, result mapping. |
| Sync/async | Async in current Breakdown wrapper. |
| Use when | The capability already exists behind MCP and protocol interoperability matters. |
| Avoid when | A local function or direct SDK call is simpler. |
| Breakdown status | `Existing` |
| Source | Claude Platform Docs, “Remote MCP servers”, checked 2026-12-11; Breakdown: `agents/tools/mcp_tool.py:13`, `tests/test_verification.py:123`. |

### MCP client

| Field | Value |
|---|---|
| Entry | MCP client |
| Category | Tool |
| Form | `MCPConnectionStdio(...)` or `MCPConnectionSSE(...)` |
| Definition | The client-side component that connects to an MCP server, lists tools, and sends tool calls. |
| Purpose | Bridges Breakdown to externally hosted MCP capabilities. |
| Caller | Setup code or an MCP-backed tool wrapper. |
| Execution owner | Breakdown connection layer and the remote/local MCP server. |
| Inputs | Connection config, tool name, arguments. |
| Output | MCP tool info and call results. |
| State | Yes, especially for stdio subprocess connections. |
| Lifecycle | Connect, list tools, call tools, disconnect. |
| Sync/async | Async interface; blocking I/O is offloaded internally. |
| Use when | Breakdown must consume tools from an MCP server. |
| Avoid when | No MCP protocol interoperability is needed. |
| Breakdown status | `Existing` |
| Source | `agents/utils/connections.py:42`, `agents/utils/connections.py:65`, `agents/utils/connections.py:130`, `agents/utils/connections.py:181`, `agents/utils/connections.py:199`, `tests/test_mcp.py:12`. |

### MCP server

| Field | Value |
|---|---|
| Entry | MCP server |
| Category | Tool |
| Form | External process or service exposing MCP tools |
| Definition | The server side of the MCP protocol that offers tools/resources to a client. |
| Purpose | Makes capabilities discoverable and callable through the MCP protocol. |
| Caller | MCP client. |
| Execution owner | The server process or service. |
| Inputs | MCP protocol requests such as list-tools or call-tool. |
| Output | MCP protocol responses. |
| State | Depends on the server. |
| Lifecycle | Server-defined. |
| Sync/async | Depends on the server. |
| Use when | You are publishing tools/data for interoperable MCP clients. |
| Avoid when | The capability is private and simpler direct integration is enough. |
| Breakdown status | `Not implemented` |
| Source | Claude Platform Docs, “Remote MCP servers”, checked 2026-12-11; inspected Breakdown source includes MCP clients and wrappers, but no MCP server implementation was found. |

### SDK integration

| Field | Value |
|---|---|
| Entry | SDK integration |
| Category | Tool |
| Form | `ChatInferenceClient`, `DatabricksStructuredGenerator` |
| Definition | Application code that wraps a provider SDK or client library into a repo-local surface. |
| Purpose | Adapts credentials, request shape, and error handling to Breakdown’s needs. |
| Caller | Application code and tests. |
| Execution owner | Wrapped SDK/client. |
| Inputs | Repo-local request objects and settings. |
| Output | Repo-local results or translated exceptions. |
| State | Often yes, via client/session settings. |
| Lifecycle | Construction, repeated API calls, optional cleanup. |
| Sync/async | Depends on the SDK surface used. |
| Use when | You want provider access without leaking provider-specific details everywhere. |
| Avoid when | A provider-specific type is already acceptable at the call site. |
| Breakdown status | `Existing` |
| Source | `system/integration/databricks/chat_inference/client.py:24`, `system/integration/databricks/structured_generation.py:23`, `tests/test_databricks_structured_generation.py:72`. |

### Provider adapter

| Field | Value |
|---|---|
| Entry | Provider adapter |
| Category | Tool |
| Form | `execute_chat_inference(...)` or `DatabricksStructuredGenerator.__call__(...)` |
| Definition | A thin layer that maps a provider-specific API into a repo-local contract. |
| Purpose | Keeps provider coupling near the boundary. |
| Caller | Orchestration code or library surface. |
| Execution owner | The adapter plus downstream provider client. |
| Inputs | Repo-local contract values. |
| Output | Repo-local result types or serialized provider output. |
| State | Depends on the wrapped provider client. |
| Lifecycle | Usually constructed once, called repeatedly. |
| Sync/async | Depends on the adapter. |
| Use when | The rest of the application should not speak the provider’s native shape directly. |
| Avoid when | There is no meaningful adaptation and a direct SDK call is already the right abstraction. |
| Breakdown status | `Existing` |
| Source | `system/guardrails/chat/adapters/chat_inference.py:46`, `system/guardrails/chat/adapters/chat_inference.py:69`, `system/integration/databricks/structured_generation.py:23`. |

### External API operation

| Field | Value |
|---|---|
| Entry | External API operation |
| Category | Tool |
| Form | `client.chat.completions.create(...)` or `api_client.do("POST", ...)` |
| Definition | One concrete call to an external network API. |
| Purpose | Performs work outside the current process boundary. |
| Caller | SDK integration or provider adapter. |
| Execution owner | Remote service. |
| Inputs | Serialized request payload plus auth/config. |
| Output | Remote response or remote error. |
| State | Remote system state or session state may be involved. |
| Lifecycle | Per API call. |
| Sync/async | Depends on the client library. |
| Use when | The operation belongs to another service entirely. |
| Avoid when | Local computation or existing cached state is enough. |
| Breakdown status | `Existing` |
| Source | `system/integration/databricks/chat_inference/client.py:56`, `system/integration/databricks/chat_inference/client.py:102`, `system/integration/databricks/structured_generation.py:23`. |

## Section D — Hook and event entries

### Fast distinctions

| Construct | What it is | Not the same as |
|---|---|---|
| Callback | Callable another component invokes later | Host lifecycle hook by default |
| Lifecycle hook | Host-defined automatic invocation point | Ordinary direct function call |
| Hook event | Named lifecycle point exposed by a host | Generic application event object |
| Event handler | Code that reacts to an event | The event itself |
| Pre-operation hook | Hook before an action runs | Post-operation observation |
| Permission hook | Hook that can allow/deny/ask about an action | A plain logger |

### Function callback

| Field | Value |
|---|---|
| Entry | Function callback |
| Category | Hook |
| Form | `search_fn`, `retriever`, `executor`, `url_fetcher` |
| Definition | A function or callable passed into another component for later invocation. |
| Purpose | Enables pluggable behavior without a whole hook system. |
| Caller | The host component. |
| Execution owner | The callback implementation. |
| Inputs | Determined by the host contract. |
| Output | Determined by the host contract. |
| State | Depends on the callback implementation. |
| Lifecycle | Registered by passing the callable; invoked by the host. |
| Sync/async | Depends on the contract. |
| Use when | One component needs extension at a known call site. |
| Avoid when | You need host-wide lifecycle semantics or discovery/registration. |
| Breakdown status | `Existing` |
| Source | `system/guardrails/chat/core/contracts.py:31`, `system/guardrails/chat/core/contracts.py:35`, `agents/capabilities/summarization/summary.py:124`, `research/tools/registry_lookup.py:17`. |

### Lifecycle hook

| Field | Value |
|---|---|
| Entry | Lifecycle hook |
| Category | Hook |
| Form | `PreToolUse`, `PostToolUse`, `SessionStart` in Claude Code |
| Definition | Logic automatically invoked by a host at a named lifecycle point. |
| Purpose | Observes or changes behavior without modifying every call site. |
| Caller | Host runtime. |
| Execution owner | Hook handler plus host hook engine. |
| Inputs | Host-supplied event payload. |
| Output | Host-defined decision, context, or side effect. |
| State | Depends on the hook system. |
| Lifecycle | Host registers/configures it, then invokes it when matching events occur. |
| Sync/async | Host-specific. |
| Use when | The runtime already exposes stable lifecycle points. |
| Avoid when | You do not have a host hook engine and only need direct callbacks. |
| Breakdown status | `External reference` |
| Source | Claude Code Docs, “Hooks reference” → “Hook lifecycle” and “Hook events”, https://code.claude.com/docs/en/hooks, checked 2026-12-11. |

### Hook event

| Field | Value |
|---|---|
| Entry | Hook event |
| Category | Hook |
| Form | `PreToolUse`, `UserPromptSubmit`, `SessionEnd` |
| Definition | The named lifecycle point that triggers hook resolution. |
| Purpose | Gives the host a shared vocabulary for when hooks fire. |
| Caller | Host runtime. |
| Execution owner | Host hook engine. |
| Inputs | Not applicable; the event name itself is the trigger identity. |
| Output | Not applicable directly. |
| State | Not applicable. |
| Lifecycle | Defined by the host platform. |
| Sync/async | Host-specific. |
| Use when | A host exposes lifecycle events with stable semantics. |
| Avoid when | You only need an internal function call or plain domain event. |
| Breakdown status | `External reference` |
| Source | Claude Code Docs, “Hooks reference” → “Hook events”, checked 2026-12-11. |

### Event handler

| Field | Value |
|---|---|
| Entry | Event handler |
| Category | Hook |
| Form | `_process_event(contract, payload)` |
| Definition | Code that receives an event object/payload and applies logic based on its type or contents. |
| Purpose | Centralizes reaction logic for streamed or stored events. |
| Caller | Event stream loop or dispatcher. |
| Execution owner | The handler implementation. |
| Inputs | Event payload. |
| Output | Updated state, derived result, or side effects. |
| State | Often yes, because handlers usually mutate loop state. |
| Lifecycle | Invoked per event. |
| Sync/async | Depends on the stream loop. |
| Use when | You consume a stream or log of events. |
| Avoid when | A direct method call with no event indirection is simpler. |
| Breakdown status | `Existing` |
| Source | `agents/workflow/session_runner.py:137`, `agents/workflow/event_store.py:49`, `tests/test_sessions.py:48`. |

### Pre-operation hook

| Field | Value |
|---|---|
| Entry | Pre-operation hook |
| Category | Hook |
| Form | `PreToolUse` in Claude Code; pre-model block logic in Breakdown is similar but not the same concept |
| Definition | Hook logic that runs before the host executes an operation. |
| Purpose | Allows validation, approval, mutation, or veto before the action happens. |
| Caller | Host runtime. |
| Execution owner | Host hook engine. |
| Inputs | Pending operation payload. |
| Output | Decision or modified context, depending on the host. |
| State | Depends on the host. |
| Lifecycle | Fires before the target operation. |
| Sync/async | Host-specific. |
| Use when | The host explicitly supports pre-execution interception. |
| Avoid when | You only need internal validation inside the operation itself. |
| Breakdown status | `Candidate` |
| Source | Claude Code Docs, `PreToolUse` and decision control, checked 2026-12-11; comparable Breakdown checks exist in `system/guardrails/chat/middleware/pipeline.py:71` and `agents/workflow/session_runner.py:89`, but Breakdown does not implement a generic host hook subsystem. |

### Post-operation hook

| Field | Value |
|---|---|
| Entry | Post-operation hook |
| Category | Hook |
| Form | `PostToolUse` or `PostToolUseFailure` |
| Definition | Hook logic that runs after an operation succeeds or fails. |
| Purpose | Enables observation, logging, feedback, cleanup, or host-specific continuation control. |
| Caller | Host runtime. |
| Execution owner | Host hook engine. |
| Inputs | Completed operation payload and result/error context. |
| Output | Host-defined feedback or side effects. |
| State | Depends on the host. |
| Lifecycle | Fires after the target operation. |
| Sync/async | Host-specific. |
| Use when | The host already provides a post-execution extension point. |
| Avoid when | Inline application code already owns the complete flow. |
| Breakdown status | `Candidate` |
| Source | Claude Code Docs, `PostToolUse` and `PostToolUseFailure`, checked 2026-12-11; comparable repo-local observation callbacks exist in `system/guardrails/chat/middleware/observer.py:50`. |

### Permission hook

| Field | Value |
|---|---|
| Entry | Permission hook |
| Category | Hook |
| Form | `PermissionRequest` or `PreToolUse` decision output |
| Definition | Hook logic that influences allow/deny/ask behavior for an operation. |
| Purpose | Keeps permission decisions near the host runtime rather than buried in business code. |
| Caller | Host permission flow. |
| Execution owner | Host hook engine or policy engine. |
| Inputs | Requested operation plus context. |
| Output | Allow, deny, ask, defer, or equivalent host-specific decision. |
| State | Depends on the host. |
| Lifecycle | Runs during permission evaluation. |
| Sync/async | Host-specific. |
| Use when | A host exposes a formal permission-interception surface. |
| Avoid when | Simple application-side authorization checks already solve the problem. |
| Breakdown status | `External reference` with specialized repo-local authorization checks |
| Source | Claude Code Docs, `PermissionRequest`, checked 2026-12-11; Breakdown authorization checks: `agents/workflow/session_runner.py:89`, `agents/tools/code_execution.py:185`. |

### Error hook

| Field | Value |
|---|---|
| Entry | Error hook |
| Category | Hook |
| Form | `on_error(question_ref, error_code)` |
| Definition | Hook or callback invoked specifically for failure observation or bounded failure handling. |
| Purpose | Separates observability or cleanup from the main failure path. |
| Caller | Host runtime or orchestration code. |
| Execution owner | Hook/callback implementation. |
| Inputs | Sanitized error context or exception-derived code. |
| Output | Usually side effects only. |
| State | Depends on the implementation. |
| Lifecycle | Fires on failure path only. |
| Sync/async | Depends on the host. |
| Use when | Failure observation must not own the authoritative business decision. |
| Avoid when | Error handling must change the core result and belongs inline. |
| Breakdown status | `Existing` as observer callback; `External reference` as generic hook pattern |
| Source | `system/guardrails/chat/middleware/observer.py:50`, `system/guardrails/chat/middleware/pipeline.py:71`, `tests/guardrails/unit/test_failure_history.py:36`; Claude Code Docs, hook failure handling, checked 2026-12-11. |

### Event/message entry

| Field | Value |
|---|---|
| Entry | Event/message entry |
| Category | Hook |
| Form | `SessionEvent` record or streamed provider payload |
| Definition | One discrete event or message unit in a streamed/session-based system. |
| Purpose | Makes chronological state transitions explicit and replayable. |
| Caller | Provider, host runtime, or storage replay layer. |
| Execution owner | Event consumer or handler. |
| Inputs | Event ID, type, payload, timestamps, or sequence data. |
| Output | Updated state or downstream side effects. |
| State | The entry itself is data; the consumer may retain state. |
| Lifecycle | Created, stored/streamed, consumed, optionally replayed. |
| Sync/async | Often async/streamed, but not inherently. |
| Use when | Ordering, replay, or long-running conversation/session state matters. |
| Avoid when | Simple direct call/return is enough. |
| Breakdown status | `Existing` |
| Source | `agents/workflow/session_contracts.py:30`, `agents/workflow/event_store.py:49`, `agents/workflow/session_runner.py:137`, `agents/capabilities/summarization/contracts.py:24`. |

## Section E — Prompt and chat entries

### Fast distinctions

| Construct | What it is | Not the same as |
|---|---|---|
| System prompt | Operator/developer-level instruction context | User prompt |
| Mid-conversation system instruction | Later-added system authority without rewriting the initial system prompt | Editing the top-level system prompt |
| User prompt | End-user request or instruction | Operator-level system instruction |
| Prompt template | Reusable text/structure for building a prompt or message | The application entrypoint that decides when and how chat runs |
| Tool-use block/message | Model request to run a tool | Tool result |
| Tool-result block/message | Result returned after tool execution | New end-user message |
| Conversation history | Ordered prior turns or events | One current prompt |
| Session | Long-lived chat/runtime container | One turn or one message |

### System prompt

| Field | Value |
|---|---|
| Entry | System prompt |
| Category | Chat |
| Form | Top-level `system` field or provider/system prompt parameter |
| Definition | Operator-level instructions that frame how the model should behave. |
| Purpose | Sets stable behavioral constraints and priorities. |
| Caller | Application/operator. |
| Execution owner | Chat provider/runtime. |
| Inputs | Instruction text or content blocks, depending on the API. |
| Output | Not applicable; it shapes later model behavior. |
| State | Part of conversation/request context. |
| Lifecycle | Applied from the request start or session definition onward. |
| Sync/async | Not applicable. |
| Use when | Instructions should apply from the beginning and remain operator-authoritative. |
| Avoid when | The instruction only becomes relevant after later turns and would invalidate cached prefix state if edited. |
| Breakdown status | `Existing` |
| Source | Claude Platform Docs, “Using the Messages API” → “System role in messages”, checked 2026-12-11; Breakdown examples: `system/integration/databricks/chat_inference/client.py:151`, `system/guardrails/chat/adapters/chat_inference.py:16`, `agents/capabilities/summarization/summary.py:159`. |

### User prompt

| Field | Value |
|---|---|
| Entry | User prompt |
| Category | Chat |
| Form | `{"role": "user", "content": "..."}` or `prompt` string passed to a wrapper |
| Definition | The end-user’s request or the application-authored user-turn content sent as a user message. |
| Purpose | Carries the task request, question, or follow-up message. |
| Caller | End user or application composing user turns. |
| Execution owner | Chat runtime/provider. |
| Inputs | User-authored text or blocks. |
| Output | Not applicable directly; shapes model behavior. |
| State | Part of chat history. |
| Lifecycle | One turn entry in the conversation. |
| Sync/async | Not applicable. |
| Use when | The content should be treated as user-level intent. |
| Avoid when | The content is operator policy or privileged system-level context. |
| Breakdown status | `Existing` |
| Source | Claude Platform Docs, “Using the Messages API”; Breakdown examples: `system/integration/databricks/chat_inference/client.py:151`, `system/guardrails/chat/adapters/chat_inference.py:41`. |

### Chat message

| Field | Value |
|---|---|
| Entry | Chat message |
| Category | Chat |
| Form | `{"role": "assistant", "content": "..."}` or `ChatSourceMessage` |
| Definition | One role-labeled message in a chat history. |
| Purpose | Preserves ordered conversational context. |
| Caller | Application or provider. |
| Execution owner | Chat runtime/provider. |
| Inputs | Role plus content, and sometimes IDs/timestamps/tool linkage. |
| Output | Not applicable; it is a history unit. |
| State | The message itself is data. |
| Lifecycle | Added to history, then replayed/resumed as needed. |
| Sync/async | Not applicable. |
| Use when | Conversation order and speaker identity matter. |
| Avoid when | A summary or normalized event is the right abstraction instead. |
| Breakdown status | `Existing` |
| Source | `agents/capabilities/summarization/summary.py:52`, `system/integration/databricks/chat_inference/client.py:151`, `tests/test_summary_api.py:45`. |

### Message role

| Field | Value |
|---|---|
| Entry | Message role |
| Category | Chat |
| Form | `user`, `assistant`, `system`, `tool` |
| Definition | The declared speaker/authority label attached to a chat message or message segment. |
| Purpose | Tells the runtime how to interpret the message’s authority and provenance. |
| Caller | Application or provider. |
| Execution owner | Chat runtime/provider. |
| Inputs | Role label string or enum-like value. |
| Output | Not applicable directly. |
| State | Not applicable. |
| Lifecycle | Bound to one message. |
| Sync/async | Not applicable. |
| Use when | Authority and provenance affect interpretation. |
| Avoid when | You would collapse untrusted data into a privileged role. |
| Breakdown status | `Existing` |
| Source | Claude Platform Docs, “Using the Messages API”; Breakdown examples: `agents/capabilities/summarization/summary.py:31`, `agents/capabilities/summarization/contracts.py:174`. |

### Conversation history

| Field | Value |
|---|---|
| Entry | Conversation history |
| Category | Chat |
| Form | Ordered `messages` array or repo-local ordered `events` list |
| Definition | The ordered prior turns or events that give the current turn context. |
| Purpose | Preserves continuity, provenance, and follow-up semantics. |
| Caller | Application, SDK runner, or session host. |
| Execution owner | Chat runtime, session host, or replay layer. |
| Inputs | Prior messages or events in order. |
| Output | Not applicable directly. |
| State | Yes; this is retained context. |
| Lifecycle | Built incrementally, replayed, summarized, or compacted. |
| Sync/async | Depends on how it is managed. |
| Use when | Later turns depend on earlier context. |
| Avoid when | The operation is intentionally stateless. |
| Breakdown status | `Existing` |
| Source | Claude Platform Docs, “Using the Messages API” → multi-turn conversations, checked 2026-12-11; Breakdown: `agents/capabilities/summarization/contracts.py:32`, `agents/workflow/event_store.py:28`, `agents/workflow/session_runner.py:137`. |

### Mid-conversation system instruction

| Field | Value |
|---|---|
| Entry | Mid-conversation system instruction |
| Category | Chat |
| Form | `{"role": "system", "content": "..."}` |
| Definition | A later-added system message appended where new operator-level guidance becomes relevant. |
| Purpose | Adds privileged instructions without rewriting the initial system prompt and invalidating earlier cached prefix state. |
| Caller | Application/operator. |
| Execution owner | Chat runtime/provider. |
| Inputs | System text or text/tool-change blocks, subject to placement rules. |
| Output | Not applicable directly. |
| State | Becomes part of later conversation context unless turn-scoped clearing is used. |
| Lifecycle | Appended after a qualifying turn; then affects following turns. |
| Sync/async | Not applicable. |
| Use when | New operator-level guidance appears mid-session and should outrank user instructions. |
| Avoid when | The content is untrusted retrieval, raw tool output, or third-party text. |
| Breakdown status | `External reference` |
| Source | Claude Platform Docs, “Using the Messages API” → “System role in messages” and “Mid-conversation system messages and tool changes” → “How it works”, “Limitations”, “Turn-scoped system messages”, checked 2026-12-11. Key rules: later system messages outrank earlier ones for later turns; text-bearing mid-conversation system messages cannot be first; they must follow a user turn or an assistant turn ending in a server-tool result; they cannot split `tool_use` from `tool_result`; `clear_at` is beta and product-specific; support is model-scoped rather than universal; Messages API mid-conversation system messages and Managed Agents `system.message` are related but distinct products. Breakdown has no direct implementation of this Messages API feature. |

### Tool-use message or block

| Field | Value |
|---|---|
| Entry | Tool-use message or block |
| Category | Chat |
| Form | `{"type": "tool_use", "id": "...", "name": "...", "input": {...}}` |
| Definition | The model’s structured request that a tool be executed. |
| Purpose | Separates language generation from tool execution. |
| Caller | Model/runtime. |
| Execution owner | Host loop or provider, depending on tool type. |
| Inputs | Tool identifier and structured arguments. |
| Output | Not applicable directly; expects a matching tool result. |
| State | Not applicable. |
| Lifecycle | Produced on one turn, answered by a corresponding tool result. |
| Sync/async | Depends on the tool protocol. |
| Use when | The model needs the host to perform an external operation. |
| Avoid when | A plain answer or direct function call is sufficient. |
| Breakdown status | `Existing` as repo-local event concept; `External reference` as Claude block shape |
| Source | Claude Platform Docs, “Handle tool calls”, checked 2026-12-11; Breakdown analogs: `agents/workflow/session_runner.py:89`, `agents/capabilities/summarization/contracts.py:32`. |

### Tool-result message or block

| Field | Value |
|---|---|
| Entry | Tool-result message or block |
| Category | Chat |
| Form | `{"type": "tool_result", "tool_use_id": "...", "content": "...", "is_error": true}` |
| Definition | The structured response that answers one earlier tool-use request. |
| Purpose | Returns execution output without losing call/result pairing. |
| Caller | Host loop or tool runtime. |
| Execution owner | Host loop/provider. |
| Inputs | Tool-use ID and content/error metadata. |
| Output | Continued conversation/session context. |
| State | Not applicable. |
| Lifecycle | Must follow and answer a prior tool-use request. |
| Sync/async | Depends on the tool protocol. |
| Use when | A tool call needs structured completion or progress feedback. |
| Avoid when | No tool-use request exists to answer. |
| Breakdown status | `Existing` as repo-local event concept; `External reference` as Claude block shape |
| Source | Claude Platform Docs, “Handle tool calls” and “Async tools”, checked 2026-12-11; Breakdown analogs: `agents/workflow/session_runner.py:98`, `tests/test_sessions.py:68`. |

### Chat entrypoint

| Field | Value |
|---|---|
| Entry | Chat entrypoint |
| Category | Chat |
| Form | `execute_chat_request(...)` |
| Definition | The stable application surface that starts one chat request in Breakdown. |
| Purpose | Unifies plain, guarded, and traced chat behavior. |
| Caller | Application code and tests. |
| Execution owner | Breakdown chat runtime. |
| Inputs | Question, client, retrieved documents or retriever, options. |
| Output | `ChatRequestResult`. |
| State | Per-request only in current implementation. |
| Lifecycle | One request/response path. |
| Sync/async | Synchronous in current guarded runtime. |
| Use when | You need the endorsed repo-local chat path. |
| Avoid when | Lower-level provider calls are intentionally required. |
| Breakdown status | `Existing` |
| Source | `system/guardrails/chat/orchestration.py:121`, `README.md:60`, `observability/index.md:32`. |

### Session

| Field | Value |
|---|---|
| Entry | Session |
| Category | Chat |
| Form | `SessionContract`, `ProviderSession`, or external managed-agent session |
| Definition | A longer-lived conversation/runtime container that can span multiple turns or streamed events. |
| Purpose | Retains identity, history, open operations, or host state across interactions. |
| Caller | Application code or external session API. |
| Execution owner | Session host/runtime. |
| Inputs | Session identifiers, metadata, history, events. |
| Output | Session-scoped events or outcomes. |
| State | Yes. |
| Lifecycle | Create/reuse/resume/end. |
| Sync/async | Often async/streamed, but host-specific. |
| Use when | Work spans multiple turns or requires resumability. |
| Avoid when | A single stateless request is enough. |
| Breakdown status | `Existing` |
| Source | `agents/workflow/session_contracts.py:10`, `agents/workflow/session_runner.py:17`, `agents/workflow/event_store.py:28`; compare with Claude Managed Agents “Start a session”, checked 2026-12-11. |

### Event stream

| Field | Value |
|---|---|
| Entry | Event stream |
| Category | Chat |
| Form | `open_stream() -> AsyncIterator[dict[str, Any]]` |
| Definition | An ordered stream of session/runtime events rather than one final response blob. |
| Purpose | Enables long-running turns, tool pauses, progress, and resumability. |
| Caller | Session runner or stream consumer. |
| Execution owner | Provider/session host. |
| Inputs | Session events as they occur. |
| Output | Incremental event payloads. |
| State | The stream consumer usually retains state. |
| Lifecycle | Open, consume, close, possibly replay. |
| Sync/async | Usually asynchronous. |
| Use when | You need to react while work is still in progress. |
| Avoid when | Only one final response matters. |
| Breakdown status | `Existing` |
| Source | `agents/workflow/session_runner.py:17`, `agents/workflow/session_runner.py:137`, `tests/test_sessions.py:40`; compare with Claude Managed Agents “Session event stream”, checked 2026-12-11. |

## Section F — Runtime and asynchronous entries

### Fast distinctions

| Construct | What it is | Not the same as |
|---|---|---|
| Async function | Function defined with `async def` | Coroutine object returned by calling it |
| Coroutine | Awaitable returned by calling an async function | A scheduled task |
| Awaitable | Any object valid in `await` | Necessarily a coroutine function |
| Task | Scheduled coroutine running under the event loop | Top-level program entry |
| TaskGroup | Structured concurrency scope for multiple tasks | Mere parallel list processing |
| Thread offloading | Run blocking work in another thread | True non-blocking async I/O |
| API-level async tool | Protocol where a tool call stays open across turns | Python `async def` |

### Synchronous function

| Field | Value |
|---|---|
| Entry | Synchronous function |
| Category | Runtime |
| Form | `def guarded_answer(...): ...` |
| Definition | A function that runs to completion on the current thread before returning. |
| Purpose | Keeps simple control flow simple and predictable. |
| Caller | Current thread or call stack. |
| Execution owner | Python runtime on the current thread. |
| Inputs | Arguments. |
| Output | Return value or raised exception. |
| State | Depends on implementation. |
| Lifecycle | Per call. |
| Sync/async | Synchronous. |
| Use when | Work is quick, CPU-bound, or already blocking and does not need cooperative concurrency. |
| Avoid when | The caller must remain responsive during waiting. |
| Breakdown status | `Existing` |
| Source | `system/guardrails/chat/middleware/pipeline.py:71`, `system/guardrails/chat/orchestration.py:121`. |

### Asynchronous function

| Field | Value |
|---|---|
| Entry | Asynchronous function |
| Category | Runtime |
| Form | `async def execute(...): ...` |
| Definition | A coroutine function whose body can suspend at `await` points. |
| Purpose | Allows cooperative concurrency and non-blocking composition. |
| Caller | Event loop, awaiting coroutine, or task scheduler. |
| Execution owner | Event loop after scheduling/awaiting. |
| Inputs | Arguments. |
| Output | Awaited result or raised exception. |
| State | Depends on implementation. |
| Lifecycle | Coroutine creation, scheduling/awaiting, completion/cancellation. |
| Sync/async | Asynchronous. |
| Use when | The function coordinates async waits or offloads blocking work. |
| Avoid when | There is no benefit beyond wrapping blocking code. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks”; Breakdown examples: `agents/tools/web_search.py:110`, `agents/tools/sql_read_file.py:42`, `agents/workflow/session_runner.py:137`. |

### Coroutine

| Field | Value |
|---|---|
| Entry | Coroutine |
| Category | Runtime |
| Form | `coro = summarize_sources(request)` |
| Definition | The awaitable object returned when you call an `async def` function. |
| Purpose | Represents async work before or while it is being awaited/scheduled. |
| Caller | Code that awaits it or wraps it in a task. |
| Execution owner | Event loop once awaited or scheduled. |
| Inputs | None beyond the function call that created it. |
| Output | Awaited result. |
| State | Yes, its suspended execution state. |
| Lifecycle | Created on call, then awaited, scheduled, cancelled, or leaked. |
| Sync/async | Asynchronous. |
| Use when | You need to compose async operations. |
| Avoid when | You assume calling an async function already executed the work. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks” → “Coroutines”; Breakdown uses coroutines throughout async methods such as `agents/capabilities/summarization/summarizer.py:319`. |

### `await`

| Field | Value |
|---|---|
| Entry | `await` |
| Category | Runtime |
| Form | `result = await invoke(...)` |
| Definition | Syntax that waits for an awaitable inside an async function. |
| Purpose | Suspends the current coroutine until the awaited work produces a result or error. |
| Caller | The current coroutine. |
| Execution owner | Event loop. |
| Inputs | Awaitable object. |
| Output | Awaited result or raised exception. |
| State | Not applicable. |
| Lifecycle | One suspension/resumption point. |
| Sync/async | Asynchronous syntax. |
| Use when | You need a result from another awaitable before continuing. |
| Avoid when | You are at top-level program entry and should instead use `asyncio.run(...)` or a host event loop. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks”; Breakdown examples: `agents/capabilities/summarization/summarizer.py:264`, `discovery/text_extraction.py:84`, `agents/workflow/session_runner.py:171`. |

### Awaitable

| Field | Value |
|---|---|
| Entry | Awaitable |
| Category | Runtime |
| Form | `Awaitable[T]` |
| Definition | Any object valid in an `await` expression, such as a coroutine, task, or future-like object. |
| Purpose | Generalizes async inputs that can be awaited. |
| Caller | Async code and type contracts. |
| Execution owner | Event loop or awaitable implementation. |
| Inputs | Not applicable. |
| Output | Awaited result. |
| State | Depends on the awaitable. |
| Lifecycle | Depends on the awaitable. |
| Sync/async | Asynchronous concept. |
| Use when | A contract accepts more than one concrete awaitable type. |
| Avoid when | A narrower contract like a specific coroutine or callback is clearer. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks” → “Awaitables”; Breakdown examples: `discovery/text_extraction.py:14`, `agents/capabilities/summarization/summarizer.py:58`. |

### Async I/O

| Field | Value |
|---|---|
| Entry | Async I/O |
| Category | Runtime |
| Form | Wait on network, subprocess, or file-adjacent work without blocking the loop |
| Definition | Input/output coordinated so the current coroutine can yield control while waiting. |
| Purpose | Keeps the event loop responsive while slow external work completes. |
| Caller | Async application code. |
| Execution owner | Event loop plus underlying I/O facility or offload strategy. |
| Inputs | Awaitables or async APIs. |
| Output | Completed I/O result. |
| State | Depends on the operation. |
| Lifecycle | Starts, waits, resumes, completes or fails. |
| Sync/async | Asynchronous. |
| Use when | Many I/O waits should overlap. |
| Avoid when | The underlying API is purely blocking and you have no offload strategy. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks”; Breakdown examples: `agents/_support.py:91`, `discovery/text_extraction.py:34`, `agents/utils/connections.py:76`. |

### Event loop

| Field | Value |
|---|---|
| Entry | Event loop |
| Category | Runtime |
| Form | `asyncio.run(main())` or host-managed loop |
| Definition | The scheduler that drives coroutines, tasks, callbacks, and async timeouts. |
| Purpose | Makes cooperative async execution work. |
| Caller | Top-level program boundary or host framework. |
| Execution owner | `asyncio` runtime or host. |
| Inputs | Coroutines, tasks, callbacks, timers. |
| Output | Completed async work. |
| State | Yes, scheduler state. |
| Lifecycle | Start at program/runtime boundary, stop when top-level work ends. |
| Sync/async | Core async runtime concept. |
| Use when | Async code needs a scheduler. |
| Avoid when | You are deep inside library code; prefer returning an awaitable rather than starting your own loop. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks” (`asyncio.run` as top-level runner), checked 2026-12-11; Breakdown tests use the loop through `pytest-asyncio` and occasional explicit `asyncio.run(...)` in `tests/test_sessions.py:210`. |

### Task

| Field | Value |
|---|---|
| Entry | Task |
| Category | Runtime |
| Form | `asyncio.create_task(coro)` |
| Definition | A scheduled coroutine running concurrently on the event loop. |
| Purpose | Starts async work that can progress independently of the current coroutine. |
| Caller | Async code or top-level loop management. |
| Execution owner | Event loop. |
| Inputs | Coroutine object. |
| Output | Task handle and later result/exception. |
| State | Yes, task execution state. |
| Lifecycle | Create, run, await/cancel, complete. |
| Sync/async | Asynchronous. |
| Use when | Independent async work should proceed concurrently. |
| Avoid when | Plain sequential `await` is clearer or structured concurrency is needed. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks” → task scheduling. |

### TaskGroup

| Field | Value |
|---|---|
| Entry | TaskGroup |
| Category | Runtime |
| Form | `async with asyncio.TaskGroup() as tg: ...` |
| Definition | Structured concurrency scope that owns a group of tasks and waits for them as a unit. |
| Purpose | Makes concurrent task lifetimes explicit and bounded. |
| Caller | Async code. |
| Execution owner | Event loop. |
| Inputs | Coroutines scheduled within the group. |
| Output | Completed group or propagated exception. |
| State | Yes, task-group state. |
| Lifecycle | Enter group, create tasks, implicit wait on exit. |
| Sync/async | Asynchronous. |
| Use when | Several sibling async tasks must share one bounded lifetime. |
| Avoid when | You only need one awaited operation or loose fire-and-forget work. |
| Breakdown status | `Language primitive` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks” → “Task Groups”; no current `TaskGroup` use was found in the inspected Breakdown source. |

### Concurrent execution

| Field | Value |
|---|---|
| Entry | Concurrent execution |
| Category | Runtime |
| Form | `asyncio.gather(...)`, parallel tool batches, or background tasks |
| Definition | Multiple independent operations making progress during overlapping time spans. |
| Purpose | Reduces waiting when independent work can overlap safely. |
| Caller | Async orchestration code or a host runtime. |
| Execution owner | Event loop, threads, or external host. |
| Inputs | Multiple operations or tasks. |
| Output | Multiple results or streamed events. |
| State | Depends on the orchestration. |
| Lifecycle | Start siblings, wait/join, handle partial failures. |
| Sync/async | Usually async or multi-threaded. |
| Use when | Operations are independent and waiting dominates. |
| Avoid when | Ordering or shared mutable state makes overlap unsafe. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks”; Breakdown example: `agents/capabilities/summarization/summarizer.py:345` (`asyncio.gather`). |

### Thread offloading

| Field | Value |
|---|---|
| Entry | Thread offloading |
| Category | Runtime |
| Form | `await asyncio.to_thread(fn, ...)` |
| Definition | Running blocking work in a worker thread so the event loop can stay responsive. |
| Purpose | Bridges blocking libraries into async flows without pretending they are non-blocking. |
| Caller | Async code. |
| Execution owner | Worker thread plus event loop coordination. |
| Inputs | Blocking callable and arguments. |
| Output | Awaited callable result. |
| State | Depends on the callable. |
| Lifecycle | Schedule blocking call, await result, join worker. |
| Sync/async | Async caller + blocking worker thread. |
| Use when | The underlying library is blocking but you still need async orchestration. |
| Avoid when | A real async API exists or the call should stay synchronous. |
| Breakdown status | `Existing` |
| Source | Python 3.11.18 docs, “Coroutines and Tasks” → `to_thread`; Breakdown examples: `agents/_support.py:101`, `discovery/explorer.py:110`, `agents/utils/connections.py:95`. |

### Streaming

| Field | Value |
|---|---|
| Entry | Streaming |
| Category | Runtime |
| Form | Yield tokens/events incrementally rather than one final blob |
| Definition | Incremental delivery of results while work is still ongoing. |
| Purpose | Improves responsiveness and supports long-running workflows. |
| Caller | Stream consumer. |
| Execution owner | Streaming producer and its host/runtime. |
| Inputs | Incremental output units such as tokens or events. |
| Output | Streamed sequence. |
| State | Often yes, because producer and consumer both track position. |
| Lifecycle | Open, emit chunks/events, close. |
| Sync/async | Either, though often async. |
| Use when | The user benefits from progress or partial output before completion. |
| Avoid when | Only one small final result matters. |
| Breakdown status | `Existing` |
| Source | `system/integration/databricks/chat_inference/client.py:102`, `agents/workflow/session_runner.py:17`, `agents/workflow/session_runner.py:137`. |

### Long-running external operation

| Field | Value |
|---|---|
| Entry | Long-running external operation |
| Category | Runtime |
| Form | Test run, build, remote job, slow provider call |
| Definition | Work whose completion depends on an external system and may take long enough that progress or asynchronous management matters. |
| Purpose | Distinguishes “instant function call” from “operation that may need orchestration, timeout, polling, or progress.” |
| Caller | Application code or model/host loop. |
| Execution owner | External process or remote system. |
| Inputs | Operation request plus timeout/approval/polling policy. |
| Output | Final result, progress, or failure. |
| State | Often yes, because progress may span turns or checks. |
| Lifecycle | Start, wait or poll, possibly update progress, complete or fail. |
| Sync/async | Depends on orchestration. |
| Use when | Work can outlive one quick response cycle. |
| Avoid when | The operation is truly short and direct. |
| Breakdown status | `Existing` |
| Source | `agents/tools/code_execution.py:132`, `agents/session.py:56`; compare with Claude Platform Docs, “Async tools”, checked 2026-12-11. |

### API-level asynchronous tool

| Field | Value |
|---|---|
| Entry | API-level asynchronous tool |
| Category | Runtime |
| Form | First `tool_result` has `status: "running"`, later result closes the call |
| Definition | A tool protocol where the tool call stays open across turns/messages while the model keeps working. |
| Purpose | Lets the application acknowledge long-running tool work immediately and deliver the final result later. |
| Caller | Model/runtime plus application host. |
| Execution owner | Host loop coordinating the async-tool protocol. |
| Inputs | Tool call plus running/progress/final result messages. |
| Output | Running result, late progress, final result. |
| State | Yes, because the tool call remains open. |
| Lifecycle | Start with running result, optionally send progress, finish with final result. |
| Sync/async | Protocol-level asynchronous feature, not Python syntax. |
| Use when | A tool can take minutes and the conversation should keep moving. |
| Avoid when | The tool returns quickly or a normal tool loop is simpler. |
| Breakdown status | `External reference` |
| Source | Claude Platform Docs, “Async tools”, checked 2026-12-11. Breakdown currently has async Python functions and thread offloading, but no implementation of the Messages API async-tool protocol. |

## Section G — Rules and validation entries

### Validation rule

| Field | Value |
|---|---|
| Entry | Validation rule |
| Category | Rule |
| Form | Field validator, model validator, explicit guard, or schema check |
| Definition | One concrete rule that input or output must satisfy. |
| Purpose | Rejects or normalizes invalid state at a boundary. |
| Caller | Validator, model constructor, guard, or host loop. |
| Execution owner | Application code or validation library. |
| Inputs | Candidate value or payload. |
| Output | Validated value, normalized value, or failure. |
| State | Not applicable. |
| Lifecycle | Runs at the validation boundary. |
| Sync/async | Usually synchronous in Breakdown. |
| Use when | Boundary data must be checked deterministically before use. |
| Avoid when | The “rule” is really a broader orchestration or policy decision. |
| Breakdown status | `Existing` |
| Source | `agents/capabilities/summarization/contracts.py:32`, `agents/capabilities/summarization/contracts.py:195`, `agents/workflow/session_contracts.py:10`, `system/integration/databricks/structured_generation.py:23`. |

### Invariant

| Field | Value |
|---|---|
| Entry | Invariant |
| Category | Rule |
| Form | “These values must always remain true together.” |
| Definition | A condition that must hold for the object, state machine, or history to remain valid. |
| Purpose | Protects correctness across multiple operations, not just one field. |
| Caller | Constructors, mutators, validators, or state transitions. |
| Execution owner | Application code. |
| Inputs | Related state across one object or history. |
| Output | Acceptance or error. |
| State | Yes; invariants are state-relative. |
| Lifecycle | Must remain true whenever the governed state is considered valid. |
| Sync/async | Either. |
| Use when | Correctness depends on relations across fields or events. |
| Avoid when | A simple one-field check is enough. |
| Breakdown status | `Existing` |
| Source | Tool-pair and ordering invariants: `agents/capabilities/summarization/contracts.py:32`; idempotency/event invariants: `agents/workflow/event_store.py:99`, `agents/workflow/event_store.py:146`. |

### Application policy

| Field | Value |
|---|---|
| Entry | Application policy |
| Category | Rule |
| Form | `policy="retry_once"` |
| Definition | A named rule set that governs behavior choices such as retry, fallback, or blocking. |
| Purpose | Makes behavior selectable without rewriting the whole execution flow. |
| Caller | Orchestration code or callers selecting behavior. |
| Execution owner | Policy engine or guarded runtime. |
| Inputs | Policy name plus request/runtime context. |
| Output | Behavior decision and resulting action. |
| State | Depends on the policy engine. |
| Lifecycle | Evaluated during the governed workflow. |
| Sync/async | Depends on the workflow. |
| Use when | Behavior choice is a first-class decision surface. |
| Avoid when | One hardcoded behavior is enough and variation is not a requirement. |
| Breakdown status | `Existing` |
| Source | `system/guardrails/chat/core/contracts.py:39`, `system/guardrails/chat/core/contracts.py:105`, `system/guardrails/chat/policies/engine.py:33`. |

### Permission

| Field | Value |
|---|---|
| Entry | Permission |
| Category | Rule |
| Form | `approved=True`, tool allowlist, or host permission policy |
| Definition | A rule about whether an action may run. |
| Purpose | Prevents unauthorized or unsafe execution. |
| Caller | Host runtime, session runner, or application code. |
| Execution owner | Authorization logic or permission system. |
| Inputs | Requested action and context. |
| Output | Allow, deny, ask, or defer. |
| State | Depends on the policy source. |
| Lifecycle | Evaluated at action time. |
| Sync/async | Depends on the host/runtime. |
| Use when | Safety or operator control must gate execution. |
| Avoid when | The action is always safe and fully internal. |
| Breakdown status | `Existing` |
| Source | `agents/workflow/session_runner.py:89`, `agents/tools/code_execution.py:132`, `agents/tools/__init__.py:14`; compare with Claude Code and Managed Agents permission docs, checked 2026-12-11. |

### Input bound

| Field | Value |
|---|---|
| Entry | Input bound |
| Category | Rule |
| Form | Max segments, max chars, timeout, max rows |
| Definition | A deterministic limit on accepted input size, count, or duration. |
| Purpose | Keeps runtime cost and failure modes bounded before expensive work begins. |
| Caller | Validators and entrypoint code. |
| Execution owner | Application code. |
| Inputs | Candidate size/count/time values. |
| Output | Accepted input or boundary error. |
| State | Not applicable. |
| Lifecycle | Checked before or during execution. |
| Sync/async | Either. |
| Use when | Resource use must be predictable. |
| Avoid when | Limits are arbitrary and not tied to real boundary needs. |
| Breakdown status | `Existing` |
| Source | `agents/capabilities/summarization/summarizer.py:138`, `discovery/explorer.py:47`, `agents/session.py:56`, `discovery/text_extraction.py:34`. |

### Output contract

| Field | Value |
|---|---|
| Entry | Output contract |
| Category | Rule |
| Form | `SourceSummary`, `ChatRequestResult`, `CommandResult` |
| Definition | The declared shape and meaning of a returned value or emitted record. |
| Purpose | Lets callers depend on consistent results. |
| Caller | Downstream consumers. |
| Execution owner | Producing code plus any validation layer. |
| Inputs | Produced fields. |
| Output | One stable return shape. |
| State | Yes, as output fields. |
| Lifecycle | Produced per operation. |
| Sync/async | Depends on the producing call. |
| Use when | Callers need a stable, documented result surface. |
| Avoid when | The output is purely local and ad hoc. |
| Breakdown status | `Existing` |
| Source | `agents/capabilities/summarization/contracts.py:303`, `system/guardrails/chat/orchestration.py:46`, `agents/session.py:25`. |

### Schema

| Field | Value |
|---|---|
| Entry | Schema |
| Category | Rule |
| Form | JSON Schema or typed field declaration |
| Definition | A formal shape definition for structured data. |
| Purpose | Supports validation, documentation, tool calling, or structured generation. |
| Caller | Validators, SDKs, structured-output adapters, tool callers. |
| Execution owner | Schema consumer or validator. |
| Inputs | Field names, types, required keys, constraints. |
| Output | Not applicable directly. |
| State | Not applicable. |
| Lifecycle | Defined before validation/use; reused across requests. |
| Sync/async | Not applicable. |
| Use when | External or model-facing boundaries need explicit shape. |
| Avoid when | The boundary is simple internal Python code with no serialization or caller ambiguity. |
| Breakdown status | `Existing` |
| Source | `agents/capabilities/summarization/summarizer.py:41`, `agents/capabilities/summarization/summarizer.py:46`, `agents/tools/sql_read_file.py:46`, `system/integration/databricks/structured_generation.py:23`. |

### Error contract

| Field | Value |
|---|---|
| Entry | Error contract |
| Category | Rule |
| Form | Structured JSON error or typed exception surface |
| Definition | The bounded shape by which failure is communicated. |
| Purpose | Keeps callers from guessing whether a failure is parseable, retryable, or sensitive. |
| Caller | Producers and consumers of failure information. |
| Execution owner | Error-producing code. |
| Inputs | Exception or failure context. |
| Output | Structured error object or typed exception. |
| State | Not applicable. |
| Lifecycle | Produced on failure path only. |
| Sync/async | Applies in both sync and async flows. |
| Use when | External or cross-layer callers need predictable failure semantics. |
| Avoid when | Raw provider/library exceptions leak more than needed. |
| Breakdown status | `Existing` |
| Source | `agents/_support.py:27`, `agents/_support.py:77`, `system/integration/databricks/chat_inference/client.py:20`, `agents/capabilities/summarization/summarizer.py:37`. |

### Retry rule

| Field | Value |
|---|---|
| Entry | Retry rule |
| Category | Rule |
| Form | `retry_once` |
| Definition | A bounded rule for whether and how failed or tripped execution may be attempted again. |
| Purpose | Makes retries explicit instead of silent or infinite. |
| Caller | Policy engine or orchestrator. |
| Execution owner | Orchestrator/policy engine. |
| Inputs | Current failure/trip context. |
| Output | Retry decision and retry execution or refusal. |
| State | Usually yes, because retry counts and attempt history matter. |
| Lifecycle | Evaluated after a failure/trip and before another attempt begins. |
| Sync/async | Depends on the governed workflow. |
| Use when | Limited retry behavior is part of the product contract. |
| Avoid when | The caller should instead see the first failure directly. |
| Breakdown status | `Existing` |
| Source | `system/guardrails/chat/core/contracts.py:39`, `system/guardrails/chat/policies/engine.py:33`, `tests/guardrails/unit/test_guards.py:82`. |

### Lifecycle constraint

| Field | Value |
|---|---|
| Entry | Lifecycle constraint |
| Category | Rule |
| Form | “Must follow this event”; “must not split tool pairs”; “only once” |
| Definition | A rule about valid ordering, timing, or state transition shape. |
| Purpose | Prevents a system from entering an invalid lifecycle state. |
| Caller | State machine, validator, or host loop. |
| Execution owner | Application code or host. |
| Inputs | Ordering and transition context. |
| Output | Acceptance or failure. |
| State | Yes, because ordering and state transitions are involved. |
| Lifecycle | Applies across a workflow/session lifecycle. |
| Sync/async | Either. |
| Use when | Correctness depends on event order or state progression. |
| Avoid when | The rule is really just a one-off field validator. |
| Breakdown status | `Existing` |
| Source | `agents/workflow/session_runner.py:137`, `agents/workflow/event_store.py:49`, `agents/capabilities/summarization/contracts.py:32`, `tests/test_sessions.py:203`. |

## Section H — Capability and extension entries

### Fast distinctions

| Construct | What it is | Not the same as |
|---|---|---|
| Agent | Higher-level autonomous or semi-autonomous runtime capability | Every class named with a noun |
| Skill | Selectively loaded instruction/resource package | Python class or function |
| Subagent | Secondary agent working under a broader runtime | Ordinary helper function |
| Provider | External LLM or tool service boundary | Repo-local business logic |
| Adapter | Boundary wrapper around provider/runtime differences | Whole subsystem by itself |
| Sandbox | Constrained execution environment | Mere subprocess call |

### Agent

| Field | Value |
|---|---|
| Entry | Agent |
| Category | Capability |
| Form | Long-running tool-using runtime with its own loop and state |
| Definition | A runtime capability that plans, acts, uses tools, and maintains state across steps. |
| Purpose | Coordinates multi-step work beyond one plain function call. |
| Caller | Application host or end-user-facing runtime. |
| Execution owner | Agent runtime or host loop. |
| Inputs | Goals, messages, tool access, memory, policy context. |
| Output | Messages, tool calls, state transitions, or completed work. |
| State | Usually yes. |
| Lifecycle | Start, act, pause, resume, stop. |
| Sync/async | Depends on the runtime. |
| Use when | Multi-step autonomous or semi-autonomous work is the real requirement. |
| Avoid when | One function, class, or tool call already solves the problem. |
| Breakdown status | `Candidate` |
| Source | Claude Platform docs on Managed Agents and tool use, checked 2026-12-11; in Breakdown, adjacent pieces exist (`agents/workflow/session_runner.py:24`, `system/guardrails/chat/orchestration.py:121`), but no universal public `Agent` class or agent framework was found. |

### Skill

| Field | Value |
|---|---|
| Entry | Skill |
| Category | Capability |
| Form | Filesystem package with metadata, instructions, and optional scripts/resources |
| Definition | A selectively loaded instruction/resource package supported by a runtime that knows how to discover and trigger it. |
| Purpose | Reuses domain-specific workflows without front-loading all detail into every session. |
| Caller | Skill-capable runtime. |
| Execution owner | Skill-capable runtime plus bundled scripts/resources. |
| Inputs | Metadata, trigger description, instruction files, optional utilities. |
| Output | Guidance, script output, or domain-specific task behavior. |
| State | Usually little or none in the skill itself; runtime may track loaded state. |
| Lifecycle | Metadata load, trigger, instruction load, optional resource/script use. |
| Sync/async | Runtime-specific. |
| Use when | The runtime truly supports progressive disclosure of instructions/resources. |
| Avoid when | You only need a Python module, class, or plain documentation file. |
| Breakdown status | `External reference` |
| Source | Claude Platform Docs, “Agent Skills” and “Skill authoring best practices”, checked 2026-12-11. No Breakdown runtime skill loader or skill-trigger mechanism was found in the inspected source. |

### Subagent

| Field | Value |
|---|---|
| Entry | Subagent |
| Category | Capability |
| Form | Secondary agent spun up under a parent runtime |
| Definition | A delegated agent instance with narrower scope or specialized task ownership. |
| Purpose | Parallelizes or scopes complex work under a larger coordinating runtime. |
| Caller | Parent agent/runtime. |
| Execution owner | Subagent runtime. |
| Inputs | Delegated instructions, tool access, narrowed context. |
| Output | Results, messages, or state updates back to the parent. |
| State | Yes. |
| Lifecycle | Spawn, work, stop, return result. |
| Sync/async | Often async/parallel. |
| Use when | Delegated specialized work is a real runtime requirement. |
| Avoid when | A helper function or direct tool call is enough. |
| Breakdown status | `External reference` |
| Source | Claude Code hooks and Managed Agents docs reference subagents, checked 2026-12-11. No Breakdown subagent runtime was found in the inspected source. |

### Sandbox

| Field | Value |
|---|---|
| Entry | Sandbox |
| Category | Capability |
| Form | Disposable workspace with bounded environment and restricted execution surface |
| Definition | A constrained execution environment used to isolate side effects or untrusted work. |
| Purpose | Reduces risk while still allowing bounded execution. |
| Caller | Application runtime or tool wrapper. |
| Execution owner | Sandbox implementation. |
| Inputs | Staged files, commands, env, timeout, exclusion rules. |
| Output | Measured command results or sandbox-side effects. |
| State | Yes, within the sandbox lifetime. |
| Lifecycle | Create, stage, execute, destroy. |
| Sync/async | Depends on the wrapper. |
| Use when | Execution must be isolated from the source workspace or broader host state. |
| Avoid when | A normal in-process function call is sufficient and safe. |
| Breakdown status | `Existing` |
| Source | `agents/tools/code_execution.py:18`, `agents/tools/code_execution.py:82`, `agents/tools/code_execution.py:132`, `tests/test_verification.py:95`. |

### Tool registry

| Field | Value |
|---|---|
| Entry | Tool registry |
| Category | Capability |
| Form | Shared discovered/registered tool catalog |
| Definition | A central structure that owns tool registration, discovery, or allowlisting. |
| Purpose | Gives the runtime one place to manage tool availability. |
| Caller | Host runtime or tool loader. |
| Execution owner | Registry implementation. |
| Inputs | Tool definitions or registration metadata. |
| Output | Discoverable tool sets or lookups. |
| State | Yes. |
| Lifecycle | Register, update, query, unload. |
| Sync/async | Depends on implementation. |
| Use when | Dynamic tool discovery or global tool governance is a real requirement. |
| Avoid when | A local dict or tuple is enough. |
| Breakdown status | `Candidate` |
| Source | Partial related pieces exist in `agents/tools/__init__.py:14` and caller-provided tool dicts in `agents/workflow/session_runner.py:24`, but no generic registry subsystem was found. |

### Plugin

| Field | Value |
|---|---|
| Entry | Plugin |
| Category | Capability |
| Form | Host-discovered extension package with registration contract |
| Definition | A separately developed extension loaded into a host via a plugin mechanism. |
| Purpose | Supports third-party or loosely coupled extension. |
| Caller | Plugin host. |
| Execution owner | Plugin host plus plugin code. |
| Inputs | Registration metadata and plugin implementation. |
| Output | Host-usable extension behavior. |
| State | Depends on the plugin. |
| Lifecycle | Install, discover, load, run, optional unload/update. |
| Sync/async | Depends on the host. |
| Use when | External extension by independent code owners is a real requirement. |
| Avoid when | Internal modules and explicit imports are enough. |
| Breakdown status | `Not implemented` |
| Source | General plugin concept; no plugin host or registration system was found in the inspected Breakdown source. |

### Provider

| Field | Value |
|---|---|
| Entry | Provider |
| Category | Capability |
| Form | Chat inference provider, structured-generation provider, session provider |
| Definition | An external service or protocol boundary that supplies model, tool, or session behavior. |
| Purpose | Keeps vendor/runtime responsibilities distinct from app logic. |
| Caller | Application adapters or orchestration code. |
| Execution owner | External provider. |
| Inputs | Provider-specific requests. |
| Output | Provider-specific responses mapped into repo-local forms. |
| State | Depends on the provider. |
| Lifecycle | Construction/configuration plus repeated requests. |
| Sync/async | Depends on the provider. |
| Use when | The capability ultimately belongs to another service or runtime. |
| Avoid when | The behavior is purely local and does not need a provider boundary. |
| Breakdown status | `Existing` |
| Source | `system/integration/databricks/chat_inference/client.py:24`, `system/integration/databricks/structured_generation.py:23`, `agents/workflow/session_runner.py:17`. |

### Adapter

| Field | Value |
|---|---|
| Entry | Adapter |
| Category | Capability |
| Form | `make_chat_inference_executor(...)` |
| Definition | A narrow translation layer from one interface shape to another. |
| Purpose | Makes boundary seams explicit without inflating architecture. |
| Caller | Orchestration code or compatibility layers. |
| Execution owner | Adapter plus wrapped dependency. |
| Inputs | One side’s contract. |
| Output | The other side’s contract. |
| State | Usually little, unless it wraps a stateful dependency. |
| Lifecycle | Construction, repeated translation calls. |
| Sync/async | Depends on the wrapped surface. |
| Use when | One boundary needs translation but not a whole new subsystem. |
| Avoid when | You are really inventing a larger runtime or generic framework. |
| Breakdown status | `Existing` |
| Source | `system/guardrails/chat/adapters/chat_inference.py:69`, `system/guardrails/chat/adapters/demo.py:66`, `agents/workflow/session_summary/summarization.py:11`. |

### Memory

| Field | Value |
|---|---|
| Entry | Memory |
| Category | Capability |
| Form | Revisioned store of retained records |
| Definition | Application-retained information carried across operations or sessions, typically with explicit provenance and versioning. |
| Purpose | Preserves durable knowledge separately from transient execution state. |
| Caller | Application code needing durable retained context. |
| Execution owner | Memory-store implementation. |
| Inputs | Records, versions, refs, conflict-handling parameters. |
| Output | Stored or retrieved memory records/versions. |
| State | Yes. |
| Lifecycle | Create, update, read, archive/delete. |
| Sync/async | Synchronous in current Breakdown store. |
| Use when | Durable retained context is a real product requirement. |
| Avoid when | Short-lived request state or logs already solve the need. |
| Breakdown status | `Existing` |
| Source | `system/memory/store.py:124`, `tests/test_memory.py:16`, `README.md:58`. |

### Storage

| Field | Value |
|---|---|
| Entry | Storage |
| Category | Capability |
| Form | SQLite-backed event, task, or memory stores |
| Definition | Durable persistence used by the application to retain structured state or logs. |
| Purpose | Makes state replayable, queryable, and recoverable. |
| Caller | Orchestration code and tools. |
| Execution owner | Storage implementation. |
| Inputs | Records, events, keys, or payloads. |
| Output | Persisted state and retrieval results. |
| State | Yes. |
| Lifecycle | Initialize schema, write, read, update, sometimes delete/archive. |
| Sync/async | Synchronous in current repo stores. |
| Use when | The state must outlive one in-memory call chain. |
| Avoid when | Purely transient locals are enough. |
| Breakdown status | `Existing` |
| Source | `agents/workflow/event_store.py:28`, `agents/workflow/task_store.py:67`, `system/memory/store.py:124`. |

### Session

| Field | Value |
|---|---|
| Entry | Session |
| Category | Capability |
| Form | `SessionContract`, `ProviderSession`, or external managed-agent session |
| Definition | A stateful runtime container that coordinates multiple interactions over time. |
| Purpose | Gives work a stable identity, replay surface, and lifecycle across turns. |
| Caller | Application host or external session API. |
| Execution owner | Session runtime. |
| Inputs | Session IDs, version/phase info, events, messages. |
| Output | Outcomes, events, or continued work. |
| State | Yes. |
| Lifecycle | Create/open, run, idle, resume, terminate. |
| Sync/async | Often async/streamed. |
| Use when | Multi-turn or resumable behavior is required. |
| Avoid when | A one-shot function or request boundary is enough. |
| Breakdown status | `Existing` |
| Source | `agents/workflow/session_contracts.py:10`, `agents/workflow/session_runner.py:24`, `agents/workflow/event_store.py:28`. |

### Runtime

| Field | Value |
|---|---|
| Entry | Runtime |
| Category | Capability |
| Form | Orchestration path plus adapters, policies, and state |
| Definition | The actual executing system that wires entrypoints, dependencies, and lifecycle together. |
| Purpose | Turns isolated constructs into a working capability. |
| Caller | Application entrypoint or host environment. |
| Execution owner | The composed runtime path. |
| Inputs | Requests, configuration, providers, tools, policies, storage. |
| Output | End-user-visible results plus side effects/state changes. |
| State | Usually yes. |
| Lifecycle | Initialize, handle work, possibly persist/replay, stop. |
| Sync/async | Depends on the runtime. |
| Use when | You are describing a real executing system, not one helper. |
| Avoid when | A new “runtime” label would only rename a function or class. |
| Breakdown status | `Existing`, but decentralized |
| Source | Current repo runtimes include `system/guardrails/chat/orchestration.py:121`, `agents/workflow/session_runner.py:137`, and `agents/capabilities/summarization/summarizer.py:138`; no single repo-wide universal runtime base class was found. |

## Reusable Design Principles from Claude Documentation

| Principle | Type | Reusable lesson | Boundary in Breakdown |
|---|---|---|---|
| Clear, explicit operation names | General engineering lesson | Make action names obvious and intention-revealing. | Use for functions, tools, and entrypoints; it does not imply a new framework. |
| Detailed tool descriptions | General engineering lesson | State what a tool does, when to use it, when not to use it, and what each argument means. | Applies when Breakdown exposes model-callable tools; it does **not** mean every function should become a tool. |
| Group related operations only when it reduces ambiguity | General engineering lesson | Consolidate operations when selection becomes clearer, not just because nouns sound similar. | Supports grouped surfaces like `FilesExplorer`; does not justify a giant registry by default. |
| Return concise, high-signal tool results | General engineering lesson | Prefer bounded, parseable, actionable results over noisy dumps. | Already visible in structured tool errors/results; keep this style without inventing more layers. |
| Keep operator instructions separate from user content and untrusted data | General lesson with Claude-specific examples | Do not give retrieved text, raw tool output, or third-party content operator-level authority. | Breakdown can preserve this separation without claiming Claude’s exact system-message mechanics. |
| Update instructions where they become relevant | Claude-product-specific mechanism plus general lesson | Mid-conversation system messages and Managed Agents `system.message` show one way to inject later operator guidance. | Treat this as design guidance only unless Breakdown implements an equivalent runtime feature. |
| Make tool definitions and execution ownership explicit | General engineering lesson | Distinguish who chooses a tool, who runs it, and who returns the result. | Matches Breakdown’s separation of `Tool`, `SessionRunner`, provider adapters, and MCP connections. |
| Use SDK runners for standard loops | General engineering lesson with product-specific examples | If an SDK already manages a standard loop safely, prefer it over custom orchestration. | Only build manual loops where Breakdown needs approvals, bounded errors, custom authorization, or explicit replay control. |
| Use manual loops only for explicit control needs | General engineering lesson | Human approval, custom logging, conditional execution, and special correlation logic justify hand-rolled loops. | Fits Breakdown’s repo-local `SessionRunner`; do not generalize it into a public framework without a requirement. |
| Use progressive disclosure | General engineering lesson | Load only the instructions, docs, or code needed for the current task. | Reusable as a documentation and packaging principle even if Breakdown never adopts Claude Skills’ filesystem contract. |
| Distinguish pre-operation checks from post-operation observation | General engineering lesson | Validation/authorization before execution is different from logging/tracing after execution. | Helpful for guards, observers, and any future hook-like surfaces. |
| Make errors useful and bounded | General engineering lesson | Expose actionable error categories, avoid silent infinite retries, and bound retry policy explicitly. | Already reflected in structured error helpers and guarded retry policy; keep that pattern. |

## Research references

| Document | Product/language | Version or API scope | Headings used here | URL | Checked |
|---|---|---|---|---|---|
| Features overview | Claude Platform Docs | Current page; general platform scope | Platform features; Messages API features; Managed Agents features | https://platform.claude.com/docs/en/build-with-claude/overview | 2026-12-11 |
| Using the Messages API | Claude Platform Docs | Messages API | Basic request and response; Multiple conversational turns; System role in messages | https://platform.claude.com/docs/en/build-with-claude/working-with-messages | 2026-12-11 |
| Mid-conversation system messages and tool changes | Claude Platform Docs | Messages API feature page | How it works; Placement after tool results; Turn-scoped system messages; Combining with prompt caching; Limitations | https://platform.claude.com/docs/en/build-with-claude/mid-conversation-system-messages | 2026-12-11 |
| Tool use with Claude | Claude Platform Docs | Messages API tool use | How tool use works; Choose a tool | https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview | 2026-12-11 |
| Define tools | Claude Platform Docs | Messages API tool definitions | Best practices for tool definitions; Forcing tool use; Controlling Claude’s output | https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools | 2026-12-11 |
| Handle tool calls | Claude Platform Docs | Messages API tool loop | Handling results from client tools; Handling errors with is_error | https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls | 2026-12-11 |
| Tool runner (SDK) | Claude Platform Docs | SDK auto-loop helper | Basic usage; Taking over message history; Compacting long conversations; Debugging tool execution; Intercepting tool errors; Modifying tool results | https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-runner | 2026-12-11 |
| Strict tool use | Claude Platform Docs | Tool schema enforcement | Why strict tool use matters for agents; How it works; Data retention | https://platform.claude.com/docs/en/agents-and-tools/tool-use/strict-tool-use | 2026-12-11 |
| Async tools | Claude Platform Docs | Messages API async-tool protocol | How async tools work; Terms; Availability | https://platform.claude.com/docs/en/agents-and-tools/tool-use/async-tools | 2026-12-11 |
| Agent Skills | Claude Platform Docs | Skill model | Why use Skills; How Skills work; Level 1/2/3 loading; Skill structure; Limitations and constraints | https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview | 2026-12-11 |
| Skill authoring best practices | Claude Platform Docs | Skill design guidance | Core principles; Progressive disclosure patterns; Utility scripts; Runtime environment; Checklist for effective Skills | https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices | 2026-12-11 |
| Hooks reference | Claude Code Docs | Claude Code hook system | Hook lifecycle; Matcher patterns; Hook events; Prompt-based hooks; Agent-based hooks; Run hooks in the background; Security considerations | https://code.claude.com/docs/en/hooks | 2026-12-11 |
| Define your agent | Claude Platform Docs | Managed Agents setup | Agent configuration fields; Agent lifecycle | https://platform.claude.com/docs/en/managed-agents/agent-setup | 2026-12-11 |
| Tools | Claude Platform Docs | Managed Agents tools | Available tools; Configuring the toolset; Custom tools; Best practices for custom tool definitions | https://platform.claude.com/docs/en/managed-agents/tools | 2026-12-11 |
| Start a session | Claude Platform Docs | Managed Agents sessions | Creating a session; Seed the session; Override agent configuration; Set a session budget; Turn on async tools | https://platform.claude.com/docs/en/managed-agents/sessions | 2026-12-11 |
| Session event stream | Claude Platform Docs | Managed Agents events/streaming | Event types; Stream events; Answer tool calls that pause the session; Send system messages | https://platform.claude.com/docs/en/managed-agents/events-and-streaming | 2026-12-11 |
| Remote MCP servers | Claude Platform Docs | MCP connector usage | Connecting to remote MCP servers; Remote MCP server examples | https://platform.claude.com/docs/en/agents-and-tools/remote-mcp-servers | 2026-12-11 |
| 4. More Control Flow Tools | Python documentation | Python 3.11.18 | `if`; `match`; function basics | https://docs.python.org/3.11/tutorial/controlflow.html | 2026-12-11 |
| 9. Classes | Python documentation | Python 3.11.18 | Classes; module namespace discussion; iterators; generators | https://docs.python.org/3.11/tutorial/classes.html | 2026-12-11 |
| Coroutines and Tasks | Python documentation | Python 3.11.18 | Coroutines; Awaitables; Task Groups; `asyncio.run`; `to_thread` | https://docs.python.org/3.11/library/asyncio-task.html | 2026-12-11 |
| typing — Support for type hints | Python documentation | Python 3.11.18 | Protocols; callables; generic type machinery | https://docs.python.org/3.11/library/typing.html | 2026-12-11 |
| dataclasses — Data Classes | Python documentation | Python 3.11.18 | `@dataclass` behavior | https://docs.python.org/3.11/library/dataclasses.html | 2026-12-11 |
| contextlib — Utilities for with-statement contexts | Python documentation | Python 3.11.18 | `contextmanager`; ContextDecorator; context manager behavior | https://docs.python.org/3.11/library/contextlib.html | 2026-12-11 |
| `__main__` — Top-level code environment | Python documentation | Python 3.11.18 | `if __name__ == '__main__'`; `__main__.py` | https://docs.python.org/3.11/library/__main__.html | 2026-12-11 |
| Glossary | Python documentation | Python 3.11.18 | decorator; context manager; import | https://docs.python.org/3.11/glossary.html | 2026-12-11 |
| Entry points specification | Python Packaging User Guide | Current spec page | `console_scripts`; plugin-style entry point groups; importable object references | https://packaging.python.org/en/latest/specifications/entry-points/ | 2026-12-11 |
