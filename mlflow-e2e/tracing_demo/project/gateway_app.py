"""Gateway-path variant (plan task 5, C3-corrected) of the demo RAG call path.

The model call goes through Unity Gateway (system.ai.gpt-oss-120b via the
/ai-gateway/mlflow/v1 OpenAI-compatible route) with mlflow.openai.autolog()
and a W3C traceparent header derived from the ACTIVE MLflow trace context
(trace id from mlflow.tracing.fluent.get_active_trace_id(), span id from
get_current_active_span()). The header therefore carries the real
application trace/span IDs — no fabricated values. When no trace is active,
the header is omitted rather than invented.

Identifier hygiene (per the corrected architecture): the MLflow trace_id,
the gateway request_id, and the gateway invocation_id are kept DISTINCT.
Sending a genuine traceparent does NOT by itself establish gateway-side
span linkage — until the per-workspace trace-linking Beta is enabled, the
gateway does not emit linked spans from this header, and cross-system
correlation remains requester + time window only. End-to-end span linkage
is NOT claimed.
See telemetry-decisions.md §2.

Parameterization: EXPERIMENT_ID, GATEWAY_MODEL, and BASE_ROUTE are
importable module constants; gateway_answer() accepts question, max_tokens,
and extra headers overrides. Ambient workspace auth only.
"""
import os

import mlflow
from databricks.sdk import WorkspaceClient
from mlflow.entities import SpanType
from mlflow.tracing.fluent import get_active_trace_id, get_current_active_span
from openai import OpenAI

EXPERIMENT_ID = "3045828936171540"   # same UC trace location as the demo app
GATEWAY_MODEL = "system.ai.gpt-oss-120b"
BASE_ROUTE = "/ai-gateway/mlflow/v1"  # OpenAI-compatible Unity Gateway route

# --- MLflow tracing configuration (identical pattern to app.py) ---
mlflow.set_tracking_uri("databricks")
os.environ["MLFLOW_TRACING_SQL_WAREHOUSE_ID"] = "a797d871c56e2c4a"
# Reuse the EXISTING experiment: traces land in the same UC trace tables.
mlflow.set_experiment(experiment_id=EXPERIMENT_ID)
mlflow.openai.autolog()

# Ambient workspace auth; the token is held only in memory.
_w = WorkspaceClient()
_auth_headers = _w.config.authenticate()
_api_key = _auth_headers.get("Authorization", "").removeprefix("Bearer ")
_client = OpenAI(base_url=f"{_w.config.host}{BASE_ROUTE}", api_key=_api_key)


def _traceparent():
    """W3C trace-context header derived from the ACTIVE MLflow trace.

    Format: 00-<32-hex trace id>-<16-hex span id>-01. The trace id is the
    raw hex segment of the active trace URI; the span id is that of the
    current active (Live)Span — both verified W3C-compatible in mlflow
    3.12.0 (see the UC otel_spans table's trace_id/span_id formats).

    Returns None when no trace is active: the header is then OMITTED rather
    than fabricated with random IDs (C3 correction — the previous version
    generated a random traceparent not derived from any real trace).
    """
    try:
        span = get_current_active_span()
        trace_uri = get_active_trace_id()
    except Exception:
        return None  # no active trace context — omit the header
    if not span or not trace_uri:
        return None
    trace_hex = trace_uri.rsplit("/", 1)[-1]
    if len(trace_hex) != 32:
        return None  # unexpected format — omit rather than guess
    return f"00-{trace_hex}-{span.span_id}-01"


@mlflow.trace(span_type=SpanType.CHAIN)
def gateway_answer(question: str, max_tokens: int = 500, extra_headers: dict = None) -> str:
    """Traced gateway call. Sends a traceparent header derived from the ACTIVE
    MLflow trace/span context (omitted when no trace is active); the MLflow
    trace_id, gateway request_id, and invocation_id remain distinct identifiers.

    max_tokens defaults to 500: gpt-oss-120b is a reasoning model whose
    reasoning phase consumes the token budget before visible content.
    """
    headers = {}
    tp = _traceparent()
    if tp:
        headers["traceparent"] = tp
    if extra_headers:
        headers.update(extra_headers)
    response = _client.chat.completions.create(
        model=GATEWAY_MODEL,
        messages=[
            {"role": "system", "content": "You are a concise technical assistant."},
            {"role": "user", "content": question},
        ],
        max_tokens=max_tokens,
        extra_headers=headers,
    )
    return response.choices[0].message.content


if __name__ == "__main__":
    print("Gateway variant ready: model =", GATEWAY_MODEL, "| route =", BASE_ROUTE)