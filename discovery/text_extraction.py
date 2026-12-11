"""Explicit, injected document-text extraction, separate from repository indexing."""

from __future__ import annotations

import asyncio
import hashlib
import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from agents._support import ToolTimeoutError, dumps, error, invoke


@dataclass(frozen=True)
class ExtractionResult:
    content: str
    media_type: str = "text/plain"
    page_count: int | None = None


DocumentExtractor = Callable[
    [Path, str, int], ExtractionResult | Awaitable[ExtractionResult]
]


class TextExtractor(Protocol):
    def __call__(
        self, source: Path, media_type: str, max_bytes: int,
    ) -> ExtractionResult | Awaitable[ExtractionResult]: ...


async def extract_text(
    source: Path,
    extractor: TextExtractor,
    *,
    media_type: str,
    max_source_bytes: int = 10_000_000,
    max_content_chars: int = 50_000,
    timeout_seconds: float = 20.0,
    offset: int = 0,
) -> str:
    """Extract bounded text using a caller-provided parser, never during indexing.

    The application resolves and validates the source path. The extractor owns
    format-specific parsing and must not be inferred from a filename or model input.
    """
    if not callable(extractor):
        return error("invalid_input", "a document extractor is required")
    if not isinstance(media_type, str) or not media_type.strip():
        return error("invalid_input", "media_type must be explicitly declared")
    if (
        not isinstance(max_source_bytes, int)
        or isinstance(max_source_bytes, bool)
        or max_source_bytes < 1
    ):
        return error("invalid_input", "max_source_bytes must be a positive integer")
    if (
        not isinstance(max_content_chars, int)
        or isinstance(max_content_chars, bool)
        or not 1 <= max_content_chars <= 50_000
    ):
        return error("invalid_input", "max_content_chars must be from 1 to 50000")
    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds)
        or timeout_seconds <= 0
    ):
        return error("invalid_input", "timeout_seconds must be a finite positive number")
    if timeout_seconds <= 0:
        return error("invalid_input", "timeout_seconds must be positive")
    if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
        return error("invalid_input", "offset must be a nonnegative integer")
    try:
        path = Path(source).resolve(strict=True)
        if not path.is_file() or path.is_symlink():
            return error("blocked", "source must be a regular file inside the application boundary")
        if path.stat().st_size > max_source_bytes:
            return error("too_large", "source exceeds the extraction size limit")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        async with asyncio.timeout(timeout_seconds):
            result = await invoke(
                extractor, path, media_type.strip().casefold(), max_source_bytes,
                timeout=timeout_seconds,
            )
        if not isinstance(result, ExtractionResult):
            return error("extraction_failed", "extractor returned an invalid result")
        if not isinstance(result.content, str):
            return error("extraction_failed", "extractor content must be text")
        if offset > len(result.content):
            return error("invalid_input", "offset is beyond the extracted content")
        if not result.content:
            return error("extraction_empty", "extractor returned no source text")
        remaining = result.content[offset:]
        encoded = remaining.encode("utf-8")[:max_content_chars]
        text = encoded.decode("utf-8", errors="ignore")
        if not text:
            # Never stall continuation because a multibyte code point exceeds
            # the requested byte budget. Preserve one complete code point.
            text = remaining[0]
        return dumps({
            "content": text,
            "media_type": result.media_type,
            "page_count": result.page_count,
            "source_sha256": digest,
            "offset": offset,
            "truncated": len(text) < len(remaining),
            "next_offset": offset + len(text) if len(text) < len(remaining) else None,
        })
    except FileNotFoundError:
        return error("not_found", "document does not exist")
    except (TimeoutError, ToolTimeoutError):
        return error("timeout", "document extraction exceeded its time limit", retryable=True)
    except Exception as exc:
        # Parser implementations are application-supplied and may raise custom
        # extraction exceptions. Do not expose their potentially sensitive text.
        return error("extraction_failed", f"document extraction failed ({type(exc).__name__})")
