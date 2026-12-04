"""Breakdown Bot: Independent event-driven agent bot runtime (D40).

Learns the hosting and multi-agent patterns from Claude Agent SDK and Managed Agents:
- Task ingestion: accepts natural tasks ("go research ...", "go plan ...", "implement ...")
- Event streaming: yields typed BotEvents (stage transitions, approvals, tool calls, completions)
- Session persistence: preserves runs and cross-session baseline memory
- Interactive decision routing: surfaces approvals and resumes seamlessly
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator, Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import AwareDatetime, Field
from breakdown.shared.models import (
    BaselineMap,
    RunRecord,
    RunState,
    Settings,
    StrictModel,
)
from breakdown.system.memory import MemoryStore, get_baseline_map
from breakdown.system.runtime.bootstrap import Runtime, build_runtime
from breakdown.system.runtime.engine import WorkflowEngine

class BotEvent(StrictModel):
    """Event emitted during Breakdown Bot execution."""

    event_type: Literal[
        "bot_started",
        "intent_resolved",
        "stage_started",
        "stage_completed",
        "approval_needed",
        "decision_recorded",
        "completed",
        "failed",
        "cancelled",
    ]
    run_id: str
    session_id: str | None = None
    stage_id: str | None = None
    message: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: AwareDatetime = Field(default_factory=lambda: datetime.now(UTC))


class BotRunResult(StrictModel):
    """Terminal or paused outcome of a Breakdown Bot invocation."""

    run_id: str
    session_id: str | None = None
    status: Literal["created", "running", "awaiting_decision", "cancelling", "terminal"]
    current_stage: str | None = None
    pending_approval: str | None = None
    allowed_actions: tuple[str, ...] = ()
    events: tuple[BotEvent, ...] = ()
    report_summary: str = ""


class BreakdownBot:
    """Independent Breakdown Bot runner with event streaming and session management."""

    def __init__(self, runtime: Runtime) -> None:
        self.runtime = runtime
        self.engine: WorkflowEngine = runtime.engine
        self.settings: Settings = runtime.settings
        state_root = (self.settings.target_repo.resolve() / self.settings.state_root).resolve()
        self.memory = MemoryStore(state_root)
        self._sync_runner: asyncio.Runner | None = None
        self._async_mode_used = False
        self._async_loop: asyncio.AbstractEventLoop | None = None

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        offline_demo: bool = False,
        task_text: str = "",
        force_unlock: bool = False,
        agent_types: Mapping[str, Any] | None = None,
    ) -> BreakdownBot:
        """Construct a BreakdownBot synchronously outside an event loop."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("from_settings() cannot run inside an event loop; await afrom_settings() instead")
        if offline_demo:
            from breakdown.system.runtime.demo import OfflineDemoCodingBackend, OfflineDemoRoleBackend

            runtime = build_runtime(
                settings,
                role_backend=OfflineDemoRoleBackend(task_text),
                coding_backend=OfflineDemoCodingBackend(task_text),
                offline_demo=True,
                force_unlock=force_unlock,
                agent_types=agent_types,
            )
        else:
            from breakdown.system.runtime.bootstrap import build_live_backends

            role_backends, coding_backend = build_live_backends(settings)
            runtime = build_runtime(
                settings,
                role_backends=role_backends,
                coding_backend=coding_backend,
                runtime_kind="live_openai",
                force_unlock=force_unlock,
                agent_types=agent_types,
            )
        return cls(runtime)

    @classmethod
    async def afrom_settings(
        cls,
        settings: Settings,
        *,
        offline_demo: bool = False,
        task_text: str = "",
        force_unlock: bool = False,
        agent_types: Mapping[str, Any] | None = None,
    ) -> BreakdownBot:
        """Construct the bot without blocking; release its lock if construction is cancelled."""
        worker = asyncio.create_task(
            asyncio.to_thread(
                cls.from_settings,
                settings,
                offline_demo=offline_demo,
                task_text=task_text,
                force_unlock=force_unlock,
                agent_types=agent_types,
            )
        )
        cancelled = False
        while True:
            try:
                bot = await asyncio.shield(worker)
                break
            except asyncio.CancelledError:
                cancelled = True
            except Exception as exc:
                if cancelled:
                    raise asyncio.CancelledError from exc
                raise

        if cancelled:
            try:
                await bot.aclose()
            finally:
                raise asyncio.CancelledError
        return bot

    def parse_intent(self, task: str) -> dict[str, Any]:
        """Classify user task intent (e.g. 'go research', 'go plan', full workflow)."""
        stripped = task.strip()
        lower = stripped.lower()
        if re.match(r"^(?:go\s+)?research\b", lower):
            mode = "research"
            query = re.sub(r"^(?:go\s+)?research\s*:?\s*", "", stripped, flags=re.IGNORECASE)
        elif re.match(r"^(?:go\s+)?plan\b", lower):
            mode = "plan"
            query = re.sub(r"^(?:go\s+)?plan\s*:?\s*", "", stripped, flags=re.IGNORECASE)
        elif re.match(r"^(?:go\s+)?(?:build|execute|implement)\b", lower):
            mode = "build"
            query = re.sub(r"^(?:go\s+)?(?:build|execute|implement)\s*:?\s*", "", stripped, flags=re.IGNORECASE)
        else:
            mode = "workflow"
            query = stripped
        return {"mode": mode, "query": query or stripped}

    def get_repo_baseline(self, repository_identity: str) -> BaselineMap | None:
        """Inspect cached baseline map synchronously outside an event loop."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("get_repo_baseline() cannot run inside an event loop; await aget_repo_baseline()")
        if self._async_mode_used:
            raise RuntimeError("this bot used async methods; await aget_repo_baseline()")
        return get_baseline_map(self.memory, repository_identity)

    async def aget_repo_baseline(self, repository_identity: str) -> BaselineMap | None:
        """Read cross-session memory without blocking the caller's event loop."""
        self._claim_async_mode()
        return await asyncio.to_thread(get_baseline_map, self.memory, repository_identity)

    def _claim_async_mode(self) -> None:
        if self._sync_runner is not None:
            raise RuntimeError("do not mix sync and async APIs on one bot instance")
        current_loop = asyncio.get_running_loop()
        if self._async_loop is None:
            self._async_loop = current_loop
        elif self._async_loop is not current_loop:
            raise RuntimeError("an async bot instance must stay on its original event loop")
        self._async_mode_used = True

    def _get_sync_runner(self) -> asyncio.Runner:
        """Return the persistent event loop used by synchronous bot adapters."""
        if self._async_mode_used:
            raise RuntimeError("do not mix sync and async APIs on one bot instance")
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("synchronous bot methods cannot run inside an event loop; use their async counterparts")
        if self._sync_runner is None:
            self._sync_runner = asyncio.Runner()
        return self._sync_runner

    def close(self) -> None:
        """Close clients on the same loop used by synchronous bot operations."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("close() cannot run inside an event loop; await aclose() instead")
        if self._async_mode_used:
            raise RuntimeError("this bot used async methods; await aclose() instead")

        runner = self._sync_runner
        if runner is None:
            # No bot operation has claimed an event loop yet; create one only
            # for releasing the unused async clients and runtime lock.
            with asyncio.Runner() as cleanup_runner:
                cleanup_runner.run(self.runtime.aclose())
            return
        try:
            runner.run(self.runtime.aclose())
        finally:
            runner.close()
            self._sync_runner = None

    async def aclose(self) -> None:
        """Asynchronously close resources on the event loop that owns their clients."""
        if self._sync_runner is not None:
            raise RuntimeError("this bot used the synchronous API; call close() outside the event loop")
        current_loop = asyncio.get_running_loop()
        if self._async_loop is not None and self._async_loop is not current_loop:
            raise RuntimeError("aclose() must run on the bot's original event loop")
        await self.runtime.aclose()

    def __enter__(self) -> BreakdownBot:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    async def __aenter__(self) -> BreakdownBot:
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    def run_stream(
        self,
        task: str,
        *,
        user_identity: str = "user",
        session_id: str | None = None,
        run_id: str | None = None,
        auto_approve: bool = False,
    ) -> Iterator[BotEvent]:
        """Synchronous adapter over the async event stream.

        One Runner keeps a single event loop alive for the full stream, including
        auto-approval continuations that may reuse the same async backend client.
        """
        stream = self.astream(
            task,
            user_identity=user_identity,
            session_id=session_id,
            run_id=run_id,
            auto_approve=auto_approve,
        )
        async def next_event() -> tuple[bool, BotEvent | None]:
            try:
                return True, await anext(stream)
            except StopAsyncIteration:
                return False, None

        async def close_stream() -> None:
            await stream.aclose()

        runner = self._get_sync_runner()
        try:
            while True:
                has_event, event = runner.run(next_event())
                if not has_event:
                    break
                assert event is not None
                yield event
        finally:
            runner.run(close_stream())

    async def astream(
        self,
        task: str,
        *,
        user_identity: str = "user",
        session_id: str | None = None,
        run_id: str | None = None,
        auto_approve: bool = False,
    ) -> AsyncIterator[BotEvent]:
        """Asynchronously stream events without blocking the caller's event loop."""
        running_loop = asyncio.get_running_loop()
        if self._sync_runner is None:
            self._claim_async_mode()
        elif self._sync_runner.get_loop() is not running_loop:
            raise RuntimeError("do not mix sync and async APIs on one bot instance")
        intent = self.parse_intent(task)

        if run_id is None:
            record = await self.engine.astart_run(task, user_identity=user_identity, session_id=session_id)
            run_id = record.run_id
            yield BotEvent(
                event_type="bot_started",
                run_id=run_id,
                session_id=session_id,
                message=f"Bot started run {run_id}",
                payload={"task": task, "intent": intent},
            )
            yield BotEvent(
                event_type="intent_resolved",
                run_id=run_id,
                session_id=session_id,
                message=f"Task intent resolved to {intent['mode']}",
                payload=intent,
            )
        else:
            record = await asyncio.to_thread(self.engine._reload, run_id)
            yield BotEvent(
                event_type="bot_started",
                run_id=run_id,
                session_id=session_id,
                message=f"Bot resumed run {run_id}",
                payload={"task": task},
            )

        while record.state is not RunState.TERMINAL:
            current_stage = record.current_stage or "unknown"
            yield BotEvent(
                event_type="stage_started",
                run_id=run_id,
                session_id=session_id,
                stage_id=current_stage,
                message=f"Advancing stage '{current_stage}'",
            )

            record = await self.engine.aadvance(run_id)

            if record.state is RunState.AWAITING_DECISION:
                stage_id = record.current_stage or "unknown"
                stage_def = self.engine.definition.get_stage(stage_id)
                options = tuple(stage_def.options)
                yield BotEvent(
                    event_type="approval_needed",
                    run_id=run_id,
                    session_id=session_id,
                    stage_id=stage_id,
                    message=f"Approval needed for stage '{stage_id}': actions={options}",
                    payload={"stage_id": stage_id, "allowed_actions": options},
                )

                if auto_approve and "approve" in options:
                    record = await self.engine.arecord_decision(
                        run_id,
                        action="approve",
                        user_identity="bot_auto_approve",
                        reason="Automatic approval granted by BreakdownBot",
                    )
                    yield BotEvent(
                        event_type="decision_recorded",
                        run_id=run_id,
                        session_id=session_id,
                        stage_id=stage_id,
                        message=f"Auto-approved stage '{stage_id}'",
                        payload={"action": "approve"},
                    )
                    continue
                break

            yield BotEvent(
                event_type="stage_completed",
                run_id=run_id,
                session_id=session_id,
                stage_id=current_stage,
                message=f"Stage '{current_stage}' finished (run state: {record.state.value})",
                payload={"state": record.state.value, "terminal_outcome": record.terminal_outcome},
            )

        if record.state is RunState.TERMINAL:
            outcome = record.terminal_outcome or "completed"
            if outcome in ("succeeded", "success"):
                yield BotEvent(
                    event_type="completed",
                    run_id=run_id,
                    session_id=session_id,
                    message=f"Run {run_id} completed successfully",
                    payload={"terminal_outcome": outcome},
                )
            elif outcome == "cancelled":
                yield BotEvent(
                    event_type="cancelled",
                    run_id=run_id,
                    session_id=session_id,
                    message=f"Run {run_id} was cancelled",
                    payload={"terminal_outcome": outcome},
                )
            else:
                yield BotEvent(
                    event_type="failed",
                    run_id=run_id,
                    session_id=session_id,
                    message=f"Run {run_id} terminated with outcome: {outcome}",
                    payload={"terminal_outcome": outcome, "reason": record.reason},
                )

    async def arun(
        self,
        task: str,
        *,
        user_identity: str = "user",
        session_id: str | None = None,
        run_id: str | None = None,
        auto_approve: bool = False,
    ) -> BotRunResult:
        """Run asynchronously and return the aggregate BotRunResult."""
        events = [
            event
            async for event in self.astream(
                task,
                user_identity=user_identity,
                session_id=session_id,
                run_id=run_id,
                auto_approve=auto_approve,
            )
        ]
        active_run_id = events[0].run_id if events else (run_id or "unknown")
        record: RunRecord = await asyncio.to_thread(self.engine._reload, active_run_id)

        pending_stage = None
        allowed_actions: tuple[str, ...] = ()
        if record.state is RunState.AWAITING_DECISION and record.current_stage:
            stage_def = self.engine.definition.get_stage(record.current_stage)
            pending_stage = record.current_stage
            allowed_actions = tuple(stage_def.options)

        summary = f"Run {active_run_id} state={record.state.value} outcome={record.terminal_outcome or 'none'}"
        return BotRunResult(
            run_id=active_run_id,
            session_id=session_id,
            status=record.state.value,
            current_stage=record.current_stage,
            pending_approval=pending_stage,
            allowed_actions=allowed_actions,
            events=tuple(events),
            report_summary=summary,
        )

    def run(
        self,
        task: str,
        *,
        user_identity: str = "user",
        session_id: str | None = None,
        run_id: str | None = None,
        auto_approve: bool = False,
    ) -> BotRunResult:
        """Run task and collect all events into a final BotRunResult."""
        events: list[BotEvent] = []
        for event in self.run_stream(
            task,
            user_identity=user_identity,
            session_id=session_id,
            run_id=run_id,
            auto_approve=auto_approve,
        ):
            events.append(event)

        active_run_id = events[0].run_id if events else (run_id or "unknown")
        record: RunRecord = self.engine._reload(active_run_id)

        pending_stage = None
        allowed_actions: tuple[str, ...] = ()
        if record.state is RunState.AWAITING_DECISION and record.current_stage:
            stage_def = self.engine.definition.get_stage(record.current_stage)
            pending_stage = record.current_stage
            allowed_actions = tuple(stage_def.options)

        summary = f"Run {active_run_id} state={record.state.value} outcome={record.terminal_outcome or 'none'}"
        return BotRunResult(
            run_id=active_run_id,
            session_id=session_id,
            status=record.state.value,
            current_stage=record.current_stage,
            pending_approval=pending_stage,
            allowed_actions=allowed_actions,
            events=tuple(events),
            report_summary=summary,
        )

    async def adecide(
        self,
        run_id: str,
        action: str,
        *,
        user_identity: str = "user",
        reason: str = "",
    ) -> RunRecord:
        """Record a decision without blocking the caller's event loop."""
        self._claim_async_mode()
        return await self.engine.arecord_decision(
            run_id,
            action=action,
            user_identity=user_identity,
            reason=reason,
        )

    def decide(
        self,
        run_id: str,
        action: str,
        *,
        user_identity: str = "user",
        reason: str = "",
    ) -> RunRecord:
        """Record decision synchronously outside an active event loop."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise RuntimeError("decide() cannot run inside an event loop; await adecide() instead")
        if self._async_mode_used:
            raise RuntimeError("this bot used async methods; await adecide() instead")
        return self.engine.record_decision(
            run_id,
            action=action,
            user_identity=user_identity,
            reason=reason,
        )
