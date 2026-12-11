"""Approval-gated execution of application-supplied argv verification commands."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path, PurePosixPath

from agents.session import BashSession

from .base import Tool


def _safe_relative(value: str) -> PurePosixPath:
    if not value or "\\" in value:
        raise ValueError(f"unsafe path: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or path.as_posix() != value:
        raise ValueError(f"unsafe path: {value!r}")
    return path


def _prepare_workspace(
    source: Path,
    destination: Path,
    exclude: set[str],
    staged_files: list[tuple[str, str]],
    remove: list[str],
) -> None:
    excluded = {name.casefold() for name in exclude}
    excluded.update({
        ".git", ".venv", "__pycache__", ".env",
        ".aws", ".azure", ".ssh", ".gnupg", ".docker", ".kube",
        ".netrc", ".npmrc", ".pypirc",
    })

    for current, dirs, files in os.walk(source, topdown=True, followlinks=False):
        current_path = Path(current)
        rel_dir = current_path.relative_to(source)
        (destination / rel_dir).mkdir(parents=True, exist_ok=True)
        dirs[:] = [
            d for d in dirs
            if d.casefold() not in excluded
            and not (current_path / d).is_symlink()
        ]
        for name in files:
            src = current_path / name
            if (
                name.casefold() in excluded
                or name.casefold().startswith(".env")
                or src.is_symlink()
                or not src.is_file()
            ):
                continue
            shutil.copy2(src, destination / rel_dir / name)

    for raw in remove:
        rel = _safe_relative(raw)
        target = destination.joinpath(*rel.parts)
        if target.is_symlink():
            raise ValueError(f"refusing to remove symlink: {raw}")
        if target.is_file():
            target.unlink()

    for raw, content in staged_files:
        rel = _safe_relative(raw)
        target = destination.joinpath(*rel.parts)
        if any(
            p.is_symlink()
            for p in [target.parent, *target.parent.parents]
            if p != destination.parent
        ):
            raise ValueError(f"refusing to write through symlink: {raw}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def exec_sandbox(
    repo_root: Path,
    staged_files: list[tuple[str, str]],
    commands: list[list[str]],
    *,
    timeout: int,
    exclude: list[str] | None = None,
    remove: list[str] | None = None,
):
    source = Path(repo_root).resolve(strict=True)
    if timeout < 1:
        raise ValueError("timeout must be positive")
    if not commands:
        raise ValueError("at least one argv command is required")

    path_entries = [str(Path(sys.executable).parent), "/usr/local/bin", "/usr/bin", "/bin"]
    with tempfile.TemporaryDirectory(prefix="breakdown-sandbox-") as tmp:
        temp_root = Path(tmp)
        workspace = temp_root / "workspace"
        home = temp_root / "home"
        home.mkdir()
        workspace.mkdir()

        _prepare_workspace(source, workspace, set(exclude or []), staged_files, remove or [])

        env = {
            "PATH": os.pathsep.join(dict.fromkeys(path_entries)),
            "HOME": str(home),
            "PYTHONPATH": str(workspace),
            "TMPDIR": str(temp_root),
            "TEMP": str(temp_root),
            "TMP": str(temp_root),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
        }
        if os.name == "nt" and os.environ.get("SYSTEMROOT"):
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]

        results = []
        with BashSession(cwd=workspace, env=env) as session:
            for command in commands:
                result = session.execute(command, timeout=timeout)
                result.output = result.output[-4000:]
                results.append(result)

        return results


class CodeExecutionTool(Tool):
    """Run authorized verification commands and return measured process evidence.

    This is not a general-purpose coding or mutation tool. It must be explicitly
    enabled by the application for a specific run. It is never model-authorized
    merely because its schema is visible.
    """

    model_allowed = False

    def __init__(
        self,
        repo_root: Path,
        *,
        approved: bool = False,
        staged_files: list[tuple[str, str]] | None = None,
        exclude: list[str] | None = None,
        remove: list[str] | None = None,
        timeout: int = 60,
    ) -> None:
        self.repo_root = Path(repo_root)
        self.approved = approved
        self.staged_files = staged_files or []
        self.exclude = exclude or []
        self.remove = remove or []
        self.timeout = timeout
        super().__init__(
            name="code_execution",
            description=(
                "Run application-approved argv verification commands in a disposable workspace. "
                "Returns structured command results with exit_code, status, timed_out, duration, "
                "and bounded output. Output text such as 'pass' is not verification evidence. "
                "The source repository is not modified by this tool. Requires explicit approval."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "commands": {
                        "type": "array",
                        "items": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                        },
                        "description": "Application-approved argv sequences to execute.",
                        "minItems": 1,
                    },
                },
                "required": ["commands"],
                "additionalProperties": False,
            },
        )

    async def execute(self, commands: list[list[str]]) -> str:
        if not self.approved:
            return json.dumps({
                "error": {
                    "code": "unauthorized",
                    "message": "code execution requires explicit application approval",
                }
            })

        def _run() -> str:
            results = exec_sandbox(
                repo_root=self.repo_root,
                staged_files=self.staged_files,
                commands=commands,
                timeout=self.timeout,
                exclude=self.exclude,
                remove=self.remove,
            )
            return json.dumps([
                result.model_dump() | {"valid": result.valid}
                for result in results
            ])

        return await asyncio.to_thread(_run)

