"""Planning-only orchestration entrypoints."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from agents._support import invoke

from .adapters import (
    EvaluationSourceAdapter,
    ResearchPolicy,
    TargetProjectInspector,
)
from .contracts import (
    ConversationSnapshot,
    ConversationSummary,
    Feature,
    Plan,
    PlanCandidate,
    PlanningBundle,
    PlanningContext,
    PlanningRequest,
    PlanningRun,
    PlanningRunState,
    PlanProposal,
    ProjectStructure,
    SelectionDecision,
    ValidationReport,
)
from .store import PlanningRunStore
from .validation import PlanningValidator

SnapshotProvider = Callable[
    [PlanningRequest],
    ConversationSnapshot | Awaitable[ConversationSnapshot],
]
SummaryProvider = Callable[
    [PlanningRequest, ConversationSnapshot],
    ConversationSummary | Awaitable[ConversationSummary],
]
ProposalProvider = Callable[
    [PlanningRequest, PlanningRun, PlanningContext],
    PlanProposal | Awaitable[PlanProposal],
]
FeatureProvider = Callable[
    [Plan, PlanningContext],
    list[Feature] | Awaitable[list[Feature]],
]
StructureProvider = Callable[
    [Plan, list[Feature], PlanningContext],
    ProjectStructure | Awaitable[ProjectStructure],
]


class PlanningProgress:
    def __init__(self, run: PlanningRun, proposal: PlanProposal) -> None:
        self.run = run
        self.proposal = proposal


class PlanningExecutionResult:
    def __init__(
        self,
        run: PlanningRun,
        *,
        proposal: PlanProposal | None = None,
        bundle: PlanningBundle | None = None,
        validation_report: ValidationReport | None = None,
    ) -> None:
        self.run = run
        self.proposal = proposal
        self.bundle = bundle
        self.validation_report = validation_report


class PlanningEngine:
    """Two-step planning flow: propose first, then resume with a user decision."""

    def __init__(
        self,
        *,
        run_store: PlanningRunStore,
        snapshot_provider: SnapshotProvider,
        summary_provider: SummaryProvider,
        evaluation_adapter: EvaluationSourceAdapter,
        research_policy: ResearchPolicy,
        proposal_provider: ProposalProvider,
        feature_provider: FeatureProvider,
        structure_provider: StructureProvider,
        validator: PlanningValidator | None = None,
        target_inspector: TargetProjectInspector | None = None,
        timeout: float = 30.0,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        self.run_store = run_store
        self.snapshot_provider = snapshot_provider
        self.summary_provider = summary_provider
        self.evaluation_adapter = evaluation_adapter
        self.research_policy = research_policy
        self.proposal_provider = proposal_provider
        self.feature_provider = feature_provider
        self.structure_provider = structure_provider
        self.validator = validator or PlanningValidator()
        self.target_inspector = target_inspector
        self.timeout = timeout

    async def plan(self, request: PlanningRequest) -> PlanningProgress:
        if request.selection_mode is None:
            raise ValueError("selection_mode must be explicit for planning requests")
        run = PlanningRun(request_id=request.request_id, lifecycle_phase="intake_validated")
        snapshot = ConversationSnapshot.model_validate(
            await invoke(
            self.snapshot_provider, request, timeout=self.timeout,
        )
        )
        summary = ConversationSummary.model_validate(
            await invoke(
            self.summary_provider, request, snapshot, timeout=self.timeout,
        )
        )
        evaluation_context = self.evaluation_adapter.retrieve(request, summary)
        target_context = request.target_project_context
        if target_context is None and self.target_inspector is not None:
            target_context = self.target_inspector.inspect(request)
        research_findings = self.research_policy.resolve(request, summary, evaluation_context)
        planning_context = PlanningContext(
            conversation_summary=summary,
            evaluation_context=evaluation_context,
            research_findings=research_findings,
            target_project_context=target_context,
        )
        run.lifecycle_phase = "awaiting_user_decision"
        proposal = PlanProposal.model_validate(
            await invoke(
                self.proposal_provider,
                request,
                run,
                planning_context,
                timeout=self.timeout,
            ),
        )
        run.proposal_id = proposal.proposal_id
        state = PlanningRunState(
            request=request,
            run=run,
            snapshot=snapshot,
            conversation_summary=summary,
            evaluation_context=evaluation_context,
            research_findings=research_findings,
            target_project_context=target_context,
            planning_context=planning_context,
            proposal=proposal,
        )
        self.run_store.save(state)
        return PlanningProgress(run=run, proposal=proposal)

    async def resume(
        self, run_id: str, decision: SelectionDecision,
    ) -> PlanningExecutionResult:
        state = self.run_store.get(run_id)
        proposal = state.proposal
        if proposal is None or state.planning_context is None:
            raise ValueError("planning run has no pending proposal")
        if decision.proposal_id != proposal.proposal_id:
            raise ValueError("selection decision does not match the stored proposal")
        candidate = proposal.get_candidate(decision.candidate_id, decision.candidate_revision)
        if candidate is None:
            raise ValueError("selection decision does not match a stored candidate revision")

        if decision.decision == "edit":
            revised = self._revised_candidate(candidate, proposal, decision)
            proposal = PlanProposal(
                proposal_id=proposal.proposal_id,
                run_id=proposal.run_id,
                selection_mode=proposal.selection_mode,
                candidates=[*proposal.candidates, revised],
            )
            state.proposal = proposal
            state.selection_decision = decision
            state.run.lifecycle_phase = "awaiting_user_decision"
            self.run_store.save(state)
            return PlanningExecutionResult(run=state.run, proposal=proposal)

        if decision.decision == "reject":
            state.selection_decision = decision
            state.run.lifecycle_phase = "selection_rejected"
            state.run.outcome = "blocked"
            self.run_store.save(state)
            return PlanningExecutionResult(run=state.run, proposal=proposal)

        plan = Plan.from_candidate(proposal.proposal_id, candidate)
        features = [
            Feature.model_validate(feature)
            for feature in await invoke(
                self.feature_provider, plan, state.planning_context, timeout=self.timeout,
            )
        ]
        structure = ProjectStructure.model_validate(
            await invoke(
                self.structure_provider,
                plan,
                features,
                state.planning_context,
                timeout=self.timeout,
            ),
        )
        validation = self.validator.validate(
            request=state.request,
            run=state.run,
            context=state.planning_context,
            proposal=proposal,
            decision=decision,
            plan=plan,
            feature_list=features,
            project_structure=structure,
        )
        state.selection_decision = decision
        state.plan = plan
        state.feature_list = features
        state.project_structure = structure
        state.validation_report = validation
        state.run.selected_plan_id = plan.plan_id
        state.run.lifecycle_phase = "result_delivered"
        state.run.outcome = bundle_status_to_run_outcome(validation.status)
        bundle = PlanningBundle(
            status=validation.status,
            request=state.request,
            run=state.run,
            plan=plan,
            feature_list=features,
            project_structure=structure,
            selection_decision=decision,
            validation_report=validation,
            target_project_context=state.target_project_context,
        )
        state.bundle = bundle
        self.run_store.save(state)
        return PlanningExecutionResult(
            run=state.run,
            bundle=bundle,
            validation_report=validation,
        )

    @staticmethod
    def _revised_candidate(
        candidate: PlanCandidate,
        proposal: PlanProposal,
        decision: SelectionDecision,
    ) -> PlanCandidate:
        if decision.edited_candidate is None:
            raise ValueError("edit decisions require edited_candidate content")
        revised = decision.edited_candidate
        return PlanCandidate(
            candidate_id=candidate.candidate_id,
            revision=proposal.next_revision(candidate.candidate_id),
            title=revised.title,
            summary=revised.summary,
            scope=revised.scope,
            design_direction=revised.design_direction,
            dependencies=revised.dependencies,
            tradeoffs=revised.tradeoffs,
            risks=revised.risks,
            assumptions=revised.assumptions,
            rationale=revised.rationale,
            supported_claims=revised.supported_claims,
            unresolved_items=revised.unresolved_items,
        )


def bundle_status_to_run_outcome(status: str) -> str:
    if status == "validated_for_review":
        return "completed"
    if status == "partial":
        return "partial"
    return "blocked"
