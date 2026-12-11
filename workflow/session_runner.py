"""Stream-first provider session runner; Breakdown remains the workflow authority."""

from __future__ import annotations

import inspect
import json
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any, Protocol

from agents.tools.base import Tool

from .event_store import EventStore
from .session_contracts import SessionContract, SessionEvent, SessionOutcome


class ProviderSession(Protocol):
    def open_stream(self) -> AsyncIterator[dict[str, Any]]: ...
    async def stream_ready(self) -> None: ...
    async def send_user_message(self, content: str) -> None: ...
    async def send_tool_result(self, invocation_id: str, result: str,
                               is_error: bool) -> None: ...


class SessionRunner:
    """Open the stream before the first message and validate every client tool request."""

    def __init__(self, provider: ProviderSession, events: EventStore,
                 tools: dict[str, Tool], *, max_events: int = 10_000) -> None:
        if max_events < 1:
            raise ValueError("max_events must be positive")
        self.provider = provider
        self.events = events
        self.tools = tools
        self.max_events = max_events
        self.open_runs: set[str] = set()
        self.phase_names: dict[tuple[str, str], str] = {}
        self.last_sequence = 0
        self._appended_event_ids: set[str] = set()

    def _append(self, contract: SessionContract, payload: dict[str, Any]) -> SessionEvent:
        event = SessionEvent.model_validate(payload)
        sequence, inserted = self.events.append(
            contract.session_id, event.event_id, event.type, payload,
        )
        self.last_sequence = max(self.last_sequence, sequence)
        if inserted:
            self._appended_event_ids.add(event.event_id)
        return event

    def rebuild(self, contract: SessionContract) -> None:
        """Rebuild missed run state from the journal before reconnecting a live stream."""
        cursor = self.last_sequence
        while True:
            batch = self.events.replay(contract.session_id, cursor)
            if not batch:
                break
            for payload in batch:
                event = SessionEvent.model_validate(payload)
                self._apply(event)
                cursor = payload["sequence"]
                self.last_sequence = max(self.last_sequence, cursor)
            if len(batch) < 500:
                break

    def _apply(self, event: SessionEvent) -> None:
        if event.type == "workflow_run.created" and event.workflow_run_id:
            self.open_runs.add(event.workflow_run_id)
        elif event.type == "workflow_run.status_ended" and event.workflow_run_id:
            self.open_runs.discard(event.workflow_run_id)
        elif event.type == "session.status_idle" and not self.open_runs:
            reason = self._stop_reason(event)
            if reason == "end_turn":
                self._idle = True

    @staticmethod
    def _stop_reason(event: SessionEvent) -> str:
        if isinstance(event.stop_reason, dict):
            return str(event.stop_reason.get("type", "unknown"))
        return event.stop_reason or "unknown"

    async def _tool(self, contract: SessionContract, event: SessionEvent) -> None:
        invocation_id = event.custom_tool_use_id or event.event_id
        tool = self.tools.get(event.name or "")
        if (
            event.name in {"sql_write", "code_execution"}
            or event.name not in contract.tool_names
            or tool is None
            or getattr(tool, "model_allowed", True) is False
        ):
            await self.provider.send_tool_result(
                invocation_id,
                json.dumps({
                    "error": {"code": "unauthorized", "message": "tool is not authorized"},
                }),
                True,
            )
            return
        try:
            result = tool.execute(**event.input)
            if inspect.isawaitable(result):
                result = await result
            if not isinstance(result, str):
                raise TypeError("tool result must be serialized text")
            failed = False
            with suppress(json.JSONDecodeError):
                failed = "error" in json.loads(result)
            await self.provider.send_tool_result(invocation_id, result, failed)
        except Exception:
            await self.provider.send_tool_result(
                invocation_id,
                json.dumps({
                    "error": {"code": "execution_failed", "message": "tool execution failed"},
                }),
                True,
            )

    async def _process_event(self, contract: SessionContract,
                             payload: dict[str, Any]) -> SessionEvent | None:
        event = self._append(contract, payload)
        if event.event_id not in self._appended_event_ids:
            return None
        self._appended_event_ids.discard(event.event_id)
        self._apply(event)
        return event

    async def run(self, contract: SessionContract, user_message: str, *,
                  idempotency_key: str) -> SessionOutcome:
        if not user_message.strip():
            raise ValueError("user_message must be non-empty")
        self._idle = False
        if not idempotency_key.strip():
            raise ValueError("idempotency_key must be non-empty")
        if not self.events.record_command(
            contract.session_id,
            idempotency_key,
            {"message": user_message},
            contract.fingerprint(),
        ):
            self.rebuild(contract)
            previous = self.events.get_outcome(contract.session_id, idempotency_key)
            if previous is not None:
                return SessionOutcome.model_validate(previous)
            return self._outcome(
                contract,
                "incomplete",
                "an identical earlier attempt has no terminal outcome; inspect and resume it",
                idempotency_key,
            )
        self.rebuild(contract)
        # Provider streams deliver only subsequent events. Opening first prevents loss.
        stream = self.provider.open_stream()
        # Async iterators are lazy: wait for the adapter to confirm that its stream
        # subscription is actually active, rather than relying on generator creation.
        await self.provider.stream_ready()
        await self.provider.send_user_message(user_message)
        count = 0
        async for payload in stream:
            event = await self._process_event(contract, payload)
            if event is None:
                continue
            count += 1
            if count > self.max_events:
                return self._outcome(contract, "failed", "event limit exceeded", idempotency_key)
            if event.type == "workflow_run.created":
                for phase in getattr(event, "phases", []):
                    if event.workflow_run_id and isinstance(phase, dict):
                        self.phase_names[event.workflow_run_id, phase.get("id", "")] = phase.get(
                            "name", ""
                        )
            if event.type in {"agent.custom_tool_use", "agent.tool_use", "agent.mcp_tool_use"}:
                await self._tool(contract, event)
            elif event.type == "session.status_terminated":
                return self._outcome(
                    contract, "terminated", "provider terminated the session", idempotency_key,
                )
            elif event.type == "session.status_idle":
                reason = self._stop_reason(event)
                if not self.open_runs and reason in {"end_turn", "requires_action"}:
                    # This is a provider turn result, not independent proof of task success.
                    return self._outcome(contract, "provider_completed", reason, idempotency_key)
                if reason not in {"end_turn", "requires_action"}:
                    return self._outcome(contract, "failed", reason, idempotency_key)
        if self.open_runs:
            return self._outcome(
                contract, "incomplete", "stream closed with open runs", idempotency_key,
            )
        return self._outcome(
            contract, "incomplete", "stream closed before end_turn", idempotency_key,
        )

    def _outcome(self, contract: SessionContract, status: str, reason: str,
                 idempotency_key: str) -> SessionOutcome:
        outcome = SessionOutcome(
            session_id=contract.session_id,
            status=status,
            open_run_ids=sorted(self.open_runs),
            last_sequence=self.last_sequence,
            reason=reason,
        )
        self.events.save_outcome(
            contract.session_id, idempotency_key, outcome.model_dump(mode="json"),
        )
        return outcome
