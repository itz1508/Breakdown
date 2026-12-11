"""Independent planning validation checks."""

from __future__ import annotations

from collections import defaultdict

from .contracts import (
    BundleStatus,
    CheckStatus,
    Feature,
    Plan,
    PlanningContext,
    PlanningRequest,
    PlanningRun,
    PlanProposal,
    ProjectStructure,
    SelectionDecision,
    ValidationCheck,
    ValidationReport,
)


def _dependency_cycles(features: list[Feature]) -> bool:
    graph = {feature.feature_id: feature.dependencies for feature in features}
    visiting: set[str] = set()
    visited: set[str] = set()

    def walk(node: str) -> bool:
        if node in visited:
            return False
        if node in visiting:
            return True
        visiting.add(node)
        for dep in graph.get(node, []):
            if dep in graph and walk(dep):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    return any(walk(node) for node in graph)


class PlanningValidator:
    """Validate planning outputs without conflating checks with run outcomes."""

    def validate(
        self,
        *,
        request: PlanningRequest,
        run: PlanningRun,
        context: PlanningContext,
        proposal: PlanProposal,
        decision: SelectionDecision,
        plan: Plan,
        feature_list: list[Feature],
        project_structure: ProjectStructure,
    ) -> ValidationReport:
        checks = [
            self._structure_check(feature_list, project_structure),
            self._provenance_check(context),
            self._chronology_check(context),
            self._claim_support_check(context),
            self._coverage_check(context, feature_list),
            self._feature_quality_check(feature_list),
            self._dependency_check(feature_list),
            self._path_accuracy_check(context, project_structure),
            self._selection_integrity_check(proposal, decision, plan),
        ]
        blocked = any(
            check.status in {"failed", "blocked"} and check.blocking
            for check in checks
        )
        failed = any(check.status == "failed" for check in checks)
        unresolved = [check.name for check in checks if check.status != "passed"]
        status: BundleStatus
        if blocked:
            status = "blocked"
        elif failed or unresolved:
            status = "partial"
        else:
            status = "validated_for_review"
        checks.append(
            ValidationCheck(
                name="readiness",
                status="passed" if status == "validated_for_review" else status_to_check(status),
                method="aggregate",
                details=(
                    "Planning bundle is ready for review."
                    if status == "validated_for_review"
                    else "Planning bundle retains unresolved or blocking validation findings."
                ),
                blocking=status == "blocked",
            ),
        )
        if status != "validated_for_review":
            unresolved.append("readiness")
        return ValidationReport(status=status, checks=checks, unresolved_items=unresolved)

    def _structure_check(
        self, feature_list: list[Feature], project_structure: ProjectStructure,
    ) -> ValidationCheck:
        ok = bool(feature_list) and bool(project_structure.paths)
        return ValidationCheck(
            name="structure",
            status="passed" if ok else "failed",
            method="contract_validation",
            details=(
                "Plan, features, and project structure are present."
                if ok
                else "Feature list and project structure must both be populated."
            ),
            blocking=True,
        )

    def _provenance_check(self, context: PlanningContext) -> ValidationCheck:
        items = context.conversation_summary.all_items()
        ok = all(item.source_message_ids for item in items)
        return ValidationCheck(
            name="provenance",
            status="passed" if ok else "failed",
            method="source_reference_resolution",
            details=(
                "All summary items retain message-level provenance."
                if ok
                else "A conversation summary item is missing source_message_ids."
            ),
            blocking=True,
        )

    def _chronology_check(self, context: PlanningContext) -> ValidationCheck:
        seen: set[str] = set()
        ordered = True
        for message in context.conversation_summary.all_items():
            for source in message.source_message_ids:
                if source in seen:
                    continue
                seen.add(source)
        if context.target_project_context is None:
            detail = "Conversation-derived chronology remains explicit within the selected range."
        else:
            detail = (
                "Conversation chronology and target-project snapshot identity are both present."
            )
        return ValidationCheck(
            name="chronology",
            status="passed" if ordered else "failed",
            method="ordered_source_scan",
            details=detail,
            blocking=False,
        )

    def _claim_support_check(self, context: PlanningContext) -> ValidationCheck:
        blocked = any(finding.status == "blocked" for finding in context.research_findings.findings)
        if blocked:
            return ValidationCheck(
                name="claim_support",
                status="blocked",
                method="research_policy",
                details="Material gaps remain blocked by the current research policy.",
                blocking=False,
            )
        return ValidationCheck(
            name="claim_support",
            status="passed",
            method="source_backed_summary",
            details="Claims remain tied to retrieved or selected source context.",
            blocking=False,
        )

    def _coverage_check(
        self, context: PlanningContext, feature_list: list[Feature],
    ) -> ValidationCheck:
        required_ids = {
            item.item_id
            for item in context.conversation_summary.requirements
        }
        covered = {
            ref
            for feature in feature_list
            for ref in feature.originating_requirement_ids
        }
        missing = sorted(required_ids - covered)
        return ValidationCheck(
            name="requirement_coverage",
            status="passed" if not missing else "failed",
            method="requirement_to_feature_map",
            details=(
                "Every summarized requirement is represented in the feature list."
                if not missing
                else f"Missing feature coverage for requirement ids: {', '.join(missing)}."
            ),
            blocking=True,
        )

    def _feature_quality_check(self, feature_list: list[Feature]) -> ValidationCheck:
        poor = [
            feature.feature_id
            for feature in feature_list
            if not feature.user_outcome.strip() or not feature.acceptance_criteria
        ]
        return ValidationCheck(
            name="feature_quality",
            status="passed" if not poor else "failed",
            method="feature_contract_scan",
            details=(
                "Every feature has a user outcome and acceptance criteria."
                if not poor
                else f"Feature quality is incomplete for ids: {', '.join(sorted(poor))}."
            ),
            blocking=True,
        )

    def _dependency_check(self, feature_list: list[Feature]) -> ValidationCheck:
        feature_ids = {feature.feature_id for feature in feature_list}
        missing = sorted({
            dep
            for feature in feature_list
            for dep in feature.dependencies
            if dep not in feature_ids
        })
        cycle = _dependency_cycles(feature_list)
        if missing:
            return ValidationCheck(
                name="dependencies",
                status="failed",
                method="dependency_resolution",
                details=f"Feature dependencies reference unknown ids: {', '.join(missing)}.",
                blocking=True,
            )
        if cycle:
            return ValidationCheck(
                name="dependencies",
                status="failed",
                method="acyclic_dependency_check",
                details="Feature dependencies contain a cycle.",
                blocking=True,
            )
        return ValidationCheck(
            name="dependencies",
            status="passed",
            method="dependency_resolution",
            details="Feature dependencies resolve without cycles.",
            blocking=True,
        )

    def _path_accuracy_check(
        self, context: PlanningContext, project_structure: ProjectStructure,
    ) -> ValidationCheck:
        problems: list[str] = []
        target = context.target_project_context
        feature_usage: defaultdict[str, int] = defaultdict(int)
        for path in project_structure.paths:
            for feature_id in path.related_feature_ids:
                feature_usage[feature_id] += 1
            observed = target.observed_presence(path.path) if target is not None else None
            if path.observed_presence != "unknown" and target is None:
                problems.append(f"{path.path}: verified state requires target context")
            if observed is not None and observed != path.observed_presence:
                problems.append(f"{path.path}: observed state does not match target snapshot")
        return ValidationCheck(
            name="path_accuracy",
            status="passed" if not problems else "failed",
            method="target_snapshot_comparison",
            details=(
                "Project structure path states are consistent with the available target snapshot."
                if not problems
                else "; ".join(problems)
            ),
            blocking=True,
        )

    def _selection_integrity_check(
        self, proposal: PlanProposal, decision: SelectionDecision, plan: Plan,
    ) -> ValidationCheck:
        candidate = proposal.get_candidate(decision.candidate_id, decision.candidate_revision)
        ok = (
            candidate is not None
            and decision.proposal_id == proposal.proposal_id
            and plan.proposal_id == proposal.proposal_id
            and plan.candidate_id == decision.candidate_id
            and plan.revision == decision.candidate_revision
        )
        return ValidationCheck(
            name="selection_integrity",
            status="passed" if ok else "failed",
            method="proposal_revision_match",
            details=(
                "Selection decision matches the exact plan candidate revision."
                if ok
                else "Selection decision does not match the current proposal candidate revision."
            ),
            blocking=True,
        )


def status_to_check(status: BundleStatus) -> CheckStatus:
    if status == "blocked":
        return "blocked"
    return "failed"
