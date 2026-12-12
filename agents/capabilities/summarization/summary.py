"""Public library façade for source-grounded summarization."""

from __future__ import annotations

import hashlib
import html
import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, ClassVar, Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import AliasChoices, ConfigDict, Field, model_validator

from agents._support import invoke, validate_url

from .contracts import (
    Contract,
    SourceRef,
    SourceSegment,
    SourceSummary,
    SourceSummaryInput,
)
from .summarizer import SessionSummarizer, StructuredGenerationRequest, SummarizationError

PublicChatRole = Literal["user", "assistant", "tool", "system"]


class TextSource(Contract):
    kind: Literal["text"] = "text"
    text: str = Field(min_length=1)
    source_id: str | None = Field(default=None, min_length=1, max_length=200)
    revision: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=500)


class UrlSource(Contract):
    kind: Literal["url"] = "url"
    url: str = Field(min_length=1, max_length=2048)

    @model_validator(mode="after")
    def validate_http_url(self) -> UrlSource:
        self.url = validate_url(self.url)
        return self


class ChatSourceMessage(Contract):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    role: PublicChatRole
    content: str = Field(min_length=1)
    message_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        validation_alias=AliasChoices("message_id", "id"),
    )
    timestamp: str | None = None
    tool_call_id: str | None = Field(default=None, max_length=200)
    tool_result_for: str | None = Field(default=None, max_length=200)


class ChatSource(Contract):
    kind: Literal["chat"] = "chat"
    messages: tuple[ChatSourceMessage, ...] = Field(min_length=1)
    chat_id: str | None = Field(default=None, min_length=1, max_length=200)


SummarySource = TextSource | UrlSource | ChatSource


class Source:
    """Typed constructors for supported public source variants."""

    @staticmethod
    def text(
        text: str,
        *,
        source_id: str | None = None,
        revision: str | None = None,
        location: str | None = None,
    ) -> TextSource:
        return TextSource(
            text=text,
            source_id=source_id,
            revision=revision,
            location=location,
        )

    @staticmethod
    def url(url: str) -> UrlSource:
        return UrlSource(url=url)

    @staticmethod
    def chat(
        messages: Sequence[ChatSourceMessage | Mapping[str, Any]],
        *,
        chat_id: str | None = None,
    ) -> ChatSource:
        normalized = tuple(
            message
            if isinstance(message, ChatSourceMessage)
            else ChatSourceMessage.model_validate(dict(message))
            for message in messages
        )
        return ChatSource(messages=normalized, chat_id=chat_id)


@dataclass(frozen=True)
class UrlFetchResult:
    final_url: str
    content: str
    content_type: str = "text/plain"


UrlFetchFunction = Callable[[str, int, float], UrlFetchResult | Awaitable[UrlFetchResult]]


class Summary:
    """Small public façade that normalizes inputs into ``SourceSummaryInput``."""

    DEFAULT_URL_TIMEOUT = 15.0
    DEFAULT_MAX_URL_RESPONSE_BYTES = 1_000_000
    DEFAULT_MAX_URL_REDIRECTS = 5

    def __init__(
        self,
        generator: Callable[[StructuredGenerationRequest], Any | Awaitable[Any]],
        *,
        model: str | None = None,
        system_prompt: str | None = None,
        timeout: float = 60.0,
        max_source_segments: int = SessionSummarizer.DEFAULT_MAX_SOURCE_SEGMENTS,
        max_source_segment_chars: int = SessionSummarizer.DEFAULT_MAX_SOURCE_SEGMENT_CHARS,
        max_source_total_chars: int = SessionSummarizer.DEFAULT_MAX_SOURCE_TOTAL_CHARS,
        url_fetcher: UrlFetchFunction | None = None,
        url_timeout: float = DEFAULT_URL_TIMEOUT,
        max_url_response_bytes: int = DEFAULT_MAX_URL_RESPONSE_BYTES,
    ) -> None:
        if system_prompt is not None and not system_prompt.strip():
            raise ValueError("system_prompt must be a non-empty string when provided")
        if url_timeout <= 0:
            raise ValueError("url_timeout must be positive")
        if max_url_response_bytes < 1:
            raise ValueError("max_url_response_bytes must be positive")
        self._system_prompt = system_prompt.strip() if system_prompt else None
        self._url_fetcher = url_fetcher or self._default_url_fetch
        self.url_timeout = url_timeout
        self.max_url_response_bytes = max_url_response_bytes
        self._summarizer = SessionSummarizer(
            self._with_system_prompt(generator),
            model=model or getattr(generator, "endpoint_name", "injected"),
            timeout=timeout,
            max_source_segments=max_source_segments,
            max_source_segment_chars=max_source_segment_chars,
            max_source_total_chars=max_source_total_chars,
        )

    async def summarize(
        self,
        *,
        source: SummarySource,
        user_prompt: str,
    ) -> SourceSummary:
        if not isinstance(user_prompt, str) or not user_prompt.strip():
            raise ValueError("user_prompt must be a non-empty string")
        request = await self._to_source_summary_input(source, user_prompt.strip())
        return await self._summarizer.summarize_sources(request)

    def _with_system_prompt(
        self,
        generator: Callable[[StructuredGenerationRequest], Any | Awaitable[Any]],
    ) -> Callable[[StructuredGenerationRequest], Any | Awaitable[Any]]:
        if not self._system_prompt:
            return generator

        def wrapped(request: StructuredGenerationRequest) -> Any | Awaitable[Any]:
            if request.operation != "source_summary" or not request.messages:
                return generator(request)
            messages = list(request.messages)
            first = dict(messages[0])
            if first.get("role") == "system":
                first["content"] = (
                    f"{first['content'].rstrip()}\n\n"
                    "## Trusted application guidance\n"
                    f"{self._system_prompt}"
                )
                messages[0] = first
                request = StructuredGenerationRequest(
                    operation=request.operation,
                    response_model_name=request.response_model_name,
                    response_schema=request.response_schema,
                    messages=tuple(messages),
                )
            return generator(request)

        return wrapped

    async def _to_source_summary_input(
        self,
        source: SummarySource,
        objective: str,
    ) -> SourceSummaryInput:
        if isinstance(source, TextSource):
            return self._text_source_input(source, objective)
        if isinstance(source, ChatSource):
            return self._chat_source_input(source, objective)
        if isinstance(source, UrlSource):
            return await self._url_source_input(source, objective)
        raise TypeError("source must be created with Source.text(), Source.url(), or Source.chat()")

    def _text_source_input(self, source: TextSource, objective: str) -> SourceSummaryInput:
        source_id = source.source_id or self._generated_id("text", source.text)
        segments = self._text_segments(
            source.text,
            source_id=source_id,
            revision=source.revision,
            location=source.location,
        )
        identifiers = {"source_id": source.source_id} if source.source_id else {}
        return SourceSummaryInput(
            objective=objective,
            source_kind="plain_text",
            segments=segments,
            required_identifiers=identifiers,
        )

    async def _url_source_input(self, source: UrlSource, objective: str) -> SourceSummaryInput:
        self._assert_public_remote(source.url)
        fetched = await invoke(
            self._url_fetcher,
            source.url,
            self.max_url_response_bytes,
            self.url_timeout,
            timeout=self.url_timeout,
        )
        if not isinstance(fetched, UrlFetchResult):
            raise SummarizationError("URL fetcher returned an invalid result")
        final_url = validate_url(fetched.final_url)
        self._assert_public_remote(final_url)
        if not isinstance(fetched.content, str) or not fetched.content.strip():
            raise SummarizationError("URL extraction returned no source text")
        segments = self._text_segments(
            fetched.content,
            source_id=final_url,
            location=final_url,
        )
        return SourceSummaryInput(
            objective=objective,
            source_kind="plain_text",
            segments=segments,
            required_identifiers={"url": final_url},
        )

    def _chat_source_input(self, source: ChatSource, objective: str) -> SourceSummaryInput:
        chat_id = source.chat_id or self._generated_id(
            "chat",
            "|".join(f"{message.role}:{message.content}" for message in source.messages),
        )
        segments = tuple(
            SourceSegment(
                segment_id=message.message_id or f"message_{position}",
                source_ref=SourceRef(
                    source_label="message",
                    source_id=message.message_id or f"message_{position}",
                ),
                speaker_role=message.role,
                content=message.content,
                position=position,
                timestamp=message.timestamp,
                tool_call_id=message.tool_call_id,
                tool_result_for=message.tool_result_for,
            )
            for position, message in enumerate(source.messages, start=1)
        )
        identifiers = {"chat_id": source.chat_id} if source.chat_id else {}
        return SourceSummaryInput(
            objective=objective,
            source_kind="selected_conversation",
            source_container_ref=SourceRef(source_label="chat", source_id=chat_id),
            segments=segments,
            required_identifiers=identifiers,
        )

    def _text_segments(
        self,
        text: str,
        *,
        source_id: str,
        revision: str | None = None,
        location: str | None = None,
    ) -> tuple[SourceSegment, ...]:
        chunks = self._split_text(text, self._summarizer.max_source_segment_chars)
        if not chunks:
            raise SummarizationError("source text is empty after normalization")
        locations = self._segment_locations(location, len(chunks))
        return tuple(
            SourceSegment(
                segment_id=f"segment_{index}",
                source_ref=SourceRef(
                    source_label="text",
                    source_id=source_id,
                    revision=revision,
                    location=locations[index - 1],
                ),
                speaker_role="source",
                content=chunk,
                position=index,
            )
            for index, chunk in enumerate(chunks, start=1)
        )

    @staticmethod
    def _split_text(text: str, limit: int) -> tuple[str, ...]:
        normalized = text.replace("\r\n", "\n").strip()
        if not normalized:
            return ()
        paragraphs = [part.strip() for part in re.split(r"\n\s*\n", normalized) if part.strip()]
        chunks: list[str] = []
        for paragraph in paragraphs or [normalized]:
            remaining = paragraph
            while remaining:
                if len(remaining) <= limit:
                    chunks.append(remaining)
                    break
                split_at = remaining.rfind(" ", 0, limit + 1)
                if split_at <= 0:
                    split_at = limit
                chunk = remaining[:split_at].strip()
                if not chunk:
                    chunk = remaining[:limit]
                chunks.append(chunk)
                remaining = remaining[len(chunk):].lstrip()
        return tuple(chunks)

    @staticmethod
    def _segment_locations(base: str | None, count: int) -> tuple[str | None, ...]:
        if count == 1:
            return (base,)
        if base:
            return tuple(f"{base}#segment-{index}" for index in range(1, count + 1))
        return tuple(f"segment-{index}" for index in range(1, count + 1))

    @staticmethod
    def _generated_id(prefix: str, value: str) -> str:
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
        return f"{prefix}_{digest}"

    @classmethod
    def _default_url_fetch(cls, url: str, max_bytes: int, timeout_seconds: float) -> UrlFetchResult:
        current_url = validate_url(url)
        for _ in range(cls.DEFAULT_MAX_URL_REDIRECTS + 1):
            cls._assert_public_remote(current_url)
            response = cls._open_url(current_url, timeout_seconds)
            if 300 <= response.status < 400:
                location = response.headers.get("Location")
                if not isinstance(location, str) or not location.strip():
                    raise SummarizationError(
                        "URL redirect response did not include a Location header",
                    )
                current_url = validate_url(urljoin(current_url, location.strip()))
                continue
            content_type = response.headers.get("Content-Type", "text/plain")
            raw_bytes = cls._read_bounded(response, max_bytes)
            content = cls._extract_text(raw_bytes, content_type)
            if not content:
                raise SummarizationError("URL extraction returned no source text")
            return UrlFetchResult(
                final_url=current_url,
                content=content,
                content_type=content_type,
            )
        raise SummarizationError("URL exceeded the maximum redirect limit")

    @staticmethod
    def _open_url(url: str, timeout_seconds: float):
        class _NoRedirectHandler(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        opener = build_opener(_NoRedirectHandler)
        request = Request(
            url,
            headers={
                "User-Agent": "BreakdownSummary/0.1",
                "Accept": (
                    "text/html, text/plain, text/markdown, "
                    "application/json, application/xhtml+xml"
                ),
            },
        )
        try:
            return opener.open(request, timeout=timeout_seconds)
        except HTTPError as exc:
            if 300 <= exc.code < 400:
                return exc
            raise SummarizationError(f"URL fetch failed with HTTP {exc.code}") from exc
        except URLError as exc:
            raise SummarizationError("URL fetch failed") from exc

    @staticmethod
    def _read_bounded(response, max_bytes: int) -> bytes:
        content_length = response.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    raise SummarizationError("URL response exceeded the configured size limit")
            except ValueError:
                pass
        data = response.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise SummarizationError("URL response exceeded the configured size limit")
        return data

    @staticmethod
    def _extract_text(payload: bytes, content_type: str) -> str:
        lowered = content_type.casefold()
        charset = Summary._charset(content_type)
        decoded = payload.decode(charset, errors="ignore")
        if "html" in lowered:
            parser = _HtmlTextExtractor()
            parser.feed(decoded)
            return parser.text()
        if (
            lowered.startswith("text/")
            or "json" in lowered
            or "xml" in lowered
            or not lowered.strip()
        ):
            return decoded.strip()
        raise SummarizationError(f"unsupported URL content type: {content_type}")

    @staticmethod
    def _charset(content_type: str) -> str:
        for part in content_type.split(";")[1:]:
            key, _, value = part.partition("=")
            if key.strip().casefold() == "charset" and value.strip():
                return value.strip()
        return "utf-8"

    @staticmethod
    def _assert_public_remote(url: str) -> None:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        if not hostname:
            raise SummarizationError("URL must include a hostname")
        try:
            infos = socket.getaddrinfo(
                hostname,
                parsed.port or (443 if parsed.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        except OSError as exc:
            raise SummarizationError("URL host could not be resolved") from exc
        seen: set[str] = set()
        for info in infos:
            address = info[4][0].split("%", 1)[0]
            if address in seen:
                continue
            seen.add(address)
            ip = ipaddress.ip_address(address)
            if (
                ip.is_loopback
                or ip.is_private
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                raise SummarizationError("URL host resolves to a prohibited network address")


class _HtmlTextExtractor(HTMLParser):
    _BLOCK_TAGS: ClassVar[frozenset[str]] = frozenset({
        "article", "aside", "blockquote", "br", "div", "footer", "h1", "h2", "h3",
        "h4", "h5", "h6", "header", "li", "main", "ol", "p", "pre", "section", "tr", "ul",
    })
    _SKIP_TAGS: ClassVar[frozenset[str]] = frozenset({"script", "style", "noscript", "template"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        lowered = tag.casefold()
        if lowered in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if lowered in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.casefold()
        if lowered in self._SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
            return
        if lowered in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth or not data.strip():
            return
        self._parts.append(data)

    def text(self) -> str:
        raw = html.unescape("".join(self._parts))
        lines = [re.sub(r"\s+", " ", line).strip() for line in raw.splitlines()]
        return "\n\n".join(line for line in lines if line)
