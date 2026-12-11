from __future__ import annotations

import pytest

from system.guardrails.chat.adapters import (
    DEFAULT_SYSTEM_PROMPT,
    format_context,
    make_chat_inference_executor,
)
from system.guardrails.chat.core.contracts import RetrievedDocument
from system.integration.databricks.chat_inference import ChatInferenceClient, ChatInferenceSettings


def _docs() -> tuple[RetrievedDocument, ...]:
    return (
        RetrievedDocument(content="first source", doc_id="kb://d1"),
        RetrievedDocument(content="second source", doc_id="kb://d2"),
    )


def _fake_client(reply: str = "answer [0] [1]"):
    calls: list[dict] = []

    class FakeChatInferenceClient(ChatInferenceClient):
        pass

    def ask(prompt: str, **kwargs):
        calls.append({"prompt": prompt, **kwargs})
        return reply

    fake = FakeChatInferenceClient(
        ChatInferenceSettings(api_key="sk-fake", model="demo-model", base_url=None),
        openai_client=object(),
    )
    fake.ask = ask  # type: ignore[method-assign]
    return fake, calls


def test_format_context_matches_demo_layout():
    assert format_context(_docs()) == "[0] first source\n[1] second source"


def test_chat_inference_executor_reuses_existing_client():
    client, calls = _fake_client()
    executor = make_chat_inference_executor(client, max_tokens=123)
    result = executor("How?", _docs())
    assert result == "answer [0] [1]"
    assert len(calls) == 1
    assert calls[0]["system_prompt"] == DEFAULT_SYSTEM_PROMPT
    assert calls[0]["max_tokens"] == 123
    assert calls[0]["prompt"] == "Context:\n[0] first source\n[1] second source\n\nQuestion: How?"


def test_chat_inference_executor_rejects_empty_documents():
    client, _ = _fake_client()
    executor = make_chat_inference_executor(client)
    with pytest.raises(RuntimeError, match="pre-model guard"):
        executor("How?", ())
