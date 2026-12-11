"""Environment-only configuration for Databricks/OpenAI chat inference.

Credentials are resolved at load time and held only in the frozen dataclass;
they are never logged, printed, or persisted to disk.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True, repr=False)
class ChatInferenceSettings:
    """Immutable chat inference configuration loaded from the environment."""

    api_key: str
    model: str
    base_url: str | None

    def __repr__(self) -> str:
        """Redact api_key so credentials never appear in logs or tracebacks."""
        key = self.api_key
        redacted = f"{key[:4]}***{key[-4:]}" if len(key) > 8 else "***"
        return (
            f"ChatInferenceSettings(api_key={redacted!r}, "
            f"model={self.model!r}, base_url={self.base_url!r})"
        )


def load_settings() -> ChatInferenceSettings:
    """Build settings from environment variables.

    Required
    --------
    OPENAI_API_KEY : str
        API key for the OpenAI-compatible endpoint.

    Optional
    --------
    OPENAI_MODEL : str
        Model identifier (default ``gpt-4o-mini``).
    OPENAI_BASE_URL : str
        Base URL override for Databricks serving endpoints or compatible proxies.

    Raises
    ------
    ValueError
        If ``OPENAI_API_KEY`` is missing or empty.
    """
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "OPENAI_API_KEY must be set in the environment"
        )
    model = os.environ.get("OPENAI_MODEL", "").strip() or "gpt-4o-mini"
    raw_url = os.environ.get("OPENAI_BASE_URL", "").strip() or None
    return ChatInferenceSettings(api_key=api_key, model=model, base_url=raw_url)
