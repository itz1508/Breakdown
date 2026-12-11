"""exec_sandbox — run verification commands in a disposable workspace.

Creates a temporary copy of the repository with staged changes applied,
runs all commands inside one persistent shell session, returns results.
State persists across commands within the session.

Filesystem isolation only — processes run as the current OS user.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path, PurePosixPath

from agents.session import BashSession
from workflow.verification import CommandResult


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
    """Copy repository into workspace, apply removals and staged writes."""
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
) -> list[CommandResult]:
    """Run application-supplied argv commands in a disposable workspace copy.

    Every result contains measured process evidence, not a textual pass/fail claim.
    Commands execute independently so earlier shell state cannot affect later ones.
    """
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

        results: list[CommandResult] = []
        with BashSession(cwd=workspace, env=env) as session:
            for command in commands:
                result = session.execute(command, timeout=timeout)
                result.output = result.output[-4000:]
                results.append(result)

        return results

