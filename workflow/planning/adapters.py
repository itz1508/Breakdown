"""Planning-only read adapters and policy helpers."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from .contracts import (
    ConversationSummary,
    EvaluationContextBundle,
    EvaluationRecord,
    PlanningRequest,
    ResearchFinding,
    ResearchFindings,
    SourceRef,
    TargetProjectContext,
    TargetProjectPath,
)


class EvaluationSourceAdapter(Protocol):
    def retrieve(
        self, request: PlanningRequest, summary: ConversationSummary,
    ) -> EvaluationContextBundle: ...


class StaticEvaluationSourceAdapter:
    """Return pre-authorized evaluation records without executing evaluators."""

    def __init__(
        self,
        records: list[EvaluationRecord] | None = None,
        *,
        lookup: (
            Callable[[PlanningRequest, ConversationSummary], list[EvaluationRecord]] | None
        ) = None,
    ) -> None:
        self._records = records or []
        self._lookup = lookup

    def retrieve(
        self, request: PlanningRequest, summary: ConversationSummary,
    ) -> EvaluationContextBundle:
        if self._lookup is not None:
            records = self._lookup(request, summary)
        else:
            records = list(self._records)
        return EvaluationContextBundle(records=records)


class ResearchPolicy(Protocol):
    def resolve(
        self,
        request: PlanningRequest,
        summary: ConversationSummary,
        evaluation_context: EvaluationContextBundle,
    ) -> ResearchFindings: ...


class GapAwareResearchPolicy:
    """Skip or block research; never fetch external sources in this phase."""

    def __init__(self, *, authorized_sources: tuple[str, ...] = ()) -> None:
        self.authorized_sources = authorized_sources

    def resolve(
        self,
        request: PlanningRequest,
        summary: ConversationSummary,
        evaluation_context: EvaluationContextBundle,
    ) -> ResearchFindings:
        if not summary.open_questions and not summary.conflicts:
            return ResearchFindings(
                findings=[
                    ResearchFinding(
                        gap="no material research gap",
                        status="not_needed",
                        summary="Research is skipped because the planning context is sufficient.",
                    ),
                ],
            )
        if not self.authorized_sources:
            return ResearchFindings(
                findings=[
                    ResearchFinding(
                        gap="material gap remains",
                        status="blocked",
                        summary=(
                            "Research is blocked because no authorized external source is "
                            "configured for this planning phase."
                        ),
                    ),
                ],
            )
        return ResearchFindings(
            findings=[
                ResearchFinding(
                    gap="authorized sources configured",
                    status="blocked",
                    summary=(
                        "Research adapters are intentionally not implemented in the planning-only "
                        "phase; use retrieved evidence only."
                    ),
                    source_refs=[
                        SourceRef(source_type="policy", source_id=source)
                        for source in self.authorized_sources
                    ],
                ),
            ],
        )


class TargetProjectInspector(Protocol):
    def inspect(
        self, request: PlanningRequest,
    ) -> TargetProjectContext | None: ...


class FilesystemTargetProjectInspector:
    """Read-only filesystem snapshot for target-project path evidence."""

    def inspect(self, request: PlanningRequest) -> TargetProjectContext | None:
        if (
            not request.target_project_id
            or not request.target_project_revision
            or not request.target_project_root
        ):
            return None
        root = Path(request.target_project_root)
        if not root.exists() or not root.is_dir():
            raise FileNotFoundError("target_project_root must exist and be a directory")
        observed: list[TargetProjectPath] = []
        for path in sorted(root.rglob("*")):
            relative = path.relative_to(root).as_posix()
            if not relative:
                continue
            observed.append(
                TargetProjectPath(
                    path=relative,
                    presence="verified_existing",
                ),
            )
        return TargetProjectContext(
            project_id=request.target_project_id,
            revision=request.target_project_revision,
            observed_paths=observed,
        )
