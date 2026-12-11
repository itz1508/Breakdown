from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path

from discovery.explorer import FilesExplorer
from discovery.index import build


async def test_rebuild_removes_deleted_files_and_stale_metadata(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("import os\ndef hello():\n    return 1\n", encoding="utf-8")
    db = tmp_path / "index.db"
    build(repo, db)
    (repo / "a.py").unlink()
    checkpoint = build(repo, db)
    assert checkpoint
    explorer = FilesExplorer(str(db))
    assert json.loads(await explorer.execute("scan"))["files"] == []
    assert json.loads(await explorer.execute("get_symbol", name="hello"))[
        "error"
    ]["code"] == "not_found"
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM imports").fetchone()[0] == 0
        assert conn.execute("SELECT value FROM metadata WHERE key='checkpoint'").fetchone()[
            0
        ] == checkpoint


async def test_redacted_file_does_not_keep_previous_symbols(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    path = repo / "secret.py"
    path.write_text("def old():\n    return 1\n", encoding="utf-8")
    db = tmp_path / "index.db"
    build(repo, db)
    path.write_text('password = "not-a-real-secret"\n', encoding="utf-8")
    build(repo, db, forbidden_names=["secret.py"])
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0] == 0
        assert conn.execute("SELECT content_status FROM files").fetchone()[0] == "path_redacted"


def test_build_failure_preserves_previous_index(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.txt").write_text("original", encoding="utf-8")
    db = tmp_path / "index.db"
    original_checkpoint = build(repo, db)
    original = db.read_bytes()
    (repo / "a.txt").write_text("changed", encoding="utf-8")
    (repo / "nested").mkdir()
    # This filename duplicates the temporary build path, forcing an explicit failure.
    destination = db.with_name(f".{db.name}.{__import__('os').getpid()}.tmp")
    destination.write_text("in-progress")
    try:
        import pytest
        with pytest.raises(FileExistsError):
            build(repo, db)
    finally:
        destination.unlink()
    assert db.read_bytes() == original
    assert build(repo, db) != original_checkpoint


async def test_index_filename_with_uri_reserved_characters(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.txt").write_text("content", encoding="utf-8")
    db = tmp_path / "index#special.db" if os.name == "nt" else tmp_path / "index#special?.db"
    build(repo, db)
    result = json.loads(await FilesExplorer(str(db)).execute("read_file", path="a.txt"))
    assert result["content"] == "content"


def test_sqlite_uri_encodes_reserved_path_characters(tmp_path: Path):
    from discovery.explorer import sqlite_read_uri

    uri = sqlite_read_uri(str(tmp_path / "index#question?.db"))
    assert "%23" in uri and "%3F" in uri
    assert uri.endswith("?mode=ro")


async def test_empty_file_read_has_defined_result(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "empty.txt").write_text("", encoding="utf-8")
    db = tmp_path / "index.db"
    build(repo, db)
    result = json.loads(await FilesExplorer(str(db)).execute("read_file", path="empty.txt"))
    assert result["content"] == ""
    assert result["truncated"] is False
    assert result["line_start"] == 1
    assert result["line_end"] == 0
    assert result["next_offset"] is None


async def test_line_start_and_offset_must_be_consistent(repo_db: str):
    result = json.loads(await FilesExplorer(repo_db).execute(
        "read_file", path="README.md", line_start=2, offset=0,
    ))
    assert result["error"]["code"] == "invalid_input"
