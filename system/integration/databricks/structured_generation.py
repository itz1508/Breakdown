"""Databricks structured-generation adapter for Breakdown summarization.

This repo-local integration remains outside the default Breakdown wheel. It
translates the existing ``StructuredGenerationRequest`` into a Databricks Model
Serving chat invocation with a root-level ``response_format`` JSON Schema.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from agents.capabilities.summarization.summarizer import StructuredGenerationRequest

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient


class DatabricksStructuredGenerationError(RuntimeError):
    """Databricks structured generation failed before a valid JSON body was returned."""


class DatabricksStructuredGenerator:
    """Callable adapter backed by Databricks SDK authentication and API transport."""

    def __init__(
        self,
        endpoint_name: str,
        *,
        workspace_client: WorkspaceClient | None = None,
        profile: str | None = None,
    ) -> None:
        endpoint = endpoint_name.strip()
        if not endpoint:
            raise ValueError("endpoint_name must be a non-empty string")
        if workspace_client is not None and profile is not None:
            raise ValueError("workspace_client and profile are mutually exclusive")
        self.endpoint_name = endpoint
        self._workspace_client = workspace_client
        self.profile = profile

    def __call__(self, request: StructuredGenerationRequest) -> dict[str, Any]:
        self._validate_schema(request.response_schema)
        try:
            response = self._get_workspace_client().api_client.do(
                "POST",
                path=f"/serving-endpoints/{self.endpoint_name}/invocations",
                body=self._request_body(request),
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
            )
        except Exception as exc:
            raise DatabricksStructuredGenerationError(
                f"Databricks serving invocation failed: {type(exc).__name__}",
            ) from exc
        return self._parse_response(response)

    @staticmethod
    def _validate_schema(schema: dict[str, Any]) -> None:
        try:
            from jsonschema.validators import Draft202012Validator
        except Exception as exc:
            raise DatabricksStructuredGenerationError(
                "jsonschema is required to validate Databricks structured-output schemas",
            ) from exc
        try:
            Draft202012Validator.check_schema(schema)
            DatabricksStructuredGenerator._validate_internal_refs(schema, schema)
        except Exception as exc:
            raise DatabricksStructuredGenerationError(
                f"invalid structured-output schema: {type(exc).__name__}",
            ) from exc

    @staticmethod
    def _validate_internal_refs(root: Any, current: Any) -> None:
        if isinstance(current, dict):
            for key, value in current.items():
                if key == "$ref":
                    DatabricksStructuredGenerator._resolve_ref(root, value)
                else:
                    DatabricksStructuredGenerator._validate_internal_refs(root, value)
        elif isinstance(current, list):
            for value in current:
                DatabricksStructuredGenerator._validate_internal_refs(root, value)

    @staticmethod
    def _resolve_ref(root: Any, ref: Any) -> Any:
        if not isinstance(ref, str) or not ref.startswith("#/"):
            raise ValueError("only internal JSON Schema refs are supported")
        current = root
        for token in ref[2:].split("/"):
            token = token.replace("~1", "/").replace("~0", "~")
            if not isinstance(current, dict) or token not in current:
                raise ValueError(f"{ref!r} does not exist in the response schema")
            current = current[token]
        return current

    def _get_workspace_client(self) -> WorkspaceClient:
        if self._workspace_client is not None:
            return self._workspace_client
        try:
            from databricks.sdk import WorkspaceClient
        except Exception as exc:
            raise DatabricksStructuredGenerationError(
                "databricks-sdk is required for Databricks structured generation",
            ) from exc
        kwargs: dict[str, Any] = {}
        if self.profile is not None:
            kwargs["profile"] = self.profile
        self._workspace_client = WorkspaceClient(**kwargs)
        return self._workspace_client

    @staticmethod
    def _request_body(request: StructuredGenerationRequest) -> dict[str, Any]:
        return {
            "messages": [dict(message) for message in request.messages],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": request.response_model_name,
                    "schema": request.response_schema,
                    "strict": True,
                },
            },
        }

    @classmethod
    def _parse_response(cls, response: Any) -> dict[str, Any]:
        if not isinstance(response, dict):
            raise DatabricksStructuredGenerationError("Databricks returned a non-object response")
        try:
            content = response["choices"][0]["message"]["content"]
        except Exception as exc:
            raise DatabricksStructuredGenerationError(
                "Databricks response is missing choices[0].message.content",
            ) from exc
        if isinstance(content, dict):
            return content
        if isinstance(content, list):
            content = cls._single_text_block(content)
        if not isinstance(content, str):
            raise DatabricksStructuredGenerationError(
                "Databricks structured response content must be a JSON string",
            )
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise DatabricksStructuredGenerationError(
                "Databricks returned non-JSON structured content",
            ) from exc
        if not isinstance(parsed, dict):
            raise DatabricksStructuredGenerationError(
                "Databricks structured response must decode to a JSON object",
            )
        return parsed

    @staticmethod
    def _single_text_block(content: list[Any]) -> str:
        text_blocks = [
            block.get("text")
            for block in content
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ]
        if len(text_blocks) != 1:
            raise DatabricksStructuredGenerationError(
                "Databricks structured response must contain exactly one text block",
            )
        return text_blocks[0]
