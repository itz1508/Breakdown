# Observability Runtime Reference

Compact reference for Breakdown's traced chat runtime and its ownership split.

## Canonical Structure

```text
observability/
├── tracing_config.py
├── tracing_runtime.py
├── rag_tracing_workflow.py
├── live_trace_verification.py
└── guard_integrations/
    └── active_trace_observer.py
```

## Ownership Split

| Area | Owns | Does Not Own |
|------|------|--------------|
| `system.guardrails.chat` | application-facing orchestration, retrieve-once flow, guard result normalization | MLflow configuration, separate trace management, provider credentials |
| `system.guardrails.chat.core` | synchronous stdlib-only guard contracts and checks | provider calls, MLflow imports, runtime tracing |
| `observability.tracing_config` | MLflow settings resolution and autolog activation | retrieval, guard policy, provider prompting |
| `observability.tracing_runtime` | active/root span reuse and trace lifecycle | guard checks, provider execution decisions |
| `observability.guard_integrations.active_trace_observer` | guard TOOL spans and parent guard summary attributes | opening a second root trace |
| `system.integration.databricks.chat_inference` | provider client execution | guard logic, MLflow tracing ownership |

## Endorsed Runtime Paths

| Use Case | API | Notes |
|----------|-----|-------|
| Plain application chat | `execute_chat_request(...)` | canonical entrypoint with guards off |
| Guarded application chat | `execute_chat_request(...)` + `GuardConfig` | canonical guarded path |
| Guarded traced chat | `execute_chat_request(...)` + `TracingConfig` | canonical production traced path |
| Guard core composition | `guarded_answer(...)` | low-level synchronous middleware contract |
| Live trace verification | `verify_live_trace()` | explicit real-provider verification helper |
| Traced demo-style RAG workflow | `RagTracingWorkflow` | compact traced retrieval + LLM workflow |

## Trace Shapes

- **Plain traced execution**
  - one application root span from `tracing_runtime`
  - provider/autologged model span beneath that root
- **Guarded traced execution**
  - one application root span from `tracing_runtime`
  - guard TOOL spans from `ActiveTraceMlflowGuardObserver`
  - provider spans beneath the same root
- **Legacy compatibility mode**
  - `system.guardrails.chat.integrations.mlflow.MlflowGuardObserver`
  - separate-root trace behavior only
  - legacy compatibility observer, not the endorsed production path

## Decision Guide

- Use `execute_chat_request(...)` for all application-facing chat execution.
- Use `TracingConfig` when the application wants MLflow tracing on that request.
- Use `guarded_answer(...)` only when composing directly against the guard middleware contract.
- Use `verify_live_trace()` only when explicitly validating that traces persist remotely.
- Use `RagTracingWorkflow` for the compact traced RAG demo/reference workflow.

## Invariants

- Retrieval resolves exactly once per request.
- The same immutable document tuple flows through guards, provider calls, and retry.
- Guard observers receive sanitized metadata only.
- Production traced guarded execution must not open a second root trace.
- The legacy compatibility observer remains available only when a separate per-request trace is explicitly desired.
