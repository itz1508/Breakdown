"""Approval-gated execution of application-supplied argv verification commands."""

import asyncio
import json
from pathlib import Path

from workflow.sandbox import exec_sandbox

from .base import Tool


class CodeExecutionTool(Tool):
    """Run authorized verification commands and return measured process evidence.

    This is not a general-purpose coding or mutation tool. It must be explicitly
    enabled by the application for a specific run. It is never model-authorized
    merely because its schema is visible.
    """

    model_allowed = False

    def __init__(
        self,
        repo_root: Path,
        *,
        approved: bool = False,
        staged_files: list[tuple[str, str]] | None = None,
        exclude: list[str] | None = None,
        remove: list[str] | None = None,
        timeout: int = 60,
    ) -> None:
        self.repo_root = Path(repo_root)
        self.approved = approved
        self.staged_files = staged_files or []
        self.exclude = exclude or []
        self.remove = remove or []
        self.timeout = timeout
        super().__init__(
            name="code_execution",
            description=(
                "Run application-approved argv verification commands in a disposable workspace. "
                "Returns structured command results with exit_code, status, timed_out, duration, "
                "and bounded output. Output text such as 'pass' is not verification evidence. "
                "The source repository is not modified by this tool. Requires explicit approval."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "commands": {
                        "type": "array",
                        "items": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                        },
                        "description": "Application-approved argv sequences to execute.",
                        "minItems": 1,
                    },
                },
                "required": ["commands"],
                "additionalProperties": False,
            },
        )

    async def execute(self, commands: list[list[str]]) -> str:
        if not self.approved:
            return json.dumps({
                "error": {
                    "code": "unauthorized",
                    "message": "code execution requires explicit application approval",
                }
            })

        def _run() -> str:
            results = exec_sandbox(
                repo_root=self.repo_root,
                staged_files=self.staged_files,
                commands=commands,
                timeout=self.timeout,
                exclude=self.exclude,
                remove=self.remove,
            )
            return json.dumps([
                result.model_dump() | {"valid": result.valid}
                for result in results
            ])

        return await asyncio.to_thread(_run)

