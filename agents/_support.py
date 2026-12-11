"""Dependency-neutral bounded-tool result and input helpers.

This module does not import concrete tools, discovery, or workflow packages. It is
safe to import while any of those packages is still initializing.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, TypeVar

T = TypeVar("T")


class ToolInputError(ValueError):
    """A tool argument failed application-side validation."""


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def error(code: str, message: str, *, retryable: bool = False) -> str:
    """Return a structured, machine-readable error without sensitive internals."""
    return dumps({"error": {"code": code, "message": message, "retryable": retryable}})


def bounded_text(value: Any, limit: int, *, field: str = "value") -> tuple[str, bool]:
    if not isinstance(value, str):
        raise ToolInputError(f"{field} must be a string")
    return value[:limit], len(value) > limit


def validate_url(value: str) -> str:
    from urllib.parse import urlsplit

    if not isinstance(value, str) or len(value) > 2048:
        raise ToolInputError("url must be a non-empty string of at most 2048 characters")
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError as exc:
        raise ToolInputError("url is invalid") from exc
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ToolInputError("only HTTP(S) URLs with a hostname are allowed")
    if parsed.username is not None or parsed.password is not None:
        raise ToolInputError("URLs containing credentials are not allowed")
    return value


def domain_matches(hostname: str, domains: set[str] | frozenset[str]) -> bool:
    host = hostname.rstrip(".").casefold()
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def normalize_domains(domains: set[str] | frozenset[str] | None) -> frozenset[str]:
    result: set[str] = set()
    for raw in domains or ():
        if not isinstance(raw, str):
            raise ToolInputError("domain entries must be strings")
        domain = raw.strip().rstrip(".").casefold()
        if not domain or "/" in domain or ":" in domain or domain.startswith("."):
            raise ToolInputError(f"invalid domain: {raw!r}")
        result.add(domain)
    return frozenset(result)


class ToolTimeoutError(TimeoutError):
    def __init__(self, timeout: float) -> None:
        self.timeout = timeout
        super().__init__(f"operation exceeded its {timeout:g}-second limit")


async def invoke(
    fn: Callable[..., T | Awaitable[T]], *args: Any, timeout: float, **kwargs: Any,
) -> T:
    """Await async dependencies directly and isolate blocking ones in a thread."""

    async def call() -> T:
        if inspect.iscoroutinefunction(fn):
            value = fn(*args, **kwargs)
        else:
            value = await asyncio.to_thread(fn, *args, **kwargs)
        if inspect.isawaitable(value):
            return await value
        return value

    try:
        async with asyncio.timeout(timeout):
            return await call()
    except TimeoutError as exc:
        raise ToolTimeoutError(timeout) from exc


def provider_error(exc: Exception) -> str:
    """Map provider exceptions to safe machine-readable errors."""
    if isinstance(exc, ToolTimeoutError):
        return error("timeout", str(exc), retryable=True)
    if isinstance(exc, ToolInputError):
        return error("invalid_input", str(exc))
    if isinstance(exc, (ConnectionError, ConnectionRefusedError)):
        return error("provider_error", "external provider could not be reached", retryable=True)
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return error("timeout", "external provider timed out", retryable=True)
    if isinstance(exc, (ValueError, TypeError, KeyError)):
        return error("provider_error", "external provider returned an invalid response")
    return error("provider_error", f"external provider failed ({type(exc).__name__})")
