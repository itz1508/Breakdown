from __future__ import annotations

from pathlib import Path

import pytest

from workflow.planning import (
    ConversationMessage,
    ConversationSelection,
    ConversationSnapshot,
    Feature,
    FilesystemTargetProjectInspector,
    GapAwareResearchPolicy,
    InMemoryPlanningRunStore,
    PlanCandidate,
    PlanCandidateEdit,
    PlanningEngine,
    PlanningRequest,
    PlanProposal,
    ProjectPath,
    ProjectStructure,
    SelectionDecision,
    SourceRef,
    StaticEvaluationSourceAdapter,
    SummaryItem,
)


def _request(
    *,
    selection_mode: str = "options",
    with_target: bool = False,
    target_root: Path | None = None,
) -> PlanningRequest:
    return PlanningRequest(
        objective="Plan a reporting workflow for the selected conversation.",
        selection_mode=selection_mode,
        conversation_selection=ConversationSelection(selected_source_ids=["m1", "m2"]),
        target_project_id="target-project" if with_target else None,
        target_project_revision="rev-1" if with_target else None,
        target_project_root=str(target_root) if target_root else None,
    )


async def _snapshot_provider(request: PlanningRequest) -> ConversationSnapshot:
    return ConversationSnapshot(
        selection=request.conversation_selection,
        messages=[
            ConversationMessage(
                message_id="m1",
                source_ref=SourceRef(source_type="conversation", source_id="m1"),
                speaker="user",
                content="The product must stop at planning.",
                selected_position=1,
            ),
            ConversationMessage(
                message_id="m2",
                source_ref=SourceRef(source_type="conversation", source_id="m2"),
                speaker="user",
                content="The generated structure should reflect the selected plan.",
                selected_position=2,
            ),
        ],
    )


async def _summary_provider(request: PlanningRequest, snapshot: ConversationSnapshot):
    return {
        "requirements": [
            SummaryItem(
                item_id="req_plan_boundary",
                text="Breakdown stops at planning output.",
                source_message_ids=["m1"],
            ),
            SummaryItem(
                item_id="req_structure",
                text="Project structure maps to the selected plan.",
                source_message_ids=["m2"],
            ),
        ],
        "constraints": [
            SummaryItem(
                item_id="constraint_mutation",
                text="No repository mutation occurs in this phase.",
                source_message_ids=["m1"],
            ),
        ],
    }


async def _proposal_provider(request, run, context):
    candidates = [
        PlanCandidate(
            candidate_id="candidate_alpha",
            revision=1,
            title="Planning-first architecture",
            summary="Keep synthesis and validation in one application-owned flow.",
            scope="Conversation-to-plan bundle",
            design_direction="Single planning workflow",
            dependencies=["selected conversation input", "retrieved evaluation context"],
            tradeoffs=["Less runtime complexity"],
            risks=["Needs exact revision tracking"],
            assumptions=["No repository mutation in this phase"],
            rationale="Matches the v3.1.0 planning boundary.",
        ),
    ]
    if request.selection_mode == "options":
        candidates.append(
            PlanCandidate(
                candidate_id="candidate_beta",
                revision=1,
                title="Planning with stronger adapter seams",
                summary="Separate adapters for input, evaluation, and target-project reads.",
                scope="Conversation-to-plan bundle",
                design_direction="Adapter-heavy planning workflow",
                dependencies=["selected conversation input", "retrieved evaluation context"],
                tradeoffs=["More seams to maintain"],
                risks=["More surface area"],
                assumptions=["Read-only adapters only"],
                rationale="Keeps boundaries explicit for later integrations.",
            ),
        )
    return PlanProposal(
        run_id=run.run_id,
        selection_mode=request.selection_mode,
        candidates=candidates,
    )


async def _feature_provider(plan, context):
    return [
        Feature(
            feature_id="feature_planning_bundle",
            title="Validated planning handoff",
            user_outcome="Users receive a validated planning bundle instead of code changes.",
            originating_requirement_ids=["req_plan_boundary"],
            acceptance_criteria=[
                "Produces a selected plan with validation results.",
                "Stops before repository mutation.",
            ],
            verification_expectations=["Bundle validation passes"],
        ),
        Feature(
            feature_id="feature_project_structure",
            title="Project structure mapping",
            user_outcome="Users see proposed paths mapped to the selected plan.",
            originating_requirement_ids=["req_structure"],
            acceptance_criteria=["Each path maps to at least one feature."],
            dependencies=["feature_planning_bundle"],
            verification_expectations=["Path-to-feature mapping is complete"],
        ),
    ]


async def _structure_provider(plan, features, context):
    if context.target_project_context is not None:
        return ProjectStructure(
            paths=[
                ProjectPath(
                    path="src/app.py",
                    purpose="Existing application entrypoint remains in the target structure.",
                    related_feature_ids=["feature_planning_bundle"],
                    observed_presence="verified_existing",
                    intended_action="reuse",
                    target_project_id=context.target_project_context.project_id,
                    target_project_revision=context.target_project_context.revision,
                ),
                ProjectPath(
                    path="docs/planning_bundle.md",
                    purpose="Stores the generated planning handoff artifact.",
                    related_feature_ids=[
                        "feature_planning_bundle",
                        "feature_project_structure",
                    ],
                    observed_presence="verified_absent",
                    intended_action="add",
                    target_project_id=context.target_project_context.project_id,
                    target_project_revision=context.target_project_context.revision,
                ),
            ],
        )
    return ProjectStructure(
        paths=[
            ProjectPath(
                path="docs/planning_bundle.md",
                purpose="Stores the generated planning handoff artifact.",
                related_feature_ids=["feature_planning_bundle", "feature_project_structure"],
                observed_presence="unknown",
                intended_action="add",
            ),
        ],
    )


def _engine(*, target_inspector=None) -> PlanningEngine:
    return PlanningEngine(
        run_store=InMemoryPlanningRunStore(),
        snapshot_provider=_snapshot_provider,
        summary_provider=_summary_provider,
        evaluation_adapter=StaticEvaluationSourceAdapter(),
        research_policy=GapAwareResearchPolicy(),
        proposal_provider=_proposal_provider,
        feature_provider=_feature_provider,
        structure_provider=_structure_provider,
        target_inspector=target_inspector,
    )


async def test_planning_engine_returns_proposal_before_user_selection():
    engine = _engine()
    progress = await engine.plan(_request())
    assert progress.run.lifecycle_phase == "awaiting_user_decision"
    assert len(progress.proposal.latest_candidates()) == 2


async def test_planning_engine_resume_select_builds_validated_bundle(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "src").mkdir()
    (target / "src" / "app.py").write_text("print('hello')\n", encoding="utf-8")
    engine = _engine(target_inspector=FilesystemTargetProjectInspector())
    progress = await engine.plan(_request(with_target=True, target_root=target))
    result = await engine.resume(
        progress.run.run_id,
        SelectionDecision(
            proposal_id=progress.proposal.proposal_id,
            candidate_id="candidate_alpha",
            candidate_revision=1,
            decision="select",
        ),
    )
    assert result.bundle is not None
    assert result.bundle.status == "validated_for_review"
    assert result.run.outcome == "completed"


async def test_planning_engine_edit_creates_new_candidate_revision():
    engine = _engine()
    progress = await engine.plan(_request())
    result = await engine.resume(
        progress.run.run_id,
        SelectionDecision(
            proposal_id=progress.proposal.proposal_id,
            candidate_id="candidate_alpha",
            candidate_revision=1,
            decision="edit",
            edited_candidate=PlanCandidateEdit(
                title="Planning-first architecture (edited)",
                summary="Edited after user review.",
                scope="Conversation-to-plan bundle",
                design_direction="Single planning workflow",
                dependencies=["selected conversation input"],
                tradeoffs=["Slightly narrower scope"],
                risks=["Needs review"],
                assumptions=["Still no repository mutation"],
                rationale="Capture the user's exact revision before selection.",
            ),
        ),
    )
    assert result.bundle is None
    assert result.proposal is not None
    revised = result.proposal.get_candidate("candidate_alpha", 2)
    assert revised is not None
    assert revised.title.endswith("(edited)")


async def test_planning_engine_reject_marks_run_blocked():
    engine = _engine()
    progress = await engine.plan(_request(selection_mode="recommendation"))
    result = await engine.resume(
        progress.run.run_id,
        SelectionDecision(
            proposal_id=progress.proposal.proposal_id,
            candidate_id="candidate_alpha",
            candidate_revision=1,
            decision="reject",
        ),
    )
    assert result.bundle is None
    assert result.run.outcome == "blocked"


async def test_planning_engine_requires_explicit_selection_mode():
    engine = _engine()
    request = PlanningRequest(
        objective="Plan the analytics experience",
        conversation_selection=ConversationSelection(selected_source_ids=["m1"]),
    )
    with pytest.raises(ValueError, match="selection_mode must be explicit"):
        await engine.plan(request)
