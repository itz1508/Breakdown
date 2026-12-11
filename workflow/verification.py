"""Machine-checkable verification outcomes, never pass/failed prose assertions."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

VerificationStatus = Literal[
    "completed",
    "failed",
    "timed_out",
    "error",
    "unauthorized",
]


class CommandResult(BaseModel):
    """Evidence about one actual process execution."""

    model_config = ConfigDict(extra="forbid")

    command: str = Field(min_length=1)
    status: VerificationStatus
    exit_code: int | None
    timed_out: bool
    duration_ms: int = Field(ge=0)
    output: str = ""
    stdout: str = ""
    stderr: str = ""
    error_code: str | None = None

    @property
    def valid(self) -> bool:
        """Only a measured, completed zero exit can be valid."""
        return (
            self.status == "completed"
            and self.exit_code == 0
            and not self.timed_out
            and self.error_code is None
        )


def valid_results(results: list[CommandResult], *, require_commands: bool = True) -> bool:
    """Require every recorded command to have valid execution evidence."""
    if require_commands and not results:
        return False
    return all(result.valid for result in results)
