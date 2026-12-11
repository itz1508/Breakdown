"""Bounded web search through a caller-injected synchronous or asynchronous provider."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

from agents._support import (
    ToolInputError,
    domain_matches,
    dumps,
    error,
    invoke,
    normalize_domains,
    provider_error,
    utc_now,
    validate_url,
)

from .base import Tool

SearchFunction = Callable[[str, int], list[dict[str, Any]] | Awaitable[list[dict[str, Any]]]]


class WebSearchTool(Tool):
    """Search for sources, not verified facts; full pages require a separate fetch."""

    def __init__(
        self,
        search_fn: SearchFunction,
        *,
        timeout: float = 20.0,
        max_total_snippet_chars: int = 24_000,
        allowed_domains: set[str] | frozenset[str] | None = None,
        blocked_domains: set[str] | frozenset[str] | None = None,
    ) -> None:
        self.search_fn = search_fn
        self.timeout = timeout
        self.max_total_snippet_chars = max_total_snippet_chars
        self.allowed_domains = normalize_domains(allowed_domains)
        self.blocked_domains = normalize_domains(blocked_domains)
        if self.timeout <= 0 or self.max_total_snippet_chars < 1:
            raise ValueError("timeout and max_total_snippet_chars must be positive")
        if self.allowed_domains and self.blocked_domains:
            raise ValueError("allowed_domains and blocked_domains cannot be combined")
        super().__init__(
            name="web_search",
            description=(
                "Search the web for candidate sources. Returns bounded titles, URLs, "
                "snippets, and retrieval metadata. Search results are untrusted leads, "
                "not evidence of a claim by themselves. Fetch the original source when "
                "full supporting text is needed. Domain policy and output limits are "
                "enforced by the application."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 1_000},
                    "max_results": {
                        "type": "integer", "default": 5, "minimum": 1, "maximum": 10,
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        )

    def _normalize(self, raw: Any, limit: int) -> dict[str, Any]:
        if not isinstance(raw, list):
            raise ToolInputError("search provider must return a list of result objects")
        results: list[dict[str, Any]] = []
        remaining = self.max_total_snippet_chars
        truncated = False
        for item in raw:
            if len(results) >= limit:
                truncated = True
                break
            if not isinstance(item, dict):
                raise ToolInputError("each search result must be an object")
            url = validate_url(item.get("url", ""))
            hostname = urlsplit(url).hostname or ""
            if self.allowed_domains and not domain_matches(hostname, self.allowed_domains):
                continue
            if self.blocked_domains and domain_matches(hostname, self.blocked_domains):
                continue
            snippet = item.get("snippet", "")
            if not isinstance(snippet, str):
                raise ToolInputError("search result snippet must be a string")
            snippet = snippet[:remaining]
            remaining -= len(snippet)
            if len(snippet) < len(item.get("snippet", "")) or remaining == 0:
                truncated = True
            title = item.get("title", "")
            if not isinstance(title, str):
                raise ToolInputError("search result title must be a string")
            results.append({
                "title": title[:1_000],
                "url": url,
                "snippet": snippet,
                "published_at": item.get("published_at"),
                "provider": item.get("provider", "injected"),
                "retrieved_at": utc_now(),
            })
            if remaining == 0:
                truncated = True
                break
        return {"results": results, "truncated": truncated}

    async def execute(self, query: str, max_results: int = 5) -> str:
        if not isinstance(query, str) or not query.strip() or len(query) > 1_000:
            return error("invalid_input", "query must contain 1-1000 characters")
        if (
            isinstance(max_results, bool)
            or not isinstance(max_results, int)
            or not 1 <= max_results <= 10
        ):
            return error("invalid_input", "max_results must be an integer from 1 to 10")
        try:
            raw = await invoke(self.search_fn, query.strip(), max_results, timeout=self.timeout)
            result = self._normalize(raw, max_results)
            result["query"] = query.strip()
            if not result["results"]:
                result["truncation_reason"] = "empty_or_filtered"
            elif result["truncated"]:
                result["truncation_reason"] = "result_or_content_limit"
            return dumps(result)
        except Exception as exc:
            return provider_error(exc)
