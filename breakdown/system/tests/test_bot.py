"""Tests for BreakdownBot independent bot runtime and CLI (D40)."""

from __future__ import annotations

from pathlib import Path

import pytest
from breakdown.shared.models import Settings
from breakdown.system.runtime.bot import BreakdownBot

@pytest.fixture
def test_repo(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    (src / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    return tmp_path


def test_bot_parse_intent(test_repo: Path) -> None:
    bot = BreakdownBot.from_settings(Settings(target_repo=test_repo), offline_demo=True)

    r1 = bot.parse_intent("go research vector search index")
    assert r1["mode"] == "research"
    assert r1["query"] == "vector search index"

    r2 = bot.parse_intent("research how to configure cache")
    assert r2["mode"] == "research"
    assert r2["query"] == "how to configure cache"

    r3 = bot.parse_intent("go plan migration of database")
    assert r3["mode"] == "plan"
    assert r3["query"] == "migration of database"

    r4 = bot.parse_intent("implement subtract function")
    assert r4["mode"] == "build"
    assert r4["query"] == "subtract function"

    r5 = bot.parse_intent("Add divide function with unit tests")
    assert r5["mode"] == "workflow"
    assert r5["query"] == "Add divide function with unit tests"
    bot.close()


async def test_afrom_settings_releases_lock_when_cancelled(test_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    import threading

    original_from_settings = BreakdownBot.from_settings
    started = threading.Event()
    release = threading.Event()

    def delayed_from_settings(cls, settings, **kwargs):
        started.set()
        release.wait()
        return original_from_settings(settings, **kwargs)

    monkeypatch.setattr(BreakdownBot, "from_settings", classmethod(delayed_from_settings))
    settings = Settings(target_repo=test_repo)
    lock_path = (test_repo / settings.state_root).resolve() / "lock"
    task = asyncio.create_task(BreakdownBot.afrom_settings(settings, offline_demo=True))
    assert await asyncio.to_thread(started.wait, 1.0)
    task.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not lock_path.exists()

async def test_astart_run_terminalizes_run_when_cancelled(test_repo: Path) -> None:
    import asyncio
    import threading
    from breakdown.shared.models import RunState

    bot = await BreakdownBot.afrom_settings(Settings(target_repo=test_repo), offline_demo=True)
    original_start = bot.engine.start_run
    started = threading.Event()
    release = threading.Event()

    def delayed_start(*args, **kwargs):
        started.set()
        release.wait()
        return original_start(*args, **kwargs)

    bot.engine.start_run = delayed_start  # type: ignore[method-assign]
    try:
        task = asyncio.create_task(bot.engine.astart_run("request", user_identity="test"))
        assert await asyncio.to_thread(started.wait, 1.0)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        run_ids = bot.engine.stores.runs.list_runs()
        assert len(run_ids) == 1
        stored = bot.engine.stores.runs.load(run_ids[0])
        assert stored is not None
        assert stored[1].state is RunState.TERMINAL
        assert stored[1].terminal_outcome == "cancelled"
    finally:
        release.set()
        await bot.aclose()

async def test_bot_astream_uses_async_engine(test_repo: Path) -> None:
    bot = await BreakdownBot.afrom_settings(Settings(target_repo=test_repo), offline_demo=True)

    def reject_sync_advance(run_id: str):
        raise AssertionError("async stream must use WorkflowEngine.aadvance()")

    bot.engine.advance = reject_sync_advance  # type: ignore[method-assign]
    try:
        events = [
            event
            async for event in bot.astream("go research subtract function", auto_approve=False)
        ]
    finally:
        await bot.aclose()

    event_types = [event.event_type for event in events]
    assert "bot_started" in event_types
    assert "intent_resolved" in event_types
    assert "stage_started" in event_types
    assert "approval_needed" in event_types


async def test_bot_async_auto_approval_uses_async_decision(test_repo: Path) -> None:
    bot = await BreakdownBot.afrom_settings(Settings(target_repo=test_repo), offline_demo=True)
    original_arecord = bot.engine.arecord_decision
    async_calls = 0

    async def observe_async_decision(*args, **kwargs):
        nonlocal async_calls
        async_calls += 1
        return await original_arecord(*args, **kwargs)

    bot.engine.arecord_decision = observe_async_decision  # type: ignore[method-assign]
    try:
        events = [
            event
            async for event in bot.astream("Add subtract to calc.py", auto_approve=True)
        ]
    finally:
        await bot.aclose()

    event_types = [event.event_type for event in events]
    assert async_calls == 2
    assert "decision_recorded" in event_types
    assert event_types[-1] == "completed"


async def test_sync_engine_entrypoints_reject_active_event_loop(test_repo: Path) -> None:
    bot = await BreakdownBot.afrom_settings(Settings(target_repo=test_repo), offline_demo=True)
    try:
        with pytest.raises(RuntimeError, match="start_run.*event loop"):
            bot.engine.start_run("request", user_identity="test")
        with pytest.raises(RuntimeError, match="advance.*event loop"):
            bot.engine.advance("run-unused")
        with pytest.raises(RuntimeError, match="record_decision.*event loop"):
            bot.engine.record_decision("run-unused", "approve", user_identity="test")
        with pytest.raises(RuntimeError, match="cancel.*event loop"):
            bot.engine.cancel("run-unused", reason="test")
    finally:
        await bot.aclose()


async def test_bot_arun_returns_aggregate_result(test_repo: Path) -> None:
    bot = await BreakdownBot.afrom_settings(Settings(target_repo=test_repo), offline_demo=True)
    try:
        result = await bot.arun("go research subtract function", auto_approve=False)
    finally:
        await bot.aclose()

    assert result.status == "awaiting_decision"
    assert result.pending_approval == "research_approval"
    assert any(event.event_type == "approval_needed" for event in result.events)


def test_bot_run_pause_at_approval(test_repo: Path) -> None:
    settings = Settings(target_repo=test_repo)
    bot = BreakdownBot.from_settings(settings, offline_demo=True)

    result = bot.run("go research subtract function", auto_approve=False)
    assert result.status == "awaiting_decision"
    assert result.pending_approval == "research_approval"
    assert "approve" in result.allowed_actions

    # Verify event trail
    event_types = [e.event_type for e in result.events]
    assert "bot_started" in event_types
    assert "intent_resolved" in event_types
    assert "stage_started" in event_types
    assert "approval_needed" in event_types
    bot.close()


def test_live_bot_from_settings_marks_live_runtime(test_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from breakdown.system.runtime import bootstrap as bootstrap_module
    from breakdown.system.runtime.demo import OfflineDemoCodingBackend, OfflineDemoRoleBackend

    monkeypatch.setattr(
        bootstrap_module,
        "build_live_backends",
        lambda settings: ({"auditor": OfflineDemoRoleBackend("live test")}, OfflineDemoCodingBackend("live test")),
    )
    bot = BreakdownBot.from_settings(Settings(target_repo=test_repo), offline_demo=False)
    try:
        assert bot.engine.runtime_kind == "live_openai"
        with pytest.raises(RuntimeError, match="live runtimes must use await aadvance"):
            bot.engine.advance("unused-run")
    finally:
        bot.close()


def test_bot_close_before_live_execution_uses_cleanup_loop(test_repo: Path) -> None:
    bot = BreakdownBot.from_settings(Settings(target_repo=test_repo), offline_demo=True)
    bot.engine.runtime_kind = "live_openai"

    # No request has used the async client yet, so close owns a one-shot cleanup loop.
    bot.close()
    assert not (test_repo / Settings(target_repo=test_repo).state_root / "lock").exists()


def test_bot_sync_runner_reused_across_resume(test_repo: Path) -> None:
    bot = BreakdownBot.from_settings(Settings(target_repo=test_repo), offline_demo=True)
    try:
        paused = bot.run("Add subtract to calc.py", auto_approve=False)
        runner = bot._sync_runner
        assert runner is not None
        assert paused.status == "awaiting_decision"

        bot.decide(paused.run_id, "approve")
        completed = bot.run(
            "continue the approved request",
            run_id=paused.run_id,
            auto_approve=True,
        )

        assert bot._sync_runner is runner
        assert completed.status == "terminal"
    finally:
        bot.close()


def test_async_bot_cannot_move_between_event_loops(test_repo: Path) -> None:
    import asyncio

    bot = BreakdownBot.from_settings(Settings(target_repo=test_repo), offline_demo=True)

    async def use_and_close() -> None:
        assert await bot.aget_repo_baseline("missing-repository") is None
        await bot.aclose()

    asyncio.run(use_and_close())

    async def reuse_on_another_loop() -> None:
        with pytest.raises(RuntimeError, match="original event loop"):
            await bot.aget_repo_baseline("missing-repository")

    asyncio.run(reuse_on_another_loop())


def test_live_engine_requires_async_progression(test_repo: Path) -> None:
    bot = BreakdownBot.from_settings(Settings(target_repo=test_repo), offline_demo=True)
    bot.engine.runtime_kind = "live_openai"
    try:
        with pytest.raises(RuntimeError, match="live runtimes must use await aadvance"):
            bot.engine.advance("run-unused")
    finally:
        bot.close()


def test_bot_run_auto_approve_full_cycle(test_repo: Path) -> None:
    settings = Settings(target_repo=test_repo)
    bot = BreakdownBot.from_settings(settings, offline_demo=True)

    events = list(bot.run_stream("Add subtract to calc.py", auto_approve=True))
    event_types = [e.event_type for e in events]

    assert "bot_started" in event_types
    assert "intent_resolved" in event_types
    assert "approval_needed" in event_types
    assert "decision_recorded" in event_types
    assert "completed" in event_types

    final_event = events[-1]
    assert final_event.event_type == "completed"
    assert final_event.payload.get("terminal_outcome") in ("success", "succeeded")
    bot.close()


def test_bot_cli_stream(test_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from breakdown.__main__ import main

    exit_code = main(
        [
            "bot",
            "go research vector search",
            "--target",
            str(test_repo),
            "--offline-demo",
            "--stream",
        ]
    )
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "[bot_started]" in captured.out
    assert "[intent_resolved]" in captured.out
    assert "[approval_needed]" in captured.out


def test_bot_decide_cancel_transitions_to_terminal(test_repo: Path) -> None:
    from breakdown.shared.models import RunState

    settings = Settings(target_repo=test_repo)
    bot = BreakdownBot.from_settings(settings, offline_demo=True)

    result = bot.run("go research subtract function", auto_approve=False)
    assert result.status == "awaiting_decision"

    record = bot.decide(result.run_id, "cancel", reason="user cancelled via bot")
    assert record.state == RunState.TERMINAL
    assert record.terminal_outcome == "cancelled"
    bot.close()


def test_bot_persists_and_retrieves_repo_baseline(test_repo: Path) -> None:
    settings = Settings(target_repo=test_repo)
    bot = BreakdownBot.from_settings(settings, offline_demo=True)

    # Execute run to terminal completion
    result = bot.run("implement subtract in calc.py", auto_approve=True)
    assert result.status == "terminal"

    # Inspect cross-session memory for the repository baseline
    mem_docs = bot.memory.list("baselines/")
    assert len(mem_docs) >= 1
    assert mem_docs[0].path.startswith("baselines/")

    # Retrieve baseline map using bot helper
    repo_id = mem_docs[0].path.removeprefix("baselines/").removesuffix(".json")
    baseline = bot.get_repo_baseline(repo_id)
    assert baseline is not None
    assert len(baseline.entries) >= 1
    bot.close()
