from __future__ import annotations

import json

from agents.tools import SQLWriteTool, ThinkTool
from agents.workflow.event_store import EventStore
from agents.workflow.session_contracts import SessionContract
from agents.workflow.session_runner import SessionRunner


class FakeProvider:
    def __init__(self, events):
        self.events = events
        self.opened = False
        self.messages = []
        self.tool_results = []

    def open_stream(self):
        async def iterator():
            self.opened = True
            for event in self.events:
                yield event
        return iterator()

    async def stream_ready(self):
        self.opened = True

    async def send_user_message(self, content: str):
        assert self.opened, "stream must be open before user.message"
        self.messages.append(content)

    async def send_tool_result(self, invocation_id: str, result: str, is_error: bool):
        self.tool_results.append((invocation_id, json.loads(result), is_error))


def _contract(tools=frozenset()):
    return SessionContract(session_id="s1", phase="research", expected_version=0, tool_names=tools)


async def test_stream_opens_before_message_and_waits_for_run(tmp_path):
    provider = FakeProvider([
        {"event_id": "e1", "type": "workflow_run.created", "workflow_run_id": "run1"},
        {"event_id": "e2", "type": "session.status_idle", "stop_reason": {"type": "end_turn"}},
        {"event_id": "e3", "type": "workflow_run.status_ended", "workflow_run_id": "run1",
         "result": {"type": "completed"}},
        {"event_id": "e4", "type": "session.status_idle", "stop_reason": {"type": "end_turn"}},
    ])
    runner = SessionRunner(provider, EventStore(tmp_path / "events.db"), {})
    outcome = await runner.run(_contract(), "inspect", idempotency_key="m1")
    assert outcome.status == "provider_completed"
    assert provider.messages == ["inspect"]
    assert [event["event_id"] for event in runner.events.replay("s1")] == ["e1", "e2", "e3", "e4"]


async def test_tool_authorization_and_actual_result_correlation(tmp_path):
    provider = FakeProvider([
        {"event_id": "event-call-1", "type": "agent.custom_tool_use", "name": "think",
         "custom_tool_use_id": "provider-tool-call-1", "input": {"thought": "scratchpad"}},
        {"event_id": "call2", "type": "agent.custom_tool_use", "name": "sql_write",
         "input": {}},
        {"event_id": "end", "type": "session.status_idle", "stop_reason": {"type": "end_turn"}},
    ])
    runner = SessionRunner(
        provider,
        EventStore(tmp_path / "events.db"),
        {"think": ThinkTool(), "sql_write": SQLWriteTool(str(tmp_path / "forbidden.db"))},
    )
    outcome = await runner.run(
        _contract({"think", "sql_write"}), "work", idempotency_key="m1",
    )
    assert outcome.status == "provider_completed"
    assert provider.tool_results[0][0] == "provider-tool-call-1"
    assert provider.tool_results[0][1]["persisted"] is False
    assert provider.tool_results[0][2] is False
    assert provider.tool_results[1][1]["error"]["code"] == "unauthorized"
    assert provider.tool_results[1][2] is True


async def test_idempotent_command_does_not_send_twice(tmp_path):
    provider = FakeProvider([
        {"event_id": "end", "type": "session.status_idle", "stop_reason": {"type": "end_turn"}},
    ])
    runner = SessionRunner(provider, EventStore(tmp_path / "events.db"), {})
    await runner.run(_contract(), "once", idempotency_key="same")
    outcome = await runner.run(_contract(), "once", idempotency_key="same")
    assert outcome.status == "provider_completed"
    assert outcome.reason == "end_turn"
    assert provider.messages == ["once"]


def test_reconnect_rebuilds_open_run_state(tmp_path):
    events = EventStore(tmp_path / "events.db")
    events.append("s1", "e1", "workflow_run.created", {
        "event_id": "e1", "type": "workflow_run.created", "workflow_run_id": "r1",
    })
    events.append("s1", "e1", "workflow_run.created", {
        "event_id": "e1", "type": "workflow_run.created", "workflow_run_id": "r1",
    })
    provider = FakeProvider([])
    runner = SessionRunner(provider, events, {})
    runner.rebuild(_contract())
    assert runner.open_runs == {"r1"}
    events.append("s1", "e2", "workflow_run.status_ended", {
        "event_id": "e2", "type": "workflow_run.status_ended", "workflow_run_id": "r1",
    })
    runner.rebuild(_contract())
    assert runner.open_runs == set()
    assert runner.last_sequence == 3


async def test_open_run_or_error_is_not_success(tmp_path):
    provider = FakeProvider([
        {"event_id": "e1", "type": "workflow_run.created", "workflow_run_id": "r1"},
        {"event_id": "e2", "type": "workflow_run.status_ended", "workflow_run_id": "r1",
         "result": {"type": "completed"}},
        {"event_id": "e3", "type": "session.status_idle",
         "stop_reason": {"type": "retries_exhausted"}},
    ])
    outcome = await SessionRunner(provider, EventStore(tmp_path / "events.db"), {}).run(
        _contract(), "work", idempotency_key="m1",
    )
    assert outcome.status == "failed" and outcome.reason == "retries_exhausted"

    provider.events = [{"event_id": "e1", "type": "workflow_run.created", "workflow_run_id": "r1"}]
    outcome = await SessionRunner(provider, EventStore(tmp_path / "open.db"), {}).run(
        _contract(), "work", idempotency_key="m1",
    )
    assert outcome.status == "incomplete" and outcome.open_run_ids == ["r1"]


async def test_new_event_applies_transition_once(tmp_path):
    provider = FakeProvider([
        {"event_id": "e1", "type": "workflow_run.created", "workflow_run_id": "r1"},
        {"event_id": "e2", "type": "workflow_run.status_ended", "workflow_run_id": "r1",
         "result": {"type": "completed"}},
        {"event_id": "e3", "type": "session.status_idle", "stop_reason": {"type": "end_turn"}},
    ])
    runner = SessionRunner(provider, EventStore(tmp_path / "events.db"), {})
    applied = []
    original = runner._apply
    def record(event):
        applied.append(event.event_id)
        original(event)
    runner._apply = record
    outcome = await runner.run(_contract(), "work", idempotency_key="m1")
    assert outcome.status == "provider_completed"
    assert applied == ["e1", "e2", "e3"]



async def test_idempotent_replay_returns_saved_outcome_and_contract_mismatch(tmp_path):
    store = EventStore(tmp_path / "events.db")
    provider = FakeProvider([
        {"event_id": "end", "type": "session.status_idle", "stop_reason": {"type": "end_turn"}},
    ])
    runner = SessionRunner(provider, store, {})
    first = await runner.run(_contract(), "once", idempotency_key="same")
    second = await runner.run(_contract(), "once", idempotency_key="same")
    assert first == second
    assert provider.messages == ["once"]
    assert store.get_outcome("s1", "same") == first.model_dump(mode="json")
    other = SessionContract(session_id="s1", phase="different", expected_version=0)
    import pytest
    with pytest.raises(ValueError, match="different session contract"):
        await runner.run(other, "once", idempotency_key="same")
    with pytest.raises(ValueError, match="different command"):
        await runner.run(_contract(), "different", idempotency_key="same")


async def test_incomplete_attempt_is_not_returned_as_success(tmp_path):
    provider = FakeProvider([
        {"event_id": "e1", "type": "workflow_run.created", "workflow_run_id": "r1"},
    ])
    runner = SessionRunner(provider, EventStore(tmp_path / "events.db"), {})
    first = await runner.run(_contract(), "work", idempotency_key="m1")
    assert first.status == "incomplete"
    second = await runner.run(_contract(), "work", idempotency_key="m1")
    assert second.status == "incomplete"
    assert provider.messages == ["work"]


async def test_requires_action_with_no_open_runs_returns_provider_completed(tmp_path):
    # gpt-oss-120b sends requires_action after tool results are dispatched.
    # Without open workflow runs this is the terminal state for the turn;
    # the runner must return instead of waiting forever.
    provider = FakeProvider([
        {"event_id": "tc1", "type": "agent.custom_tool_use", "name": "think",
         "custom_tool_use_id": "cid-1", "input": {"thought": "reasoning"}},
        {"event_id": "idle1", "type": "session.status_idle",
         "stop_reason": {"type": "requires_action"}},
    ])
    runner = SessionRunner(
        provider,
        EventStore(tmp_path / "events.db"),
        {"think": ThinkTool()},
    )
    outcome = await runner.run(_contract({"think"}), "work", idempotency_key="k1")
    assert outcome.status == "provider_completed"
    assert outcome.reason == "requires_action"
    assert provider.tool_results[0][0] == "cid-1"


def test_duplicate_event_cannot_rewind_sequence(tmp_path):
    events = EventStore(tmp_path / "events.db")
    runner = SessionRunner(FakeProvider([]), events, {})
    import asyncio
    event = {
        "event_id": "e2", "type": "workflow_run.created", "workflow_run_id": "r1",
    }
    asyncio.run(runner._process_event(_contract(), event))
    first = runner.last_sequence
    assert runner.open_runs == {"r1"}
    duplicate = asyncio.run(runner._process_event(_contract(), event))
    assert duplicate is None
    assert runner.last_sequence == first
    assert runner.open_runs == {"r1"}
    runner.rebuild(_contract())
    assert runner.last_sequence == first
    assert runner.open_runs == {"r1"}

