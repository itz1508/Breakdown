from __future__ import annotations

import asyncio
import json
import sqlite3

import pytest

from agents.tools import (
    MODEL_SAFE_TOOL_TYPES,
    SQLReadFile,
    SQLWriteTool,
    ThinkTool,
    WebFetchTool,
    WebSearchTool,
)
from discovery.explorer import FilesExplorer


async def test_think_is_ephemeral_and_bounded():
    result = json.loads(await ThinkTool().execute("  consider options  "))
    assert result == {
        "thought": "consider options", "persisted": False,
        "authoritative": False, "truncated": False,
    }
    assert "error" in json.loads(await ThinkTool().execute(" "))
    long = json.loads(await ThinkTool().execute("x" * 8_100))
    assert long["truncated"] is True and len(long["thought"]) == 8_000


async def test_files_explorer_matches_tool(repo_db: str):
    sql = SQLReadFile(repo_db)
    reader = FilesExplorer(repo_db)
    query = {"operation": "query", "sql": "SELECT path FROM files ORDER BY path"}
    assert json.loads(await sql.execute(**query)) == json.loads(await reader.execute(**query))
    result = json.loads(await sql.execute("read_file", path="src/main.py"))
    assert "def hello():" in result["content"] and len(result["sha256"]) == 64
    for path in ("../secret", "/etc/passwd", "src\\main.py", ".env"):
        denied = json.loads(await sql.execute("read_file", path=path))
        assert denied["error"]["code"] in {"invalid_input", "blocked", "not_found"}
    search = json.loads(await sql.execute("search_files", query="hello"))
    assert search["results"][0]["path"] == "src/main.py"
    assert json.loads(await sql.execute("get_symbol", name="hello"))["name"] == "hello"
    assert len(json.loads(await sql.execute("list_imports", path="src/main.py"))["imports"]) == 2
    scan = json.loads(await sql.execute("scan", prefix="src/", limit=1))
    assert scan["files"][0]["path"] == "src/main.py" and scan["truncated"] is False
    assert "content" not in scan["files"][0]
    assert json.loads(await sql.execute("scan", prefix="../"))["error"]["code"] == "invalid_input"
    config = json.loads(await sql.execute("read_config"))
    assert config["configs"]["pyproject.toml"]["content"].startswith("[project]")
    assert "fixture-project" in config["configs"]["pyproject.toml"]["content"]


@pytest.mark.parametrize("statement", [
    "DELETE FROM files", "PRAGMA journal_mode=OFF", "ATTACH DATABASE '/tmp/x' AS x",
    "SELECT * FROM sqlite_master", "SELECT * FROM files; DROP TABLE files",
])
async def test_sql_rejects_mutation_and_metadata(repo_db: str, statement: str):
    result = json.loads(await SQLReadFile(repo_db).execute("query", sql=statement))
    assert "error" in result


async def test_sync_and_async_search_are_normalized_and_bounded():
    def sync_provider(query: str, count: int):
        return [{"title": query, "url": "https://docs.example.com/a", "snippet": "abcdef"}]

    async def async_provider(query: str, count: int):
        await asyncio.sleep(0)
        return sync_provider(query, count)

    for provider in (sync_provider, async_provider):
        result = json.loads(await WebSearchTool(
            provider, allowed_domains={"example.com"}, max_total_snippet_chars=3,
        ).execute("api"))
        assert result["results"][0]["snippet"] == "abc"
        assert result["truncated"] is True


async def test_search_timeout_and_domain_policy():
    async def slow(query: str, count: int):
        await asyncio.sleep(1)
        return []

    timeout = json.loads(await WebSearchTool(slow, timeout=0.01).execute("q"))
    assert timeout["error"]["code"] == "timeout"
    result = json.loads(await WebSearchTool(
        lambda q, n: [{"title": "x", "url": "https://evil.test/x", "snippet": "x"}],
        allowed_domains={"example.com"},
    ).execute("query"))
    assert result["results"] == []


async def test_fetch_async_truncation_continuation_and_redirect_policy():
    async def fetch(url: str, limit: int, offset: int, cache: bool):
        await asyncio.sleep(0)
        return {"final_url": url, "content": "abcdef", "status_code": 200}

    tool = WebFetchTool(fetch, allowed_domains={"example.com"})
    first = json.loads(await tool.execute("https://example.com/doc", max_content_chars=3))
    assert first["content"] == "abc" and first["next_offset"] == 3
    second = json.loads(await tool.execute(
        "https://example.com/doc", max_content_chars=3, start_offset=first["next_offset"],
    ))
    assert second["content"] == "def" and second["truncated"] is False
    assert first["content_sha256"] == second["content_sha256"]
    assert json.loads(await tool.execute("https://evil.test/doc"))["error"]["code"] == "blocked"
    assert json.loads(await tool.execute("file:///etc/passwd"))["error"]["code"] == "invalid_input"
    with_credentials = json.loads(await tool.execute("https://user:secret@example.com"))
    assert with_credentials["error"]["code"] == "invalid_input"


async def test_fetch_validates_final_url_and_response_limit():
    redirected = WebFetchTool(
        lambda *args: {"final_url": "https://evil.test", "content": "bad"},
        allowed_domains={"example.com"},
    )
    assert json.loads(await redirected.execute("https://example.com"))["error"]["code"] == "blocked"
    limited = WebFetchTool(lambda *args: {"content": "too long"}, max_response_chars=2)
    limited_result = json.loads(await limited.execute("https://example.com"))
    assert limited_result["error"]["code"] == "invalid_input"


async def test_findings_require_actual_evidence(tmp_path):
    from agents.workflow.task_store import TaskStore

    db = tmp_path / "task.db"
    TaskStore(db)
    writer = SQLWriteTool(
        str(db),
        evidence_resolver=lambda source: "version 2.14" if source == "inv1" else None,
    )
    finding = {"claim": "pydantic v2", "source": "inv1", "excerpt": "2.14"}
    assert json.loads(await writer.execute("finding", finding))["validated"] is True
    bad = json.loads(await writer.execute("finding", {**finding, "excerpt": "9.99"}))
    assert bad["error"]["code"] == "invalid_evidence"
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM findings").fetchone()[0] == 1


async def test_findings_delegate_to_task_store_record_finding(tmp_path, monkeypatch):
    import agents.workflow.task_store as task_store_module

    calls: dict[str, object] = {}

    class StubTaskStore:
        def __init__(self, db_path):
            calls["db_path"] = str(db_path)

        def record_finding(self, claim, source, excerpt, evidence):
            calls["record_finding"] = (claim, source, excerpt, evidence)
            return 99

        def begin_invocation(self, **kwargs):
            raise AssertionError("unexpected begin_invocation call")

        def complete_invocation(self, **kwargs):
            raise AssertionError("unexpected complete_invocation call")

    monkeypatch.setattr(task_store_module, "TaskStore", StubTaskStore)
    writer = SQLWriteTool(
        str(tmp_path / "task.db"),
        evidence_resolver=lambda source: "version 2.14" if source == "inv1" else None,
    )
    finding = {"claim": "pydantic v2", "source": "inv1", "excerpt": "2.14"}
    result = json.loads(await writer.execute("finding", finding))
    assert result == {"ok": True, "finding_id": 99, "validated": True}
    assert calls["record_finding"] == ("pydantic v2", "inv1", "2.14", "version 2.14")


def test_registry_excludes_write_tools():
    assert SQLWriteTool not in MODEL_SAFE_TOOL_TYPES
    assert SQLWriteTool.model_allowed is False


def test_tool_definitions_are_openai_compatible(repo_db: str):
    tools = [
        ThinkTool(),
        SQLReadFile(repo_db),
        SQLWriteTool(repo_db),
        WebSearchTool(search_fn=lambda q, n: []),
    ]
    for tool in tools:
        definition = tool.to_dict()
        assert definition["type"] == "function"
        assert definition["function"]["name"] == tool.name
        assert definition["function"]["description"]
        assert definition["function"]["parameters"]["type"] == "object"


def test_task_store_schema_and_indexed_imports(tmp_path, repo_db: str):
    from agents.workflow.task_store import TaskStore

    TaskStore(tmp_path / "task.db")
    with sqlite3.connect(tmp_path / "task.db") as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'",
            ).fetchall()
        }
    assert {"receipts", "findings", "bearer_tokens"} <= tables
    with sqlite3.connect(repo_db) as conn:
        imports = conn.execute("SELECT module FROM imports").fetchall()
    assert {("json",), ("os",)} <= set(imports)
