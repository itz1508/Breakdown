# Breakdown Planning Guide

## Runtime Order

1. Accept an explicit `PlanningRequest`.
2. Capture an exact `ConversationSnapshot` from the selected turn references.
3. Produce a typed `ConversationSummary`.
4. Retrieve existing evaluation context only.
5. Apply the configured research policy.
6. Generate a `PlanProposal`.
7. Resume with the user's exact `SelectionDecision`.
8. Build `feature_list`, `ProjectStructure`, `ValidationReport`, and the final
   `PlanningBundle`.

## Main Interfaces

| Interface | Purpose |
|----------|---------|
| `workflow.planning.PlanningEngine` | Entry point for `plan(...)` and `resume(...)` |
| `PlanningRequest` | Explicit planning input envelope |
| `PlanProposal` | User-reviewable planning candidate container |
| `SelectionDecision` | Exact user choice tied to candidate revision |
| `PlanningBundle` | Final validated planning handoff |

## Adapter Boundaries

| Adapter | Current role |
|--------|---------------|
| `StaticEvaluationSourceAdapter` | Retrieves existing evaluation records only |
| `GapAwareResearchPolicy` | Skips or blocks research without external fetches |
| `FilesystemTargetProjectInspector` | Builds a read-only target snapshot |

## Key Constraints

- Planning stops before code generation or repository mutation.
- `selection_mode` must be explicit.
- Proposal continuation must use the exact stored candidate revision.
- `ProjectStructure` path facts must come from the target project snapshot, not the
  Breakdown repository.
- Validation checks remain separate from run outcome.
