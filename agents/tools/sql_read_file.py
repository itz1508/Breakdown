"""Model-facing repository exploration backed by FilesExplorer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from discovery.explorer import FilesExplorer
from discovery.text_extraction import DocumentExtractor

from .base import Tool


class SQLReadFile(Tool):
    """Read indexed files and metadata, never arbitrary application databases."""

    def __init__(
        self,
        db_path: str,
        *,
        source_root: Path | None = None,
        document_extractors: dict[str, DocumentExtractor] | None = None,
    ) -> None:
        self._index_path = db_path
        self._explorer = FilesExplorer(
            db_path,
            source_root=source_root,
            document_extractors=document_extractors,
        )
        super().__init__(
            name="sql_read_file",
            description=(
                "Read an indexed repository through bounded operations: scan, search_files, "
                "read_file, read_config, get_symbol, list_imports, extract_text, or a "
                "compatibility query. "
                "read-only SELECT/WITH over files, symbols, and imports for compatibility. "
                "No operation reads arbitrary filesystem paths or writes to the database."
            ),
            input_schema=repository_input_schema(),
        )

    async def execute(self, operation: str, **kwargs: Any) -> str:
        return await self._explorer.execute(operation, **kwargs)


def repository_input_schema() -> dict[str, Any]:
    scalar = {"oneOf": [
        {"type": "string"}, {"type": "integer"}, {"type": "number"},
        {"type": "boolean"}, {"type": "null"},
    ]}
    return {
        "type": "object",
        "properties": {
            "operation": {
                "type": "string",
                "enum": [
                    "scan", "search_files", "read_file", "read_config",
                    "get_symbol", "list_imports", "extract_text", "query",
                ],
            },
            "path": {"type": "string", "description": "Normalized indexed POSIX path."},
            "query": {"type": "string", "description": "Literal file search text."},
            "sql": {"type": "string", "description": "One compatibility SELECT/WITH query."},
            "params": {"type": "array", "items": scalar, "default": []},
            "max_rows": {"type": "integer", "minimum": 1, "maximum": 200, "default": 100},
            "path_prefix": {"type": "string", "default": ""},
            "prefix": {"type": "string", "default": ""},
            "line_start": {"type": "integer", "minimum": 1, "default": 1},
            "line_end": {"type": "integer", "minimum": 1},
            "offset": {
                "type": "integer", "minimum": 0, "default": 0,
                "description": "Character cursor for continuation of read_file/extract_text.",
            },
            "max_chars": {"type": "integer", "minimum": 1, "maximum": 50_000, "default": 50_000},
            "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 20},
            "name": {"type": "string", "description": "Exact Python symbol name."},
            "media_type": {
                "type": "string",
                "description": "Declared document media type, e.g. application/pdf.",
            },
            "max_source_bytes": {
                "type": "integer", "minimum": 1, "default": 10_000_000,
            },
        },
        "required": ["operation"],
        "additionalProperties": False,
    }
