from __future__ import annotations

from types import SimpleNamespace

import pytest

from system.integration.databricks.chat_inference import (
    ChatInferenceClient,
    ChatInferenceError,
    ChatInferenceSettings,
    load_settings,
)

# ---------------------------------------------------------------------------
# load_settings — environment validation
# ---------------------------------------------------------------------------


def test_missing_api_key_is_rejected(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        load_settings()


def test_empty_api_key_is_rejected(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "   ")
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        load_settings()


def test_load_settings_reads_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://workspace.example.com/serving-endpoints")
    settings = load_settings()
    assert settings.api_key == "sk-test-key"
    assert settings.model == "gpt-4o"
    assert settings.base_url == "https://workspace.example.com/serving-endpoints"


def test_default_model_fallback(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    settings = load_settings()
    assert settings.model == "gpt-4o-mini"
    assert settings.base_url is None


def test_base_url_is_optional(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    settings = load_settings()
    assert settings.base_url is None


def test_settings_are_frozen(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    settings = load_settings()
    with pytest.raises(AttributeError):
        settings.api_key = "overwrite"  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Fake OpenAI client helpers (matches tests/test_observability.py pattern)
# ---------------------------------------------------------------------------


def _fake_settings() -> ChatInferenceSettings:
    return ChatInferenceSettings(api_key="sk-fake", model="gpt-4o-mini", base_url=None)


def _fake_client(reply: str = "Hello, test world!"):
    choice = SimpleNamespace(message=SimpleNamespace(content=reply))
    completion = SimpleNamespace(choices=[choice])
    chat = SimpleNamespace(
        completions=SimpleNamespace(create=lambda **kw: completion),
    )
    return SimpleNamespace(chat=chat)


def _fake_streaming_client(tokens: list[str] | None = None):
    """Return a fake OpenAI client whose create(stream=True) yields chunks."""
    if tokens is None:
        tokens = ["Hello", ", ", "world", "!"]

    def create(**kw):
        if kw.get("stream"):
            return iter([
                SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content=t))],
                )
                for t in tokens
            ])
        combined = "".join(tokens)
        choice = SimpleNamespace(message=SimpleNamespace(content=combined))
        return SimpleNamespace(choices=[choice])

    chat = SimpleNamespace(completions=SimpleNamespace(create=create))
    return SimpleNamespace(chat=chat)


# ---------------------------------------------------------------------------
# ChatInferenceClient.ask — non-streaming
# ---------------------------------------------------------------------------


def test_ask_returns_string():
    client = ChatInferenceClient(_fake_settings(), openai_client=_fake_client())
    answer = client.ask("Say hi.")
    assert isinstance(answer, str)
    assert answer == "Hello, test world!"


def test_ask_with_system_prompt():
    calls: list[dict] = []

    def capturing_create(**kw):
        calls.append(kw)
        choice = SimpleNamespace(message=SimpleNamespace(content="sys-reply"))
        return SimpleNamespace(choices=[choice])

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=capturing_create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    result = client.ask("user msg", system_prompt="You are helpful.")

    assert result == "sys-reply"
    assert len(calls) == 1
    messages = calls[0]["messages"]
    assert messages[0] == {"role": "system", "content": "You are helpful."}
    assert messages[1] == {"role": "user", "content": "user msg"}


def test_ask_without_system_prompt_sends_only_user_message():
    calls: list[dict] = []

    def capturing_create(**kw):
        calls.append(kw)
        choice = SimpleNamespace(message=SimpleNamespace(content="reply"))
        return SimpleNamespace(choices=[choice])

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=capturing_create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    client.ask("just user")

    assert len(calls[0]["messages"]) == 1
    assert calls[0]["messages"][0]["role"] == "user"


def test_ask_model_override():
    calls: list[dict] = []

    def capturing_create(**kw):
        calls.append(kw)
        choice = SimpleNamespace(message=SimpleNamespace(content="ok"))
        return SimpleNamespace(choices=[choice])

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=capturing_create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    client.ask("hi", model="gpt-4o")

    assert calls[0]["model"] == "gpt-4o"


def test_ask_uses_default_model_when_no_override():
    calls: list[dict] = []

    def capturing_create(**kw):
        calls.append(kw)
        choice = SimpleNamespace(message=SimpleNamespace(content="ok"))
        return SimpleNamespace(choices=[choice])

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=capturing_create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    client.ask("hi")

    assert calls[0]["model"] == "gpt-4o-mini"


# ---------------------------------------------------------------------------
# ChatInferenceClient.ask_stream — streaming
# ---------------------------------------------------------------------------


def test_ask_stream_yields_tokens():
    tokens = ["one", " two", " three"]
    client = ChatInferenceClient(
        _fake_settings(), openai_client=_fake_streaming_client(tokens),
    )
    collected = list(client.ask_stream("stream me"))
    assert collected == tokens


def test_ask_stream_with_system_prompt():
    calls: list[dict] = []

    def capturing_create(**kw):
        calls.append(kw)
        return iter([
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="t"))]),
        ])

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=capturing_create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    list(client.ask_stream("prompt", system_prompt="sys"))

    assert calls[0]["messages"][0] == {"role": "system", "content": "sys"}
    assert calls[0]["stream"] is True


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


def test_openai_error_wrapped_in_chat_inference_error():
    from openai import OpenAIError

    def failing_create(**kw):
        raise OpenAIError("test failure")

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=failing_create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    with pytest.raises(ChatInferenceError, match="test failure"):
        client.ask("boom")


def test_stream_openai_error_wrapped():
    from openai import OpenAIError

    def failing_create(**kw):
        raise OpenAIError("stream failure")

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=failing_create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    with pytest.raises(ChatInferenceError, match="stream failure"):
        list(client.ask_stream("boom"))


# ---------------------------------------------------------------------------
# Dependency injection + credential safety
# ---------------------------------------------------------------------------


def test_client_accepts_injected_openai_client():
    custom = _fake_client("injected reply")
    client = ChatInferenceClient(_fake_settings(), openai_client=custom)
    assert client.ask("test") == "injected reply"
    assert client._client is custom


def test_client_does_not_persist_credentials():
    client = ChatInferenceClient(_fake_settings(), openai_client=_fake_client())
    for attr_value in vars(client).values():
        if isinstance(attr_value, str):
            assert "Bearer" not in attr_value
            assert "token" not in attr_value.lower() or attr_value == "max_tokens"


# ---------------------------------------------------------------------------
# Edge cases discovered by gap analysis
# ---------------------------------------------------------------------------


def test_ask_handles_none_content():
    """Model may return content=None (e.g. function-call-only or refusal)."""
    def create(**kw):
        choice = SimpleNamespace(message=SimpleNamespace(content=None))
        return SimpleNamespace(choices=[choice])

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    result = client.ask("test")
    assert result == ""


def test_ask_stream_skips_none_content():
    """Streaming chunks with content=None must be silently skipped."""
    def create(**kw):
        return iter([
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=None))]),
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="hello"))]),
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=""))]),
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=" world"))]),
        ])

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    tokens = list(client.ask_stream("test"))
    assert tokens == ["hello", " world"]


def test_settings_repr_redacts_api_key():
    settings = ChatInferenceSettings(api_key="sk-secret-12345-long-key", model="m", base_url=None)
    r = repr(settings)
    assert "sk-secret-12345-long-key" not in r
    assert "sk-s" in r     # first 4 chars preserved
    assert "-key" in r     # last 4 chars preserved
    assert "***" in r      # redaction marker present


def test_settings_repr_redacts_short_key():
    settings = ChatInferenceSettings(api_key="short", model="m", base_url=None)
    r = repr(settings)
    assert "short" not in r
    assert "***" in r


def test_non_openai_error_wrapped_in_ask():
    """Non-OpenAIError exceptions (e.g. transport) are also wrapped."""
    def create(**kw):
        raise ConnectionError("network down")

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    with pytest.raises(ChatInferenceError, match="network down"):
        client.ask("boom")


def test_non_openai_error_wrapped_in_ask_stream():
    """Non-OpenAIError exceptions during streaming are also wrapped."""
    def create(**kw):
        def gen():
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="hi"))])
            raise ConnectionError("stream cut")
        return gen()

    fake = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
    )
    client = ChatInferenceClient(_fake_settings(), openai_client=fake)
    with pytest.raises(ChatInferenceError, match="stream cut"):
        list(client.ask_stream("boom"))

