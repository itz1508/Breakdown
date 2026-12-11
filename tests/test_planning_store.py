from __future__ import annotations

from workflow.planning import (
    ConversationSelection,
    InMemoryPlanningRunStore,
    PlanningRequest,
    PlanningRun,
    PlanningRunState,
    SQLitePlanningRunStore,
)


def _state() -> PlanningRunState:
    request = PlanningRequest(
        objective="Plan the analytics surface",
        selection_mode="recommendation",
        conversation_selection=ConversationSelection(selected_source_ids=["m1"]),
    )
    run = PlanningRun(request_id=request.request_id, lifecycle_phase="awaiting_user_decision")
    return PlanningRunState(request=request, run=run)


def test_in_memory_planning_run_store_round_trip():
    store = InMemoryPlanningRunStore()
    state = _state()
    store.save(state)
    loaded = store.get(state.run.run_id)
    assert loaded.run.run_id == state.run.run_id
    assert loaded.request.objective == "Plan the analytics surface"


def test_sqlite_planning_run_store_round_trip(tmp_path):
    store = SQLitePlanningRunStore(tmp_path / "planning.db")
    state = _state()
    store.save(state)
    loaded = store.get(state.run.run_id)
    assert loaded.run.lifecycle_phase == "awaiting_user_decision"
    assert loaded.request.request_id == state.request.request_id
