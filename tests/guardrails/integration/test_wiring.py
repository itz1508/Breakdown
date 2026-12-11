"""Integration wiring test: the demo ADAPTER end-to-end against the REAL
demo app (`mlflow-e2e/tracing_demo/project/app.py`) with a stubbed model client.

Boundary stubs:
  - mlflow.trace -> no-op BEFORE importing the DEMO app (the demo app's own
    decorators would otherwise create traces when retrieve_docs runs; the
    chat-ai-guard core itself imports NO mlflow at all).
  - app._client.chat.completions.create -> canned completions (zero LLM calls)
Everything else - retrieve_docs routing/scoring, the adapter executor's
prompt construction, the full guard pipeline - runs the real code.

Path configuration: CHAT_AI_GUARD_DEMO_PROJECT_DIR env var overrides the
default `mlflow-e2e/tracing_demo/project` location in this workspace.

Requires openai installed in the session (app.py imports it at module level):
    %pip install openai==3.66.0

Run from a session with the package available:
    import sys
    sys.path.insert(0, "/Workspace/Users/<your-user>/chat-ai-guard/tests/integration")
    import test_wiring; test_wiring.main()

main() returns the failure count (0 = all pass).
"""

import os
import sys
from collections import deque
from importlib import import_module
from pathlib import Path
from types import ModuleType, SimpleNamespace

_ROOT = Path(__file__).resolve().parents[3]
_DEMO_DEFAULT = _ROOT / "mlflow-e2e" / "tracing_demo" / "project"
os.environ.setdefault("CHAT_AI_GUARD_DEMO_PROJECT_DIR", str(_DEMO_DEFAULT))

import mlflow  # noqa: E402

_ORIGINAL_MLFLOW_TRACE = mlflow.trace
_ORIGINAL_MLFLOW_SET_TRACKING_URI = mlflow.set_tracking_uri
_ORIGINAL_MLFLOW_SET_EXPERIMENT = mlflow.set_experiment
_ORIGINAL_MLFLOW_OPENAI = getattr(mlflow, "openai", None)
_ORIGINAL_DATABRICKS = sys.modules.get("databricks")
_ORIGINAL_DATABRICKS_SDK = sys.modules.get("databricks.sdk")
_ORIGINAL_OPENAI = sys.modules.get("openai")


class _NoTrace:
    """No-op stand-in for mlflow.trace: protects the DEMO app's decorators."""

    def __call__(self, fn=None, **kwargs):
        if fn is not None:
            return fn
        return lambda f: f


mlflow.trace = _NoTrace()
mlflow.set_tracking_uri = lambda *a, **k: None
mlflow.openai = SimpleNamespace(autolog=lambda: None)
# The demo app calls mlflow.set_experiment(EXPERIMENT_ID) at module level;
# stub it so importing the app NEVER touches the tracking server or the
# existing experiment (hard requirement for this test round).
mlflow.set_experiment = lambda *a, **k: None

fake_databricks = ModuleType("databricks")
fake_databricks_sdk = ModuleType("databricks.sdk")


class _FakeWorkspaceClient:
    def __init__(self):
        self.config = SimpleNamespace(
            host="https://workspace.example.com",
            authenticate=lambda: {"Authorization": "Bearer test-token"},
        )


fake_databricks_sdk.WorkspaceClient = _FakeWorkspaceClient
sys.modules.setdefault("databricks", fake_databricks)
sys.modules["databricks.sdk"] = fake_databricks_sdk

fake_openai = ModuleType("openai")


class _FakeOpenAI:
    def __init__(self, *args, **kwargs):
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=lambda **kw: None),
        )


class _FakeOpenAIError(Exception):
    pass


fake_openai.OpenAI = _FakeOpenAI
fake_openai.OpenAIError = _FakeOpenAIError
sys.modules["openai"] = fake_openai

from system.guardrails import chat as gm  # noqa: E402                      (core: no mlflow)
from system.guardrails.chat.adapters import demo as demo_adapter  # noqa: E402

app = demo_adapter.load_demo_app()  # real demo app module (env/default path)

mlflow.trace = _ORIGINAL_MLFLOW_TRACE
mlflow.set_tracking_uri = _ORIGINAL_MLFLOW_SET_TRACKING_URI
mlflow.set_experiment = _ORIGINAL_MLFLOW_SET_EXPERIMENT
if _ORIGINAL_MLFLOW_OPENAI is not None:
    mlflow.openai = _ORIGINAL_MLFLOW_OPENAI
else:
    delattr(mlflow, "openai")
if _ORIGINAL_DATABRICKS is not None:
    sys.modules["databricks"] = _ORIGINAL_DATABRICKS
else:
    sys.modules.pop("databricks", None)
if _ORIGINAL_DATABRICKS_SDK is not None:
    sys.modules["databricks.sdk"] = _ORIGINAL_DATABRICKS_SDK
else:
    sys.modules.pop("databricks.sdk", None)
if _ORIGINAL_OPENAI is not None:
    sys.modules["openai"] = _ORIGINAL_OPENAI
else:
    sys.modules["openai"] = import_module("openai")


# ------------------------------------------------------------------
# Canned OpenAI-compatible client
# ------------------------------------------------------------------

CLEAN_ANSWER = ("Use mlflow.openai.autolog() before constructing the client [0], "
                "or the @mlflow.trace decorator for custom spans [1].")
HALLUCINATED_CITATION = "The answer involves the Unity Catalog warehouse setup [2]."

ON_KB_QUESTION = "How do I enable MLflow tracing in Python?"
OFF_KB_QUESTION = "What is the capital of France?"


class _StubCompletions:
    """Canned chat.completions.create(): counts calls, captures messages."""

    def __init__(self, responses):
        self.responses = deque(responses)
        self.calls = 0
        self.last_messages = None

    def create(self, **kwargs):
        self.calls += 1
        self.last_messages = kwargs.get("messages")
        text = self.responses.popleft()

        class _Msg:  content = text
        class _Choice: message = _Msg()
        class _Resp:  choices = [_Choice()]
        return _Resp()


class _StubChat:
    def __init__(self, responses):
        self.completions = _StubCompletions(responses)


class _StubClient:
    def __init__(self, responses):
        self.chat = _StubChat(responses)


def _run(question, responses, config=None):
    """Stub the app's client, run the guarded pipeline via the demo adapter.

    Returns (result, stub, retrieval_calls); the retriever is wrapped with a
    counter to prove retrieval happens EXACTLY once.
    """
    stub = _StubClient(responses)
    app._client = stub
    base_retriever = demo_adapter.make_demo_retriever(app)
    counter = {"retrievals": 0}

    def counting_retriever(q):
        counter["retrievals"] += 1
        return base_retriever(q)

    executor = demo_adapter.make_demo_executor(app)
    r = gm.guarded_answer(question, counting_retriever, executor, config=config)
    return r, stub, counter["retrievals"]


# ------------------------------------------------------------------
# Cases
# ------------------------------------------------------------------

def test_real_retrieval_feeds_guards():
    docs = app.retrieve_docs(ON_KB_QUESTION)
    assert len(docs) == 2, f"expected 2 real chunks (d1+d2), got {len(docs)}"
    pass
def test_on_kb_passes_with_retrieval_exactly_once():
    r, stub, retrievals = _run(ON_KB_QUESTION, [CLEAN_ANSWER])
    assert r.passed and r.text == CLEAN_ANSWER, r.summary()
    assert r.action_taken == "pass_through" and r.tripped_guards == []
    assert retrievals == 1, f"retrieval ran {retrievals}x (must be exactly 1)"
    assert stub.chat.completions.calls == 1
    pass
def test_off_kb_blocks_with_zero_llm_calls():
    r, stub, retrievals = _run(OFF_KB_QUESTION, ["The capital of France is Paris."])
    assert r.blocked_pre_model and r.passed, r.summary()
    assert r.text == gm.ABSTENTION_MESSAGE and r.action_taken == "blocked_pre_model"
    assert stub.chat.completions.calls == 0, "LLM must never be called on empty retrieval"
    assert retrievals == 1
    pass
def test_hallucinated_citation_trips_real_pipeline():
    r, stub, retrievals = _run(ON_KB_QUESTION, [HALLUCINATED_CITATION])
    assert not r.passed and "citation_validity" in r.tripped_guards, r.summary()
    assert r.text == gm.SAFE_FALLBACK and r.action_taken == "fail_safe_substitution"
    assert stub.chat.completions.calls == 1 and retrievals == 1
    pass
def test_executor_prompt_built_from_guard_validated_docs():
    """The model prompt must be built from the exact documents the guards saw."""
    r, stub, retrievals = _run(ON_KB_QUESTION, [CLEAN_ANSWER])
    assert r.passed
    chunks = app.retrieve_docs(ON_KB_QUESTION)  # deterministic demo KB
    user_msg = next(m["content"] for m in stub.chat.completions.last_messages
                    if m["role"] == "user")
    for i, chunk in enumerate(chunks):
        assert f"[{i}] {chunk['page_content']}" in user_msg, \
            f"doc {i} missing from the executor prompt"
    pass
def test_load_demo_app_requires_configured_path():
    """No path configured -> explicit ValueError, never a blind import."""
    saved = os.environ.pop("CHAT_AI_GUARD_DEMO_PROJECT_DIR", None)
    try:
        try:
            demo_adapter.load_demo_app(None)
        except ValueError:
            return
        raise AssertionError("load_demo_app must reject an unconfigured path")
    finally:
        if saved is not None:
            os.environ["CHAT_AI_GUARD_DEMO_PROJECT_DIR"] = saved


# ------------------------------------------------------------------
# Zero-dependency runner
# ------------------------------------------------------------------

def main():
    tests = [
        test_real_retrieval_feeds_guards,
        test_on_kb_passes_with_retrieval_exactly_once,
        test_off_kb_blocks_with_zero_llm_calls,
        test_hallucinated_citation_trips_real_pipeline,
        test_executor_prompt_built_from_guard_validated_docs,
        test_load_demo_app_requires_configured_path,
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
    print("(zero LLM calls: client stubbed; zero traces: demo-app mlflow.trace stubbed)")
    return failures


if __name__ == "__main__":
    import sys

    sys.exit(main())
