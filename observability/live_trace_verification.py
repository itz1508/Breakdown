"""Run one live traced request and verify the trace persisted remotely."""

from __future__ import annotations

import os


def verify_live_trace(message: str = "Hello!") -> dict[str, object]:
    """Run one real traced workflow request only when explicitly invoked."""
    if not os.environ.get("DATABRICKS_TOKEN"):
        raise RuntimeError("DATABRICKS_TOKEN is required for remote MLflow execution")

    import mlflow

    from observability.rag_tracing_workflow import RagTracingWorkflow, RagTracingWorkflowSettings
    from observability.tracing_config import configure_mlflow

    mlflow_settings = configure_mlflow()
    workflow_settings = RagTracingWorkflowSettings(
        host=mlflow_settings.host,
        model_endpoint=os.environ.get(
            "MLFLOW_MODEL_ENDPOINT", "databricks-meta-llama-3-3-70b-instruct"
        ),
        sql_warehouse_id=os.environ.get("MLFLOW_TRACING_SQL_WAREHOUSE_ID", ""),
        experiment_id=mlflow_settings.experiment_id,
    )
    workflow = RagTracingWorkflow(workflow_settings)
    answer = workflow.answer(message)

    result: dict[str, object] = {"answer": answer}
    trace_id = mlflow.get_last_active_trace_id()
    result["trace_id"] = trace_id
    result["trace_persisted"] = False
    if trace_id:
        mlflow.flush_trace_async_logging()
        trace = mlflow.get_trace(trace_id)
        result["trace_persisted"] = trace is not None
    return result
