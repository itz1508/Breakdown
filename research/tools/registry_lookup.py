"""registry_lookup - query a package registry for metadata.

Tool subclass. No SDK dependency. OpenAI-compatible to_dict() format.
Caller-injected implementation — no hardcoded registry provider.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

from agents.tools.base import Tool


class RegistryLookupTool(Tool):
    """Look up a package in a registry via a caller-provided function.

    The tool contract is fixed. The implementation is injected so this
    works with PyPI, npm, or any other registry without changing this file.
    The lookup_fn must accept (package_name: str, registry: str) and
    return a dict with at minimum: name, version, found.
    """

    def __init__(self, lookup_fn: Callable[[str, str], dict[str, Any]]) -> None:
        self.lookup_fn = lookup_fn
        super().__init__(
            name="registry_lookup",
            description=(
                "Look up a package in a registry (pypi or npm). Returns the "
                "package name, latest version, description, and dependency list. "
                "Use to verify a dependency exists and check its current version "
                "before adding it to the project. Does not return source code or "
                "changelogs. Returns found:false if the package is not found."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "package_name": {
                        "type": "string",
                        "description": "Package name to look up.",
                        "minLength": 1,
                    },
                    "registry": {
                        "type": "string",
                        "enum": ["pypi", "npm"],
                        "description": "Which registry to query.",
                    },
                },
                "required": ["package_name", "registry"],
                "additionalProperties": False,
            },
        )

    async def execute(self, package_name: str, registry: str) -> str:
        """Call the injected lookup function and return JSON."""

        def _run() -> str:
            try:
                result = self.lookup_fn(package_name, registry)
                return json.dumps(result)
            except Exception as exc:
                return json.dumps({"error": str(exc)})

        return await asyncio.to_thread(_run)

