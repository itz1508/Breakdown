"""Thin OpenAI chat-completion wrapper with dependency-injectable client.

Credentials are passed only to the OpenAI constructor and held in memory.
They are never set as module-global state, logged, or persisted.
"""

from __future__ import annotations

import logging
from collections.abc import Generator
from typing import Any

from openai import OpenAI, OpenAIError

from .config import ChatInferenceSettings

_log = logging.getLogger(__name__)


class ChatInferenceError(RuntimeError):
    """Chat inference request failed; the original provider error is chained."""


class ChatInferenceClient:
    """OpenAI-compatible chat-completion client with optional streaming.

    Parameters
    ----------
    settings:
        Resolved configuration (API key, model, optional base URL).
    openai_client:
        Pre-built OpenAI client for testing or custom transports.  When
        ``None`` the constructor creates one from *settings*.  Credentials
        are held only in memory, never logged or persisted.
    """

    def __init__(
        self,
        settings: ChatInferenceSettings,
        *,
        openai_client: Any = None,
    ) -> None:
        self.settings = settings
        if openai_client is not None:
            self._client = openai_client
        else:
            self._client = OpenAI(
                api_key=settings.api_key,
                base_url=settings.base_url,
            )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def ask(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 500,
    ) -> str:
        """Send a single user message and return the model reply as plain text.

        Parameters
        ----------
        prompt:
            User message content.
        system_prompt:
            Optional system-level instruction prepended to the conversation.
        model:
            Override the configured default model for this call.
        temperature:
            Sampling temperature (0-2).
        max_tokens:
            Upper bound on response length.

        Raises
        ------
        ChatInferenceError
            Wraps any ``OpenAIError`` from the provider.
        """
        model_name = model or self.settings.model
        messages = self._build_messages(prompt, system_prompt)
        _log.debug("ask model=%s temperature=%s max_tokens=%s", model_name, temperature, max_tokens)
        try:
            completion = self._client.chat.completions.create(
                model=model_name,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = completion.choices[0].message.content
            return (content or "").strip()
        except OpenAIError as exc:
            raise ChatInferenceError(f"OpenAI API error: {exc}") from exc
        except Exception as exc:
            raise ChatInferenceError(f"unexpected error: {exc}") from exc

    def ask_stream(
        self,
        prompt: str,
        *,
        system_prompt: str | None = None,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 500,
    ) -> Generator[str, None, None]:
        """Stream the model reply token-by-token.

        Yields
        ------
        str
            Individual content tokens as they arrive.

        Raises
        ------
        ChatInferenceError
            Wraps any ``OpenAIError`` from the provider.
        """
        model_name = model or self.settings.model
        messages = self._build_messages(prompt, system_prompt)
        _log.debug(
            "ask_stream model=%s temperature=%s max_tokens=%s",
            model_name, temperature, max_tokens,
        )
        try:
            stream = self._client.chat.completions.create(
                model=model_name,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                stream=True,
            )
            for chunk in stream:
                delta = chunk.choices[0].delta
                if delta.content:
                    yield delta.content
        except OpenAIError as exc:
            raise ChatInferenceError(f"OpenAI API error: {exc}") from exc
        except Exception as exc:
            raise ChatInferenceError(f"unexpected error: {exc}") from exc

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_messages(
        prompt: str, system_prompt: str | None,
    ) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        return messages
