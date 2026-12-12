from __future__ import annotations

import pytest

from agents.capabilities.summarization import (
    Source,
    SummarizationError,
    Summary,
    source_draft_schema,
)
from agents.capabilities.summarization.summary import UrlFetchResult


async def test_summary_text_normalizes_to_validated_source_summary_and_schema():
    captured = {}

    def draft(request_object):
        captured["request"] = request_object
        return {
            "summary_text": "Approval is required and retention is unresolved.",
            "summary_source_segment_ids": ["segment_2", "segment_1"],
            "items": [{
                "category": "key_fact",
                "text": "Approval is required and retention is unresolved.",
                "source_segment_ids": ["segment_2", "segment_1"],
            }],
        }

    summary = Summary(generator=draft)
    result = await summary.summarize(
        source=Source.text(
            "Approval is required.\n\nRetention is unresolved.",
            source_id="doc-1",
        ),
        user_prompt="Summarize the important facts.",
    )

    assert captured["request"].response_schema == source_draft_schema()
    assert "Objective: Summarize the important facts." in captured["request"].messages[1]["content"]
    assert result.exact_identifiers == {"source_id": "doc-1"}
    assert [source.segment_id for source in result.summary_sources] == ["segment_1", "segment_2"]
    assert [source.segment_id for source in result.items[0].sources] == ["segment_1", "segment_2"]


async def test_summary_chat_preserves_roles_and_chat_container():
    def draft(_request):
        return {
            "summary_text": "The assistant proposed a plan and the user corrected it.",
            "summary_source_segment_ids": ["message_1", "message_2"],
            "items": [
                {
                    "category": "proposal",
                    "text": "Use option A.",
                    "source_segment_ids": ["message_1"],
                },
                {
                    "category": "correction",
                    "text": "Correction: use option B.",
                    "source_segment_ids": ["message_2"],
                },
            ],
        }

    summary = Summary(generator=draft)
    result = await summary.summarize(
        source=Source.chat(
            messages=[
                {"role": "assistant", "content": "Use option A."},
                {"role": "user", "content": "Correction: use option B."},
            ],
            chat_id="thread-1",
        ),
        user_prompt="Summarize the selected conversation.",
    )

    assert result.metadata.source_container_ref is not None
    assert result.metadata.source_container_ref.source_id == "thread-1"
    assert result.items[0].sources[0].speaker_role == "assistant"
    assert result.items[1].sources[0].speaker_role == "user"
    assert result.exact_identifiers == {"chat_id": "thread-1"}


async def test_summary_appends_trusted_system_prompt_without_replacing_mandatory_instructions():
    captured = {}

    def draft(request_object):
        captured["request"] = request_object
        return {
            "summary_text": "Approval is required.",
            "summary_source_segment_ids": ["segment_1"],
            "items": [{
                "category": "key_fact",
                "text": "Approval is required.",
                "source_segment_ids": ["segment_1"],
            }],
        }

    summary = Summary(generator=draft, system_prompt="Focus on regulatory constraints.")
    await summary.summarize(
        source=Source.text("Approval is required."),
        user_prompt="Summarize the text.",
    )

    system_message = captured["request"].messages[0]["content"]
    assert "summary_source_segment_ids" in system_message
    assert "Trusted application guidance" in system_message
    assert "Focus on regulatory constraints." in system_message


async def test_summary_url_uses_builtin_retrieval_and_preserves_provenance(monkeypatch):
    class _FakeResponse:
        def __init__(self, content: bytes, content_type: str = "text/html; charset=utf-8"):
            self.status = 200
            self.headers = {"Content-Type": content_type}
            self._content = content

        def read(self, size: int = -1) -> bytes:
            if size < 0:
                return self._content
            return self._content[:size]

    monkeypatch.setattr(Summary, "_assert_public_remote", staticmethod(lambda url: None))
    monkeypatch.setattr(
        Summary,
        "_open_url",
        staticmethod(
            lambda url, timeout: _FakeResponse(
                b"<html><body><h1>Approval</h1><p>Approval is required.</p>"
                b"<p>Retention is unresolved.</p></body></html>",
            ),
        ),
    )

    def draft(_request):
        return {
            "summary_text": "Approval is required and retention is unresolved.",
            "summary_source_segment_ids": ["segment_1"],
            "items": [{
                "category": "key_fact",
                "text": "Approval is required and retention is unresolved.",
                "source_segment_ids": ["segment_1"],
            }],
        }

    summary = Summary(generator=draft)
    result = await summary.summarize(
        source=Source.url("https://example.com/doc"),
        user_prompt="Summarize the page.",
    )

    assert result.exact_identifiers == {"url": "https://example.com/doc"}
    assert result.summary_sources[0].source_ref.source_id == "https://example.com/doc"
    assert result.summary_sources[0].source_ref.source_label == "text"


async def test_summary_url_can_preserve_final_redirect_url_via_injected_fetcher():
    calls = {"count": 0}

    def fetcher(url: str, max_bytes: int, timeout_seconds: float):
        calls["count"] += 1
        return UrlFetchResult(
            final_url="https://example.com/final",
            content="Final extracted text.",
            content_type="text/plain",
        )

    def draft(_request):
        return {
            "summary_text": "Final extracted text.",
            "summary_source_segment_ids": ["segment_1"],
            "items": [{
                "category": "key_fact",
                "text": "Final extracted text.",
                "source_segment_ids": ["segment_1"],
            }],
        }

    summary = Summary(generator=draft, url_fetcher=fetcher)
    result = await summary.summarize(
        source=Source.url("https://example.com/start"),
        user_prompt="Summarize the page.",
    )

    assert calls["count"] == 1
    assert result.exact_identifiers == {"url": "https://example.com/final"}
    assert result.summary_sources[0].source_ref.source_id == "https://example.com/final"


async def test_summary_url_rejects_prohibited_hosts_before_fetch():
    called = {"count": 0}

    def fetcher(url: str, max_bytes: int, timeout_seconds: float):
        called["count"] += 1
        return UrlFetchResult(final_url=url, content="never", content_type="text/plain")

    summary = Summary(
        generator=lambda _request: {
            "summary_text": "x",
            "summary_source_segment_ids": ["segment_1"],
            "items": [],
        },
        url_fetcher=fetcher,
    )

    with pytest.raises(SummarizationError, match="prohibited network address"):
        await summary.summarize(
            source=Source.url("http://127.0.0.1/internal"),
            user_prompt="Summarize the page.",
        )
    assert called["count"] == 0


async def test_summary_rejects_invalid_generated_source_references():
    def bad(_request):
        return {
            "summary_text": "Bad summary",
            "summary_source_segment_ids": ["ghost"],
            "items": [{
                "category": "key_fact",
                "text": "Bad summary",
                "source_segment_ids": ["segment_1"],
            }],
        }

    summary = Summary(generator=bad)
    with pytest.raises(
        SummarizationError,
        match="source summary narrative cited a segment outside",
    ):
        await summary.summarize(
            source=Source.text("Approval is required."),
            user_prompt="Summarize the text.",
        )


async def test_summary_rejects_oversized_input_before_model_invocation():
    called = {"count": 0}

    def never_called(_request):
        called["count"] += 1
        return {
            "summary_text": "noop",
            "summary_source_segment_ids": ["segment_1"],
            "items": [],
        }

    summary = Summary(never_called, max_source_total_chars=40)
    with pytest.raises(SummarizationError, match="total serialized-input limit"):
        await summary.summarize(
            source=Source.text("x" * 500),
            user_prompt="Summarize the text.",
        )
    assert called["count"] == 0


async def test_summary_provider_failure_propagates_through_public_api():
    def fail(_request):
        raise RuntimeError("provider down")

    summary = Summary(fail)
    with pytest.raises(SummarizationError, match="source summary generation failed"):
        await summary.summarize(
            source=Source.text("Approval is required."),
            user_prompt="Summarize the text.",
        )


def test_source_factories_reject_empty_or_invalid_inputs():
    with pytest.raises(ValueError):
        Source.text("")
    with pytest.raises(ValueError):
        Source.chat(messages=[])
    with pytest.raises(ValueError):
        Source.url("file:///etc/passwd")
