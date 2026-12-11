"""MLflow trace runtime helpers for application-owned execution paths."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from .tracing_config import configure_mlflow


@dataclass(frozen=True)
class MLflowTraceRuntime:
    """Resolved MLflow trace context for one application request."""

    active: bool
    trace_id: str | None = None
    span: Any = None


def apply_span_attributes(span: Any, attributes: Mapping[str, Any]) -> None:
    """Attach attributes to a span without making observability authoritative."""
    if not span or not attributes:
        return
    try:
        if hasattr(span, "set_attributes"):
            span.set_attributes(dict(attributes))
            return
        for key, value in attributes.items():
            span.set_attribute(key, value)
    except Exception:
        return


def current_trace_id() -> str | None:
    """Return the active MLflow trace id when one exists."""
    try:
        from mlflow.tracing.fluent import get_active_trace_id

        return get_active_trace_id()
    except Exception:
        return None


def current_active_span() -> Any:
    """Return the current MLflow span when one exists."""
    try:
        from mlflow.tracing.fluent import get_current_active_span

        return get_current_active_span()
    except Exception:
        return None


@contextmanager
def mlflow_trace_scope(
    *,
    enabled: bool,
    root_span_name: str,
    configure: bool,
    attributes: Mapping[str, Any] | None = None,
):
    """Open or reuse one MLflow application span for a request."""
    if not enabled:
        yield MLflowTraceRuntime(active=False)
        return
    if configure:
        configure_mlflow()
    import mlflow

    active_span = current_active_span()
    active_trace = current_trace_id()
    if active_span is not None and active_trace:
        apply_span_attributes(active_span, attributes or {})
        yield MLflowTraceRuntime(active=True, trace_id=active_trace, span=active_span)
        return

    with mlflow.start_span(name=root_span_name) as root_span:
        trace_id = getattr(root_span, "trace_id", None) or current_trace_id()
        apply_span_attributes(root_span, attributes or {})
        yield MLflowTraceRuntime(active=True, trace_id=trace_id, span=root_span)
