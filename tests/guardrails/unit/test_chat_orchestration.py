from __future__ import annotations

from contextlib import contextmanager
from types import ModuleType, SimpleNamespace

import pytest

from system.guardrails.chat import (
    ChatRequestContext,
    GuardConfig,
    GuardObserver,
    RetrievedDocument,
    TracingConfig,
    execute_chat_request,
)
from system.integration.databricks.chat_inference import ChatInferenceClient, ChatInferenceSettings


def _docs() -> tuple[RetrievedDocument, ...]:
    return (
        RetrievedDocument(content="first source", doc_id="kb://d1"),
        RetrievedDocument(content="second source", doc_id="kb://d2"),
    )


def _fake_client(responses: list[str] | None = None):
    response_queue = list(responses or ["answer [0]"])
    calls: list[dict] = []

    class FakeChatInferenceClient(ChatInferenceClient):
        pass

    def ask(prompt: str, **kwargs):
        calls.append({"prompt": prompt, **kwargs})
        return response_queue.pop(0)

    fake = FakeChatInferenceClient(
        ChatInferenceSettings(api_key="sk-fake", model="demo-model", base_url=None),
        openai_client=object(),
    )
    fake.ask = ask  # type: ignore[method-assign]
    return fake, calls


def test_plain_call_path_with_guards_off():
    client, calls = _fake_client(["plain answer"])
    retrievals = {"count": 0}

    def retriever(question: str):
        retrievals["count"] += 1
        return _docs()

    result = execute_chat_request(
        "How?",
        retriever=retriever,
        client=client,
    )

    assert result.text == "plain answer"
    assert result.guards_active is False
    assert result.tracing_active is False
    assert result.guard_action == "not_guarded"
    assert result.attempts == ()
    assert result.trace_id is None
    assert result.documents == _docs()
    assert retrievals["count"] == 1
    assert len(calls) == 1
    assert calls[0]["prompt"] == "Context:\n[0] first source\n[1] second source\n\nQuestion: How?"


def test_guarded_path_with_tracing_off():
    client, calls = _fake_client(["guarded answer [0]"])

    result = execute_chat_request(
        "How?",
        documents=_docs(),
        client=client,
        guard_config=GuardConfig(),
    )

    assert result.text == "guarded answer [0]"
    assert result.guards_active is True
    assert result.tracing_active is False
    assert result.guard_action == "pass_through"
    assert len(result.attempts) == 1
    assert result.attempts[0].response == "guarded answer [0]"
    assert len(calls) == 1


def test_blocked_pre_model_path_makes_zero_provider_calls():
    client, calls = _fake_client(["should not be used"])

    result = execute_chat_request(
        "How?",
        documents=(),
        client=client,
        guard_config=GuardConfig(),
    )

    assert result.text == "I don't have information about that in my knowledge base."
    assert result.blocked_pre_model is True
    assert result.guard_action == "blocked_pre_model"
    assert result.guards_active is True
    assert len(result.attempts) == 1
    assert calls == []


def test_retry_path_retrieves_once_and_calls_provider_twice():
    client, calls = _fake_client(["bad citation [9]", "recovered answer [0]"])
    retrievals = {"count": 0}

    def retriever(question: str):
        retrievals["count"] += 1
        return _docs()

    result = execute_chat_request(
        "How?",
        retriever=retriever,
        client=client,
        guard_config=GuardConfig(policy="retry_once"),
    )

    assert result.text == "recovered answer [0]"
    assert result.guard_action == "retry_once_recovered"
    assert len(result.attempts) == 2
    assert result.attempts[0].outcome == "trip"
    assert result.attempts[1].outcome == "pass"
    assert retrievals["count"] == 1
    assert len(calls) == 2


def test_guarded_path_with_tracing_on_uses_single_root(monkeypatch):
    state = {
        "active_span": None,
        "active_trace_id": None,
        "roots": [],
        "tool_starts": [],
        "tool_ends": [],
    }

    class FakeRootSpan:
        def __init__(self, name: str):
            self.name = name
            self.span_id = f"root-{len(state['roots']) + 1}"
            self.trace_id = f"trace-{len(state['roots']) + 1}"
            self.attributes: dict[str, object] = {}

        def set_attribute(self, key: str, value: object) -> None:
            self.attributes[key] = value

        def set_attributes(self, attributes: dict[str, object]) -> None:
            self.attributes.update(attributes)

    @contextmanager
    def start_span(name: str):
        span = FakeRootSpan(name)
        previous_span = state["active_span"]
        previous_trace_id = state["active_trace_id"]
        state["roots"].append(span)
        state["active_span"] = span
        state["active_trace_id"] = span.trace_id
        try:
            yield span
        finally:
            state["active_span"] = previous_span
            state["active_trace_id"] = previous_trace_id

    class FakeMlflowClient:
        def start_span(self, name, trace_id, parent_id, span_type=None, inputs=None):
            span = SimpleNamespace(
                name=name,
                trace_id=trace_id,
                parent_id=parent_id,
                span_id=f"tool-{len(state['tool_starts']) + 1}",
                span_type=span_type,
                inputs=inputs,
            )
            state["tool_starts"].append(span)
            return span

        def end_span(self, trace_id, span_id, outputs=None):
            state["tool_ends"].append(
                {"trace_id": trace_id, "span_id": span_id, "outputs": outputs}
            )

    fake_mlflow = ModuleType("mlflow")
    fake_mlflow.start_span = start_span
    fake_mlflow.set_tracking_uri = lambda uri: None
    fake_mlflow.set_registry_uri = lambda uri: None
    fake_mlflow.set_experiment = lambda experiment_id=None, **kwargs: None
    fake_mlflow.openai = SimpleNamespace(autolog=lambda: None)

    fake_entities = ModuleType("mlflow.entities")
    fake_entities.SpanType = SimpleNamespace(TOOL="TOOL")

    fake_fluent = ModuleType("mlflow.tracing.fluent")
    fake_fluent.get_active_trace_id = lambda: state["active_trace_id"]
    fake_fluent.get_current_active_span = lambda: state["active_span"]

    fake_tracking = ModuleType("mlflow.tracking")
    fake_tracking.MlflowClient = FakeMlflowClient

    monkeypatch.setitem(__import__("sys").modules, "mlflow", fake_mlflow)
    monkeypatch.setitem(__import__("sys").modules, "mlflow.entities", fake_entities)
    monkeypatch.setitem(__import__("sys").modules, "mlflow.tracing.fluent", fake_fluent)
    monkeypatch.setitem(__import__("sys").modules, "mlflow.tracking", fake_tracking)
    import observability.guard_integrations.active_trace_observer as active_trace

    monkeypatch.setattr(active_trace, "MlflowClient", FakeMlflowClient)
    monkeypatch.setattr(active_trace, "get_active_trace_id", fake_fluent.get_active_trace_id)
    monkeypatch.setattr(
        active_trace,
        "get_current_active_span",
        fake_fluent.get_current_active_span,
    )

    client, calls = _fake_client(["guarded answer [0]"])
    result = execute_chat_request(
        "How?",
        documents=_docs(),
        client=client,
        guard_config=GuardConfig(),
        tracing=TracingConfig(enabled=True, configure_mlflow=False),
        context=ChatRequestContext(user_id="u-1", session_id="s-1", metadata={"route": "chat"}),
    )

    assert result.text == "guarded answer [0]"
    assert result.guards_active is True
    assert result.tracing_active is True
    assert result.trace_id == "trace-1"
    assert result.guard_action == "pass_through"
    assert len(state["roots"]) == 1
    assert {span.name for span in state["tool_starts"]} == {"guard_attempt", "guard_checks"}
    assert all(span.parent_id == state["roots"][0].span_id for span in state["tool_starts"])
    assert state["roots"][0].attributes["guard.action"] == "pass_through"
    assert state["roots"][0].attributes["guard.attempts"] == 1
    assert state["roots"][0].attributes["chat.user_id"] == "u-1"
    assert state["roots"][0].attributes["chat.session_id"] == "s-1"
    assert state["roots"][0].attributes["chat.metadata_keys"] == "route"
    assert len(calls) == 1


def test_plain_path_with_tracing_on_opens_one_root_without_guard_spans(monkeypatch):
    state = {
        "active_span": None,
        "active_trace_id": None,
        "roots": [],
    }

    class FakeRootSpan:
        def __init__(self, name: str):
            self.name = name
            self.span_id = f"root-{len(state['roots']) + 1}"
            self.trace_id = f"trace-{len(state['roots']) + 1}"
            self.attributes: dict[str, object] = {}

        def set_attribute(self, key: str, value: object) -> None:
            self.attributes[key] = value

        def set_attributes(self, attributes: dict[str, object]) -> None:
            self.attributes.update(attributes)

    @contextmanager
    def start_span(name: str):
        span = FakeRootSpan(name)
        previous_span = state["active_span"]
        previous_trace_id = state["active_trace_id"]
        state["roots"].append(span)
        state["active_span"] = span
        state["active_trace_id"] = span.trace_id
        try:
            yield span
        finally:
            state["active_span"] = previous_span
            state["active_trace_id"] = previous_trace_id

    fake_mlflow = ModuleType("mlflow")
    fake_mlflow.start_span = start_span

    fake_fluent = ModuleType("mlflow.tracing.fluent")
    fake_fluent.get_active_trace_id = lambda: state["active_trace_id"]
    fake_fluent.get_current_active_span = lambda: state["active_span"]

    monkeypatch.setitem(__import__("sys").modules, "mlflow", fake_mlflow)
    monkeypatch.setitem(__import__("sys").modules, "mlflow.tracing.fluent", fake_fluent)

    client, _ = _fake_client(["plain traced answer"])
    result = execute_chat_request(
        "How?",
        documents=_docs(),
        client=client,
        tracing=TracingConfig(enabled=True, configure_mlflow=False),
    )

    assert result.text == "plain traced answer"
    assert result.guards_active is False
    assert result.tracing_active is True
    assert result.guard_action == "not_guarded"
    assert result.trace_id == "trace-1"
    assert len(state["roots"]) == 1
    assert state["roots"][0].attributes["chat.guards_active"] is False
    assert state["roots"][0].attributes["chat.doc_count"] == 2


def test_tracing_and_custom_observer_are_composed(monkeypatch):
    state = {
        "active_span": None,
        "active_trace_id": None,
        "roots": [],
        "tool_starts": [],
    }

    class FakeRootSpan:
        def __init__(self, name: str):
            self.name = name
            self.span_id = f"root-{len(state['roots']) + 1}"
            self.trace_id = f"trace-{len(state['roots']) + 1}"
            self.attributes: dict[str, object] = {}

        def set_attribute(self, key: str, value: object) -> None:
            self.attributes[key] = value

        def set_attributes(self, attributes: dict[str, object]) -> None:
            self.attributes.update(attributes)

    @contextmanager
    def start_span(name: str):
        span = FakeRootSpan(name)
        previous_span = state["active_span"]
        previous_trace_id = state["active_trace_id"]
        state["roots"].append(span)
        state["active_span"] = span
        state["active_trace_id"] = span.trace_id
        try:
            yield span
        finally:
            state["active_span"] = previous_span
            state["active_trace_id"] = previous_trace_id

    class FakeMlflowClient:
        def start_span(self, name, trace_id, parent_id, span_type=None, inputs=None):
            span = SimpleNamespace(
                name=name,
                trace_id=trace_id,
                parent_id=parent_id,
                span_id=f"tool-{len(state['tool_starts']) + 1}",
                span_type=span_type,
                inputs=inputs,
            )
            state["tool_starts"].append(span)
            return span

        def end_span(self, trace_id, span_id, outputs=None):
            return None

    class RecordingObserver(GuardObserver):
        def __init__(self) -> None:
            self.events: list[tuple[str, tuple[object, ...]]] = []

        def on_request(self, question_ref, doc_count):
            self.events.append(("request", (question_ref, doc_count)))

        def on_attempt(self, question_ref, attempt_number, doc_count):
            self.events.append(("attempt", (question_ref, attempt_number, doc_count)))

        def on_checks(self, question_ref, attempt_number, checks):
            self.events.append(("checks", (question_ref, attempt_number, checks)))

        def on_action(self, question_ref, action, attempts_total):
            self.events.append(("action", (question_ref, action, attempts_total)))

    fake_mlflow = ModuleType("mlflow")
    fake_mlflow.start_span = start_span

    fake_entities = ModuleType("mlflow.entities")
    fake_entities.SpanType = SimpleNamespace(TOOL="TOOL")

    fake_fluent = ModuleType("mlflow.tracing.fluent")
    fake_fluent.get_active_trace_id = lambda: state["active_trace_id"]
    fake_fluent.get_current_active_span = lambda: state["active_span"]

    fake_tracking = ModuleType("mlflow.tracking")
    fake_tracking.MlflowClient = FakeMlflowClient

    monkeypatch.setitem(__import__("sys").modules, "mlflow", fake_mlflow)
    monkeypatch.setitem(__import__("sys").modules, "mlflow.entities", fake_entities)
    monkeypatch.setitem(__import__("sys").modules, "mlflow.tracing.fluent", fake_fluent)
    monkeypatch.setitem(__import__("sys").modules, "mlflow.tracking", fake_tracking)
    import observability.guard_integrations.active_trace_observer as active_trace

    monkeypatch.setattr(active_trace, "MlflowClient", FakeMlflowClient)
    monkeypatch.setattr(active_trace, "get_active_trace_id", fake_fluent.get_active_trace_id)
    monkeypatch.setattr(
        active_trace,
        "get_current_active_span",
        fake_fluent.get_current_active_span,
    )

    observer = RecordingObserver()
    client, _ = _fake_client(["guarded answer [0]"])
    result = execute_chat_request(
        "How?",
        documents=_docs(),
        client=client,
        guard_config=GuardConfig(),
        tracing=TracingConfig(enabled=True, configure_mlflow=False),
        observer=observer,
    )

    assert result.text == "guarded answer [0]"
    assert result.guard_action == "pass_through"
    assert {span.name for span in state["tool_starts"]} == {"guard_attempt", "guard_checks"}
    event_names = [name for name, _payload in observer.events]
    assert event_names == ["request", "attempt", "checks", "action"]


def test_production_modules_do_not_import_tracing_demo():
    import ast
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    production_roots = (root / "system", root / "observability")

    for production_root in production_roots:
        for path in production_root.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                else:
                    continue
                assert all("tracing_demo" not in name for name in names), path


def test_public_docs_prefer_endorsed_runtime_path():
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    readme = (root / "README.md").read_text(encoding="utf-8")
    observability_reference = (root / "observability" / "index.md").read_text(encoding="utf-8")
    package_doc = (root / "system" / "guardrails" / "chat" / "__init__.py").read_text(
        encoding="utf-8"
    )

    assert "execute_chat_request(...)" in readme
    assert "observability/index.md" in readme
    assert "legacy compatibility observer" in readme
    assert "execute_chat_request(...)" in observability_reference
    assert "legacy compatibility observer" in observability_reference
    assert "RagTracingWorkflow" in observability_reference
    assert "verify_live_trace()" in observability_reference
    assert "MlflowGuardObserver" not in package_doc


def test_documents_and_retriever_are_mutually_exclusive():
    client, _ = _fake_client()
    with pytest.raises(ValueError, match="exactly one"):
        execute_chat_request(
            "How?",
            documents=_docs(),
            retriever=lambda question: _docs(),
            client=client,
        )
