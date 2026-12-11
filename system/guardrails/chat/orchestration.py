"""Single application-facing chat execution path."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from observability.tracing_runtime import (
    MLflowTraceRuntime,
    apply_span_attributes,
    mlflow_trace_scope,
)
from system.integration.databricks.chat_inference import ChatInferenceClient

from .adapters.chat_inference import (
    DEFAULT_SYSTEM_PROMPT,
    ChatInferenceOptions,
    execute_chat_inference,
)
from .core.contracts import AttemptRecord, GuardConfig, RetrievedDocument, Retriever
from .middleware.fanout import compose_observers
from .middleware.observer import GuardObserver
from .middleware.pipeline import _validate_documents, guarded_answer


@dataclass(frozen=True)
class ChatRequestContext:
    """Optional application call context for orchestration and tracing."""

    user_id: str | None = None
    session_id: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TracingConfig:
    """Explicit tracing controls for ``execute_chat_request``."""

    enabled: bool = False
    root_span_name: str = "execute_chat_request"
    configure_mlflow: bool = True


@dataclass(frozen=True)
class ChatRequestResult:
    """Normalized result for plain, guarded, and traced chat execution."""

    text: str
    guards_active: bool
    tracing_active: bool
    guard_action: str
    attempts: tuple[AttemptRecord, ...]
    trace_id: str | None = None
    blocked_pre_model: bool = False
    documents: tuple[RetrievedDocument, ...] = ()


def _resolve_documents(
    question: str,
    *,
    documents: Sequence[RetrievedDocument] | None,
    retriever: Retriever | None,
) -> tuple[RetrievedDocument, ...]:
    if (documents is None) == (retriever is None):
        raise ValueError("pass exactly one of documents= or retriever=")
    if retriever is not None:
        return _validate_documents(retriever(question))
    return _validate_documents(documents)


def _span_attributes(
    *,
    guards_active: bool,
    context: ChatRequestContext | None,
    doc_count: int | None = None,
) -> dict[str, Any]:
    attributes: dict[str, Any] = {"chat.guards_active": guards_active}
    if doc_count is not None:
        attributes["chat.doc_count"] = doc_count
    if context is None:
        return attributes
    if context.user_id:
        attributes["chat.user_id"] = context.user_id
    if context.session_id:
        attributes["chat.session_id"] = context.session_id
    if context.metadata:
        attributes["chat.metadata_keys"] = ",".join(sorted(str(key) for key in context.metadata))
    return attributes


def _guard_observer_for(
    tracing_state: MLflowTraceRuntime,
    observer: GuardObserver | None,
) -> GuardObserver | None:
    if not tracing_state.active:
        return observer
    from observability.guard_integrations import ActiveTraceMlflowGuardObserver

    return compose_observers(ActiveTraceMlflowGuardObserver(), observer)


def _normalize_guarded_result(
    result: Any,
    *,
    documents: tuple[RetrievedDocument, ...],
    tracing_state: MLflowTraceRuntime,
) -> ChatRequestResult:
    return ChatRequestResult(
        text=result.text,
        guards_active=True,
        tracing_active=tracing_state.active,
        guard_action=result.action_taken,
        attempts=result.attempts,
        trace_id=tracing_state.trace_id,
        blocked_pre_model=result.blocked_pre_model,
        documents=documents,
    )


def execute_chat_request(
    question: str,
    *,
    client: ChatInferenceClient,
    documents: Sequence[RetrievedDocument] | None = None,
    retriever: Retriever | None = None,
    guard_config: GuardConfig | None = None,
    tracing: TracingConfig | None = None,
    observer: GuardObserver | None = None,
    context: ChatRequestContext | None = None,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    model: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 200,
) -> ChatRequestResult:
    """Execute one chat request through the endorsed runtime path."""
    inference_options = ChatInferenceOptions(
        system_prompt=system_prompt,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    trace_attributes = _span_attributes(
        guards_active=guard_config is not None,
        context=context,
    )

    with mlflow_trace_scope(
        enabled=tracing.enabled if tracing is not None else False,
        root_span_name=tracing.root_span_name if tracing is not None else "execute_chat_request",
        configure=tracing.configure_mlflow if tracing is not None else False,
        attributes=trace_attributes,
    ) as traced:
        resolved_documents = _resolve_documents(
            question,
            documents=documents,
            retriever=retriever,
        )
        apply_span_attributes(
            traced.span,
            _span_attributes(
                guards_active=guard_config is not None,
                context=context,
                doc_count=len(resolved_documents),
            ),
        )

        if guard_config is None:
            text = execute_chat_inference(
                client,
                question,
                resolved_documents,
                options=inference_options.allowing_empty_documents(),
            )
            return ChatRequestResult(
                text=text,
                guards_active=False,
                tracing_active=traced.active,
                guard_action="not_guarded",
                attempts=(),
                trace_id=traced.trace_id,
                documents=resolved_documents,
            )

        guarded = guarded_answer(
            question,
            lambda _question: resolved_documents,
            lambda prompt, docs: execute_chat_inference(
                client,
                prompt,
                docs,
                options=inference_options,
            ),
            config=guard_config,
            observer=_guard_observer_for(traced, observer),
        )
        return _normalize_guarded_result(
            guarded,
            documents=resolved_documents,
            tracing_state=traced,
        )
