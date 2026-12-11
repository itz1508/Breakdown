"""Agent module — mirror of cell 5 of the notebook
/Users/mistraldaddy03@outlook.com/MLflow Tracing Demo App, including the
post-eval gap fixes (meta-version 1.2): P1 early abstention when retrieval
is empty, P2 retriever scores keywords in both the question and the doc text;
plus instrumentation (plan task 4): explicit TOOL/decision span and an
exception path (simulate_failure + try/except around the model call).
Ambient workspace auth only; no credentials stored.
"""
import os
import mlflow
from databricks.sdk import WorkspaceClient
from mlflow.entities import SpanType
from openai import OpenAI

EXPERIMENT_ID = "3045828936171540"
MODEL_ENDPOINT = "databricks-meta-llama-3-3-70b-instruct"

# --- MLflow tracing configuration (no credentials stored anywhere) ---
# "databricks" tracking URI uses ambient workspace auth on Databricks compute.
mlflow.set_tracking_uri("databricks")
# SQL warehouse used to write Unity Catalog trace tables.
os.environ["MLFLOW_TRACING_SQL_WAREHOUSE_ID"] = "a797d871c56e2c4a"
# Reuse the EXISTING experiment by ID: its Unity Catalog trace location
# (workspace.default.3045828936171540) is preserved. Do NOT create a new experiment.
mlflow.set_experiment(experiment_id=EXPERIMENT_ID)

# Framework autolog for the LLM calls; must be enabled BEFORE the OpenAI client is used.
mlflow.openai.autolog()

# Client credentials are resolved at runtime from ambient workspace auth.
# Do NOT print, log, or persist the token anywhere.
_w = WorkspaceClient()
# Under ambient workspace auth, config.token is not populated; resolve the bearer
# credential from the authenticated headers instead (held only in memory).
_auth_headers = _w.config.authenticate()
_api_key = _auth_headers.get("Authorization", "").removeprefix("Bearer ")
_client = OpenAI(base_url=f"{_w.config.host}/serving-endpoints", api_key=_api_key)

# Tiny in-memory knowledge base standing in for a document store.
_KB = [
    {"id": "d1", "text": "Enable MLflow tracing in Python with framework autolog such as mlflow.openai.autolog(), called before constructing the framework client."},
    {"id": "d2", "text": "Use the @mlflow.trace decorator to create custom spans for application-specific operations like orchestration (SpanType.CHAIN), retrieval (SpanType.RETRIEVER), and tools (SpanType.TOOL)."},
    {"id": "d3", "text": "On Databricks, traces can be stored in Unity Catalog Delta tables by binding the experiment to a UC trace location and setting MLFLOW_TRACING_SQL_WAREHOUSE_ID to a SQL warehouse."},
    {"id": "d4", "text": "For conversational agents, set mlflow.trace.user and mlflow.trace.session metadata on the trace so multi-turn sessions can be grouped and evaluated."},
    {"id": "d5", "text": "Verify tracing by flushing async logging with mlflow.flush_trace_async_logging() and fetching the trace with mlflow.get_trace()."},
]

@mlflow.trace(span_type=SpanType.RETRIEVER)
def retrieve_docs(question: str, top_k: int = 2) -> list:
    """Keyword search over the in-memory knowledge base (retriever span)."""
    q = question.lower()
    # Score each doc by keywords present in BOTH the question and the doc text
    # (fix: previously the score depended only on the question, so any keyword
    # match tied all docs and top_k always returned d1, d2).
    scored = [(sum(1 for w in ["trace", "span", "autolog", "unity", "catalog",
                               "session", "warehouse", "databricks", "mlflow",
                               "openai", "verify", "flush"]
                   if w in q and w in d["text"].lower()), d) for d in _KB]
    hits = sorted(scored, key=lambda x: -x[0])[:top_k]
    # Return MLflow-standard chunk dicts: built-in retrieval judges (e.g.
    # RetrievalGroundedness) extract context only from retriever spans whose
    # outputs are chunks with a "page_content" key (plus optional
    # "metadata"."doc_uri"). Returning {"id","text"} dicts made every judge
    # see an empty context. (Synced with notebook cell 5.)
    return [
        {"page_content": d["text"], "metadata": {"doc_uri": f"kb://{d['id']}"}}
        for score, d in hits if score > 0
    ]

@mlflow.trace(span_type=SpanType.TOOL)
def route_query(question: str, docs: list) -> str:
    """Intermediate decision tool span: ABSTAIN on empty retrieval, else answer from context."""
    return "ABSTAIN" if not docs else "ANSWER_FROM_CONTEXT"

@mlflow.trace(span_type=SpanType.CHAIN)
def answer(question: str, user_id: str = "demo-user", session_id: str = "demo-session-001",
           simulate_failure: bool = False) -> str:
    """Root application span: retrieve context, then call the LLM."""
    mlflow.update_current_trace(metadata={
        "mlflow.trace.user": user_id,
        "mlflow.trace.session": session_id,
    })
    docs = retrieve_docs(question)
    decision = route_query(question, docs)  # explicit TOOL/decision span
    if not docs:
        # Off-KB guard: abstain rather than answer from world knowledge
        # (fix: previously the LLM was still called with empty context, which
        # produced fabricated answers with bogus [0] citations).
        return "I don't have information about that in my knowledge base."
    if simulate_failure:
        # Exception-path demonstration: raising inside the traced CHAIN records
        # the error on the span (visible in trace events/status).
        raise RuntimeError("Simulated model-call failure (exception-path tracing)")
    context = "\n".join(f"[{i}] {d['page_content']}" for i, d in enumerate(docs))
    try:
        response = _client.chat.completions.create(
            model=MODEL_ENDPOINT,
            messages=[
                {"role": "system", "content": "Answer the question using only the provided context. Cite sources as [0], [1], ..."},
                {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"},
            ],
            max_tokens=200,
        )
    except Exception as e:
        # Real model-call failures: annotate the trace, then propagate
        # (autolog also records the exception on the CHAT_MODEL span).
        mlflow.update_current_trace(metadata={"error.type": type(e).__name__})
        raise
    return response.choices[0].message.content

if __name__ == "__main__":
    print("Sample GenAI app ready: retrieve_docs + answer, LLM =", MODEL_ENDPOINT)
