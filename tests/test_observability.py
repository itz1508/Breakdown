from __future__ import annotations

from types import SimpleNamespace

import pytest

from observability.live_trace_verification import verify_live_trace
from observability.rag_tracing_workflow import (
    RagTracingWorkflow,
    RagTracingWorkflowSettings,
)
from observability.tracing_config import (
    apply_mlflow_settings,
    configure_mlflow,
    openai_client,
    resolve_mlflow_settings,
)

# ---------------------------------------------------------------------------
# configure_mlflow + openai_client
# ---------------------------------------------------------------------------

def test_invalid_databricks_host_is_rejected(monkeypatch):
    monkeypatch.setenv("DATABRICKS_HOST", "not-a-url")
    with pytest.raises(ValueError, match="DATABRICKS_HOST"):
        configure_mlflow()


def test_missing_experiment_id_is_rejected(monkeypatch):
    monkeypatch.setenv("DATABRICKS_HOST", "https://workspace.example.com")
    monkeypatch.delenv("MLFLOW_EXPERIMENT_ID", raising=False)
    with pytest.raises(ValueError, match="MLFLOW_EXPERIMENT_ID"):
        configure_mlflow()


def test_resolve_mlflow_settings_reads_env(monkeypatch):
    monkeypatch.setenv("DATABRICKS_HOST", "https://workspace.example.com")
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "databricks")
    monkeypatch.setenv("MLFLOW_REGISTRY_URI", "databricks-uc")
    monkeypatch.setenv("MLFLOW_EXPERIMENT_ID", "3045828936171540")
    settings = resolve_mlflow_settings()
    assert settings.host == "https://workspace.example.com"
    assert settings.tracking_uri == "databricks"
    assert settings.registry_uri == "databricks-uc"
    assert settings.experiment_id == "3045828936171540"


def test_configuration_and_autolog_order(monkeypatch):
    calls = []
    fake_mlflow = SimpleNamespace(
        set_tracking_uri=lambda uri: calls.append(("tracking", uri)),
        set_registry_uri=lambda uri: calls.append(("registry", uri)),
        set_experiment=lambda experiment_id: calls.append(("experiment", experiment_id)),
        openai=SimpleNamespace(autolog=lambda: calls.append(("autolog", True))),
    )
    monkeypatch.setitem(__import__("sys").modules, "mlflow", fake_mlflow)
    settings = apply_mlflow_settings(
        resolve_mlflow_settings(
            {
                "DATABRICKS_HOST": "https://workspace.example.com",
                "MLFLOW_TRACKING_URI": "databricks",
                "MLFLOW_REGISTRY_URI": "databricks-uc",
                "MLFLOW_EXPERIMENT_ID": "3045828936171540",
            }
        )
    )
    assert settings.experiment_id == "3045828936171540"
    assert settings.host == "https://workspace.example.com"
    assert calls == [
        ("tracking", "databricks"),
        ("registry", "databricks-uc"),
        ("experiment", "3045828936171540"),
        ("autolog", True),
    ]


def test_openai_client_is_created_after_configuration(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "observability.tracing_config.configure_mlflow",
        lambda: calls.append("configure"),
    )
    class FakeClient:
        def __init__(self):
            calls.append("client")
    monkeypatch.setitem(
        __import__("sys").modules, "openai", SimpleNamespace(OpenAI=FakeClient),
    )
    assert isinstance(openai_client(), FakeClient)
    assert calls == ["configure", "client"]


def test_live_example_requires_databricks_token(monkeypatch):
    monkeypatch.delenv("DATABRICKS_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="DATABRICKS_TOKEN"):
        verify_live_trace()


# ---------------------------------------------------------------------------
# RagTracingWorkflow — fake-provider unit tests (no live trace, no live LLM)
# ---------------------------------------------------------------------------

def _fake_settings() -> RagTracingWorkflowSettings:
    return RagTracingWorkflowSettings(
        host="https://workspace.example.com",
        model_endpoint="databricks-meta-llama-3-3-70b-instruct",
        sql_warehouse_id="a797d871c56e2c4a",
        experiment_id="3045828936171540",
    )


def _fake_client(reply: str = "Traced answer."):
    choice = SimpleNamespace(message=SimpleNamespace(content=reply))
    completion = SimpleNamespace(choices=[choice])
    chat = SimpleNamespace(
        completions=SimpleNamespace(create=lambda **kw: completion)
    )
    return SimpleNamespace(chat=chat)


def _make_chain(reply: str = "Traced answer.", kb=None) -> RagTracingWorkflow:
    return RagTracingWorkflow(_fake_settings(), kb=kb, openai_client=_fake_client(reply))


def _patch_mlflow(monkeypatch):
    """Patch mlflow + mlflow.entities so no real tracing infra is needed."""
    import types
    fake_entities = types.ModuleType("mlflow.entities")
    fake_entities.SpanType = SimpleNamespace(CHAIN="CHAIN", RETRIEVER="RETRIEVER")
    monkeypatch.setitem(__import__("sys").modules, "mlflow.entities", fake_entities)
    # mlflow.trace(fn, span_type=...) must return fn unchanged so methods still work.
    monkeypatch.setitem(
        __import__("sys").modules,
        "mlflow",
        SimpleNamespace(
            trace=lambda fn, *, span_type=None: fn,
            update_current_trace=lambda **kw: None,
            entities=fake_entities,
        ),
    )


def test_retrieve_docs_scores_relevant_question(monkeypatch):
    _patch_mlflow(monkeypatch)
    chain = _make_chain()
    hits = chain.retrieve_docs("How do I use mlflow autolog?")
    assert len(hits) >= 1
    assert all("id" in d and "text" in d for d in hits)


def test_retrieve_docs_returns_empty_for_irrelevant_question(monkeypatch):
    _patch_mlflow(monkeypatch)
    chain = _make_chain()
    hits = chain.retrieve_docs("what is the weather today?")
    assert hits == []


def test_answer_calls_llm_with_retrieved_context(monkeypatch):
    llm_calls: list[dict] = []

    def capturing_create(**kw):
        llm_calls.append(kw)
        choice = SimpleNamespace(message=SimpleNamespace(content="ctx-answer"))
        return SimpleNamespace(choices=[choice])

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=capturing_create))
    )
    _patch_mlflow(monkeypatch)
    chain = RagTracingWorkflow(_fake_settings(), openai_client=fake_client)
    result = chain.answer("How do I use mlflow autolog?")

    assert result == "ctx-answer"
    assert len(llm_calls) == 1
    messages = llm_calls[0]["messages"]
    assert any("context" in m["content"].lower() for m in messages)
    user_msg = next(m["content"] for m in messages if m["role"] == "user")
    assert "Context:" in user_msg


def test_rag_chain_uses_custom_kb(monkeypatch):
    _patch_mlflow(monkeypatch)
    custom_kb = [{"id": "x1", "text": "mlflow custom knowledge base entry with trace keyword"}]
    chain = _make_chain(kb=custom_kb)
    hits = chain.retrieve_docs("mlflow trace")
    assert hits == custom_kb


def test_rag_chain_does_not_persist_credentials(monkeypatch):
    chain = _make_chain()
    for attr in vars(chain).values():
        if isinstance(attr, str):
            assert "Bearer" not in attr
            assert "token" not in attr.lower()


def test_sql_warehouse_env_is_set_on_construction(monkeypatch):
    monkeypatch.delenv("MLFLOW_TRACING_SQL_WAREHOUSE_ID", raising=False)
    _make_chain()
    import os
    assert os.environ.get("MLFLOW_TRACING_SQL_WAREHOUSE_ID") == "a797d871c56e2c4a"

