"""Databricks/OpenAI chat inference integration.

Provides a thin, testable wrapper around the OpenAI Chat Completion API
configured entirely from environment variables.  Credentials are held
only in memory and are never logged or persisted.
"""

from .client import ChatInferenceClient, ChatInferenceError
from .config import ChatInferenceSettings, load_settings

__all__ = [
    "ChatInferenceClient",
    "ChatInferenceError",
    "ChatInferenceSettings",
    "load_settings",
]
