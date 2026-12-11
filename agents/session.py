"""Bounded process execution with real exit codes and structured results.

Each command is an argv sequence supplied by the application and measured by the OS.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Self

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
        return (
            self.status == "completed"
            and self.exit_code == 0
            and not self.timed_out
            and self.error_code is None
        )


def valid_results(results: list[CommandResult], *, require_commands: bool = True) -> bool:
    if require_commands and not results:
        return False
    return all(result.valid for result in results)


def run_command(
    argv: Sequence[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: float,
    max_output_chars: int = 16_000,
) -> CommandResult:
    """Execute one argv command and capture actual exit evidence."""
    if isinstance(argv, (str, bytes)) or not argv or not all(
        isinstance(part, str) and part.strip() for part in argv
    ):
        raise ValueError("command must be a non-empty argv sequence")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError("timeout must be positive")
    if max_output_chars < 1:
        raise ValueError("max_output_chars must be positive")
    command = " ".join(argv)
    started = time.monotonic()
    try:
        process = subprocess.run(
            list(argv), cwd=cwd, env=env, text=True, capture_output=True,
            timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return CommandResult(
            command=command, status="timed_out", exit_code=None, timed_out=True,
            duration_ms=int((time.monotonic() - started) * 1000),
            output=str(exc.stdout or "")[-max_output_chars:], error_code="timeout",
        )
    except OSError as exc:
        return CommandResult(
            command=command, status="error", exit_code=None, timed_out=False,
            duration_ms=int((time.monotonic() - started) * 1000),
            error_code=type(exc).__name__,
        )
    return CommandResult(
        command=command,
        status="completed" if process.returncode == 0 else "failed",
        exit_code=process.returncode,
        timed_out=False,
        duration_ms=int((time.monotonic() - started) * 1000),
        output=process.stdout[-max_output_chars:],
        stdout=process.stdout[-max_output_chars:],
        stderr=process.stderr[-max_output_chars:],
    )


class BashSession:
    """Compatibility facade for bounded argv execution, not a persistent shell."""

    def __init__(self, cwd: Path, env: dict[str, str]) -> None:
        self.cwd = Path(cwd)
        self.env = env

    def execute(self, command: Sequence[str] | str, timeout: float) -> CommandResult:
        if isinstance(command, str):
            raise TypeError("shell command strings are not accepted; provide argv")
        return run_command(command, cwd=self.cwd, env=self.env, timeout=timeout)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        return None
