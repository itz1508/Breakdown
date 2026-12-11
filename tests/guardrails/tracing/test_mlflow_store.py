"""REAL MLflow integration tests for runtime and compatibility trace paths.

The only suite that exercises the actual mlflow tracing API: creates a
temporary local tracking store (file:// tempdir) and an experiment THERE,
runs the observer through pass/blocked/error requests, then reads the
traces back with MlflowClient().search_traces(flush=True) and asserts:
trace name, exactly one CHAIN root per trace, TOOL spans parented to
that root, sanitized span payloads, root outputs recording the action or
error_code, and no leaked observer request state. The Databricks
experiment and the Unity Catalog trace table are NEVER touched; the
ambient tracking URI is restored in a finally block.

Run standalone (in-process):  python tests/tracing/test_mlflow_store.py
main() returns the failure count (0 = all pass).
"""

import json
import os
import sys
import tempfile
from pathlib import Path

import mlflow
import pytest
from mlflow.tracking import MlflowClient

from observability.guard_integrations import ActiveTraceMlflowGuardObserver
from system.guardrails import chat as gm
from system.guardrails.chat.integrations.mlflow import MlflowGuardObserver
from system.integration.databricks.chat_inference import (
    ChatInferenceClient,
    ChatInferenceSettings,
)

SECRET_QUESTION = "SECRET QUESTION TEXT"
SECRET_ANSWER = "SECRET RESPONSE TEXT [0]"
SECRET_DOC = "SECRET DOCUMENT CONTENT"
DOCS = (gm.RetrievedDocument(content=SECRET_DOC, doc_id="kb://d1"),)

pytestmark = [
    pytest.mark.filterwarnings("ignore:codecs.open\\(\\) is deprecated:DeprecationWarning"),
    pytest.mark.filterwarnings(
        "ignore:MlflowGuardObserver is deprecated compatibility-only behavior:DeprecationWarning"
    ),
]


def _run_all_paths(observer):
    r1 = gm.guarded_answer(SECRET_QUESTION, lambda q: DOCS,
                           lambda q, d: SECRET_ANSWER, observer=observer)
    assert r1.passed
    r2 = gm.guarded_answer(SECRET_QUESTION, lambda q: (),
                           lambda q, d: SECRET_ANSWER, observer=observer)
    assert r2.blocked_pre_model

    def boom(question, documents):
        raise RuntimeError("secret boom detail")

    try:
        gm.guarded_answer(SECRET_QUESTION, lambda q: DOCS, boom,
                          observer=observer)
        raise AssertionError("executor error swallowed")
    except gm.GuardExecutionError:
        pass


def _fake_chat_inference_client(reply: str = SECRET_ANSWER):
    class FakeChatInferenceClient(ChatInferenceClient):
        pass

    fake = FakeChatInferenceClient(
        ChatInferenceSettings(api_key="sk-fake", model="demo-model", base_url=None),
        openai_client=object(),
    )
    fake.ask = lambda prompt, **kwargs: reply  # type: ignore[method-assign]
    return fake


def test_local_store_trace_lifecycle():
    old_uri = mlflow.get_tracking_uri()
    old_allow = os.environ.get("MLFLOW_ALLOW_FILE_STORE")
    tmp = tempfile.mkdtemp(prefix="cag_mlflow_store_")
    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    mlflow.set_tracking_uri(Path(tmp).as_uri())
    try:
        exp_id = mlflow.create_experiment("chat-ai-guard-local-tracing-test")
        obs = MlflowGuardObserver(experiment_id=exp_id)
        _run_all_paths(obs)
        assert obs._active == {}, obs._active  # no leaked request state

        traces = MlflowClient().search_traces(locations=[exp_id], flush=True)
        assert len(traces) == 3, len(traces)
        dump = ""
        root_outputs = []
        for t in traces:
            root = [s for s in t.data.spans if s.parent_id in (None, "")]
            assert len(root) == 1, "exactly one CHAIN root per trace"
            root = root[0]
            assert root.name == "guarded_answer"
            assert str(root.span_type).endswith("CHAIN")
            assert set(root.inputs) <= {"question_ref", "doc_count"}
            kids = [s for s in t.data.spans if s.parent_id not in (None, "")]
            assert kids, "TOOL spans must exist under the root"
            for s in kids:
                assert s.parent_id == root.span_id
                assert str(s.span_type).endswith("TOOL")
            for s in t.data.spans:
                dump += json.dumps({"name": s.name, "in": s.inputs,
                                    "out": s.outputs}, default=str)
            root_outputs.append(json.dumps(root.outputs, default=str))
        for secret in (SECRET_QUESTION, SECRET_ANSWER, SECRET_DOC,
                       "secret boom detail"):
            assert secret not in dump, secret
        assert any('"action": "pass_through"' in r for r in root_outputs)
        assert any('"action": "blocked_pre_model"' in r for r in root_outputs)
        assert any('"error_code": "RuntimeError"' in r for r in root_outputs)
    finally:
        mlflow.set_tracking_uri(old_uri)
        if old_allow is None:
            os.environ.pop("MLFLOW_ALLOW_FILE_STORE", None)
        else:
            os.environ["MLFLOW_ALLOW_FILE_STORE"] = old_allow


def test_unknown_request_ref_is_noop_against_real_store():
    old_uri = mlflow.get_tracking_uri()
    old_allow = os.environ.get("MLFLOW_ALLOW_FILE_STORE")
    tmp = tempfile.mkdtemp(prefix="cag_mlflow_store_")
    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    mlflow.set_tracking_uri(Path(tmp).as_uri())
    try:
        exp_id = mlflow.create_experiment("chat-ai-guard-local-tracing-test")
        obs = MlflowGuardObserver(experiment_id=exp_id)
        # closing hooks for an unknown request id must do nothing
        obs.on_action("no-such-ref", "pass_through", 1)
        obs.on_error("no-such-ref", "RuntimeError")
        obs.on_attempt("no-such-ref", 1, 3)   # no active trace -> no-op
        assert obs._active == {}
        traces = MlflowClient().search_traces(locations=[exp_id], flush=True)
        assert len(traces) == 0, traces
    finally:
        mlflow.set_tracking_uri(old_uri)
        if old_allow is None:
            os.environ.pop("MLFLOW_ALLOW_FILE_STORE", None)
        else:
            os.environ["MLFLOW_ALLOW_FILE_STORE"] = old_allow


def test_active_trace_observer_attaches_to_existing_root():
    old_uri = mlflow.get_tracking_uri()
    old_allow = os.environ.get("MLFLOW_ALLOW_FILE_STORE")
    tmp = tempfile.mkdtemp(prefix="cag_active_mlflow_store_")
    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    mlflow.set_tracking_uri(Path(tmp).as_uri())
    try:
        exp_id = mlflow.create_experiment("chat-ai-guard-active-tracing-test")
        mlflow.set_experiment(experiment_id=exp_id)
        obs = ActiveTraceMlflowGuardObserver()
        with mlflow.start_span(name="application_root") as root:
            result = gm.guarded_answer(
                SECRET_QUESTION,
                lambda q: DOCS,
                lambda q, d: SECRET_ANSWER,
                observer=obs,
            )
            assert result.passed
            assert root.span_id
        mlflow.flush_trace_async_logging()
        traces = MlflowClient().search_traces(locations=[exp_id], flush=True)
        assert len(traces) == 1, len(traces)
        trace = traces[0]
        roots = [span for span in trace.data.spans if span.parent_id in (None, "")]
        assert len(roots) == 1
        root = roots[0]
        assert root.name == "application_root"
        children = [span for span in trace.data.spans if span.parent_id == root.span_id]
        assert {span.name for span in children} == {"guard_attempt", "guard_checks"}
        dump = "".join(
            json.dumps({"name": span.name, "in": span.inputs, "out": span.outputs}, default=str)
            for span in trace.data.spans
        )
        for secret in (SECRET_QUESTION, SECRET_ANSWER, SECRET_DOC):
            assert secret not in dump, secret
    finally:
        mlflow.set_tracking_uri(old_uri)
        if old_allow is None:
            os.environ.pop("MLFLOW_ALLOW_FILE_STORE", None)
        else:
            os.environ["MLFLOW_ALLOW_FILE_STORE"] = old_allow


def test_execute_chat_request_guarded_tracing_uses_one_root():
    old_uri = mlflow.get_tracking_uri()
    old_allow = os.environ.get("MLFLOW_ALLOW_FILE_STORE")
    tmp = tempfile.mkdtemp(prefix="cag_execute_mlflow_store_")
    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    mlflow.set_tracking_uri(Path(tmp).as_uri())
    try:
        exp_id = mlflow.create_experiment("chat-ai-guard-execute-tracing-test")
        mlflow.set_experiment(experiment_id=exp_id)
        result = gm.execute_chat_request(
            SECRET_QUESTION,
            documents=DOCS,
            client=_fake_chat_inference_client(),
            guard_config=gm.GuardConfig(),
            tracing=gm.TracingConfig(enabled=True, configure_mlflow=False),
        )
        assert result.text == SECRET_ANSWER
        assert result.guards_active is True
        assert result.tracing_active is True
        assert result.guard_action == "pass_through"
        mlflow.flush_trace_async_logging()
        traces = MlflowClient().search_traces(locations=[exp_id], flush=True)
        assert len(traces) == 1, len(traces)
        trace = traces[0]
        roots = [span for span in trace.data.spans if span.parent_id in (None, "")]
        assert len(roots) == 1
        root = roots[0]
        assert root.name == "execute_chat_request"
        children = [span for span in trace.data.spans if span.parent_id == root.span_id]
        assert {span.name for span in children} == {"guard_attempt", "guard_checks"}
        dump = "".join(
            json.dumps({"name": span.name, "in": span.inputs, "out": span.outputs}, default=str)
            for span in trace.data.spans
        )
        for secret in (SECRET_QUESTION, SECRET_ANSWER, SECRET_DOC):
            assert secret not in dump, secret
    finally:
        mlflow.set_tracking_uri(old_uri)
        if old_allow is None:
            os.environ.pop("MLFLOW_ALLOW_FILE_STORE", None)
        else:
            os.environ["MLFLOW_ALLOW_FILE_STORE"] = old_allow

# ------------------------------------------------------------------
# Zero-dependency runner
# ------------------------------------------------------------------

def main():
    tests = [
        test_local_store_trace_lifecycle,
        test_unknown_request_ref_is_noop_against_real_store,
        test_active_trace_observer_attaches_to_existing_root,
        test_execute_chat_request_guarded_tracing_uses_one_root,
    ]
    failures = 0
    for t in tests:
        try:
            note = t()
            print(f"PASS  {t.__name__}: {note}")
        except AssertionError as e:
            failures += 1
            print(f"FAIL  {t.__name__}: {e}")
        except Exception as e:
            failures += 1
            print(f"ERROR {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failures}/{len(tests)} passed")
    print("(local file store only: no Databricks experiment, no UC traces)")
    return failures


if __name__ == "__main__":
    sys.exit(main())
