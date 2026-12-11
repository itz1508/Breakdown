"""Breakdown adapter from guard executors to the chat inference client.

This adapter is provider-specific and intentionally lives outside the stdlib-only
guard core. It reuses the existing Breakdown chat inference component and does
not create or manage a second provider client implementation.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from system.integration.databricks.chat_inference import ChatInferenceClient

from ..core.contracts import Executor, RetrievedDocument

DEFAULT_SYSTEM_PROMPT = (
    "Answer the question using only the provided context. Cite sources as [0], [1], ..."
)


@dataclass(frozen=True)
class ChatInferenceOptions:
    """Provider call options shared by plain and guarded execution paths."""

    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    model: str | None = None
    temperature: float = 0.7
    max_tokens: int = 200
    allow_empty_documents: bool = False

    def allowing_empty_documents(self) -> ChatInferenceOptions:
        return replace(self, allow_empty_documents=True)


def format_context(documents: Sequence[RetrievedDocument]) -> str:
    """Format guard-validated documents into the demo-compatible prompt shape."""
    return "\n".join(f"[{index}] {document.content}" for index, document in enumerate(documents))


def build_user_prompt(question: str, documents: Sequence[RetrievedDocument]) -> str:
    """Build the provider prompt from already-resolved document context."""
    return f"Context:\n{format_context(documents)}\n\nQuestion: {question}"


def execute_chat_inference(
    client: ChatInferenceClient,
    question: str,
    documents: Sequence[RetrievedDocument],
    *,
    options: ChatInferenceOptions | None = None,
) -> str:
    """Execute one provider call through ``ChatInferenceClient``."""
    resolved_options = options or ChatInferenceOptions()
    if not documents and not resolved_options.allow_empty_documents:
        raise RuntimeError(
            "chat inference executor called with empty documents; the pre-model guard "
            "should have blocked this request"
        )
    return client.ask(
        build_user_prompt(question, documents),
        system_prompt=resolved_options.system_prompt,
        model=resolved_options.model,
        temperature=resolved_options.temperature,
        max_tokens=resolved_options.max_tokens,
    )


def make_chat_inference_executor(
    client: ChatInferenceClient,
    *,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    model: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 200,
) -> Executor:
    """Build a synchronous guard executor backed by ``ChatInferenceClient``.

    The returned callable preserves the guard contract:
    - it expects the immutable retrieved-document tuple from the middleware
    - it raises if invoked with an empty document collection
    - it reuses the same client instance for initial execution and retry

    Prefer ``system.guardrails.chat.execute_chat_request(...)`` for new
    application code; this helper is retained for compatibility and tests.
    """
    options = ChatInferenceOptions(
        system_prompt=system_prompt,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
    )

    def execute(question: str, documents: Sequence[RetrievedDocument]) -> str:
        return execute_chat_inference(
            client,
            question,
            documents,
            options=options,
        )

    return execute
