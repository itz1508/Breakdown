# Breakdown Summarization Guide

## Runtime Focus

1. Accept supplied plain text or a selected conversation as explicit source segments.
2. Build one provider-neutral prompt template from the validated input.
3. Request one structured summary draft from an injected model callable.
4. Deterministically validate source citations, chronology, role attribution, and required identifiers.
5. Return a concise `SourceSummary` with source-grounded key facts and categorized items.

## Main Interfaces

| Interface | Purpose |
|----------|---------|
| `agents.capabilities.summarization.SessionSummarizer` | Canonical summarization implementation |
| `SourceSummaryInput` | Summarization input for plain text or selected conversations |
| `SourceSegment` | One ordered, source-attributed input segment |
| `SourceSummary` | Concise summary plus categorized extracted items |
| `SummaryInput` / `SessionSummary` | Repo-local event-range compaction contracts |

## Key Constraints

- Summarization is source-grounded and provider-neutral.
- Assistant content cannot be promoted to a user decision during selected-conversation summarization.
- The shipped product no longer includes planning bundles, planning approval, target-project snapshots, or planning checkpoints.
- The inspected historical evaluation path was a local JSON registry, not a verified MLflow artifact reader.
- Repo-local execution helpers under `agents.workflow` and `agents.tools` remain separate from the shipped summarization wheel.
