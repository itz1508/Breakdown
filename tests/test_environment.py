from __future__ import annotations

import importlib
import importlib.metadata
import importlib.resources
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOTS = ("agents", "discovery", "observability", "research", "system")


def test_public_imports_and_packaging():
    for root in PACKAGE_ROOTS:
        for path in (ROOT / root).rglob("*.py"):
            relative = path.relative_to(ROOT).with_suffix("")
            if relative.name == "__init__":
                relative = relative.parent
            importlib.import_module(relative.as_posix().replace("/", "."))
    metadata = importlib.metadata.metadata("breakdown")
    from agents.capabilities.summarization import (
        SessionSummarizer,
        Source,
        SourceSummaryInput,
        Summary,
    )
    from agents.tools import SQLReadFile

    assert SessionSummarizer.__name__ == "SessionSummarizer"
    assert Summary.__name__ == "Summary"
    assert Source.text("ok").kind == "text"
    assert SourceSummaryInput.__name__ == "SourceSummaryInput"
    assert SQLReadFile(":memory:").to_dict()["function"]["name"] == "sql_read_file"
    assert importlib.import_module("agents._support").invoke
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("agents.capabilities.planning")
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("workflow.planning")
    assert metadata["Requires-Python"] == ">=3.11"
    assert not metadata.get_all("Provides-Extra")
    requirements = metadata.get_all("Requires-Dist") or []
    assert any(item.startswith("pydantic") for item in requirements)
    assert not any(item.startswith("openai") and "extra" not in item for item in requirements)
    assert not any(
        item.startswith("databricks-sdk") and "extra" not in item for item in requirements
    )
    assert not any(item.startswith("mlflow") and "extra" not in item for item in requirements)
    files = importlib.resources.files("agents.capabilities.summarization")
    assert files.joinpath("__init__.py").is_file()


def test_repo_local_callers_use_canonical_shared_support():
    from agents import _support
    from agents.capabilities.summarization import summarizer as session_summarizer
    from agents.tools import mcp_tool, sql_write, think, web_fetch, web_search

    assert session_summarizer.invoke is _support.invoke
    assert mcp_tool.error is _support.error
    assert mcp_tool.provider_error is _support.provider_error
    assert sql_write.dumps is _support.dumps
    assert think.bounded_text is _support.bounded_text
    assert web_fetch.validate_url is _support.validate_url
    assert web_search.normalize_domains is _support.normalize_domains


def test_core_distribution_scope_matches_summarization_product():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    packages = pyproject["tool"]["setuptools"]["packages"]
    assert packages == [
        "agents",
        "agents.capabilities",
        "agents.capabilities.summarization",
    ]
    dev = pyproject["dependency-groups"]["dev"]
    assert "openai>=1.0" in dev
    assert "databricks-sdk>=0.20" in dev
    assert "mlflow>=3.0,<4" in dev


def test_pytest_base_temp_is_recreated_after_cleanup(pytestconfig: pytest.Config):
    """Root conftest.py creates the configured base temp directory on pytest startup."""
    base = Path(pytestconfig.option.basetemp).resolve()
    assert base.is_dir()
    assert (base / ".startup-validation").parent == base
    (base / ".startup-validation").touch()
