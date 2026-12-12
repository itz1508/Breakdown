# Breakdown Summarization Guide

See `ENTRY_CATALOG.md` for the practical engineering reference used to select, implement, compose, and expose the smallest suitable programming and application entries. It is a forward-looking construction guide, not a required architecture or a repository implementation inventory.

## Runtime Focus

1. Accept supplied plain text or a selected conversation as explicit source segments.
2. Build one provider-neutral prompt template from the validated input.
3. Pass prompt messages and the authoritative full draft schema through one `StructuredGenerationRequest`.
4. Reject oversized input before model invocation using deterministic application limits.
5. Deterministically validate every cited segment and derive source metadata from the original input.
6. Return a concise `SourceSummary` with source-grounded categorized items.

## Main Interfaces

| Interface | Purpose |
|----------|---------|
| `agents.capabilities.summarization.SessionSummarizer` | Canonical summarization implementation |
| `SourceSummaryInput` | Summarization input for plain text or selected conversations |
| `SourceSegment` | One ordered, source-attributed input segment with application-owned source labels |
| `SourceSummary` | Concise summary plus categorized extracted items and derived source attributions |
| `SummaryInput` / `SessionSummary` | Repo-local event-range compaction contracts |

## Key Constraints

- Summarization is source-grounded and provider-neutral.
- Source labels are application-owned and use `text`, `chat`, and `message`.
- Assistant content cannot be promoted to a user decision during selected-conversation summarization.
- Every cited source segment is validated; later invalid references cannot be hidden by item deduplication.
- The shipped product no longer includes planning bundles, planning approval, target-project snapshots, or planning checkpoints.
- The inspected historical evaluation path was a local JSON registry, not a verified MLflow artifact reader.
- Repo-local execution helpers under `agents.workflow` and `agents.tools` remain separate from the shipped summarization wheel.
