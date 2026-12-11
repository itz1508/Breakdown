"""Optional MLflow integration (requires the ``observability`` extra).

This remains a legacy compatibility observer that opens a separate trace.
Prefer ``observability.guard_integrations.ActiveTraceMlflowGuardObserver`` or
``system.guardrails.chat.execute_chat_request(..., tracing=...)`` for
production traced execution.

    from system.guardrails.chat.integrations.mlflow import MlflowGuardObserver
"""

from .tracing import MlflowGuardObserver

__all__ = ["MlflowGuardObserver"]
