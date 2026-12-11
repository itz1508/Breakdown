"""MLflow/OpenAI tracing configuration loaded only from the environment.

Enabling autologging instruments OpenAI calls; it does not change agent behavior,
authorization, execution evidence, or prove remote trace persistence.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class MLflowSettings:
    host: str
    tracking_uri: str
    registry_uri: str
    experiment_id: str


def resolve_mlflow_settings(
    env: Mapping[str, str] | None = None,
) -> MLflowSettings:
    """Resolve MLflow settings from the environment without mutating MLflow state."""
    environment = env or os.environ
    host = environment.get("DATABRICKS_HOST", "").strip()
    parsed = urlsplit(host)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("DATABRICKS_HOST must be an HTTPS workspace URL without credentials")
    experiment_id = environment.get("MLFLOW_EXPERIMENT_ID", "").strip()
    if not experiment_id.isdigit():
        raise ValueError("MLFLOW_EXPERIMENT_ID must be a numeric experiment ID")
    return MLflowSettings(
        host=host.rstrip("/"),
        tracking_uri=environment.get("MLFLOW_TRACKING_URI", "databricks").strip()
        or "databricks",
        registry_uri=environment.get("MLFLOW_REGISTRY_URI", "databricks-uc").strip()
        or "databricks-uc",
        experiment_id=experiment_id,
    )


def apply_mlflow_settings(settings: MLflowSettings) -> MLflowSettings:
    """Apply resolved MLflow settings and enable OpenAI autologging."""
    import mlflow

    mlflow.set_tracking_uri(settings.tracking_uri)
    mlflow.set_registry_uri(settings.registry_uri)
    mlflow.set_experiment(experiment_id=settings.experiment_id)
    mlflow.openai.autolog()
    return settings


def configure_mlflow() -> MLflowSettings:
    """Set local MLflow configuration and enable OpenAI autologging.

    This performs no remote experiment lookup. Remote credentials and experiment
    existence are checked only by a live, explicitly invoked provider request.
    """
    return apply_mlflow_settings(resolve_mlflow_settings())


def openai_client():
    """Create an ordinary OpenAI client after MLflow instrumentation is enabled."""
    from openai import OpenAI

    configure_mlflow()
    return OpenAI()
