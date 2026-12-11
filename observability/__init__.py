"""Observability package - MLflow tracing configuration and adapters."""

__all__ = [
    "ActiveTraceMlflowGuardObserver",
    "MLflowTraceRuntime",
    "RagTracingWorkflow",
    "RagTracingWorkflowSettings",
    "mlflow_trace_scope",
    "verify_live_trace",
]


def __getattr__(name: str):
    if name == "ActiveTraceMlflowGuardObserver":
        from .guard_integrations import ActiveTraceMlflowGuardObserver

        return ActiveTraceMlflowGuardObserver
    if name in {"RagTracingWorkflow", "RagTracingWorkflowSettings"}:
        from .rag_tracing_workflow import (
            RagTracingWorkflow,
            RagTracingWorkflowSettings,
        )

        exports = {
            "RagTracingWorkflow": RagTracingWorkflow,
            "RagTracingWorkflowSettings": RagTracingWorkflowSettings,
        }
        return exports[name]
    if name in {"MLflowTraceRuntime", "mlflow_trace_scope"}:
        from .tracing_runtime import MLflowTraceRuntime, mlflow_trace_scope

        exports = {
            "MLflowTraceRuntime": MLflowTraceRuntime,
            "mlflow_trace_scope": mlflow_trace_scope,
        }
        return exports[name]
    if name == "verify_live_trace":
        from .live_trace_verification import verify_live_trace

        return verify_live_trace
    raise AttributeError(name)
