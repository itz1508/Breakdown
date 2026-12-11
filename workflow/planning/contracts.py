"""Canonical planning contracts for the Breakdown planning-only phase."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

SelectionMode = Literal["options", "recommendation"]
RunOutcome = Literal["completed", "partial", "blocked", "failed", "cancelled"]
CheckStatus = Literal["passed", "failed", "blocked", "not_run", "not_applicable"]
PathPresence = Literal["verified_existing", "verified_absent", "unknown"]
PathAction = Literal["keep", "reuse", "modify", "add"]
BundleStatus = Literal["validated_for_review", "partial", "blocked"]
DecisionType = Literal["select", "accept", "edit", "reject"]
Speaker = Literal["user", "assistant", "tool", "system"]


def new_identifier(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _dedupe(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def _normalized_path(path: str) -> str:
    if (
        not isinstance(path, str)
        or not path
        or path.startswith("/")
        or "\\" in path
        or "\x00" in path
    ):
        raise ValueError("path must be a non-empty POSIX-relative path")
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("path must be normalized and stay within the target project")
    return path


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceRef(Contract):
    source_type: str = Field(min_length=1, max_length=64)
    source_id: str = Field(min_length=1, max_length=200)
    revision: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=500)


class ConversationSelection(Contract):
    selected_source_ids: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_ids(self) -> ConversationSelection:
        if len(set(self.selected_source_ids)) != len(self.selected_source_ids):
            raise ValueError("selected_source_ids must be unique")
        return self


class ConversationMessage(Contract):
    message_id: str = Field(min_length=1, max_length=200)
    source_ref: SourceRef
    speaker: Speaker
    content: str = Field(min_length=1)
    selected_position: int = Field(ge=1)
    timestamp: str | None = None
    tool_call_id: str | None = Field(default=None, max_length=200)
    tool_result_for: str | None = Field(default=None, max_length=200)


class ConversationSnapshot(Contract):
    selection: ConversationSelection
    messages: list[ConversationMessage] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_messages(self) -> ConversationSnapshot:
        selected = self.selection.selected_source_ids
        message_ids = [message.message_id for message in self.messages]
        if message_ids != selected:
            raise ValueError("messages must preserve the exact selected source order")
        if len(set(message_ids)) != len(message_ids):
            raise ValueError("messages must be unique")
        positions = [message.selected_position for message in self.messages]
        if positions != list(range(1, len(self.messages) + 1)):
            raise ValueError("selected_position must be contiguous and ordered")
        call_ids = {
            message.tool_call_id
            for message in self.messages
            if message.tool_call_id is not None
        }
        for message in self.messages:
            if message.tool_result_for is not None and message.tool_result_for not in call_ids:
                raise ValueError("tool_result_for must reference a tool_call_id in the snapshot")
        return self


class SummaryItem(Contract):
    item_id: str = Field(default_factory=lambda: new_identifier("summary"))
    text: str = Field(min_length=1)
    source_message_ids: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_sources(self) -> SummaryItem:
        if len(set(self.source_message_ids)) != len(self.source_message_ids):
            raise ValueError("source_message_ids must be unique")
        return self


class ConversationSummary(Contract):
    requirements: list[SummaryItem] = Field(default_factory=list)
    constraints: list[SummaryItem] = Field(default_factory=list)
    decisions: list[SummaryItem] = Field(default_factory=list)
    corrections: list[SummaryItem] = Field(default_factory=list)
    preferences: list[SummaryItem] = Field(default_factory=list)
    proposals: list[SummaryItem] = Field(default_factory=list)
    assumptions: list[SummaryItem] = Field(default_factory=list)
    conflicts: list[SummaryItem] = Field(default_factory=list)
    open_questions: list[SummaryItem] = Field(default_factory=list)

    def all_items(self) -> list[SummaryItem]:
        return [
            *self.requirements,
            *self.constraints,
            *self.decisions,
            *self.corrections,
            *self.preferences,
            *self.proposals,
            *self.assumptions,
            *self.conflicts,
            *self.open_questions,
        ]


class EvaluationRecord(Contract):
    evaluation_id: str = Field(default_factory=lambda: new_identifier("evaluation"))
    source_ref: SourceRef
    scope: str = Field(min_length=1)
    status: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    metrics: dict[str, float | int | str] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)


class EvaluationContextBundle(Contract):
    retrieval_mode: Literal["retrieval_only"] = "retrieval_only"
    records: list[EvaluationRecord] = Field(default_factory=list)


class ResearchFinding(Contract):
    finding_id: str = Field(default_factory=lambda: new_identifier("research"))
    gap: str = Field(min_length=1)
    status: Literal["not_needed", "blocked", "supported"] = "not_needed"
    summary: str = Field(min_length=1)
    source_refs: list[SourceRef] = Field(default_factory=list)


class ResearchFindings(Contract):
    findings: list[ResearchFinding] = Field(default_factory=list)


class TargetProjectPath(Contract):
    path: str
    presence: PathPresence

    @model_validator(mode="after")
    def validate_path(self) -> TargetProjectPath:
        self.path = _normalized_path(self.path)
        return self


class TargetProjectContext(Contract):
    project_id: str = Field(min_length=1, max_length=200)
    revision: str = Field(min_length=1, max_length=200)
    observed_paths: list[TargetProjectPath] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_unique_paths(self) -> TargetProjectContext:
        paths = [item.path for item in self.observed_paths]
        if len(set(paths)) != len(paths):
            raise ValueError("observed_paths must be unique")
        return self

    def observed_presence(self, path: str) -> PathPresence | None:
        normalized = _normalized_path(path)
        for item in self.observed_paths:
            if item.path == normalized:
                return item.presence
        return None


class PlanningContext(Contract):
    conversation_summary: ConversationSummary
    evaluation_context: EvaluationContextBundle
    research_findings: ResearchFindings = Field(default_factory=ResearchFindings)
    target_project_context: TargetProjectContext | None = None


class PlanCandidate(Contract):
    candidate_id: str = Field(default_factory=lambda: new_identifier("candidate"))
    revision: int = Field(default=1, ge=1)
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    design_direction: str = Field(min_length=1)
    dependencies: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    rationale: str = Field(min_length=1)
    supported_claims: list[str] = Field(default_factory=list)
    unresolved_items: list[str] = Field(default_factory=list)


class PlanCandidateEdit(Contract):
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    design_direction: str = Field(min_length=1)
    dependencies: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    rationale: str = Field(min_length=1)
    supported_claims: list[str] = Field(default_factory=list)
    unresolved_items: list[str] = Field(default_factory=list)


class PlanProposal(Contract):
    proposal_id: str = Field(default_factory=lambda: new_identifier("proposal"))
    run_id: str = Field(min_length=1, max_length=200)
    selection_mode: SelectionMode
    candidates: list[PlanCandidate] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_candidates(self) -> PlanProposal:
        keys = [(candidate.candidate_id, candidate.revision) for candidate in self.candidates]
        if len(set(keys)) != len(keys):
            raise ValueError("candidate_id/revision pairs must be unique")
        if self.selection_mode == "options" and len(self.latest_candidates()) < 2:
            raise ValueError("options mode requires at least two distinct candidates")
        return self

    def latest_candidates(self) -> list[PlanCandidate]:
        latest: dict[str, PlanCandidate] = {}
        for candidate in self.candidates:
            current = latest.get(candidate.candidate_id)
            if current is None or candidate.revision > current.revision:
                latest[candidate.candidate_id] = candidate
        return list(latest.values())

    def get_candidate(self, candidate_id: str, revision: int) -> PlanCandidate | None:
        for candidate in self.candidates:
            if candidate.candidate_id == candidate_id and candidate.revision == revision:
                return candidate
        return None

    def next_revision(self, candidate_id: str) -> int:
        revisions = [
            candidate.revision
            for candidate in self.candidates
            if candidate.candidate_id == candidate_id
        ]
        if not revisions:
            raise ValueError("candidate_id is not part of the proposal")
        return max(revisions) + 1


class SelectionDecision(Contract):
    decision_id: str = Field(default_factory=lambda: new_identifier("decision"))
    proposal_id: str = Field(min_length=1, max_length=200)
    candidate_id: str = Field(min_length=1, max_length=200)
    candidate_revision: int = Field(ge=1)
    actor: Literal["user"] = "user"
    decision: DecisionType
    notes: str | None = None
    edited_candidate: PlanCandidateEdit | None = None

    @model_validator(mode="after")
    def validate_edit(self) -> SelectionDecision:
        if self.decision == "edit" and self.edited_candidate is None:
            raise ValueError("edited_candidate is required for edit decisions")
        if self.decision != "edit" and self.edited_candidate is not None:
            raise ValueError("edited_candidate is allowed only for edit decisions")
        return self


class Plan(Contract):
    plan_id: str = Field(default_factory=lambda: new_identifier("plan"))
    proposal_id: str = Field(min_length=1, max_length=200)
    candidate_id: str = Field(min_length=1, max_length=200)
    revision: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    design_direction: str = Field(min_length=1)
    dependencies: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    rationale: str = Field(min_length=1)

    @classmethod
    def from_candidate(cls, proposal_id: str, candidate: PlanCandidate) -> Plan:
        return cls(
            proposal_id=proposal_id,
            candidate_id=candidate.candidate_id,
            revision=candidate.revision,
            title=candidate.title,
            summary=candidate.summary,
            scope=candidate.scope,
            design_direction=candidate.design_direction,
            dependencies=candidate.dependencies,
            tradeoffs=candidate.tradeoffs,
            risks=candidate.risks,
            assumptions=candidate.assumptions,
            rationale=candidate.rationale,
        )


class Feature(Contract):
    feature_id: str = Field(default_factory=lambda: new_identifier("feature"))
    title: str = Field(min_length=1, max_length=200)
    user_outcome: str = Field(min_length=1)
    originating_requirement_ids: list[str] = Field(min_length=1)
    acceptance_criteria: list[str] = Field(min_length=1)
    dependencies: list[str] = Field(default_factory=list)
    verification_expectations: list[str] = Field(default_factory=list)
    priority: str | None = Field(default=None, max_length=50)

    @model_validator(mode="after")
    def normalize_requirement_ids(self) -> Feature:
        self.originating_requirement_ids = _dedupe(self.originating_requirement_ids)
        return self


class ProjectPath(Contract):
    path: str
    purpose: str = Field(min_length=1)
    related_feature_ids: list[str] = Field(min_length=1)
    observed_presence: PathPresence
    intended_action: PathAction
    target_project_id: str | None = Field(default=None, max_length=200)
    target_project_revision: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def validate_rules(self) -> ProjectPath:
        self.path = _normalized_path(self.path)
        self.related_feature_ids = _dedupe(self.related_feature_ids)
        if self.intended_action in {"reuse", "modify"} and self.observed_presence != (
            "verified_existing"
        ):
            raise ValueError("reuse and modify require verified_existing")
        if self.intended_action == "add" and self.observed_presence == "verified_existing":
            raise ValueError("add cannot target a verified_existing path")
        if (
            self.observed_presence != "unknown"
            and (not self.target_project_id or not self.target_project_revision)
        ):
            raise ValueError(
                "verified path states require target_project_id and target_project_revision",
            )
        return self


class ProjectStructure(Contract):
    paths: list[ProjectPath] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_unique_paths(self) -> ProjectStructure:
        values = [item.path for item in self.paths]
        if len(set(values)) != len(values):
            raise ValueError("project structure paths must be unique")
        return self


class ValidationCheck(Contract):
    name: str = Field(min_length=1, max_length=100)
    status: CheckStatus
    method: str = Field(min_length=1, max_length=100)
    details: str = Field(min_length=1)
    blocking: bool = False


class ValidationReport(Contract):
    status: BundleStatus
    checks: list[ValidationCheck] = Field(min_length=1)
    unresolved_items: list[str] = Field(default_factory=list)


class PlanningRequest(Contract):
    request_id: str = Field(default_factory=lambda: new_identifier("request"))
    objective: str = Field(min_length=1)
    conversation_selection: ConversationSelection
    selection_mode: SelectionMode | None = None
    constraints: list[str] = Field(default_factory=list)
    target_project_id: str | None = Field(default=None, max_length=200)
    target_project_revision: str | None = Field(default=None, max_length=200)
    target_project_root: str | None = Field(default=None, max_length=500)
    target_project_context: TargetProjectContext | None = None
    target_is_greenfield: bool = False

    @model_validator(mode="after")
    def validate_target_context(self) -> PlanningRequest:
        if self.target_project_context is not None:
            if (
                self.target_project_id
                and self.target_project_context.project_id != self.target_project_id
            ):
                raise ValueError("target_project_id must match target_project_context.project_id")
            if (
                self.target_project_revision
                and self.target_project_context.revision != self.target_project_revision
            ):
                raise ValueError(
                    "target_project_revision must match target_project_context.revision",
                )
        if self.target_is_greenfield and self.target_project_context is not None:
            raise ValueError("greenfield requests must not include a target_project_context")
        return self


class PlanningRun(Contract):
    run_id: str = Field(default_factory=lambda: new_identifier("run"))
    request_id: str = Field(min_length=1, max_length=200)
    lifecycle_phase: str = Field(min_length=1, max_length=100)
    outcome: RunOutcome | None = None
    proposal_id: str | None = Field(default=None, max_length=200)
    selected_plan_id: str | None = Field(default=None, max_length=200)
    error_message: str | None = None


class PlanningBundle(Contract):
    bundle_id: str = Field(default_factory=lambda: new_identifier("bundle"))
    status: BundleStatus
    request: PlanningRequest
    run: PlanningRun
    plan: Plan
    feature_list: list[Feature] = Field(min_length=1)
    project_structure: ProjectStructure
    selection_decision: SelectionDecision
    validation_report: ValidationReport
    target_project_context: TargetProjectContext | None = None


class PlanningRunState(Contract):
    request: PlanningRequest
    run: PlanningRun
    snapshot: ConversationSnapshot | None = None
    conversation_summary: ConversationSummary | None = None
    evaluation_context: EvaluationContextBundle | None = None
    research_findings: ResearchFindings | None = None
    target_project_context: TargetProjectContext | None = None
    planning_context: PlanningContext | None = None
    proposal: PlanProposal | None = None
    selection_decision: SelectionDecision | None = None
    plan: Plan | None = None
    feature_list: list[Feature] = Field(default_factory=list)
    project_structure: ProjectStructure | None = None
    validation_report: ValidationReport | None = None
    bundle: PlanningBundle | None = None
