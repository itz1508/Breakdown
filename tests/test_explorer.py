from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from discovery.explorer import FilesExplorer
from discovery.index import build


@pytest.mark.parametrize(
    "operation,kwargs",
    [
        ("scan", {"sql": "SELECT 1"}),
        ("read_config", {"path": "pyproject.toml"}),
        ("read_file", {"path": "README.md", "prefix": "src/"}),
        ("search_files", {"query": "readme", "name": "unused"}),
        ("get_symbol", {"name": "hello", "limit": 2}),
        ("list_imports", {"path": "src/main.py", "max_chars": 100}),
        ("query", {"sql": "SELECT path FROM files", "path": "README.md"}),
    ],
)
async def test_operations_reject_irrelevant_arguments(repo_db: str, operation, kwargs):
    result = json.loads(await FilesExplorer(repo_db).execute(operation, **kwargs))
    assert result["error"]["code"] == "invalid_input"


@pytest.mark.parametrize("prefix", [
    "../", "/etc", "src/../", "src\\", "src/./", "C:/", "C:",
])
async def test_scan_rejects_unsafe_prefixes(repo_db: str, prefix: str):
    result = json.loads(await FilesExplorer(repo_db).execute("scan", prefix=prefix))
    assert result["error"]["code"] == "invalid_input"


async def test_scan_is_metadata_only_and_truncates(repo_db: str):
    result = json.loads(await FilesExplorer(repo_db).execute("scan", limit=2))
    assert len(result["files"]) == 2 and result["truncated"] is True
    assert all("content" not in row for row in result["files"])
    scoped = json.loads(await FilesExplorer(repo_db).execute("scan", prefix="src"))
    assert [row["path"] for row in scoped["files"]] == ["src/main.py"]


@pytest.mark.parametrize("budget", [1, 2, 3, 4, 5, 8, 16])
async def test_read_file_ranges_and_utf8_bounds(tmp_path: Path, budget: int):
    repo = tmp_path / "repo"
    repo.mkdir()
    original = "αβγ\nlast line\nlong: " + "é" * 30 + "\n"
    (repo / "unicode.txt").write_text(original, encoding="utf-8")
    db = tmp_path / "index.db"
    build(repo, db)
    reader = FilesExplorer(str(db))
    chunks = []
    offset = 0
    for _ in range(200):
        result = json.loads(await reader.execute(
            "read_file", path="unicode.txt", max_chars=budget, offset=offset,
        ))
        if len(result["content"].encode("utf-8")) > budget:
            assert len(result["content"]) == 1
        chunks.append(result["content"])
        if not result["truncated"]:
            assert result["next_offset"] is None
            break
        assert result["next_offset"] > offset
        offset = result["next_offset"]
    else:
        raise AssertionError("continuation did not terminate")
    assert "".join(chunks) == original
    out_of_range = json.loads(await reader.execute(
        "read_file", path="unicode.txt", line_start=100,
    ))
    assert out_of_range["error"]["code"] == "invalid_input"


async def test_read_config_reports_utf8_truncation(repo_db: str):
    result = json.loads(await FilesExplorer(repo_db).execute(
        "read_config", max_chars=10,
    ))
    assert result["truncated"] is True
    assert result["configs"]["pyproject.toml"]["truncated"] is True
    assert len(result["configs"]["pyproject.toml"]["content"].encode("utf-8")) <= 10


async def test_get_symbol_ambiguity_is_explicit(repo_db: str):
    reader = FilesExplorer(repo_db)
    result = json.loads(await reader.execute("get_symbol", name="hello"))
    assert result["name"] == "hello"
    missing = json.loads(await reader.execute("get_symbol", name="not_there"))
    assert missing["error"]["code"] == "not_found"


def test_old_repository_module_is_not_importable():
    assert not (Path(__file__).parents[1] / "discovery" / "repository.py").exists()
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("discovery.repository")
