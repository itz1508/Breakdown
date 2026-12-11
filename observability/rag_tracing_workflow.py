"""MLflow-traced retrieval-augmented chat workflow backed by a serving endpoint.

Adapted from the MLflow Tracing Demo App notebook. The in-memory knowledge base
and keyword scorer are intentionally minimal; replace ``DEFAULT_KB`` and
``retrieve_docs`` for a real document store.

Credentials are resolved at runtime via ``WorkspaceClient`` ambient auth and
held only in memory - they are never logged, printed, or persisted.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RagTracingWorkflowSettings:
    host: str
    model_endpoint: str
    sql_warehouse_id: str
    experiment_id: str


DEFAULT_KB: list[dict[str, str]] = [
    {
        "id": "d1",
        "text": (
            "Enable MLflow tracing in Python with framework autolog such as "
            "mlflow.openai.autolog(), called before constructing the framework client."
        ),
    },
    {
        "id": "d2",
        "text": (
            "Use the @mlflow.trace decorator to create custom spans for "
            "application-specific operations like orchestration (SpanType.CHAIN), "
            "retrieval (SpanType.RETRIEVER), and tools (SpanType.TOOL)."
        ),
    },
    {
        "id": "d3",
        "text": (
            "On Databricks, traces can be stored in Unity Catalog Delta tables by "
            "binding the experiment to a UC trace location and setting "
            "MLFLOW_TRACING_SQL_WAREHOUSE_ID to a SQL warehouse."
        ),
    },
    {
        "id": "d4",
        "text": (
            "For conversational agents, set mlflow.trace.user and "
            "mlflow.trace.session metadata on the trace so multi-turn sessions "
            "can be grouped and evaluated."
        ),
    },
    {
        "id": "d5",
        "text": (
            "Verify tracing by flushing async logging with "
            "mlflow.flush_trace_async_logging() and fetching the trace with "
            "mlflow.get_trace()."
        ),
    },
]

_SCORE_WORDS = frozenset(
    [
        "trace",
        "span",
        "autolog",
        "unity",
        "catalog",
        "session",
        "warehouse",
        "databricks",
        "mlflow",
        "openai",
        "verify",
        "flush",
    ]
)


class RagTracingWorkflow:
    """Traced retrieval-augmented workflow backed by a Databricks serving endpoint.

    Instantiate once per process; ``answer()`` is the public entry point.
    """

    def __init__(
        self,
        settings: RagTracingWorkflowSettings,
        *,
        kb: list[dict[str, str]] | None = None,
        openai_client: Any = None,
    ) -> None:
        import os

        self.settings = settings
        self._kb: list[dict[str, str]] = kb if kb is not None else DEFAULT_KB

        if openai_client is not None:
            self._client = openai_client
        else:
            from databricks.sdk import WorkspaceClient
            from openai import OpenAI

            workspace_client = WorkspaceClient()
            auth_headers = workspace_client.config.authenticate()
            api_key = auth_headers.get("Authorization", "").removeprefix("Bearer ")
            self._client = OpenAI(
                base_url=f"{settings.host}/serving-endpoints",
                api_key=api_key,
            )

        os.environ.setdefault("MLFLOW_TRACING_SQL_WAREHOUSE_ID", settings.sql_warehouse_id)

    def retrieve_docs(self, question: str, top_k: int = 2) -> list[dict[str, str]]:
        """Keyword search over the in-memory KB (RETRIEVER span)."""
        import mlflow
        from mlflow.entities import SpanType

        traced = mlflow.trace(self._retrieve_docs, span_type=SpanType.RETRIEVER)
        return traced(question, top_k)

    def _retrieve_docs(self, question: str, top_k: int) -> list[dict[str, str]]:
        question_lower = question.lower()
        scored = [
            (sum(1 for word in _SCORE_WORDS if word in question_lower), doc)
            for doc in self._kb
        ]
        hits = sorted(scored, key=lambda item: -item[0])[:top_k]
        return [doc for score, doc in hits if score > 0]

    def answer(
        self,
        question: str,
        *,
        user_id: str = "demo-user",
        session_id: str = "demo-session-001",
    ) -> str:
        """Root application span (CHAIN): retrieve context, then call the LLM."""
        import mlflow
        from mlflow.entities import SpanType

        traced = mlflow.trace(self._answer, span_type=SpanType.CHAIN)
        return traced(question, user_id=user_id, session_id=session_id)

    def _answer(
        self,
        question: str,
        *,
        user_id: str,
        session_id: str,
    ) -> str:
        import mlflow

        mlflow.update_current_trace(
            metadata={
                "mlflow.trace.user": user_id,
                "mlflow.trace.session": session_id,
            }
        )
        docs = self.retrieve_docs(question)
        context = "\n".join(f"[{i}] {doc['text']}" for i, doc in enumerate(docs))
        response = self._client.chat.completions.create(
            model=self.settings.model_endpoint,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Answer the question using only the provided context. "
                        "Cite sources as [0], [1], ..."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Context:\n{context}\n\nQuestion: {question}",
                },
            ],
            max_tokens=200,
        )
        return response.choices[0].message.content

