# ENTRY_CATALOG

## Purpose

ENTRY_CATALOG is a forward-looking engineering reference for choosing, defining, combining, and exposing the smallest useful programming and application entries when building Breakdown.

It is not a prescribed architecture, a list of required modules, or a retrospective inventory of repository files. A capability may be implemented with one function, several functions, one stateful class, a combination of functions and classes, a model-callable tool, or a callback registered with a host. Select the smallest combination that meets the actual requirement.

The governing principles are:

1. SDK first, invention last.
2. Simple entry first, additive capability second.
3. Existing repository code is a reuse opportunity, not an architectural mandate.
4. A model may request an operation; only application or provider-owned execution code performs it.
5. State and persistence must be justified by a real lifetime, recovery, sharing, or audit requirement.
6. Provider-specific behavior stays at the provider boundary.

## Builder construction sequence

For each implementation task, Builder should:

1. Read only the catalog entries relevant to the requested capability.
2. Inspect the current repository for an existing function, class, contract, adapter, or test that already solves part of the problem.
3. Inspect installed dependencies and their existing SDK capabilities.
4. Read the official SDK/API documentation for the exact feature and installed version.
5. Choose the smallest suitable entry and define its inputs, outputs, caller, ownership, and failure behavior.
6. Implement the operation and add deterministic contracts and tests where they protect a real boundary or invariant.
7. Update this catalog only when implementation or research discovers a reusable engineering rule, not merely because another file or function was added.

Do not implement the catalog as a project plan. Do not create a class, service, tool, hook, registry, store, agent, adapter, or framework merely because that entry appears below.

## Selection guide

| Requirement | Start with | Add more only when |
|---|---|---|
| One independent operation | `def` | Related operations need shared state or lifecycle. |
| One operation composed from smaller operations | Functions and private helpers | A stable object boundary is needed. |
| Shared configuration, mutable state, or resource lifecycle | `class` | Keep the class focused on the state/resource it owns. |
| Data crossing a boundary | Dataclass or validation model | Add behavior only when it belongs to the data owner. |
| Several interchangeable implementations | `Protocol` | A concrete shared implementation or lifecycle is genuinely needed. |
| One straightforward decision or rule | `if`, `match`, validator, or guard | A generic policy abstraction is justified by multiple real policies. |
| Model must select an operation | Tool definition plus application handler | A host runner is needed for repeated tool cycles. |
| A host must invoke code at a lifecycle point | Host-supported hook or registered callback | The host has a real lifecycle and documented extension contract. |
| Another Python caller needs a stable interface | Public import or function/class entrypoint | Cross-process access requires an API or CLI. |
| Network or other asynchronous I/O must overlap | Existing async SDK method and `await` | Blocking work needs safe thread/process offloading. |
| Existing dependency already supplies the capability | Existing SDK/API | A verified gap remains after checking its documented features. |
| Information must outlive a call or process | Existing appropriate storage | Required lifetime, recovery, sharing, or audit semantics exceed transient storage. |

## 1. Configuration, environment, and secrets

### Environment variables

Definition: The process environment is a string-to-string mapping supplied by the shell, container, operating system, deployment platform, or job runner. It is a configuration input, not an application settings model.

Use when: A deployment needs to inject environment-specific values without changing source code, especially endpoints, feature switches, operational limits, or credentials consumed by an SDK.

Avoid when: A value is constant, user-facing data, a structured multi-field request, or state that must be changed and persisted while the application is running.

Basic syntax:

~~~python
import os

workspace = os.environ["DATABRICKS_HOST"]  # raises KeyError if absent
mode = os.getenv("BREAKDOWN_MODE", "local")  # returns str or None/default
~~~

`os.environ` is a mapping. Direct indexing is appropriate for required values because it fails when a required key is missing. `os.getenv(name, default)` is appropriate for optional values. Neither API validates meaning, type, range, URL format, or relationships between settings. Parse and validate those values at an application boundary instead of repeatedly reading the process environment throughout business logic.

Do not call `os.putenv()` as a substitute for assigning to `os.environ`; Python documents that direct `putenv()` calls do not update the mapping used by `os.getenv()`. Avoid mutating process environment values during ordinary request handling.

### Environment loading and .env files

Definition: Environment loading makes configuration variables available to the current process before application settings and SDK clients are initialized.

Use when: Deployment systems, shells, CI, or containers already provide the environment. A local development .env file can be a convenience for developers who do not want to export variables manually.

Avoid when: Production already injects environment variables or a provider SDK has a native credential chain. Do not make a dotenv dependency mandatory merely to read environment variables.

Basic syntax for local development with the optional python-dotenv package:

~~~python
from dotenv import load_dotenv

load_dotenv(override=False)  # load before settings and SDK client initialization
~~~

The Python standard library does not parse .env files. If python-dotenv is selected, it must be an explicit dependency. Its default is not to overwrite variables already provided by the process environment. Keep .env files containing secrets out of source control, restrict local file permissions, and provide a safe example file containing placeholders only.

Production rule: prefer the deployment platform's secret/environment injection. Do not make production startup depend on finding a developer's .env file.

### Application settings and load_settings()

Definition: `load_settings()` is a small application-owned function that reads application-owned environment values once, parses them, validates them, and returns a stable settings value.

Use when: Several functions need the same application limits, feature flags, or non-secret defaults, or when startup should fail clearly on invalid configuration.

Avoid when: One caller needs one optional environment value, or the SDK already owns the setting and can read it natively. Do not create a configuration manager, global mutable settings registry, or layered configuration framework without a demonstrated need.

Minimal pattern:

~~~python
import os
from collections.abc import Mapping
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    max_source_chars: int
    tracing_enabled: bool

def load_settings(
    environ: Mapping[str, str] | None = None,
) -> Settings:
    env = os.environ if environ is None else environ

    try:
        max_chars = int(env.get("BREAKDOWN_MAX_SOURCE_CHARS", "40000"))
    except ValueError as exc:
        raise ValueError("BREAKDOWN_MAX_SOURCE_CHARS must be an integer") from exc

    if max_chars < 1:
        raise ValueError("BREAKDOWN_MAX_SOURCE_CHARS must be positive")

    tracing_enabled = env.get("BREAKDOWN_TRACING", "false").lower() in {
        "1", "true", "yes", "on",
    }
    return Settings(
        max_source_chars=max_chars,
        tracing_enabled=tracing_enabled,
    )
~~~

Injecting the mapping makes settings deterministic in tests. Keep the function small: read, parse, validate, return. A settings object should contain application-owned configuration, not duplicate every provider SDK option.

### Settings dataclass or validation model

Choose a frozen dataclass for already-parsed, trusted application settings with a simple shape. Choose a validation model such as Pydantic when input needs coercion, detailed validation, serialization, or a formal boundary contract. A dataclass does not automatically validate runtime values. Type annotations alone do not enforce types at runtime.

Example:

~~~python
from dataclasses import dataclass

@dataclass(frozen=True)
class SearchSettings:
    max_results: int = 10
    timeout_seconds: float = 15.0
~~~

Use a Pydantic model for untrusted JSON/API/tool payloads, where field validation and a machine-readable schema are useful. Do not turn every internal value into a validation model.

### SDK-native configuration and authentication profiles

Definition: SDK-native configuration is configuration an SDK already knows how to resolve, such as its documented environment variables, named credential profile, default credential chain, workload identity, or constructor options.

Core rule: Reuse documented SDK configuration. Do not recreate SDK authentication or copy SDK credentials into an application-wide configuration object without a specific requirement.

Examples of documented provider conventions include `OPENAI_API_KEY` for the OpenAI Python SDK, `ANTHROPIC_API_KEY` for the Anthropic SDK, and Databricks SDK authentication through its native environment variables and configuration profiles such as `DATABRICKS_CONFIG_PROFILE`. These names are provider-owned interfaces; verify the installed SDK's current documentation before relying on them.

Minimal SDK-native initialization patterns:

~~~python
from openai import OpenAI

client = OpenAI()  # SDK reads its documented environment configuration
~~~

~~~python
from databricks.sdk import WorkspaceClient

workspace = WorkspaceClient()  # SDK resolves its documented auth chain
~~~

An authentication profile is a named selector for an SDK-supported credential/configuration profile, not a new secret store. For example, a Databricks profile name can select an existing local configuration profile. The SDK remains responsible for interpreting that profile and resolving credentials.

Application-owned configuration includes Breakdown-specific limits, behavior flags, and product defaults. SDK-owned configuration includes provider credentials, SDK retry settings, provider timeout options, endpoint selection, and other documented SDK settings. Pass a provider option explicitly only when the application genuinely needs to override the SDK default.

### Secret handling

Use the SDK's native authentication mechanism or an approved secret manager. Keep secret values out of source code, committed .env files, configuration examples, frontend bundles, URLs, exception messages, traces, metrics, and logs. Do not log request headers or entire SDK configuration objects. Never send provider credentials to a browser; a frontend should call an authenticated application backend.

If an application must handle a secret directly, scope it to the smallest possible boundary, avoid serializing it, avoid including it in object representations, and never persist it in ordinary application settings or task records. Prefer identity-based credentials or short-lived tokens when the provider supports them.

Common mistakes: duplicating an SDK's environment variables under new BREAKDOWN_* names; manually implementing token refresh; logging client configuration; loading production secrets from a repository .env file; and adding a configuration manager before a second real configuration source exists.

Official references: Python os, OpenAI SDK setup, Anthropic SDK authentication, Databricks SDK authentication, and python-dotenv documentation are listed in Research references.

## 2. Functions and composition

### Function: def

Definition: A function is a named operation with explicit parameters and a return value or exception.

Purpose: Functions are the default construction unit for independent behavior. They make inputs, outputs, and dependencies visible without introducing object state.

Use when: The operation can be described as a transformation or action using its parameters and injected dependencies.

Avoid when: Many related operations must own the same mutable state, long-lived client, or resource lifecycle. That is when a class may be clearer.

Basic syntax:

~~~python
def normalize_query(query: str) -> str:
    normalized = query.strip()
    if not normalized:
        raise ValueError("query must not be empty")
    return normalized
~~~

Inputs and outputs: Positional and keyword arguments enter the function. `return` hands a result to the caller. A function that reaches its end without a return statement returns `None`. An exception signals that the operation could not produce its promised result.

Caller and execution: Another function, a method, a CLI/API adapter, a test, or a host can invoke it. A normal `def` runs synchronously on the calling thread.

### Arguments, keyword arguments, and defaults

Positional arguments supply values by position. Keyword arguments name the parameter explicitly and are preferable when an operation has several options. A keyword-only parameter after `*` prevents ambiguous positional calls. A default applies only when the caller omits that parameter.

~~~python
def search_files(
    query: str,
    root: str,
    *,
    max_results: int = 20,
    include_hidden: bool = False,
) -> list[str]:
    ...
~~~

Avoid mutable default values such as `items=[]` or `options={}`. Use `None` and create a fresh value inside the function when needed. Keep required inputs required. Do not add a configurable parameter unless a caller needs to control it.

### Return values and exceptions

Definition: The return contract describes successful output. Exceptions describe failure to satisfy the operation.

Use when: Callers need to distinguish expected success from invalid input, missing resources, authorization failure, or dependency failure.

Avoid when: A function uses exceptions for routine branching that is clearer as a boolean or explicit result value.

Raise a specific exception category where callers can act differently. Preserve the original cause when translating a lower-level error:

~~~python
try:
    payload = read_source(path)
except OSError as exc:
    raise SourceReadError(f"could not read source: {path}") from exc
~~~

Do not catch broad exceptions just to return an empty value. Do not silently convert an error into an apparently successful empty result.

### Private and public functions

A leading underscore, as in `_normalize_query()`, communicates that a function is an internal implementation detail. A public function is an intentional caller-facing operation and should have a stable name, documented inputs/outputs, and appropriate tests.

Do not export every helper. Keep a public surface small and let private functions express implementation steps.

### Callable injection and callback-shaped functions

Definition: Callable injection passes a function or callable object into another operation so that the caller can supply a dependency or vary one step.

Use when: One operation needs a replaceable behavior, such as a retriever, clock, file reader, model invocation, or event observer.

Avoid when: The injected function has only one possible implementation and passing it around adds indirection without a testability or substitution benefit.

~~~python
from collections.abc import Callable

def research(
    query: str,
    *,
    retrieve: Callable[[str], list[str]],
) -> list[str]:
    sources = retrieve(query)
    return rank_sources(query, sources)
~~~

The host function invokes the injected callable. This is a normal Python callback, not necessarily a framework hook or model-callable tool. A callable may be a function, a bound method, or an object implementing __call__.

### Function composition

Definition: Function composition builds one operation by calling smaller operations in a clear order and passing outputs into later inputs.

Use when: Each step is understandable and independently testable, but the user-facing operation requires several steps.

Avoid when: A trivial function chain needs a generic pipeline engine, service container, or workflow framework.

~~~python
def index_path(path: str) -> list[str]:
    text = read_text(path)
    records = split_records(text)
    return extract_terms(records)

def search_path(path: str, query: str) -> list[str]:
    records = index_path(path)
    return match_records(records, query)
~~~

A higher-level function can compose smaller functions while keeping dependencies explicit. Introduce a class only if those functions need shared state or resource ownership.

### Decorator

Definition: A decorator receives a function or class and returns a wrapped or augmented callable/class.

Use when: The same cross-cutting behavior must apply consistently to several callables, such as a carefully designed timing or tracing wrapper.

Avoid when: One direct function call, context manager, or explicit statement is easier to understand. Avoid opaque decorators that hide important control flow, permissions, retries, or side effects.

A decorator runs when the definition is evaluated and changes the callable bound to that name. A decorator is not automatically a runtime hook.

## 3. Classes, data models, and protocols

### Class, constructor, attributes, and methods

Definition: A class defines a type. __init__ initializes an instance. Instance attributes retain state across method calls. Methods are functions bound to an instance or class.

Use when: Multiple related operations need shared configuration, mutable state, a long-lived client, a resource handle, or a clear lifecycle.

Avoid when: A capability merely has a noun-like name, has one stateless operation, or can be expressed as a few functions with explicit arguments. Do not create a class just because the feature is called FileExplorer, Research, or Sandbox.

~~~python
class FileExplorer:
    def __init__(self, root: str, *, max_results: int = 100) -> None:
        self.root = root
        self.max_results = max_results

    def search(self, query: str) -> list[str]:
        return find_matches(self.root, query, self.max_results)
~~~

Inputs and outputs: Constructor arguments establish object configuration/state; methods accept operation-specific arguments and return results. The caller creates the object, then invokes methods. The instance owns only the state it needs.

Common mistakes: putting unrelated functions into a single "manager" class; storing request-specific mutable values on a shared instance; exposing every internal attribute; and building a service layer that only forwards to one function.

### Dataclass

Definition: A dataclass is a Python class for structured values with generated methods such as initialization and representation.

Use when: A value has a small, clear field set and does not require runtime boundary validation.

Avoid when: Inputs are untrusted or require coercion, schema validation, complex constraints, or rich serialization behavior.

~~~python
from dataclasses import dataclass

@dataclass(frozen=True)
class SearchHit:
    path: str
    line_number: int
    excerpt: str
~~~

A frozen dataclass prevents ordinary attribute reassignment; it does not recursively freeze mutable values stored inside its fields.

### Validation model

Definition: A validation model enforces the shape and constraints of data at an input/output boundary.

Use when: Data comes from JSON, an API, a model response, a tool invocation, external storage, or another weakly typed boundary.

Avoid when: Internal code already owns a trusted value and a dataclass or plain typed value is sufficient.

~~~python
from pydantic import BaseModel, Field

class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    max_results: int = Field(default=20, ge=1, le=100)
~~~

Validation is deterministic application code. A model-generated JSON object or provider schema does not replace validation at a boundary the application owns.

### Protocol

Definition: A Protocol describes a structural interface. An implementation satisfies it by providing the required members; it does not need to inherit from the Protocol.

Use when: Two or more interchangeable implementations must be accepted by a function or class without coupling the caller to one concrete implementation.

Avoid when: There is only one implementation and no useful substitution boundary, or a simple Callable type describes the dependency better.

~~~python
from pathlib import Path
from typing import Protocol

class TextReader(Protocol):
    def read_text(self, path: Path) -> str: ...

def extract_terms(path: Path, reader: TextReader) -> set[str]:
    return tokenize(reader.read_text(path))
~~~

Protocols primarily help static typing and interface design. They do not automatically register, instantiate, or validate implementations at runtime.

### Context manager

Definition: A context manager brackets resource acquisition and cleanup with with or async with.

Use when: A file, database connection, lock, temporary directory, transaction, or other resource must be released reliably even if an exception occurs.

Avoid when: There is no meaningful enter/exit lifecycle.

~~~python
from pathlib import Path

with Path("input.txt").open(encoding="utf-8") as stream:
    content = stream.read()
~~~

Prefer the standard library or resource owner's existing context-manager support over writing a custom one. A custom context manager is justified only when it owns a real setup/cleanup contract.

## 4. Rules, validation, permissions, and failure behavior

### Ordinary control flow

Use if / elif / else for clear boolean conditions. Use match when dispatching on a structured value or a small set of known patterns. Neither requires a rule engine.

~~~python
def output_format(value: str) -> str:
    match value:
        case "json":
            return "application/json"
        case "text":
            return "text/plain"
        case _:
            raise ValueError("unsupported output format")
~~~

Avoid deeply nested branches when a guard clause or small helper makes the valid path obvious.

### Validation and invariants

Validation checks a candidate value at a boundary. An invariant is a condition that must remain true across operations or state transitions.

Use direct checks, a model validator, or a small named function. Examples include non-empty input, path containment, valid source references, paired tool request/result identifiers, and allowed state transitions.

~~~python
def validate_query(query: str) -> str:
    query = query.strip()
    if not query:
        raise ValueError("query must not be empty")
    if len(query) > 500:
        raise ValueError("query is too long")
    return query
~~~

Run validation before expensive or side-effecting work. Do not rely on a prompt to enforce an invariant.

### Permission checks

A permission check determines whether the caller may perform an action against a resource in a given context. It is distinct from input validation: a syntactically valid request may still be unauthorized.

~~~python
def require_write_access(*, read_only: bool) -> None:
    if read_only:
        raise PermissionError("write access is not permitted")
~~~

Check permissions at the operation boundary, close to the side effect, and do not treat model intent or a tool description as authorization.

### Application policies

A policy is a named behavior choice only when there are several meaningful behaviors to select, such as retry versus fail, redact versus reject, or allow versus require approval.

Use ordinary branches or functions for one straightforward policy. Introduce a policy object/table/engine only when multiple policy sets are selected, independently tested, and reused. Policy names should not conceal their consequences.

### Input limits and output contracts

Input limits bound count, bytes, characters, time, rows, or other resource consumption. Put the check before expensive processing where possible. A limit should derive from an actual cost, provider, safety, or product boundary, not arbitrary ceremony.

An output contract defines the successful result shape and meaning. Use a typed return object when downstream callers depend on multiple named fields. Validate provider/model output before application-owned metadata or facts are attached.

### Error handling

Separate invalid input, missing data, permission denial, provider failure, timeout, and internal programming errors when callers need different responses. Translate low-level exceptions at the adapter boundary, preserve causes with raise ... from exc, and return a bounded public error without leaking secrets or internal paths.

Do not hide unexpected failures as empty results. Do not catch BaseException for ordinary recovery. Do not swallow asyncio.CancelledError during cancellation cleanup.

### Retry conditions

Retry only when the failure is transient, the operation is safe to repeat or protected by an idempotency key, and the provider/SDK documentation supports the behavior. Bound attempts and total time. Use documented SDK retry behavior first.

Do not retry invalid input, permission errors, deterministic validation failures, or non-idempotent side effects without a safe idempotency contract. Avoid nested retry loops in both the SDK and application unless their combined budget is understood.

## 5. Tools and model-selected operations

### Ordinary callable function versus model-callable tool

An ordinary callable function is invoked by Python code that already knows which operation to call:

~~~python
matches = search_files(query, root)
~~~

A model-callable tool adds a declaration that a model can inspect and select. The application still owns the handler and execution:

1. The application declares a tool name, description, and input schema.
2. The model may return a structured tool-use request containing a tool name and arguments.
3. The application validates authorization and arguments, dispatches the handler, and performs the operation.
4. The application returns a tool result correlated with that invocation.
5. The model may continue using that result as conversation context.

The model does not execute local Python, access files, or perform application side effects merely by emitting a tool request.

### Tool definition

Definition: A model-facing declaration describing an available operation.

A useful definition includes a unique tool name, a specific description, an input schema, and a clear statement of scope and side effects. The description should explain when the tool is useful and what it must not do. The schema describes input shape; it is not authorization.

~~~python
SEARCH_TOOL = {
    "name": "search_files",
    "description": (
        "Search text files under the configured project root. "
        "Use for locating matching source text; do not modify files."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "minLength": 1},
            "max_results": {"type": "integer", "minimum": 1, "maximum": 50},
        },
        "required": ["query"],
        "additionalProperties": False,
    },
}
~~~

Tool schema formats differ by provider and protocol. Map a provider-neutral operation to the schema shape the chosen SDK expects; do not assume Anthropic, OpenAI, and MCP use identical declaration formats.

### Tool handler, invocation, result, and execution

A handler is ordinary application code. The model supplies a candidate request; the handler validates and executes it:

~~~python
def handle_search_tool(arguments: dict[str, object]) -> dict[str, object]:
    request = SearchRequest.model_validate(arguments)
    matches = search_files(request.query, max_results=request.max_results)
    return {"matches": matches}
~~~

A tool invocation is one requested call with an identifier, name, and input. A tool result is the success/error outcome paired with that invocation. Preserve correlation identifiers so a result cannot be attached to the wrong request.

Execution ownership is explicit: the selected host or application dispatcher checks permissions, calls the handler, catches expected failures, bounds the result, and returns it to the provider. A tool schema does not authorize filesystem access or network calls by itself.

### Tool runner and manual tool loop

A tool runner manages repeated model/tool/result cycles. Prefer an official provider SDK tool runner when it supports the required tools, approvals, error handling, iteration limits, and result semantics.

Use a manual loop only when a verified requirement needs control the SDK runner does not provide, such as application-specific approval, authorization, durable replay, correlation, custom cancellation, or policy enforcement. A manual loop must handle unknown tool names, malformed inputs, execution errors, result correlation, maximum iterations, and termination conditions.

Do not create a tool runner for a single direct function call. Do not recreate a standard SDK loop merely to rename it.

### Strict tool use

Some providers offer schema-constrained tool arguments. Anthropic's Messages API supports strict: true on supported custom tool definitions so model-produced tool inputs conform to the declared JSON Schema subset.

This reduces malformed tool arguments; it does not prove that a request is authorized, that a resource exists, or that the operation is safe. Application-side validation and permission checks remain necessary. Strict tool availability and schema support are provider-specific.

### SDK-provided tools

Some SDKs or platforms expose predefined tools, server-side tools, or toolsets. First decide who executes the operation. A server-side provider tool may execute remotely; a client tool supplies a schema but your application runs the handler. Use an existing SDK-provided tool when its documented scope matches the requirement. Do not wrap a native tool in another custom tool without adding a needed application boundary.

### MCP client and server

MCP is a protocol for interoperability, not a synonym for any Python function tool.

An MCP client communicates with an MCP server, discovers available tools, and invokes them through the protocol. The lifecycle is version-dependent. Protocol versions through 2025-11-25 use the initialize/initialized handshake and negotiated session lifecycle. The 2026-07-28 specification introduces a stateless request/response lifecycle without that handshake; each request carries protocol metadata in the _meta envelope, and the optional server/discover RPC provides up-front discovery of supported versions and capabilities. Tool discovery and invocation use tools/list and tools/call. Do not assume that a client/server implementation supporting one revision automatically implements the other. An MCP server exposes operations, schemas, and results to compatible clients. The server owns its implementation and tool execution; the client mediates access from the consuming application/model.

Use MCP when a capability must be discovered and invoked across an independently managed process or service boundary by MCP-compatible clients. Avoid MCP for private in-process functions or a single direct SDK operation; those are simpler as ordinary Python calls.

Use an official MCP SDK for client/server protocol handling. Do not hand-roll JSON-RPC, transport framing, capability negotiation, or tool discovery unless a documented protocol gap requires it. A tool returned by an MCP server is still subject to local application authorization and output validation.

## 6. Callbacks and lifecycle hooks

### Function callback

Definition: A callable passed to another component and invoked by that component at a known point.

Use when: One operation needs a replaceable step such as a retriever, event observer, error reporter, or executor.

Avoid when: The host has no need for delayed invocation, or a direct function call is clearer.

The component receiving the callback is the caller. The callback implementation owns its behavior. A callback is not automatically a registered hook.

### Registered callback and event handler

A registered callback is stored by a host under an event or name and invoked when that host dispatches a matching event. An event trigger is the named event or lifecycle condition that causes the host to perform that dispatch. The host owns event production, trigger matching, ordering, and callback invocation. An event handler consumes the resulting event payload and performs one bounded reaction.

Use registration only when the host genuinely needs to discover or invoke callbacks later. For sequential code, call the function directly.

~~~python
from collections.abc import Callable

handlers: dict[str, list[Callable[[object], None]]] = {}

def register(event_name: str, handler: Callable[[object], None]) -> None:
    handlers.setdefault(event_name, []).append(handler)

def dispatch(event_name: str, payload: object) -> None:
    for handler in handlers.get(event_name, []):
        handler(payload)
~~~

This is an illustrative minimal callback registry, not a recommendation to add a registry subsystem. A callback type contract, error policy, ordering rule, and lifetime are needed before a production host should own such a mechanism.

### Lifecycle hook

Definition: A host-defined extension point that automatically invokes registered logic at a named point in the host lifecycle.

Use when: The host documents a lifecycle and a hook contract, such as before or after a tool call, when a session starts, or when permission is requested.

Avoid when: Ordinary sequential application code can call a function directly. Do not create a generic hook framework just to insert one check before one operation.

The host runtime invokes the hook. The hook handler receives host-defined context and may return only the decisions or side effects allowed by that host.

### Pre-operation, post-operation, error, and permission hooks

- Pre-operation hook: runs after the host has identified a pending operation but before execution. It may validate, deny, request approval, or modify the operation only when the host contract permits it.
- Post-operation hook: runs after an operation completes. It is suitable for observation, logging, metrics, or follow-up behavior, not for pretending the completed operation did not happen.
- Error hook: runs on a host-defined failure path. Keep observation/notification separate from the code that owns error recovery.
- Permission hook: participates in the host's allow/deny/ask decision. Do not confuse permission evaluation with input validation or a simple boolean parameter.

Claude Code's PreToolUse, PostToolUse, PostToolUseFailure, and PermissionRequest are examples of Claude Code lifecycle events. They are not general Python decorators, not generic Anthropic Messages API hooks, and not automatically available in another runtime.

## 7. Prompts, messages, conversations, and sessions

### Roles and message separation

A chat message is a role-labelled content unit in a conversation. A role communicates speaker/provenance and, in providers that implement role authority, affects instruction priority.

Common concepts include:

- System prompt or system instruction: trusted application/operator guidance that defines the model's task and constraints.
- User prompt: the user's request and intent. It is not a privileged application instruction.
- Assistant message: model-produced text or structured content.
- Tool-use message/block: model-generated request for a host/tool operation.
- Tool-result message/block: application/provider execution result associated with the matching tool request.
- Conversation history: ordered messages/events retained to support follow-up turns.

Keep trusted application instructions separate from user-supplied content, retrieved documents, tool output, and other untrusted data. Do not elevate retrieved text or tool output into system-level instructions. Label and delimit untrusted material, retain provenance, and validate any model-selected action in application code.

### Basic chat message construction

~~~python
messages = [
    {"role": "user", "content": "Summarize the supplied source."},
]
~~~

The request's system instruction may be supplied in a separate top-level field, in a provider-specific message location, or by a session definition. Follow the provider API's actual message contract. Do not assume that every provider supports the same roles, placement, or authority semantics.

### Mid-conversation system messages: Claude-specific behavior

Anthropic's Messages API documents a way to append a message with role: "system" partway through a conversation. On supported models and platforms, it has the same authority as the top-level system field, and later mid-conversation system messages take precedence over earlier system instructions for subsequent turns without rewriting the original top-level system prompt. This can preserve an earlier cached prefix.

The feature has placement and availability constraints: the new system message cannot be the first message; it must follow an allowed preceding user turn or assistant turn ending in a server-tool result; it must not split a tool-use request from its matching result; and turn-scoped clearing is a separate beta feature. Exact support is model/platform/version scoped and must be rechecked against the current API documentation.

Claude Managed Agents has a related but distinct system.message event for adding system-level context to a running session. It is not the same API surface as appending a Messages API role-labelled message.

Engineering lesson: keep the original trusted instruction stable, add later instructions only through a provider feature whose ordering and authority semantics are documented, and preserve user/retrieved/tool content as lower-trust data. Breakdown should implement a provider-neutral instruction update abstraction only if a real host and use case require it. Do not imitate Claude's message placement rules in a provider-neutral layer.

### Chat entrypoint

A chat entrypoint is the application function or facade another part of Breakdown calls to run one chat request. It may accept a user question, context, a client/adapter, and optional policies, then return a typed result.

Use a function when a request is one-shot and dependencies can be passed in. Use a class when a reusable session, shared client, or lifecycle state is owned. Keep provider message construction inside the provider adapter when the formats differ.

### Session and event stream

A session is a longer-lived runtime context that owns some combination of conversation identity, history, open tool calls, and lifecycle. An event stream delivers changes incrementally so a host can react to progress, tool requests, completion, and errors.

Use a session when work must span multiple interactions, support resumption, preserve correlation, or retain a stream position. Use one request/response call when it is enough.

A session does not automatically require a database. Persist only the parts that must survive process restart, be replayed, or be shared. In-memory state may be sufficient for a bounded, single-process interaction.

## 8. Synchronous and asynchronous execution

### Synchronous function: def

A synchronous function runs when called and completes before returning to its caller. Prefer it for local CPU work, quick validation, in-memory transformations, and blocking flows that do not need concurrency.

Do not use async syntax merely because the application calls an LLM. The client library's actual I/O interface determines whether the call is blocking or awaitable.

### Asynchronous function: async def

Calling an async def function creates a coroutine object; it does not run the body to completion. The coroutine progresses when awaited or scheduled on an event loop.

~~~python
async def fetch_summary(client, request):
    response = await client.create_summary(request)
    return response
~~~

Use async when the called dependency offers non-blocking I/O, the operation must cooperate with other concurrent tasks, or the caller is already inside an async runtime. If the only available SDK method is blocking, declaring a wrapper async does not make that SDK call non-blocking.

### Coroutine, await, and Awaitable

A coroutine is the awaitable object produced by calling an async function. await suspends the current coroutine until an awaitable completes. An Awaitable type describes any value that may be awaited, including coroutines, tasks, or futures.

Do not return an unawaited coroutine when the caller expects the result. Do not call asyncio.run() inside an already-running event loop.

### Event loop and asyncio.run()

The event loop schedules coroutines, tasks, and callbacks. asyncio.run(main()) is the normal top-level entry for a standalone synchronous script that needs to run an async main coroutine.

Use it once at the program boundary. Library functions should normally return awaitables and let the application/framework that owns the loop schedule them.

### Task, TaskGroup, and asyncio.gather()

A Task schedules a coroutine to run concurrently on the event loop. In Python 3.11+, asyncio.TaskGroup provides a structured concurrency scope: it owns the child tasks, awaits them on scope exit, and cancels remaining siblings when a child fails.

~~~python
import asyncio

async def fetch_many(client, requests):
    results = [None] * len(requests)

    async def store_result(index, request):
        results[index] = await client.fetch(request)

    async with asyncio.TaskGroup() as group:
        for index, request in enumerate(requests):
            group.create_task(store_result(index, request))

    return results
~~~

asyncio.gather() concurrently awaits multiple awaitables and returns results in input order. It remains useful when its documented exception/cancellation semantics are desired. With the default return_exceptions=False, the first exception is propagated to the awaiter while other submitted awaitables are not automatically cancelled in the same way TaskGroup cancels sibling tasks. Choose based on failure ownership, not habit.

Do not create concurrent tasks for dependent operations or operations that mutate shared state without a safe coordination rule.

### Async I/O and blocking SDK operations

Async I/O allows the event loop to run other tasks while one task waits on a genuinely awaitable I/O operation. Prefer an SDK's official async client when provided.

If only a blocking SDK call exists, either keep the calling path synchronous or deliberately offload the blocking call:

~~~python
import asyncio

async def call_blocking_sdk(client, request):
    return await asyncio.to_thread(client.create_summary, request)
~~~

Thread offloading keeps the event loop responsive; it does not turn the underlying SDK into native asynchronous I/O. Respect the SDK's thread-safety and client-lifecycle documentation. Do not blindly offload CPU-heavy work to a thread and expect CPU parallelism in ordinary CPython.

### Subprocess execution

Use the async subprocess API when an async application must launch and wait for a process without blocking its event loop. Use asyncio.create_subprocess_exec() with an argument list for commands. Avoid shell interpolation for untrusted input.

Use a synchronous subprocess API at a synchronous boundary when that is simpler. A sandbox/security boundary is a separate requirement: async process creation does not itself isolate filesystem, network, credentials, or operating-system permissions.

### Streaming

Streaming is incremental delivery through an iterator or async iterator. Use it when the caller benefits from partial tokens, progress events, or large results without full materialization.

The producer owns stream creation and closure; the consumer owns iteration and should stop/close the stream when it no longer needs results. Do not introduce streaming when the result is small and only the final value matters.

### Timeout and cancellation

Use a provider/SDK timeout when the SDK owns the request. Use asyncio.timeout() to bound an async section when the caller owns the event-loop boundary.

~~~python
import asyncio

async def bounded_fetch(client, request):
    async with asyncio.timeout(20):
        return await client.fetch(request)
~~~

Cancellation is part of task lifecycle, not an ordinary application error to silently suppress. Use try/finally for cleanup and generally propagate asyncio.CancelledError after cleanup. A timeout implemented by asyncio uses cancellation internally and is converted to TimeoutError outside its timeout context.

### Provider-level asynchronous tool protocols

A Python coroutine is not the same thing as an asynchronous tool protocol. Python async determines how application code waits and schedules work inside a process. Anthropic's Messages API async-tools feature is a provider protocol for acknowledging a long-running tool as running and returning its result later while the conversation can continue.

Use a provider-level async-tool protocol only when a tool may run for minutes and the host/model needs to continue doing useful work before the tool completes. For a normal request that finishes in seconds, an ordinary tool result is simpler. The SDK tool runner may not support every provider-level async-tool feature; verify the current documentation.

## 9. Provider and SDK integration

### SDK-first evaluation order

Use this order before adding an integration layer:

1. Existing repository implementation: inspect whether an existing function, client, adapter, or contract already covers the need.
2. Existing dependency and SDK: inspect installed packages and the SDK's existing client, authentication, retries, async methods, streaming, structured output, tools, and connection lifecycle.
3. Official SDK documentation: verify behavior for the installed version, not a guessed API from another release.
4. Official API capability: confirm whether the platform offers the required operation directly.
5. Smallest missing adapter: add one only after documenting the specific gap the SDK/API does not cover.

Do not introduce another HTTP transport, provider framework, client manager, schema system, retry layer, or authentication implementation when an existing SDK is sufficient.

### Client initialization and native authentication

Initialize the existing SDK client using its documented constructor and authentication chain. Resolve environment configuration and credential profiles according to the SDK's rules. Keep SDK initialization close to application startup or the owner of the client lifecycle. Do not create a new provider abstraction just to wrap a constructor call.

Use dependency injection when it improves testability or lets the application choose among real implementations. A test fake should satisfy the same narrow interface as the production dependency.

### API call, request model, and response model

Use the SDK's documented request/response types when they already represent the operation. Create a repo-local request or response model only when Breakdown needs a stable provider-neutral contract, stricter validation, or a normalized result used by several providers.

~~~python
def summarize_with_provider(
    client,
    request: SummaryRequest,
) -> SummaryResponse:
    provider_response = client.responses.create(
        model=request.model,
        input=request.messages,
    )
    return normalize_response(provider_response)
~~~

The example illustrates the boundary, not a mandated provider API. Use the actual method and models exposed by the selected SDK.

### Provider adapter and error conversion

A provider adapter maps a narrow application contract to one provider's native request and maps its response/errors back into the application contract.

Use an adapter when the translation protects the rest of the application from provider-specific details or supports real substitution. Avoid a generic provider framework when one existing SDK client is enough.

Translate errors only where application callers need a stable category. Preserve the original exception as the cause. Do not leak API keys, authorization headers, raw secrets, or sensitive provider payloads in public error messages.

### Retry behavior and SDK-managed execution

Check whether the SDK already handles transient retries, backoff, timeouts, pagination, streaming, or tool dispatch. Configure documented behavior rather than reimplementing it.

Add application retries only when the application owns a distinct semantic requirement such as an idempotency boundary, a domain-level retry decision, or an overall deadline. Keep one clear owner for attempt counting and retry budget.

An SDK-managed tool runner or agent runner should be preferred for standard loops if it meets the required authorization, approval, observability, and cancellation needs. A low-level SDK API client—the direct request surface of the installed SDK—is appropriate when Breakdown must own the orchestration or the SDK runner does not expose a required control point.

## 10. State, storage, and persistence

Not every capability needs storage. A value should persist only when its required lifetime or use case extends beyond the current call/process or needs replay, recovery, search, sharing, or auditability.

| Form | Lifetime and purpose | Use when | Avoid when |
|---|---|---|---|
| In-memory variable/object | Current function, request, or process lifetime | Temporary computation or bounded session state | State must survive process exit or be shared across workers. |
| Temporary file/directory | Short-lived filesystem data, normally explicitly cleaned up | Large intermediate output or a process boundary needs a file | The data is a durable product record. |
| Cache | Reusable derived data that can be recomputed; usually expiry/invalidation applies | Repeated reads are expensive and staleness is manageable | The cache would become the only authoritative copy. |
| Database | Durable structured records, queries, transactions, constraints | Data needs durable querying, concurrent access, or transactional updates | One small transient value would be over-engineered by persistence. |
| Memory store | Application-curated retained context/records with explicit scope and provenance | The product needs named, revisioned information across operations | Ordinary request data or logs are sufficient. |
| Event journal | Ordered append-oriented events that can be replayed | State transitions, resumability, idempotency, or audit history matter | Only a final value is needed. |
| Task receipt | Durable record tying a command/idempotency key to an outcome/status | A repeated command must not duplicate work and callers need a stable result | The operation is local, fast, and never retried or resumed. |
| File index | Derived metadata/content index for lookup | The feature needs repeated search over a collection of files | One-off directory traversal is sufficient. |
| External object storage | Durable large blobs accessed by key, often with separate metadata | Large files, artifacts, or cross-service data need durable storage | Small relational records or short-lived temp files are enough. |

A database, a memory store, an event journal, and a cache are not interchangeable names for persistence. Choose by access pattern and correctness requirement. Do not persist secrets or unnecessary conversation content. Define retention and deletion behavior when user data is stored.

## 11. Application entrypoints and exposure

An entrypoint is the stable place a caller starts a capability. Choose it according to who the caller is and where execution occurs.

### Public Python entrypoint

Definition: An intentionally exported symbol imported by another Python module or downstream package.

~~~python
from breakdown.summarization import summarize
~~~

Use a curated package export when other code needs a stable import path. Keep private helpers private. Do not re-export every internal function.

### Function entrypoint

Definition: A public function that starts one application operation.

~~~python
result = summarize(request, generator=generator)
~~~

Use when the work is request-scoped and does not require a long-lived facade object.

### Class or facade entrypoint

Definition: A configured object that owns related operations, shared state, or resource lifecycle.

~~~python
explorer = FileExplorer(root="/workspace")
matches = explorer.search("load_settings")
~~~

Use when the object adds meaningful state or lifecycle, not merely to give one function a noun-shaped wrapper.

### Module entrypoint and main()

A module can be executed by the interpreter using python -m package.module. Keep imports side-effect free and place startup behavior in a main() function.

~~~python
def main() -> int:
    settings = load_settings()
    return run_application(settings)

if __name__ == "__main__":
    raise SystemExit(main())
~~~

### Package __main__.py

A package-level __main__.py delegates to the CLI or program entry so callers can execute python -m package_name.

~~~python
from .cli import main

raise SystemExit(main())
~~~

Keep argument parsing in the CLI layer and actual capability logic in importable functions/classes. Do not make a module import start a workflow.

### CLI entrypoint

A CLI accepts terminal arguments, validates them, invokes the application function, formats output, and returns an exit code. Use the standard library argparse or an already-installed CLI framework. Add a console-script packaging entry only when users or automation need an installed command.

### HTTP/API endpoint

An HTTP endpoint exposes a capability across a process or machine boundary. A web framework/server owns route dispatch, request parsing, authentication middleware, and response serialization.

Use when another process, service, or browser needs a network API. Avoid adding an HTTP server when a Python import or CLI is enough. Keep the route thin: validate transport input, call an application entrypoint, map the result/error to the HTTP contract. Never expose provider secrets in frontend code.

### Chat entrypoint

A chat entrypoint maps the current user turn, trusted instructions, and any permitted context into a provider/application chat operation. It may be a function or a session facade. Preserve role/provenance and separate untrusted retrieved content from trusted instructions.

### Callback entrypoint

A host calls a callback that the application supplied earlier. The contract must define the callback arguments, return/awaitable shape, error handling, and invocation timing. Use for one extension point, not as a synonym for a public API.

### Plugin entrypoint

A plugin entrypoint allows independently developed packages to advertise extensions for a host to discover, often through Python packaging entry points or a host-specific registry.

Use only when independent extension/discovery is a real product requirement. For first-party modules within one package, explicit imports are simpler. A packaging entry-point declaration does not itself implement plugin loading, isolation, version compatibility, permissions, or plugin lifecycle; the host must define those contracts.

## 12. Combining entries into a capability

A capability can be built from any of these shapes:

- One function when one operation is sufficient.
- Several related functions when explicit data flow is clearer than object state.
- One class with methods when configuration, state, or resource lifecycle belongs together.
- A combination of functions and classes when some steps are stateless and one owner holds shared state.
- A function exposed as a model-callable tool when a model must choose the operation.
- A callback registered with a host when the host owns a real lifecycle or event dispatch surface.
- A public function, class, CLI, or HTTP route depending on the caller.

Illustrative combinations:

~~~python
def index_path(path):
    ...

class FileExplorer:
    def search(self, query):
        ...

async def research(query):
    ...

class SandboxExecution:
    async def execute(self, command):
        ...
~~~

These are examples of possible forms, not a required API or class roster. The implementation decision depends on state ownership, execution semantics, security boundaries, and caller needs.

A simple construction flow may look like this:

~~~python
def run_search(query: str, *, reader: TextReader) -> SearchResponse:
    request = SearchRequest(query=query)
    source_paths = discover_paths(request.query)
    records = read_records(source_paths, reader=reader)
    matches = match_records(records, request.query)
    return SearchResponse(matches=matches)
~~~

This is still one application operation built from ordinary functions, a boundary model, and a callable dependency. It does not need a service class, agent, registry, event bus, or persistence layer unless a separate requirement justifies one.

## 13. Lessons from Claude and other SDK platforms

The following table separates product features from reusable engineering principles. Claude-specific features are references, not requirements for Breakdown.

| Concept | What Claude implements | General engineering principle | Breakdown equivalent or decision | Claude-dependent boundary |
|---|---|---|---|---|
| Tool definitions | Named tools with descriptions and JSON input schemas. | Make operations discoverable, bounded, and explicit. | A local function plus a provider-specific tool declaration when a model must select it. | Provider schema shape, selection behavior, and strict mode. |
| Tool execution | Model emits a tool request; the client/host executes client tools and returns a correlated result. | Separate request generation from side-effect ownership. | Application handler and dispatcher; validate permissions before execution. | Claude tool-use/result blocks, stop reasons, and message format. |
| Strict tool use | Schema-constrained tool inputs with strict mode on supported definitions. | Constrain machine-generated inputs before handler execution. | Provider schema feature plus application validation and authorization. | Supported JSON Schema subset and provider/model availability. |
| Tool runner | Anthropic SDK runner automates ordinary tool-use cycles. | Reuse a standard orchestration loop when it satisfies the requirement. | Prefer the selected provider SDK runner; a manual loop needs a documented gap. | Anthropic SDK API and feature limitations; it does not handle every async-tool protocol. |
| Async tools | Messages API can accept a running result and receive a later result while the model continues. | Distinguish long-running external work from a normal request/response. | Only add a durable asynchronous operation protocol when a tool can run long enough to justify it. | Provider-specific message protocol, statuses, beta/model availability. |
| Mid-conversation system messages | Messages API can append later system instructions with documented placement rules; Managed Agents has a system.message event. | Add trusted instructions at the point they become relevant without confusing them with user content. | Provider adapter only if Breakdown has a concrete instruction-update use case. | Role authority, placement, turn scope, caching, and availability differ by Claude product/model. |
| Agent Skills | Filesystem packages with metadata, instructions, references, and optional scripts loaded progressively. | Progressive disclosure avoids loading all specialist instructions/resources all the time. | Keep docs modular; use a runtime-supported loader only if one is actually present and needed. | Claude's Skill discovery, VM/filesystem, execution, and loading contract. |
| Hooks | Claude Code invokes registered handlers at host lifecycle events such as pre-tool, post-tool, failure, or permission. | Put cross-cutting behavior at a documented host lifecycle boundary. | Use direct calls/callbacks unless Breakdown runs inside a host exposing real hooks. | Event names, matchers, payloads, decisions, and hook execution belong to Claude Code. |
| Managed Agents | Anthropic-hosted agent configuration with tools, sessions, and event-driven execution. | A managed runtime can own orchestration, session execution, and hosting. | Use an existing provider runtime only if it matches product control and hosting needs; otherwise keep application logic direct. | Managed service APIs, beta contracts, supported tools/models, and deployment lifecycle. |
| Sessions and streaming | Managed Agents sessions accept events and expose event streams, including tool and status events. | Give long-running work a stable identity and explicit event lifecycle when needed. | Reuse an existing session/provider contract or a simple request function; persist only if resume/replay requires it. | Anthropic event types, event ordering, session API, and stream semantics. |
| MCP | Claude can connect to MCP servers and use their exposed tools. | Standardize independently hosted tool interoperability. | Use an MCP SDK client/server when protocol interoperability is required; otherwise use a local function or direct SDK. | Claude connector/toolset configuration and Anthropic-specific MCP availability. |

### Progressive disclosure

Progressive disclosure means loading a small discovery description first, then reading detailed instructions or resources only when a task needs them. Claude Skills implement this with metadata, a skill instruction file, and optional deeper reference files/scripts. The reusable lesson applies to documentation and context design, but a directory named skills is not a working Skill unless the consuming runtime implements discovery and loading.

### Managed runtime versus application-owned runtime

A hosted agent product may own tool dispatch, session storage, streaming, and other lifecycle machinery. This can remove infrastructure work, but it also means the provider owns part of the runtime contract. Compare deployment, control, observability, persistence, security, portability, and cost requirements before choosing it. Do not reproduce a managed runtime merely because the product demonstrates one.

## 14. Breakdown implementation examples

These examples illustrate how the construction rules relate to selected source code. They do not define required names, structure, or future architecture.

| Example | Construction lesson |
|---|---|
| agents.capabilities.summarization.SessionSummarizer | A class is justified where shared limits, a generator callable, timeout, and concurrency configuration are reused across summarization operations. Its request/result models define data boundaries. |
| system.guardrails.chat.orchestration.execute_chat_request | A public function can compose retriever resolution, provider invocation, optional guards, and tracing without making the entrypoint a state-owning service. |
| system.integration.databricks.chat_inference.ChatInferenceClient | A narrow client wrapper can own one SDK client and translate provider errors while keeping credentials in the client boundary. Prefer native SDK configuration and injection for tests. |
| agents.tools.base.Tool | A Python tool object carries a model-facing name/description/schema and an execution method. The declaration is distinct from the host runner that invokes it. |
| agents.workflow.session_runner.SessionRunner | A session runner is justified by stream consumption, event processing, tool dispatch, and session lifecycle. This is not a template for every capability. |
| system.memory.store.MemoryStore | A durable store is appropriate for revisioned records and provenance across calls. This does not imply that every feature needs memory or a database. |

Treat these as examples to inspect when relevant. A future implementation should still evaluate the task from first principles and reuse only the parts that fit.

## 15. Official references

References below are official language, platform, protocol, or project documentation. Feature availability and SDK signatures can change; verify the exact installed package version and platform before implementation. Documentation checked 2026-12-11.

### Python 3.11

| Topic | Version/scope | Reference |
|---|---|---|
| Environment mapping and getenv | Python 3.11 | https://docs.python.org/3.11/library/os.html |
| Functions and control flow | Python 3.11 | https://docs.python.org/3.11/tutorial/controlflow.html |
| Classes, methods, iterators, generators | Python 3.11 | https://docs.python.org/3.11/tutorial/classes.html |
| Dataclasses | Python 3.11 | https://docs.python.org/3.11/library/dataclasses.html |
| Typing and Protocol | Python 3.11 | https://docs.python.org/3.11/library/typing.html |
| Context managers | Python 3.11 | https://docs.python.org/3.11/library/contextlib.html |
| Coroutines, tasks, TaskGroup, gather, timeout, to_thread, cancellation | Python 3.11 | https://docs.python.org/3.11/library/asyncio-task.html |
| Async subprocesses | Python 3.11 | https://docs.python.org/3.11/library/asyncio-subprocess.html |
| Program/package entry | Python 3.11 | https://docs.python.org/3.11/library/__main__.html |
| Packaging entry points | Current packaging specification | https://packaging.python.org/en/latest/specifications/entry-points/ |

### Configuration and SDKs

| Topic | Scope | Reference |
|---|---|---|
| python-dotenv | Project README; .env loading and override behavior | https://github.com/theskumar/python-dotenv |
| OpenAI SDK setup | Official OpenAI API SDK guidance and environment configuration | https://developers.openai.com/api/docs/libraries?language=python |
| OpenAI Python SDK | Official Python client usage and configuration | https://github.com/openai/openai-python |
| Anthropic Python SDK | Official Python SDK usage and authentication | https://github.com/anthropics/anthropic-sdk-python |
| Databricks SDK authentication | Python SDK default authentication, environment variables, profiles | https://databricks-sdk-py.readthedocs.io/en/stable/authentication.html |
| Pydantic models | Pydantic 2 validation/model documentation | https://docs.pydantic.dev/latest/concepts/models/ |

### Claude platform and Claude Code

| Topic | API/product scope | Reference |
|---|---|---|
| Messages API and message roles | Claude Messages API | https://platform.claude.com/docs/en/build-with-claude/working-with-messages |
| Mid-conversation system messages and tool changes | Messages API; model/platform-scoped feature | https://platform.claude.com/docs/en/build-with-claude/mid-conversation-system-messages |
| Tool use overview and client/server execution | Claude Messages API | https://platform.claude.com/docs/en/agents-and-tools/tool-use/overview |
| Define tools and input schemas | Claude Messages API | https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools |
| Handle tool calls and results | Claude Messages API | https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls |
| Strict tool use | Claude Messages API; supported schema subset | https://platform.claude.com/docs/en/agents-and-tools/tool-use/strict-tool-use |
| Tool runner | Anthropic SDK helper | https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-runner |
| Async tools | Messages API asynchronous tool protocol | https://platform.claude.com/docs/en/agents-and-tools/tool-use/async-tools |
| Agent Skills and progressive disclosure | Claude API, Claude Code, and Managed Agents product-specific implementations | https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview |
| Skill authoring guidance | Claude Agent Skills | https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices |
| Hooks reference | Claude Code lifecycle hook system, not a generic Python hook API | https://code.claude.com/docs/en/hooks |
| Managed Agent definition | Claude Managed Agents | https://platform.claude.com/docs/en/managed-agents/agent-setup |
| Managed Agent tools | Claude Managed Agents | https://platform.claude.com/docs/en/managed-agents/tools |
| Managed Agent sessions | Claude Managed Agents | https://platform.claude.com/docs/en/managed-agents/sessions |
| Session event stream and system.message | Claude Managed Agents | https://platform.claude.com/docs/en/managed-agents/events-and-streaming |
| Remote MCP servers | Claude MCP integration | https://platform.claude.com/docs/en/agents-and-tools/remote-mcp-servers |

### Model Context Protocol

| Topic | Version/scope | Reference |
|---|---|---|
| MCP initialize/initialized lifecycle | Specification 2025-11-25 and earlier | https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle |
| MCP stateless lifecycle and version compatibility | Specification 2026-07-28 | https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning |
| MCP server tools, listing, invocation, and results | Specification 2026-07-28 | https://modelcontextprotocol.io/specification/2026-07-28/server/tools |
| Official Python SDK | MCP Python client/server implementation | https://github.com/modelcontextprotocol/python-sdk |

### Reference maintenance

Prefer stable official documentation pages over copied examples, unofficial mirrors, blog summaries, or assumptions from an older SDK version. When a feature is beta, model-scoped, platform-scoped, or version-specific, record that boundary and re-verify it when the feature is implemented. The date above records the research pass; it is not a guarantee that every API remains unchanged.
