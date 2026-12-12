"""Databricks workspace integrations."""

from .structured_generation import (
    DatabricksStructuredGenerationError,
    DatabricksStructuredGenerator,
)

__all__ = [
    "DatabricksStructuredGenerationError",
    "DatabricksStructuredGenerator",
]
