from __future__ import annotations

import importlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOTS = ("agents", "discovery", "observability", "research", "system", "workflow")


def test_public_imports_and_packaging():
    for root in PACKAGE_ROOTS:
        for path in (ROOT / root).rglob("*.py"):
            relative = path.relative_to(ROOT).with_suffix("")
            if relative.name == "__init__":
                relative = relative.parent
            importlib.import_module(relative.as_posix().replace("/", "."))
    metadata = importlib.metadata.metadata("breakdown")
    from agents.tools import SQLReadFile
    from discovery.explorer import FilesExplorer
    assert SQLReadFile.__name__ == "SQLReadFile"
    assert FilesExplorer.__name__ == "FilesExplorer"
    assert not hasattr(importlib.import_module("discovery.explorer"), "IndexedRepositoryExplorer")
    assert not hasattr(importlib.import_module("discovery.explorer"), "RepositoryReader")
    assert not hasattr(importlib.import_module("agents.tools"), "SQLReadTool")
    assert SQLReadFile(":memory:").to_dict()["function"]["name"] == "sql_read_file"
    try:
        importlib.import_module("agents.tools.sql_read")
    except ModuleNotFoundError:
        pass
    else:
        raise AssertionError("legacy agents.tools.sql_read module must not exist")
    assert metadata["Requires-Python"] == ">=3.11"
    requirements = metadata.get_all("Requires-Dist") or []
    assert any(item.startswith("openai") for item in requirements)
    assert any(item.startswith("pydantic") for item in requirements)


def test_pytest_base_temp_is_recreated_after_cleanup():
    """Root conftest.py creates .test-tmp/pytest-current on every pytest startup."""
    base = ROOT / ".test-tmp" / "pytest-current"
    assert base.is_dir()
    assert (base / ".startup-validation").parent == base
    (base / ".startup-validation").touch()
