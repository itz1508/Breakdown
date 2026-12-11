"""Optional repo-analysis script used outside Breakdown runtime paths.

This module must remain import-safe for ``tests/test_environment.py``, which
imports every Python module in the package roots. All heavyweight tooling and
optional dependencies are therefore resolved lazily at call time rather than at
import time.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
from pathlib import Path


def _load_language_tool():
    try:
        import language_tool_python
    except ModuleNotFoundError:
        return None
    return language_tool_python.LanguageTool("en-US")


def _run_command(command: list[str]) -> list[str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return [f"command not available: {command[0]}"]
    if result.returncode != 0:
        output = result.stdout.strip() or result.stderr.strip() or "unknown error"
        return output.splitlines()
    return []


def run_pylint(file_path: str) -> dict[str, list[str]]:
    issues = _run_command(["pylint", file_path])
    return {"pylint": issues} if issues else {}


def run_pyflakes(file_path: str) -> dict[str, list[str]]:
    issues = _run_command(["pyflakes", file_path])
    return {"pyflakes": issues} if issues else {}


def run_pyright(file_path: str) -> dict[str, list[str]]:
    issues = _run_command(["pyright", file_path])
    return {"pyright": issues} if issues else {}


def check_async_await(file_path: str) -> dict[str, list[str]]:
    with open(file_path, encoding="utf-8") as file:
        content = file.read()
    issues: list[str] = []
    if "async def" in content and "await" not in content:
        issues.append(f"Async/await issue in {file_path}: Missing 'await' in async function.")
    elif "await" in content and "async def" not in content:
        issues.append(f"Async/await issue in {file_path}: 'await' used outside async function.")
    return {"async_await": issues} if issues else {}


def check_file(file_path: str) -> dict[str, list[str]]:
    with open(file_path, encoding="utf-8") as file:
        content = file.read()

    issues: dict[str, list[str]] = {}
    language_tool = _load_language_tool()
    if language_tool is not None:
        grammar_issues = [str(match) for match in language_tool.check(content)]
        if grammar_issues:
            issues["grammar"] = grammar_issues

    for reporter in (run_pylint, run_pyflakes, run_pyright, check_async_await):
        issues.update(reporter(file_path))
    return issues


def format_code(file_path: str) -> dict[str, list[str]]:
    issues = _run_command(["black", "--check", file_path])
    return {"black": issues} if issues else {}


def sort_imports(file_path: str) -> dict[str, list[str]]:
    issues = _run_command(["isort", "--check-only", file_path])
    return {"isort": issues} if issues else {}


def analyze_repo(root: str | os.PathLike[str] = "D:\\Breakdown") -> dict[str, dict[str, list[str]]]:
    report: dict[str, dict[str, list[str]]] = {}
    python_files = [str(path) for path in Path(root).rglob("*.py") if path.is_file()]

    with concurrent.futures.ThreadPoolExecutor() as executor:
        futures = {executor.submit(check_file, file_path): file_path for file_path in python_files}
        for future in concurrent.futures.as_completed(futures):
            file_path = futures[future]
            file_report = future.result()
            format_report = format_code(file_path)
            import_report = sort_imports(file_path)
            report[file_path] = {**file_report, **format_report, **import_report}

    return report


def main() -> int:
    report = analyze_repo()
    with open("report.json", "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    print("Report generated: report.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
