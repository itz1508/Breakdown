# MLflow Tracing Demo — Distributable Package

Packaged 2026-12-07 from the source workspace project `mlflow-tracing-demo-eval/` and the notebook **MLflow Tracing Demo App**. The original project is untouched; everything here is a copy (project files verified byte-identical by SHA-256 at packaging time).

## Contents

```
mlflow-tracing-demo-dist/
├── MLflow Tracing Demo App      # runnable notebook copy (outputs stripped)
├── SETUP.md                     # this file
└── project/                     # byte-identical copies of the source project
    ├── app.py                   # agent module (answer / retrieve_docs / route_query)
    ├── gateway_app.py           # Unity Gateway-path variant (system.ai.gpt-oss-120b)
    ├── run_evaluation.py        # versioned evaluation runner (4 scorers)
    ├── build_eval_dataset.py    # managed eval dataset builder
    ├── usage_views.py           # read-only serving/gateway usage views
    ├── test-cases.jsonl         # 3 frozen cases (S1/S2/S3)
    ├── README.md                # project README
    ├── eval-meta.md             # frozen audit record (historical)
    ├── eval-dataset-review.md   # dataset approval record (historical)
    ├── telemetry-decisions.md   # architecture decision record
    └── results/                 # reference outputs (see provenance below)
```

The notebook is included as `MLflow Tracing Demo App.ipynb` inside the ZIP; in the workspace the copy is a **runnable notebook object** (Databricks imports .ipynb as a notebook, stripping the extension). Both forms carry the identical cell sources — with one intentional exception: cell 10's import path was made portable in the package copy (see 'Values you MUST replace'); outputs and execution results are stripped.

## Destination prerequisites

1. **Databricks workspace** with serverless or classic ML compute. Everything relies on ambient workspace auth (`WorkspaceClient`) — nothing runs outside Databricks, and no credentials are stored anywhere.
2. **Python packages** — verified source environment: Python 3.12.3, mlflow 3.12.0 (preinstalled on Databricks runtimes — do not install or pin it), databricks-sdk 0.122.0 (preinstalled), openai — NOT preinstalled on serverless; install notebook-scoped: `%pip install openai==3.66.0` (the verified version; the demo notebook's ML compute carries 2.37.0, which also worked for the demo paths). Versions are subject to destination runtime compatibility; never override core runtime packages.
3. **Model access** in the destination workspace: serving endpoint `databricks-meta-llama-3-3-70b-instruct` (agent LLM); `databricks:/databricks-gpt-oss-120b` (evaluation judge); Unity Gateway service `system.ai.gpt-oss-120b` (gateway variant).
4. **Unity Catalog**: a catalog.schema where you can create tables (the experiment's UC trace tables and the eval dataset are materialized there).
5. **A SQL warehouse** (any) — its ID feeds `MLFLOW_TRACING_SQL_WAREHOUSE_ID`.
6. Optional: `system.serving.*` / `system.ai_gateway.*` table access for `usage_views.py`.

## Values you MUST replace (workspace-specific)

Two operational values are hardcoded in the modules and the notebook app cell, plus one notebook-only placeholder in the optional cell 10; everything else is historical documentation:

| Value | Where | Replace with |
| ---- | ---- | ---- |
| `EXPERIMENT_ID = "3045828936171540"` | `project/app.py` (lines 15/24), `project/gateway_app.py` (line 32), `project/build_eval_dataset.py` (DEFAULT_EXPERIMENT), notebook app cell | Create YOUR OWN experiment (`mlflow.set_experiment("<name>")`), then use its ID. Never reuse the source ID — trace tables are keyed by it. |
| `MLFLOW_TRACING_SQL_WAREHOUSE_ID = "a797d871c56e2c4a"` | `project/app.py` (line 22), `project/gateway_app.py` (line 38), notebook app cell | Your SQL warehouse ID |
| `PROJECT_DIR = "/Workspace/Users/<your-user>/mlflow-tracing-demo-dist/project"` | notebook cell 10 (optional; the only cell that differs from the original) | **Required destination-specific setting — the value is a literal placeholder, not a working default.** Replace `<your-user>` with your workspace username (or set the full path to your copy of the package's `project/` directory) before running cell 10. Path auto-discovery is not supported in Databricks notebooks and this has not been tested under another user's path. Alternatively skip cell 10 — gateway validation is optional. |

Informational (adapt if you copy examples): `sys.path` example paths in `run_evaluation.py` / `usage_views.py` docstrings and README mention the source user's home path — substitute your package location. **Notebook cell 10** (gateway correlation validation, optional) uses a `PROJECT_DIR` variable — the only cell that differs from the original notebook. Its value is a **literal placeholder**, not a working default: `/Workspace/Users/<your-user>/mlflow-tracing-demo-dist/project`. Reliable path auto-discovery is not available in Databricks notebooks, so this is a **required destination-specific setting** (see the table above): replace `<your-user>` with your workspace username before running the cell. It is untested under any other workspace user path. Alternatively skip cell 10 — it is a validation add-on, not required for the demo. Historical documents (`eval-meta.md`, `eval-dataset-review.md`, `telemetry-decisions.md`, `results/`) reference the source workspace's experiment, host, and trace URIs as provenance records; they do not resolve at the destination and require no action.

## Setup

1. Place this folder in your workspace (or unzip `mlflow-tracing-demo-dist.zip`, which additionally contains the notebook as `MLflow Tracing Demo App.ipynb` for import via Workspace → Import).
2. Open the notebook copy, replace the two values above in the app cell, then run cells top to bottom. The notebook's install cell is `%pip install openai` (unpinned; for the verified version run `%pip install openai==3.66.0` instead). Core flow: version check → app cell → run one traced question → verify readback. **Cells 8–9 (12-case evaluation) are optional evaluation add-ons with an external prerequisite: the managed eval dataset `workspace.default.mlflow_tracing_demo_eval`, which is not shipped and cannot be recreated by the packaged three-case builder — skip cells 8–9 at a fresh destination, or edit cell 8's `get_dataset(name=...)` call to a managed eval dataset in your own workspace (see 'Not reproducible').** Cell 10 (gateway validation) requires the `PROJECT_DIR` destination-specific setting — see the table under 'Values you MUST replace'.

## Running the modules

```python
import sys; sys.path.insert(0, "/Workspace/<your-home>/mlflow-tracing-demo-dist/project")
import app; app.answer("How do I enable MLflow tracing in Python?")   # traced RAG answer
import run_evaluation; run_evaluation.run()                          # needs the dataset built first
```

The notebook defines the same app inline and is self-contained for the core demo; two exceptions: cells 8–9 need the unshipped 12-case dataset (see 'Not reproducible'), and cell 10 imports `gateway_app` from `project/` — see the path note above. The modules exist for scripted use. Documented import path: `sys.path` insertion of the package's `project/` directory — tested at packaging time (both `app` and `run_evaluation` import cleanly from the packaged copy; `run_evaluation.DEFAULT_OUTPUT_DIR` resolves to `project/results/`).

## Verification steps

1. Run one traced question. Call `mlflow.flush_trace_async_logging()` **before** `mlflow.get_trace(<id>)` — reading immediately after the call can transiently return None.
2. Expect 4 spans: `answer` (CHAIN, root), `retrieve_docs` (RETRIEVER), `route_query` (TOOL), `Completions` (CHAT_MODEL); all `STATUS_CODE_OK`; rows appear in `<catalog>.<schema>.<experiment_id>_otel_spans`.
3. Off-KB check: "What is the capital of France?" → returns "I don't have information about that in my knowledge base."; trace has exactly 3 spans and NO CHAT_MODEL span.
4. Evaluation: `build_eval_dataset.build(...)` then `run_evaluation.run()` — outputs land in `project/results/`.

## Reference outputs (`project/results/`) — source-workspace provenance

The three files were produced 2026-12-07 in the **source workspace** (experiment 3045828936171540) by the approved evaluation run `mlflow_demo_eval_approved_v2` (MLflow run `fd496aef5de94744837f69e5964130c2`, judge `databricks:/databricks-gpt-oss-120b`). They are reference evidence, not reproducible at the destination; the trace URIs inside them point at the source workspace. A packaging-time sensitivity scan found **no credentials, tokens, or secrets** in any packaged file or notebook cell.

## Not reproducible outside the source workspace

* Experiment history: all traces and evaluation runs (a destination experiment starts empty).
* The 3-case dataset's human-approval record — rebuilding via `build_eval_dataset.py` yields an equivalent dataset, not the approved artifact (the approval is documented in `eval-dataset-review.md`).
* The dashboard — not shipped; its datasets query the source workspace's experiment-ID-named UC tables and `mlflow_demo_eval_results`. Recreate from the SQL in `telemetry-decisions.md`.
* The pre-C1 snapshot table `mlflow_demo_eval_dataset_pre_c1_snapshot` — not shipped.
* The 12-case evaluation dataset `workspace.default.mlflow_tracing_demo_eval` (used by notebook cells 8–9) — a UC asset not shipped with this package, and no builder for it is included (only the 3-case `mlflow_demo_eval_dataset` is rebuildable via `build_eval_dataset.py`). At a fresh destination, cells 8–9 will fail unless you substitute your own dataset: skip cells 8–9, or point cell 8's `get_dataset(name=...)` at a managed eval dataset in your destination workspace.
* Endpoint and system-table availability must exist in the destination workspace.
