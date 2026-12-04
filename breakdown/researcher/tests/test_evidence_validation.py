from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

import breakdown.researcher.agent as researcher_agent
from breakdown.researcher.agent import (
    Researcher,
    _normalize_evidence,
    _validate_coverage,
)
from breakdown.shared.base import RoleOperationError
from breakdown.shared.models import (
    BaselineMap,
    EvidenceRecord,
    NormalizedEvidence,
    ResearchExecutionInput,
    ResearchExecutionOutput,
    ResearchProposalOutput,
    ResearchQuestion,
    ResearchRecord,
    ResearchTodo,
    ResearchTodoItem,
    ResolvedQuestion,
    ScaffoldingEntry,
    SourceCheckpoint,
    UnresolvedQuestion,
)


def _input(question_ids: tuple[str, ...]) -> ResearchExecutionInput:
    proposal = ResearchProposalOutput.model_construct(
        research_questions=tuple(
            ResearchQuestion(question_id=value, text=value, reason="approved") for value in question_ids
        )
    )
    return ResearchExecutionInput.model_construct(research_proposal=proposal)


def _output(record: ResearchRecord) -> ResearchExecutionOutput:
    return ResearchExecutionOutput.model_construct(research_record=record)


def _evidence(evidence_id: str = "ev-1") -> EvidenceRecord:
    return EvidenceRecord.model_construct(
        evidence_id=evidence_id,
        claim="A source-backed claim",
        source_identity="source",
        source_location="source://location",
    )


def test_normalized_evidence_is_derived_from_evidence_records() -> None:
    evidence = _evidence()
    injected = NormalizedEvidence(
        evidence_ref="forged-ref",
        normalized_form="model-authored normalization",
        source_identity="forged-source",
        source_location="forged-location",
    )
    record = ResearchRecord.model_construct(
        record_id="record-1",
        evidence=(evidence,),
        normalized_evidence=(injected,),
    )

    normalized = _normalize_evidence(record)

    assert len(normalized) == 1
    assert normalized[0].evidence_ref == "ev-1"
    assert normalized[0].normalized_form == "A source-backed claim"
    assert normalized[0].source_identity == "source"
    assert normalized[0].source_location == "source://location"


def test_coverage_rejects_unapproved_questions() -> None:
    record = ResearchRecord.model_construct(
        record_id="record-1",
        resolved_questions=(
            ResolvedQuestion(question_id="q-unapproved", answer="answer", evidence_refs=("ev-1",)),
        ),
        evidence=(_evidence(),),
    )

    with pytest.raises(RoleOperationError, match="unapproved questions"):
        _validate_coverage(_output(record), _input(("q-approved",)))


def test_coverage_rejects_resolved_questions_with_unknown_evidence_refs() -> None:
    record = ResearchRecord.model_construct(
        record_id="record-1",
        resolved_questions=(
            ResolvedQuestion(question_id="q1", answer="answer", evidence_refs=("ev-missing",)),
        ),
        evidence=(_evidence(),),
    )

    with pytest.raises(RoleOperationError, match="unknown evidence"):
        _validate_coverage(_output(record), _input(("q1",)))


def test_coverage_rejects_contradictions_with_unknown_evidence_refs() -> None:
    from breakdown.shared.models import Contradiction

    record = ResearchRecord.model_construct(
        record_id="record-1",
        unresolved_questions=(
            UnresolvedQuestion(question_id="q1", text="q1", missing_information="missing source"),
        ),
        contradictions=(
            Contradiction(topic="topic", positions=("one", "two"), evidence_refs=("ev-missing",)),
        ),
    )

    with pytest.raises(RoleOperationError, match="unknown evidence"):
        _validate_coverage(_output(record), _input(("q1",)))


def test_researcher_rebuilds_baseline_map_from_the_source_checkpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    actual_file = tmp_path / "actual.py"
    actual_file.write_text("def actual_symbol():\n    return True\n", encoding="utf-8")
    now = datetime.now(UTC)
    question = ResearchQuestion(question_id="q1", text="q1", reason="approved")
    source_checkpoint = SourceCheckpoint(
        repository_identity="verified-repository",
        file_hashes={"actual.py": "a" * 64},
        captured_at=now,
    )
    forged_baseline = BaselineMap(
        repository_identity="forged-repository",
        entries=(
            ScaffoldingEntry(
                path="invented.py",
                category="source",
                responsibility="Invented module",
            ),
        ),
        created_at=now,
    )
    record = ResearchRecord(
        record_id="record-1",
        unresolved_questions=(
            UnresolvedQuestion(question_id="q1", text="q1", missing_information="external source unavailable"),
        ),
        baseline_map=forged_baseline,
    )
    output = ResearchExecutionOutput(
        research_record=record,
        report_summary="External evidence was not available.",
        research_todo=ResearchTodo(items=(ResearchTodoItem(question_id="q1"),)),
    )
    proposal = ResearchProposalOutput.model_construct(research_questions=(question,))
    input_value = ResearchExecutionInput.model_construct(
        research_proposal=proposal,
        source_checkpoint=source_checkpoint,
    )

    class FakeTools:
        root = tmp_path

        def allowed_names(self) -> tuple[str, ...]:
            return ()

    async def return_output(*args: Any, **kwargs: Any) -> ResearchExecutionOutput:
        return output

    monkeypatch.setattr(researcher_agent, "generate_structured", return_output)
    researcher = Researcher(backend=cast(Any, object()), tools=cast(Any, FakeTools()))

    actual_output = asyncio.run(researcher.execute_research(input_value, context=cast(Any, None)))

    assert actual_output.research_record.baseline_map is not None
    assert actual_output.research_record.baseline_map.repository_identity == "verified-repository"
    assert [item.path for item in actual_output.research_record.baseline_map.entries] == ["actual.py"]
    assert actual_output.research_record.baseline_map.entries[0].exports == ("actual_symbol",)
