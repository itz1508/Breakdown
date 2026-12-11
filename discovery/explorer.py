"""Canonical, bounded read access to an indexed repository.

All operations share validation, connection, timeout, and error handling.
Paths are looked up in the SQLite index only, never opened from model input.
"""

from __future__ import annotations

import asyncio
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path, PurePosixPath
from typing import Any

from agents._support import ToolInputError, dumps, error
from discovery.text_extraction import DocumentExtractor, extract_text

_TABLES = frozenset({"files", "symbols", "imports"})
_READ_ACTIONS = frozenset({
    sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION,
})
_CONFIG_PATHS = ("pyproject.toml", "package.json")
_CONFIG_PLACEHOLDERS = ", ".join("?" for _ in _CONFIG_PATHS)
Operation = Callable[..., str]


def safe_index_path(value: str) -> str:
    """Reject unsafe input rather than normalizing it into another file."""
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise ToolInputError("path must be a non-empty POSIX-relative indexed path")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or path.as_posix() != value
        or any(part in {".", ".."} or part.endswith(":") for part in path.parts)
    ):
        raise ToolInputError("path must be a normalized POSIX-relative indexed path")
    return path.as_posix()


def _prefix(value: str, *, directory_only: bool) -> str:
    if not isinstance(value, str) or not value:
        return ""
    if "\\" in value or "\x00" in value or value.startswith("/"):
        raise ToolInputError("prefix must remain within the indexed repository")
    parts = value.rstrip("/").split("/")
    if any(part in {"", ".", ".."} or part.endswith(":") for part in parts):
        raise ToolInputError("prefix must be a normalized POSIX path prefix")
    return value.rstrip("/") + "/" if directory_only else value


def _integer(value: Any, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ToolInputError(f"{name} must be an integer from {minimum} to {maximum}")
    return value


def _text(value: Any, name: str, *, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ToolInputError(f"{name} must contain 1-{maximum} characters")
    return value.strip()


def sqlite_read_uri(index_path: str) -> str:
    """Encode an application-supplied database path for a read-only SQLite URI."""
    if index_path == ":memory:":
        raise ValueError("FilesExplorer requires a file-backed repository index")
    return f"{Path(index_path).resolve().as_uri()}?mode=ro"


class FilesExplorer:
    """Explore bounded metadata and content from an application-owned repository index."""

    def __init__(
        self,
        db_path: str,
        *,
        timeout_seconds: float = 2.0,
        source_root: Path | None = None,
        document_extractors: dict[str, DocumentExtractor] | None = None,
    ) -> None:
        if not isinstance(db_path, str) or not db_path:
            raise ValueError("db_path must be a non-empty string")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._index_path = db_path
        self.timeout_seconds = timeout_seconds
        self._source_root = source_root.resolve() if source_root is not None else None
        self._document_extractors = document_extractors or {}
        self._operations: dict[str, Operation] = {
            "query": self._query,
            "scan": self._scan,
            "search_files": self._search_files,
            "read_file": self._read_file,
            "read_config": self._read_config,
            "get_symbol": self._get_symbol,
            "list_imports": self._list_imports,
            "extract_text": self._extract_text,
        }

    async def execute(self, operation: str, **kwargs: Any) -> str:
        handler = self._operations.get(operation)
        if handler is None:
            return error("invalid_input", f"unknown operation: {operation!r}")
        try:
            if operation == "extract_text":
                # Document parsers can be async and must not run inside to_thread.
                return await handler(**kwargs)
            return await asyncio.to_thread(handler, **kwargs)
        except ToolInputError as exc:
            return error("invalid_input", str(exc))
        except sqlite3.DatabaseError:
            return error("query_failed", "repository query failed or exceeded its resource limit")
        except TypeError:
            return error("invalid_input", "arguments do not match the selected operation")

    def _connect(self) -> sqlite3.Connection:
        # Resolve at construction, not through raw URI concatenation. Otherwise a
        # legitimate '#' or '?' in an index filename changes its meaning.
        conn = sqlite3.connect(sqlite_read_uri(self._index_path), uri=True, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON")
        started = time.monotonic()

        def authorizer(
            action: int, arg1: str | None, arg2: str | None,
            database: str | None, source: str | None,
        ) -> int:
            if action not in _READ_ACTIONS:
                return sqlite3.SQLITE_DENY
            if action == sqlite3.SQLITE_READ and arg1 not in _TABLES:
                return sqlite3.SQLITE_DENY
            if action == sqlite3.SQLITE_FUNCTION and (arg2 or arg1 or "").casefold() in {
                "load_extension", "writefile", "readfile", "edit", "fts3_tokenizer",
                "zipfile", "eval",
            }:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        conn.set_authorizer(authorizer)
        conn.set_progress_handler(
            lambda: int(time.monotonic() - started >= self.timeout_seconds), 1_000,
        )
        return conn

    def _rows(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        """Execute an application-authored query and always close its connection."""
        with closing(self._connect()) as conn:
            return conn.execute(sql, params).fetchall()

    def _scan(self, prefix: str = "", limit: int = 100) -> str:
        prefix = _prefix(prefix, directory_only=True)
        limit = _integer(limit, "limit", 1, 200)
        rows = self._rows(
            """SELECT path, sha256, size_bytes, line_count, is_redacted, content_status
               FROM files WHERE substr(path, 1, ?) = ? ORDER BY path LIMIT ?""",
            (len(prefix), prefix, limit + 1),
        )
        return dumps({
            "files": [{
                "path": row["path"],
                "sha256": row["sha256"],
                "size_bytes": row["size_bytes"],
                "line_count": row["line_count"],
                "redacted": bool(row["is_redacted"]),
                "content_status": row["content_status"],
            } for row in rows[:limit]],
            "truncated": len(rows) > limit,
        })

    def _query(self, sql: str = "", params: list[Any] | None = None,
               max_rows: int = 100) -> str:
        sql = _text(sql, "sql", maximum=100_000)
        max_rows = _integer(max_rows, "max_rows", 1, 200)
        params = [] if params is None else params
        if not isinstance(params, list) or any(
            not isinstance(value, (str, int, float, bool, type(None))) for value in params
        ):
            raise ToolInputError("params must be an array containing only scalar values")
        stripped = sql.strip()
        if not stripped.upper().startswith(("SELECT", "WITH")):
            raise ToolInputError("only SELECT and WITH statements are allowed")
        if stripped.endswith(";"):
            stripped = stripped[:-1].rstrip()
        if ";" in stripped:
            raise ToolInputError("only one SQL statement is allowed")
        with closing(self._connect()) as conn:
            cursor = conn.execute(stripped, params)
            rows = cursor.fetchmany(max_rows + 1)
            return dumps({
                "columns": [column[0] for column in cursor.description or []],
                "rows": [list(row) for row in rows[:max_rows]],
                "truncated": len(rows) > max_rows,
            })

    def _search_files(self, query: str = "", path_prefix: str = "", limit: int = 20) -> str:
        term = _text(query, "query", maximum=200)
        limit = _integer(limit, "limit", 1, 100)
        prefix = _prefix(path_prefix, directory_only=True)
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        rows = self._rows(
            """SELECT path, sha256, content_status, line_count,
                      substr(content, max(instr(content, ?1) - 120, 1), 500) AS excerpt
               FROM files
               WHERE (path LIKE ?2 ESCAPE '\\' OR
                      (content_status = 'available' AND content LIKE ?2 ESCAPE '\\'))
                 AND substr(path, 1, ?3) = ?4
               ORDER BY path LIMIT ?5""",
            (term, f"%{escaped}%", len(prefix), prefix, limit + 1),
        )
        return dumps({
            "results": [dict(row) for row in rows[:limit]],
            "query": term,
            "truncated": len(rows) > limit,
        })

    def _file_row(self, path: str) -> sqlite3.Row | str:
        rows = self._rows(
            """SELECT path, sha256, content, content_status, line_count
               FROM files WHERE path = ?""", (safe_index_path(path),),
        )
        if not rows:
            return error("not_found", "path is not present in the repository index")
        return rows[0]

    @staticmethod
    def _bounded_utf8(value: str, budget: int) -> str:
        """Return valid bounded UTF-8, retaining one code point if needed for progress."""
        if len(value.encode("utf-8")) <= budget:
            return value
        text = value.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
        return text or value[0]


    @staticmethod
    def _chunk(content: str, start: int, end: int, max_chars: int) -> tuple[str, bool]:
        """Return a UTF-8-bounded chunk, preferring a complete line boundary."""
        if start >= end:
            return "", False
        selected = content[start:end]
        if len(selected.encode("utf-8")) <= max_chars:
            return selected, False
        encoded = selected.encode("utf-8")[:max_chars]
        text = encoded.decode("utf-8", errors="ignore")
        if not text:
            # A one-byte budget cannot contain a multibyte code point. Always
            # return one complete code point to guarantee forward progress.
            text = selected[0]
            return text, len(text) < len(selected)
        last_newline = text.rfind("\n")
        if last_newline >= 0:
            text = text[:last_newline + 1]
        return text, len(text) < len(selected)

    def _read_file(self, path: str = "", line_start: int = 1,
                   line_end: int | None = None, max_chars: int = 50_000,
                   offset: int = 0) -> str:
        line_start = _integer(line_start, "line_start", 1, 1_000_000)
        max_chars = _integer(max_chars, "max_chars", 1, 50_000)
        offset = _integer(offset, "offset", 0, 1_000_000_000)
        if line_end is not None:
            line_end = _integer(line_end, "line_end", line_start, 1_000_000)
        row = self._file_row(path)
        if isinstance(row, str):
            return row
        if row["content"] is None or row["content_status"] != "available":
            return error("blocked", "indexed file content is unavailable or redacted")
        content: str = row["content"]
        lines = content.splitlines(keepends=True)
        if line_start > len(lines) and lines:
            return error("invalid_input", "line_start is beyond the end of the file")
        if line_start != 1 and not lines:
            return error("invalid_input", "an empty file only accepts line_start=1")
        line_index = line_start - 1
        line_offset = sum(len(line) for line in lines[:line_index])
        if offset < line_offset:
            raise ToolInputError("offset precedes the requested line_start")
        if offset > len(content):
            return error("invalid_input", "offset is beyond the end of the file")
        if offset < line_offset:
            raise ToolInputError("offset precedes the requested line_start")
        line_stop = (
            sum(len(line) for line in lines[:line_end])
            if line_end is not None
            else len(content)
        )
        if offset > line_stop:
            return error("invalid_input", "offset is beyond the requested line_end")
        text, truncated = self._chunk(content, offset, line_stop, max_chars)
        next_offset = offset + len(text) if truncated else None
        next_line_start = None
        if (
            next_offset is not None
            and next_offset < line_stop
            and (next_offset == 0 or content[next_offset - 1] == "\n")
        ):
            next_line_start = line_start + content[offset:next_offset].count("\n")
        return dumps({
            "path": row["path"],
            "sha256": row["sha256"],
            "content_status": row["content_status"],
            "line_start": line_start,
            "line_end": line_start + len(text.splitlines()) - 1 if text else line_start - 1,
            "offset": offset,
            "next_offset": next_offset,
            "next_line_start": next_line_start if truncated else None,
            "content": text,
            "truncated": truncated,
            "total_lines": row["line_count"],
        })

    def _read_config(self, max_chars: int = 50_000) -> str:
        max_chars = _integer(max_chars, "max_chars", 1, 50_000)
        rows = self._rows(
            f"""SELECT path, sha256, content, content_status FROM files
                WHERE path IN ({_CONFIG_PLACEHOLDERS}) ORDER BY path""",
            _CONFIG_PATHS,
        )
        if not rows:
            return error("not_found", "no supported project configuration is indexed")
        configs: dict[str, dict[str, str | bool | int | None]] = {}
        truncated = False
        for row in rows:
            if row["content"] is None or row["content_status"] != "available":
                return error("blocked", "project configuration is unavailable or redacted")
            text = self._bounded_utf8(row["content"], max_chars)
            truncated = len(text) < len(row["content"])
            configs[row["path"]] = {
                "sha256": row["sha256"],
                "content": text,
                "truncated": len(text) < len(row["content"]),
            }
        return dumps({"configs": configs, "truncated": truncated})

    def _get_symbol(self, name: str = "", path: str | None = None,
                    max_chars: int = 20_000) -> str:
        name = _text(name, "name", maximum=300)
        max_chars = _integer(max_chars, "max_chars", 1, 20_000)
        if path is None:
            rows = self._rows(
                """SELECT file_path, kind, name, line_no, body FROM symbols
                   WHERE name = ? ORDER BY file_path, line_no""", (name,),
            )
        else:
            rows = self._rows(
                """SELECT file_path, kind, name, line_no, body FROM symbols
                   WHERE name = ? AND file_path = ? ORDER BY line_no""",
                (name, safe_index_path(path)),
            )
        if not rows:
            return error("not_found", "symbol is not present in the repository index")
        if len(rows) > 1:
            return dumps({
                "error": {"code": "ambiguous", "message": "specify path for this symbol"},
                "candidates": [{
                    "path": row["file_path"], "kind": row["kind"], "line_no": row["line_no"],
                } for row in rows],
            })
        row = rows[0]
        body = row["body"] or ""
        text = self._bounded_utf8(body, max_chars)
        return dumps({
            "path": row["file_path"],
            "kind": row["kind"],
            "name": row["name"],
            "line_no": row["line_no"],
            "body": text,
            "truncated": len(text) < len(body),
        })

    async def _extract_text(
        self,
        path: str,
        media_type: str,
        max_chars: int = 50_000,
        max_source_bytes: int = 10_000_000,
        offset: int = 0,
    ) -> str:
        if self._source_root is None:
            return error("invalid_input", "source_root is required for document extraction")
        try:
            relative_path = safe_index_path(path)
            source = (self._source_root / relative_path).resolve()
            source.relative_to(self._source_root)
        except ToolInputError as exc:
            return error("invalid_input", str(exc))
        except (ValueError, OSError) as exc:
            return error(
                "blocked", f"document is outside the source boundary: {type(exc).__name__}",
            )
        eligibility = self._file_row(relative_path)
        if isinstance(eligibility, str):
            return eligibility
        if eligibility["content_status"] in {
            "path_redacted", "content_secret_pattern", "syntax_error", "extraction_failed",
        }:
            return error("blocked", "document content is redacted or cannot be extracted")
        if eligibility["content_status"] not in {"available", "non_text"}:
            return error("blocked", "document is unavailable or unsupported by the index")
        extractor = self._document_extractors.get(media_type.casefold())
        if extractor is None:
            return error("unsupported_media_type", "no extractor is registered for this media type")
        return await extract_text(
            source,
            extractor,
            media_type=media_type,
            max_source_bytes=max_source_bytes,
            max_content_chars=max_chars,
            timeout_seconds=self.timeout_seconds,
            offset=offset,
        )

    def _list_imports(self, path: str = "", limit: int = 100) -> str:
        path = safe_index_path(path)
        limit = _integer(limit, "limit", 1, 200)
        rows = self._rows(
            "SELECT module, line_no FROM imports WHERE file_path = ? ORDER BY line_no LIMIT ?",
            (path, limit + 1),
        )
        return dumps({
            "path": path,
            "imports": [dict(row) for row in rows[:limit]],
            "truncated": len(rows) > limit,
        })



