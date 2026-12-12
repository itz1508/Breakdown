from __future__ import annotations

import pytest

from agents.capabilities.summarization import StructuredGenerationRequest
from system.integration.databricks import (
    DatabricksStructuredGenerationError,
    DatabricksStructuredGenerator,
)


class _FakeApiClient:
    def __init__(self, response):
        self.response = response
        self.calls: list[dict] = []

    def do(self, method, *, path=None, body=None, headers=None, **kwargs):
        self.calls.append({
            "method": method,
            "path": path,
            "body": body,
            "headers": headers,
            "kwargs": kwargs,
        })
        return self.response


class _FakeWorkspaceClient:
    def __init__(self, response):
        self.api_client = _FakeApiClient(response)


def _request(schema: dict | None = None) -> StructuredGenerationRequest:
    return StructuredGenerationRequest(
        operation="source_summary",
        response_model_name="SourceSummaryDraft",
        response_schema=schema or {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "summary_text": {"type": "string"},
                "summary_source_segment_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "category": {"type": "string"},
                            "text": {"type": "string"},
                            "source_segment_ids": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                        "required": ["category", "text", "source_segment_ids"],
                    },
                },
            },
            "required": ["summary_text", "summary_source_segment_ids"],
        },
        messages=(
            {"role": "system", "content": "Return JSON."},
            {"role": "user", "content": "Summarize the source."},
        ),
    )


def test_databricks_structured_generator_uses_root_level_response_format_request():
    workspace = _FakeWorkspaceClient({
        "choices": [{
            "message": {
                "content": (
                    '{"summary_text":"ok","summary_source_segment_ids":["s1"],'
                    '"items":[]}'
                ),
            },
        }],
    })
    generator = DatabricksStructuredGenerator(
        "databricks-gpt-oss-120b",
        workspace_client=workspace,
    )

    result = generator(_request())

    assert result == {
        "summary_text": "ok",
        "summary_source_segment_ids": ["s1"],
        "items": [],
    }
    assert workspace.api_client.calls == [{
        "method": "POST",
        "path": "/serving-endpoints/databricks-gpt-oss-120b/invocations",
        "body": {
            "messages": [
                {"role": "system", "content": "Return JSON."},
                {"role": "user", "content": "Summarize the source."},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "SourceSummaryDraft",
                    "schema": _request().response_schema,
                    "strict": True,
                },
            },
        },
        "headers": {
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        "kwargs": {},
    }]


def test_databricks_structured_generator_validates_schema_before_invocation():
    workspace = _FakeWorkspaceClient({"choices": []})
    generator = DatabricksStructuredGenerator("databricks-gpt-oss-120b", workspace_client=workspace)
    bad_schema = {
        "type": "object",
        "properties": {
            "item": {"$ref": "#/$defs/Missing"},
        },
    }

    with pytest.raises(
        DatabricksStructuredGenerationError,
        match="invalid structured-output schema",
    ):
        generator(_request(schema=bad_schema))
    assert workspace.api_client.calls == []


def test_databricks_structured_generator_accepts_single_text_block_content():
    workspace = _FakeWorkspaceClient({
        "choices": [{
            "message": {
                "content": [{
                    "type": "text",
                    "text": (
                        '{"summary_text":"ok","summary_source_segment_ids":["s1"],'
                        '"items":[]}'
                    ),
                }],
            },
        }],
    })
    generator = DatabricksStructuredGenerator("databricks-gpt-oss-120b", workspace_client=workspace)

    result = generator(_request())

    assert result["summary_text"] == "ok"


def test_databricks_structured_generator_rejects_non_json_content():
    workspace = _FakeWorkspaceClient({
        "choices": [{
            "message": {
                "content": "not json",
            },
        }],
    })
    generator = DatabricksStructuredGenerator("databricks-gpt-oss-120b", workspace_client=workspace)

    with pytest.raises(
        DatabricksStructuredGenerationError,
        match="Databricks returned non-JSON structured content",
    ):
        generator(_request())


def test_databricks_structured_generator_rejects_profile_and_workspace_client_together():
    with pytest.raises(ValueError, match="mutually exclusive"):
        DatabricksStructuredGenerator(
            "databricks-gpt-oss-120b",
            workspace_client=_FakeWorkspaceClient({"choices": []}),
            profile="BREAKDOWN",
        )
