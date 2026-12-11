from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from agents.session import BashSession, run_command
from agents.tools import CodeExecutionTool, MCPTool
from workflow.verification import CommandResult, valid_results


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONNOUSERSITE"] = "1"
    return env


def test_zero_exit_with_fake_pass_text_is_valid_only_from_process_evidence(tmp_path: Path):
    result = run_command(
        [sys.executable, "-c", "print('pass')"],
        cwd=tmp_path,
        env=_env(),
        timeout=10,
    )
    assert result.status == "completed"
    assert result.exit_code == 0
    assert result.valid is True
    assert result.output.strip() == "pass"
    assert result.duration_ms >= 0


def test_nonzero_exit_is_not_valid_even_if_output_says_passed(tmp_path: Path):
    result = run_command(
        [sys.executable, "-c", "print('passed'); raise SystemExit(7)"],
        cwd=tmp_path,
        env=_env(),
        timeout=10,
    )
    assert result.status == "failed"
    assert result.exit_code == 7
    assert result.valid is False
    assert result.output.strip() == "passed"


def test_timeout_has_no_exit_code_and_is_not_valid(tmp_path: Path):
    result = run_command(
        [sys.executable, "-c", "import time; time.sleep(0.2)"],
        cwd=tmp_path,
        env=_env(),
        timeout=0.001,
    )
    assert result.status == "timed_out"
    assert result.exit_code is None
    assert result.valid is False
    assert result.timed_out is True


def test_nonexistent_command_has_error_status(tmp_path: Path):
    result = run_command(
        ["breakdown-command-that-does-not-exist"],
        cwd=tmp_path,
        env=_env(),
        timeout=5,
    )
    assert result.status == "error"
    assert result.exit_code is None
    assert result.valid is False
    assert result.error_code


def test_shell_strings_and_empty_commands_are_rejected(tmp_path: Path):
    with pytest.raises(TypeError, match="shell command strings"):
        BashSession(tmp_path, _env()).execute("echo pass", timeout=1)
    with pytest.raises(ValueError, match="non-empty argv"):
        run_command([], cwd=tmp_path, env=_env(), timeout=1)


def test_fake_or_incomplete_command_evidence_is_not_valid():
    fake = CommandResult(
        command="echo pass", status="failed", exit_code=1,
        timed_out=False, duration_ms=1, output="pass",
    )
    assert fake.valid is False
    incomplete = CommandResult(
        command="echo pass", status="timed_out", exit_code=None,
        timed_out=True, duration_ms=1,
    )
    assert incomplete.valid is False
    assert valid_results([fake, incomplete]) is False
    assert valid_results([]) is False


async def test_code_execution_requires_approval_and_returns_exit_evidence(tmp_path: Path):
    denied = CodeExecutionTool(tmp_path)
    response = json.loads(await denied.execute([[sys.executable, "-c", "print('pass')"]]))
    assert response["error"]["code"] == "unauthorized"
    approved = CodeExecutionTool(tmp_path, approved=True)
    response = json.loads(await approved.execute([
        [sys.executable, "-c", "print('pass')"],
        [sys.executable, "-c", "print('passed'); raise SystemExit(3)"],
    ]))
    assert response[0]["status"] == "completed"
    assert response[0]["exit_code"] == 0
    assert response[0]["valid"] is True
    assert response[1]["status"] == "failed"
    assert response[1]["exit_code"] == 3
    assert response[1]["valid"] is False


class _Connection:
    def __init__(self, result=None, exception=None):
        self.result = result
        self.exception = exception

    async def call_tool(self, name, arguments):
        if self.exception:
            raise self.exception
        return self.result


class _Text:
    def __init__(self, text):
        self.type = "text"
        self.text = text


class _Result:
    def __init__(self, text, is_error=False):
        self.content = [_Text(text)]
        self.isError = is_error


async def test_mcp_returns_structured_errors_not_success_text():
    assert MCPTool.model_allowed is False
    error = json.loads(await MCPTool(
        "external", "test", {}, _Connection(result=_Result("failure", True)),
    ).execute())
    assert error["error"]["code"] == "tool_error"
    failure = json.loads(await MCPTool(
        "external", "test", {}, _Connection(exception=RuntimeError("secret details")),
    ).execute())
    assert failure["error"]["code"] == "provider_error"
    assert "secret details" not in failure["error"]["message"]
    invalid = json.loads(await MCPTool(
        "external", "test", {}, _Connection(result=_Result("", False)),
    ).execute())
    assert invalid["error"]["code"] == "invalid_result"
    valid = await MCPTool(
        "external", "test", {}, _Connection(result=_Result("actual content")),
    ).execute()
    assert valid == "actual content"
