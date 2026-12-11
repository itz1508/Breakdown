# MLflow Tracing Demo — Evaluation & Telemetry Project

Artifacts supporting the **MLflow Tracing Demo App** notebook: a RAG Q&A agent (LLM `databricks-meta-llama-3-3-70b-instruct`) traced with MLflow into Unity Catalog (experiment `3045828936171540`, trace location `workspace.default.3045828936171540_*`, SQL warehouse `a797d871c56e2c4a`). Ambient workspace auth only — no credentials are stored anywhere.

## Layout

| File | Role |
| ---- | ---- |
| `app.py` | Agent module, mirror of the demo notebook's app cell (`answer`/`retrieve_docs`/`route_query`; MLflow-standard `page_content` retriever chunks) |
| `gateway_app.py` | Gateway-path variant: `system.ai.gpt-oss-120b` via `/ai-gateway/mlflow/v1`, traceparent derived from the active MLflow trace (omitted when no trace is active) |
| `run_evaluation.py` | Versioned evaluation runner for the approved dataset: 4 scorers (retrieval_groundedness, off_kb_behavior, expectation_compliance, citation_completeness), judge `databricks:/databricks-gpt-oss-120b`, `version.*` tags |
| `usage_views.py` | Parameterized read-only usage views: `system.serving.endpoint_usage` × `served_entities` (joined on `served_entity_id`) and `system.ai_gateway.usage` standalone (never cross-joined) |
| `build_eval_dataset.py` | Parameterized builder for the managed eval dataset |
| `test-cases.jsonl` | The 3 frozen cases (S1 on-KB / S2 off-KB / S3 borderline); cited by SHA-256 in the eval run's version tags |
| `results/` | Output of the approved evaluation run `mlflow_demo_eval_approved_v2` (MLflow run `fd496aef5de94744837f69e5964130c2`) |
| `eval-meta.md` | Frozen audit record of the meta-evaluation — do not edit |
| `eval-dataset-review.md` | Human review record of the dataset expectations (approval gate) |
| `telemetry-decisions.md` | Architecture decision record: MLflow UC trace storage primary, UTT deferred; admin checklist; gateway correlation validation |
| `task_breakdown_demo.py`, `run_breakdown_eval.py` | Sibling task-breakdown pipeline project (separate Genie Code thread) sharing this folder and the same experiment |

## Datasets (distinct roles — do not merge)

* `workspace.default.mlflow_demo_eval_dataset` — 3 human-approved frozen regression cases; backs the versioned eval run `fd496aef…` and the dashboard's Evaluation Analytics page.
* `workspace.default.mlflow_tracing_demo_eval` — 12-record extended set (in-KB, off-KB, boundary; all with expectations); backs the extended eval run `a7df72bd9ac14f089cf5cb4171519ab1`.

Merging would invalidate the 3-case set's human-approval record.

## Running (Databricks session with `openai` installed)

```
import sys; sys.path.insert(0, "/Workspace/Users/mistraldaddy03@outlook.com/mlflow-tracing-demo-eval")
import run_evaluation; run_evaluation.run()          # versioned eval (dataset read-only)
import usage_views; usage_views.evidence()          # usage row counts / distinct endpoints
import gateway_app; gateway_app.gateway_answer("…") # one traced gateway call
```

## Related assets

* Notebook: **MLflow Tracing Demo App** (app, scorers, dry-run, full evaluation, gateway-correlation validation cells)
* Dashboard: **MLflow Tracing & Evaluation Overview** (Endpoint Inventory, Usage & Cost, Traces & Reliability, Evaluation Analytics)
* MLflow experiment `3045828936171540` holds all traces and evaluation runs

Cleanup note (2026-12-07): the v1 runner (then named `run_evaluation.py`; now in Trash), its pre-approval `results/`, and the pre-Task-13 dashboard backup were removed (trash-restorable). The v1 **evaluation records** (metrics, per-case results) remain in MLflow runs `78add87a…` (dry run) and `a7df72bd…` (full run) and in `eval-meta.md`; the v1 **source code itself** was not versioned anywhere and is recoverable only from workspace Trash. Later the same day the versioned runner `run_evaluation_v2.py` was renamed to the unversioned `run_evaluation.py` and its default output directory was corrected from `results-v2/` to `results/` (the approved outputs live in `results/`); its recorded MLflow run name `mlflow_demo_eval_approved_v2` is historical and unchanged.