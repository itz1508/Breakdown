"""Task 5 — canonical tool tests: good and bad rows.

Runtime operations (source_checkpoint, plan freeze/preflight, approval
hashing, synchronization) must never appear in the model-callable registry.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from breakdown.tools import (
    ROLE_TOOL_ALLOWLIST,
    TOOLS,
    CapabilityInspectRequest,
    SourceReadRequest,
    SourceSearchRequest,
    ToolInputNotValid,
    ToolNotAuthorized,
    capability_inspect,
    dispatch_tool,
    source_read,
    source_search,
    tool_definitions,
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (tmp_path / ".env.local").write_text("SECRET=2\n", encoding="utf-8")
    return tmp_path


def test_capability_inspect_installed_distribution() -> None:
    report = capability_inspect(CapabilityInspectRequest(distribution="pydantic"))
    assert report.installed is True
    assert report.version


def test_capability_inspect_unknown_distribution_never_imports() -> None:
    report = capability_inspect(CapabilityInspectRequest(distribution="no-such-distribution-xyz"))
    assert report.installed is False
    assert report.version is None


def test_source_search_finds_match(repo: Path) -> None:
    report = source_search(SourceSearchRequest(pattern=r"def add"), root=repo)
    assert any(match.path == "src/calc.py" for match in report.matches)


def test_source_search_invalid_pattern_rejected(repo: Path) -> None:
    with pytest.raises(ToolInputNotValid):
        source_search(SourceSearchRequest(pattern="("), root=repo)


def test_source_read_returns_file(repo: Path) -> None:
    result = source_read(SourceReadRequest(path="src/calc.py"), root=repo)
    assert "def add" in result.content
    assert result.truncated is False


@pytest.mark.parametrize("path", ["../outside.py", "/abs/path.py", ".env", ".env.local"])
def test_source_read_denies_escapes_and_secrets(repo: Path, path: str) -> None:
    with pytest.raises(ToolNotAuthorized):
        source_read(SourceReadRequest(path=path), root=repo)


def test_dispatch_validates_payload(repo: Path) -> None:
    with pytest.raises(ToolInputNotValid):
        dispatch_tool("source_read", {"path": ""}, root=repo, allowed_names=("source_read",))


def test_dispatch_unknown_tool_denied(repo: Path) -> None:
    with pytest.raises(ToolNotAuthorized):
        dispatch_tool("artifact_write", {}, root=repo, allowed_names=())


def test_dispatch_rechecks_caller_grant(repo: Path) -> None:
    with pytest.raises(ToolNotAuthorized, match="caller grant"):
        dispatch_tool("source_read", {"path": "src/calc.py"}, root=repo, allowed_names=())


def test_registry_exposes_model_callable_tools() -> None:
    # Read-only memory tools and semantic_search are canonical capabilities.
    assert set(TOOLS) == {
        "capability_inspect",
        "source_search",
        "source_read",
        "memory_list",
        "memory_read",
        "memory_search",
        "semantic_search",
    }
    for forbidden in (
        "proposal_create",
        "plan_freeze",
        "plan_preflight",
        "source_checkpoint",
        "memory_lookup",
        "memory_write",  # runtime-only write discipline (D36): no model-callable write tool
    ):
        assert forbidden not in TOOLS


def test_role_allowlists_match_matrix() -> None:
    assert ROLE_TOOL_ALLOWLIST["builder"] == ()  # builder never reads or writes memory
    assert set(ROLE_TOOL_ALLOWLIST["researcher"]) == {
        "memory_list",
        "memory_read",
        "memory_search",
    }
    assert "capability_inspect" in ROLE_TOOL_ALLOWLIST["auditor"]
    assert "semantic_search" in ROLE_TOOL_ALLOWLIST["auditor"]
    for role in ("auditor", "coder", "planner"):
        assert {"memory_list", "memory_read", "memory_search"} <= set(ROLE_TOOL_ALLOWLIST[role])


def test_tool_definitions_carry_schemas() -> None:
    definitions = tool_definitions()
    assert {definition["name"] for definition in definitions} == set(TOOLS)
    assert all("parameters" in definition for definition in definitions)


def test_semantic_search_offline_fallback(repo: Path) -> None:
    from breakdown.semantic_search import SemanticSearchRequest, semantic_search

    report = semantic_search(SemanticSearchRequest(query="calc add"), root=repo)
    assert report.mode == "lexical_fallback"
    assert len(report.matches) >= 1
    assert report.matches[0].path == "src/calc.py"
    assert "def add" in report.matches[0].snippet


def test_semantic_search_dispatch(repo: Path) -> None:
    report = dispatch_tool(
        "semantic_search", {"query": "return a + b"}, root=repo, allowed_names=ROLE_TOOL_ALLOWLIST["auditor"]
    )
    assert len(report.matches) >= 1
    assert report.matches[0].path == "src/calc.py"


def test_web_search_is_unavailable_without_a_provider() -> None:
    from breakdown.system.tools.tools import WebSearchRequest, web_search

    with pytest.raises(ToolNotAuthorized, match="no real search provider"):
        web_search(WebSearchRequest(query="pytest fixture patterns"))
    assert "web_search" not in TOOLS
    assert "web_search" not in ROLE_TOOL_ALLOWLIST["researcher"]


def test_skill_tool_inventories_match_role_allowlists() -> None:
    skill_paths = {
        "auditor": Path(__file__).resolve().parents[2] / "auditor" / "SKILL.md",
        "researcher": Path(__file__).resolve().parents[2] / "researcher" / "SKILL.md",
        "coder": Path(__file__).resolve().parents[2] / "coder" / "SKILL.md",
        "planner": Path(__file__).resolve().parents[2] / "planner" / "SKILL.md",
        "builder": Path(__file__).resolve().parents[2] / "planner" / "builder" / "SKILL.md",
    }
    for role, path in skill_paths.items():
        content = path.read_text(encoding="utf-8")
        assert "## Model-callable Tools" in content, f"{role}: missing Model-callable Tools section"
        inside = False
        declared: set[str] = set()
        for line in content.splitlines():
            if line.strip() == "## Model-callable Tools":
                inside = True
                continue
            if inside and line.startswith("## "):
                break
            if inside and line.startswith("| " + chr(96)) and line.count(chr(96)) >= 2:
                declared.add(line.split(chr(96), 2)[1])
        assert declared == set(ROLE_TOOL_ALLOWLIST[role]), (
            f"{role}: SKILL.md tool list {sorted(declared)} diverges from "
            f"ROLE_TOOL_ALLOWLIST {sorted(ROLE_TOOL_ALLOWLIST[role])}"
        )
        assert declared <= set(TOOLS), f"{role}: SKILL.md declares an unregistered model tool"
