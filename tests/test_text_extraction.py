from __future__ import annotations

import json
from pathlib import Path

from agents.tools import SQLReadFile
from discovery.index import build
from discovery.text_extraction import ExtractionResult, extract_text


async def test_plain_text_and_markdown_use_existing_read_file(repo_db: str):
    tool = SQLReadFile(repo_db)
    result = json.loads(await tool.execute("read_file", path="README.md"))
    assert result["content"].startswith("readme")
    assert result["content_status"] == "available"


async def test_injected_pdf_extractor_is_used_outside_index(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    source = repo / "guide.pdf"
    source.write_bytes(b"%PDF-1.4 binary payload")
    db = tmp_path / "index.db"
    build(repo, db)
    called = []

    def parser(path: Path, media_type: str, max_bytes: int):
        called.append((path, media_type, max_bytes))
        return ExtractionResult(content="PDF text\nsecond page", page_count=2)

    tool = SQLReadFile(
        str(db), source_root=repo,
        document_extractors={"application/pdf": parser},
    )
    scan = json.loads(await tool.execute("scan"))
    assert scan["files"][0]["content_status"] == "non_text"
    result = json.loads(await tool.execute(
        "extract_text", path="guide.pdf", media_type="application/pdf",
    ))
    assert result["content"] == "PDF text\nsecond page"
    assert result["page_count"] == 2
    assert result["source_sha256"]
    assert called[0][0] == source
    assert called[0][1] == "application/pdf"


async def test_async_extractor_and_truncation(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.pdf").write_bytes(b"%PDF-1.4")
    db = tmp_path / "index.db"
    build(repo, db)
    async def parser(path: Path, media_type: str, max_bytes: int):
        return ExtractionResult(content="αβγδε")
    tool = SQLReadFile(
        str(db), source_root=repo,
        document_extractors={"application/pdf": parser},
    )
    result = json.loads(await tool.execute(
        "extract_text", path="a.pdf", media_type="application/pdf", max_chars=4,
    ))
    assert result["content"] == "αβ"
    assert result["truncated"] is True
    assert result["next_offset"] == 2
    continuation = json.loads(await tool.execute(
        "extract_text", path="a.pdf", media_type="application/pdf",
        max_chars=4, offset=result["next_offset"],
    ))
    assert continuation["offset"] == 2
    assert continuation["content"] == "γδ"
    assert continuation["source_sha256"] == result["source_sha256"]


async def test_extraction_requires_parser_and_source_boundary(repo_db: str, tmp_path: Path):
    tool = SQLReadFile(repo_db)
    missing = json.loads(await tool.execute(
        "extract_text", path="document.pdf", media_type="application/pdf",
    ))
    assert missing["error"]["code"] == "invalid_input"
    repo = Path(repo_db).parent / "repo"
    tool = SQLReadFile(repo_db, source_root=repo)
    outside = json.loads(await tool.execute(
        "extract_text", path="../secret.pdf", media_type="application/pdf",
    ))
    assert outside["error"]["code"] == "invalid_input"
    unsupported = json.loads(await tool.execute(
        "extract_text", path="README.md", media_type="application/pdf",
    ))
    assert unsupported["error"]["code"] == "unsupported_media_type"


async def test_extraction_failure_and_size_limit(tmp_path: Path):
    source = tmp_path / "bad.pdf"
    source.write_bytes(b"%PDF-1.4")
    def fail(path: Path, media_type: str, max_bytes: int):
        raise ValueError("invalid PDF")
    result = json.loads(await extract_text(source, fail, media_type="application/pdf"))
    assert result["error"]["code"] == "extraction_failed"
    oversized = json.loads(await extract_text(
        source, lambda *args: ExtractionResult(content="unused"),
        media_type="application/pdf", max_source_bytes=2,
    ))
    assert oversized["error"]["code"] == "too_large"


def test_invalid_extraction_arguments(tmp_path: Path):
    source = tmp_path / "a.pdf"
    source.write_bytes(b"%PDF-1.4")
    import asyncio
    missing = json.loads(asyncio.run(extract_text(
        source, None, media_type="application/pdf",
    )))
    assert missing["error"]["code"] == "invalid_input"
    invalid_type = json.loads(asyncio.run(extract_text(
        source, lambda *args: "not an ExtractionResult", media_type="application/pdf",
    )))
    assert invalid_type["error"]["code"] == "extraction_failed"


async def test_redacted_document_never_reaches_parser(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    secret = repo / ".env"
    secret.write_text("API_KEY=do_not_expose", encoding="utf-8")
    db = tmp_path / "index.db"
    build(repo, db)
    called = []
    def parser(*args):
        called.append(args)
        return ExtractionResult(content="secret")
    tool = SQLReadFile(
        str(db), source_root=repo,
        document_extractors={"application/pdf": parser},
    )
    result = json.loads(await tool.execute(
        "extract_text", path=".env", media_type="application/pdf",
    ))
    assert result["error"]["code"] == "blocked"
    assert called == []


async def test_non_text_pdf_is_still_extractable_with_injected_parser(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "document.pdf").write_bytes(b"%PDF-1.4")
    db = tmp_path / "index.db"
    build(repo, db)
    tool = SQLReadFile(
        str(db), source_root=repo,
        document_extractors={"application/pdf": lambda *args: ExtractionResult(content="safe")},
    )
    result = json.loads(await tool.execute(
        "extract_text", path="document.pdf", media_type="application/pdf",
    ))
    assert result["content"] == "safe"


async def test_tiny_utf8_budget_advances_and_empty_extraction_fails(tmp_path: Path):
    source = tmp_path / "document.pdf"
    source.write_bytes(b"%PDF-1.4")
    result = json.loads(await extract_text(
        source, lambda *args: ExtractionResult(content="é"),
        media_type="application/pdf", max_content_chars=1,
    ))
    assert result["content"] == "é"
    assert result["next_offset"] is None
    first = json.loads(await extract_text(
        source, lambda *args: ExtractionResult(content="éx"),
        media_type="application/pdf", max_content_chars=1,
    ))
    assert first["content"] == "é" and first["next_offset"] == 1
    second = json.loads(await extract_text(
        source, lambda *args: ExtractionResult(content="éx"),
        media_type="application/pdf", max_content_chars=1, offset=1,
    ))
    assert second["content"] == "x" and second["next_offset"] is None
    empty = json.loads(await extract_text(
        source, lambda *args: ExtractionResult(content=""),
        media_type="application/pdf",
    ))
    assert empty["error"]["code"] == "extraction_empty"


async def test_extraction_rejects_boolean_limits_and_async_timeout(tmp_path: Path):
    source = tmp_path / "document.pdf"
    source.write_bytes(b"%PDF-1.4")
    invalid = json.loads(await extract_text(
        source, lambda *args: ExtractionResult(content="x"),
        media_type="application/pdf", max_source_bytes=True,
    ))
    assert invalid["error"]["code"] == "invalid_input"
    async def slow(*args):
        import asyncio
        await asyncio.sleep(0.05)
        return ExtractionResult(content="late")
    timed_out = json.loads(await extract_text(
        source, slow, media_type="application/pdf", timeout_seconds=0.001,
    ))
    assert timed_out["error"]["code"] == "timeout"
