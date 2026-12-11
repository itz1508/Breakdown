"""Application-owned contracts for provider-neutral streaming session execution."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SessionContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1)
    phase: str = Field(min_length=1)
    expected_version: int = Field(ge=0)
    tool_names: frozenset[str] = Field(default_factory=frozenset)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("session_id", "phase")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("session identifiers cannot be blank")
        return value

    def fingerprint(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude={"metadata"})


class SessionEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    event_id: str = Field(min_length=1)
    sequence: int = 0
    type: str = Field(min_length=1)
    workflow_run_id: str | None = None
    workflow_run_phase_id: str | None = None
    result: dict[str, Any] | None = None
    stop_reason: dict[str, Any] | str | None = None
    name: str | None = None
    custom_tool_use_id: str | None = None
    input: dict[str, Any] = Field(default_factory=dict)


class SessionOutcome(BaseModel):
    session_id: str
    status: str
    open_run_ids: list[str]
    last_sequence: int
    reason: str
