# chat-ai-guard

**v0.2.0 — contract-first, decoupled, payload-safe guard middleware** for chat AI with a retrieve-then-answer shape. It sits between retrieval, model execution, and response delivery, enforcing inline the same rules the demo project's offline evaluation scorers check after the fact — now with explicit contracts, exactly-once retrieval, preserved attempt history, and an MLflow integration that is optional AND leak-free.

## Architecture

```
Application Request
       |
       v
   guarded_answer(question, retriever, executor, config, observer)
       |
   Validation (policy, config texts, retrieval contract)
       |
   Retriever(question) -> tuple[RetrievedDocument, ...]     (called EXACTLY ONCE)
       |
   Pre-Model Guard Middleware (empty-retrieval block)
       |
       +---- BLOCK ----> Abstention Response (no model call, no cost)
       |
   Executor(question, documents) -> str
       |
   Post-Model Guard Middleware (G1-G4)
       |
       +---- TRIP ----> Apply Guard Policy (fail_safe / pass_through_flagged / retry_once)
       |
   GuardedAnswer (attempts, checks, action taken, tripped guards)
```

## Design contracts (v0.2)

| Name | Contract |
| --- | --- |
| `RetrievedDocument` | frozen dataclass: `content: str`, `doc_id: str` |
| `Retriever` | `Callable[[str], Sequence[RetrievedDocument]]` — return a tuple/list of `RetrievedDocument`; anything else raises `RetrievalContractError` |
| `Executor` | `Callable[[str, Sequence[RetrievedDocument]], str]` — receives the question and the EXACT validated documents |
| `GuardConfig` | frozen: `policy`, `citation_start_index=0`, `require_full_citation=False`, `lenient_prose_brackets=False`, `abstention_text`, `safe_fallback_text`, `refusal_markers` |
| `GuardedAnswer` | `question, text, passed, blocked_pre_model, attempts, action_taken` + `.tripped_guards`, `.summary()`; `attempts` is an immutable `tuple[AttemptRecord, ...]` |
| `GuardCheck` / `AttemptRecord` | per-attempt evidence: guard name, passed, reason, attempt number; outcomes `pass / trip / error / blocked`. Both frozen; `AttemptRecord.checks` is coerced to a tuple at construction — completed history is an immutable audit record |

The middleware owns retrieval. The **executor** (not the middleware) builds the model prompt and executes the model — closing the retrieval-duplication defect of v0.1 (retrieval ran twice per attempt, three times on retry).

## Guards

All guards are deterministic (regex/logic only): milliseconds, zero extra model calls. Logic is lifted from the demo project's proven code-based scorers (`run_evaluation.py` M2/M4).

| Guard | Check | Notes |
| --- | --- | --- |
| Pre-model block | Empty retrieval → abstain; executor never called | `blocked_pre_model` |
| G1 `citation_validity` | Every citation token is a well-formed in-range index `[start..start+n)` | malformed `[x]` / `[ ]` / `[3.2]` TRIP (v0.1 was blind to them); see "Supported citation syntax" |
| G2 `citation_completeness` | Every retrieved doc cited | **relaxed by default**; strict full-citation via `require_full_citation=True` (opt-in, restores v0.1 behavior) |
| G3 `fabrication_block` | Direct-call defense-in-depth; unreachable via `guarded_answer` | documented, not a pipeline stop |
| G4 `refusal_language` | Middleware refusal texts carry a refusal marker | guards ONLY the middleware's own texts — see "G4 execution points (scope)" |

Citations are **zero-based by default** (matching the demo app); `citation_start_index=1` configures one-based systems.

> G1 checks **index consistency** (answers cite documents that were actually retrieved), not factual grounding. Groundedness stays in offline evaluation.

### Supported citation syntax

A citation is a **standalone bracketed token whose content is digits only**: `[0]`, `[1]`, `[12]` (offset by `citation_start_index`). The scanner is shared by G1 and G2, so both apply exactly these rules:

* **Excluded — never counted, never trip:** anything inside fenced code blocks (` ```…``` `) or inline code (backticks); Markdown link labels `[text](url)` — including numeric labels like `[1](http://…)`; and index/subscript positions (`arr[0]`, `m[1][2]`), i.e. a `[` directly attached to a word character or another `]`.
* **Malformed — trips G1 (fail closed):** every other bracketed token: `[x]`, `[ ]`, `[]`, `[3.2]`. A non-digit bracket cannot be validated, so it fails closed. To write non-citation bracketed prose, wrap it in backticks.
* **Out of range — trips G1:** a digits-only token outside `[start, start+n)`.

**Strict vs lenient prose brackets** (`GuardConfig.lenient_prose_brackets`, default `False`): a non-digit bracketed token is *ambiguous* — it may be ordinary prose (`[API]`, `[key]`, `[placeholder]`, `[Note 1]`) or a typo'd citation (`[x]` meant as `[0]`); syntax alone cannot tell them apart. The default is **strict**: every non-digit bracketed token trips G1 — fail closed, so typo'd citations are caught, at the cost of tripping on harmless prose (backticks exempt it). With `lenient_prose_brackets=True`, non-digit bracketed tokens are treated as **prose** — never counted as a citation, never trip — trading typo'd-citation detection for prose-label tolerance. Digit tokens are range-checked in **both** modes (lenient does not disable G1 range checking; out-of-range indexes still trip), and G2 uses the same scanner unchanged.

### G4 execution points (scope)

G1–G3 are the **post-model** checks, run against every model attempt's response. G4 (`refusal_language`) runs **only on the middleware's own emitted texts**, at exactly two points: (1) config-time validation of `abstention_text`/`safe_fallback_text` — a "refusal" text without a refusal marker is rejected before retrieval; and (2) the abstention check recorded on the `blocked_pre_model` path. G4 is **NOT applied to model-generated responses** — detecting a refusal phrased by the model is heuristic at best, and that is deliberately not implemented.

## Policies and failure semantics

| Situation | `fail_safe` (default) | `pass_through_flagged` | `retry_once` |
| --- | --- | --- | --- |
| Guard passes | `pass_through` | `pass_through` | `pass_through` |
| Empty retrieval | `blocked_pre_model` (abstention, no model call) | same | same |
| Post-model trip | `fail_safe_substitution` | `pass_through_flagged` (original kept) | executor re-runs on the SAME documents → `retry_once_recovered` or `retry_once_failed_safe` |
| Guard raises an exception | counted as a TRIP (`guard_error: <ExceptionClass>` reason — class name only — fail closed) | flagged | not retried (only clean trips retry) |
| Retriever raises | raw exception propagates — before any attempt/span exists, so no `on_error` fires | same | same |
| Executor raises | `GuardExecutionError` carrying the FULL attempt history (`.attempts`; an `error` attempt record is appended first); original exception chained as `__cause__`; never retried | same | same |
| Malformed retrieval | `RetrievalContractError` (subclass of `ValueError`) | same | same |

Retry semantics: `MAX_ATTEMPTS = 2`; the retry re-executes the executor with the **same frozen documents tuple** (no re-retrieval); ALL attempt records are preserved (v0.1 discarded attempt 1's verdicts); retry applies only to post-model trips — never to exceptions (a broken executor or retriever fails fast). Config is validated **before** retrieval: unknown policies and refusal-marker-less `abstention_text`/`safe_fallback_text` raise `ValueError` without touching the retriever.

Any exception raised after a request starts (executor failure at either attempt, or a re-raise out of `apply_guard_policy`) triggers the observer's `on_error(question_ref, error_code)` **exactly once**, then propagates. `error_code` and `GuardExecutionError`'s message carry the attempt number and exception **class name only** — never exception text; the original message survives solely on the Python chain (`__cause__`).

## Usage

```python
import sys
sys.path.insert(0, "/Workspace/Users/<your-user>/chat-ai-guard/src")
import chat_ai_guard as gm

# your system (or the demo adapter, below)
docs = (gm.RetrievedDocument(content="Enable tracing with mlflow.openai.autolog().",
                              doc_id="kb://d1"),)
retriever = lambda q: docs                    # () -> abstention, model never called
executor = lambda q, d: my_model(q, d)        # build YOUR prompt, call YOUR model

result = gm.guarded_answer("How do I enable MLflow tracing in Python?", retriever, executor)
print(result.text)            # the answer (or the safe fallback)
print(result.passed)          # all guards green and no substitution?
print(result.action_taken)    # pass_through / blocked_pre_model / fail_safe_substitution / retry_once_* / pass_through_flagged
print(result.tripped_guards)   # which guards tripped, in order
print(result.attempts)        # FULL attempt history with per-check evidence
```

### Demo app adapter

```python
import sys
sys.path.insert(0, "/Workspace/Users/<your-user>/chat-ai-guard/src")   # the package only
from chat_ai_guard.adapters import demo

app = demo.load_demo_app("/Workspace/Users/<your-user>/mlflow-tracing-demo-dist/project")
                                     # or set CHAT_AI_GUARD_DEMO_PROJECT_DIR
retriever = demo.make_demo_retriever(app)   # app.retrieve_docs -> RetrievedDocument
executor = demo.make_demo_executor(app)    # mirrors app.answer's model call
result = gm.guarded_answer(question, retriever, executor)
```

The adapter is the ONLY place that imports the demo app; the core has zero app knowledge (v0.1 hard-imported it with demo defaults like `user_id="demo-user"`). `load_demo_app` loads `app.py` with importlib under a module name unique to its directory (realpath-keyed cache): **multiple demo directories load independently in one process**, `sys.path` is never mutated, and a directory without `app.py` raises a clear `ValueError`.

## Observability (optional, payload-safe)

Pass any `GuardObserver` to `guarded_answer(..., observer=...)` to receive `on_request / on_block / on_attempt / on_checks / on_error / on_action`. Observers are **non-authoritative**: a raising observer never changes a guard decision. Requests are referenced by an **opaque random request id** (`new_request_id()`, 16 hex chars from a CSPRNG — unlike a digest it carries no information about the question), never logged raw; every hook receives only guard names, decisions, counts, attempt numbers, and exception **class names** — never payloads or exception messages. `on_error(question_ref, error_code)` fires exactly once on any exception path after a request starts (executor failures included; retriever failures happen before any observer state exists, so they do not trigger it), and implementations must be idempotent.

`MlflowGuardObserver` (in `chat_ai_guard.integrations.mlflow`, extra: `pip install 'chat-ai-guard[mlflow]'` or use DBR's bundled mlflow) emits a CHAIN trace `guarded_answer` plus TOOL spans for BLOCK and each post-model attempt — recording **only** guard names, pass/fail decisions, and counts. It is built on the explicit **`MlflowClient` tracing API** (`start_trace` / `start_span` with explicit parent ids / `end_trace`) with per-request state keyed by the request id: no shared mutable span state and no ambient context variables — a SINGLE observer instance safely serves concurrent threads, and interleaved requests never cross wires. Every opened trace is closed exactly once: `on_action` on success, `on_error` on any exception path (both idempotent). Raw questions, responses, and documents are NEVER written to spans (v0.1's `@mlflow.trace` captured full payloads). The core imports NO mlflow: with mlflow absent, `import chat_ai_guard` still works and traces simply aren't created. Validated against a real local `file://` tracking store in `tests/tracing/test_mlflow_store.py` (trace creation, CHAIN→TOOL parent-child wiring, sanitized payloads, cleanup; ambient tracking URI restored). Note: file-store trace export is buffered — read traces back with `search_traces(..., flush=True)`.

## Dependency boundary

* Core (contracts, guards, middleware, policies): **stdlib only**, mlflow-free, verified by an import-blocking subprocess test.
* `adapters.demo`: needs `openai` (the demo app's import) — imported only when YOU import the adapter.
* `integrations.mlflow`: optional extra (`[project.optional-dependencies] mlflow`).
* Wheel: `pip wheel --no-deps` builds a zero-dependency wheel; clean-install test runs the package with mlflow blocked.

## Package layout

```
chat-ai-guard/
├── pyproject.toml            # v0.2.0; runtime deps = [] (stdlib only), mlflow as optional extra
├── README.md
├── src/chat_ai_guard/
│   ├── __init__.py           # public API (core only — NO adapters, NO mlflow)
│   ├── core/                 # contracts, guards, results, errors (stdlib-only, MLflow-free)
│   ├── middleware/           # guarded_answer pipeline + observer protocol
│   ├── policies/             # engine: fail_safe / pass_through_flagged / retry_once
│   ├── adapters/             # demo adapter (the ONLY app-aware code)
│   └── integrations/mlflow/  # OPTIONAL MlflowGuardObserver (payload-sanitized spans)
└── tests/
    ├── unit/                 # 39 cases: contracts, guards, public surface, retry, failure history, citations (strict+lenient), demo adapter, history immutability, no-mlflow
    ├── integration/          # 6 cases: real demo app + adapter, stubbed client, zero traces
    ├── tracing/              # 8 cases: fake-client lifecycle/concurrency + REAL local MLflow store
    └── package/              # 1 case: wheel build + clean install, mlflow blocked
```

## Tests

```python
import sys, subprocess
BASE = "/Workspace/Users/<your-user>/chat-ai-guard"
for suite in ("unit/test_guards.py", "unit/test_citations.py",
              "unit/test_failure_history.py", "unit/test_demo_adapter.py",
              "unit/test_history_immutability.py",
              "tracing/test_observer.py", "tracing/test_mlflow_store.py",
              "package/test_wheel.py"):
    subprocess.run([sys.executable, f"{BASE}/tests/{suite}"])  # check exit codes
sys.path.insert(0, f"{BASE}/tests/integration")
import test_wiring; test_wiring.main()          # 6/6 (needs openai; runs IN-PROCESS)
```

**Verified (2026-12-08, this workspace):** unit 39/39 PASS (guards 19 incl. public-surface check, citations 9 incl. lenient mode, failure history 3, demo adapter 4, history immutability 4), tracing 8/8 PASS (6 fake-client lifecycle/concurrency cases + 2 against a REAL local MLflow file store), integration 6/6 PASS, package 1/1 PASS (wheel built, clean-installed, run with mlflow blocked) — **54/54 total**. G1's citation contract is covered exhaustively in `test_citations.py`, and executor/retriever exception paths in `test_failure_history.py` (subsumed duplicates were removed from `test_guards.py` in the overlap cleanup). Zero LLM calls (client stubbed), zero traces created (`mlflow.trace` stubbed before the demo app import), trace invariant 74 → 74 on `workspace.default.3045828936171540_otel_spans`. The integration suite runs the real `retrieve_docs` routing/scoring and the adapter's real prompt construction from the demo app; integration runs in-process (notebook auth) because the demo app constructs a `WorkspaceClient()` at import.

## Migration 0.1 → 0.2

| v0.1 | v0.2 |
| --- | --- |
| `guarded_answer(question, retrieve_fn=..., agent_fn=..., policy=...)` | `guarded_answer(question, retriever, executor, config=GuardConfig(...), observer=None)` |
| retrieval duplicated (pipeline + app.answer both retrieved) | retrieval exactly once; executor receives validated documents |
| MLflow mandatory via eager import chain | MLflow optional; core is mlflow-free |
| `verdicts` (flat, final attempt only) | `attempts` (full per-attempt history) — retry no longer erases attempt 1 |
| G2 always strict | relaxed default; strict via `require_full_citation=True` |
| G1 ignored malformed tokens `[x]` | malformed and out-of-range both trip (strict default; `lenient_prose_brackets=True` opt-in treats prose labels as prose) |
| mutable attempt evidence (tamperable lists) | immutable tuple audit history (`GuardedAnswer.attempts`, `GuardExecutionError.attempts`, `AttemptRecord.checks`) |
| demo app hard-imported in public API | `adapters.demo`, explicit path configuration |
| spans captured raw payloads | sanitized: guard names, decisions, counts only |

## Notes and limits

* G1 is index-consistency, not factual grounding; LLM-judge checks (groundedness, expectation compliance) stay in the **offline** evaluation loop.
* G4 runs only on the middleware's own refusal texts (config-time validation + the blocked path) — it is not applied to model-generated responses.
* Privacy model: observers get opaque random request ids and exception class names only; raw exception messages survive only on the Python chain (`GuardExecutionError.__cause__`).
* v0.1 file recoverability: the two v0.1 files deleted during the v0.2 restructure (`core/verdicts.py`, the original `middleware/pipeline.py`) were deleted with move-to-trash, but the workspace Trash is **not reachable programmatically** (404 or empty on every API, filesystem, and object-id probe; no byte-exact copy survives in any readable artifact). Recovery relies on the workspace **UI Trash** (right-click → Restore; trashed objects are permanently deleted after 30 days). If you restore them from the UI, archive copies under `chat-ai-guard/archive/v0.1/` to drop the 30-day window dependency.
* `MlflowGuardObserver` was validated against mlflow 3.12's client tracing API on a local `file://` tracking store; other backend versions may need re-validation, and buffered export means trace reads should use `search_traces(..., flush=True)`.
* v0.2 is synchronous-only (no async executors).
* The pre-model guard makes "LLM never runs on empty retrieval" an architectural guarantee, not a prompt convention.
