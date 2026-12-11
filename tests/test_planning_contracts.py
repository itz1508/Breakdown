from __future__ import annotations

import pytest

from workflow.planning import (
    ConversationMessage,
    ConversationSelection,
    ConversationSnapshot,
    PathAction,
    PathPresence,
    PlanCandidate,
    PlanProposal,
    ProjectPath,
    SourceRef,
)


def test_conversation_snapshot_requires_exact_selected_order():
    selection = ConversationSelection(selected_source_ids=["m1", "m2"])
    with pytest.raises(ValueError, match="exact selected source order"):
        ConversationSnapshot(
            selection=selection,
            messages=[
                ConversationMessage(
                    message_id="m2",
                    source_ref=SourceRef(source_type="conversation", source_id="m2"),
                    speaker="user",
                    content="second",
                    selected_position=1,
                ),
                ConversationMessage(
                    message_id="m1",
                    source_ref=SourceRef(source_type="conversation", source_id="m1"),
                    speaker="assistant",
                    content="first",
                    selected_position=2,
                ),
            ],
        )


def test_options_mode_requires_two_distinct_candidates():
    with pytest.raises(ValueError, match="at least two distinct candidates"):
        PlanProposal(
            run_id="run_1",
            selection_mode="options",
            candidates=[
                PlanCandidate(
                    candidate_id="candidate_1",
                    revision=1,
                    title="Only option",
                    summary="A single option",
                    scope="Build one path",
                    design_direction="Single path",
                    rationale="Need at least two in options mode",
                ),
            ],
        )


@pytest.mark.parametrize(
    ("presence", "action", "valid"),
    [
        ("verified_existing", "reuse", True),
        ("verified_existing", "modify", True),
        ("verified_absent", "add", True),
        ("unknown", "add", True),
        ("verified_absent", "reuse", False),
        ("unknown", "modify", False),
        ("verified_existing", "add", False),
    ],
)
def test_project_path_presence_and_action_rules(
    presence: PathPresence,
    action: PathAction,
    valid: bool,
):
    kwargs = {
        "path": "src/app.py",
        "purpose": "Main app entrypoint",
        "related_feature_ids": ["feature_1"],
        "observed_presence": presence,
        "intended_action": action,
    }
    if presence != "unknown":
        kwargs["target_project_id"] = "target"
        kwargs["target_project_revision"] = "abc123"
    if valid:
        path = ProjectPath(**kwargs)
        assert path.observed_presence == presence
        assert path.intended_action == action
    else:
        with pytest.raises(ValueError):
            ProjectPath(**kwargs)
