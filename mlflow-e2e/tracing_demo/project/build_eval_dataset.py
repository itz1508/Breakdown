"""Create/populate the persistent MLflow GenAI evaluation dataset (plan task 9).

Record layout (C1 correction: expectations vs provenance separation):
- expectations: GROUND TRUTH ONLY — just expected_response.
- tags (per-record, MLflow-API-supported): provenance metadata —
  case_id, scenario, source_trace. Verified in mlflow 3.12.0:
  merge_records merges per-record tags via update_dataset_record(...,
  "expectations,tags"). Dataset-LEVEL tags are NOT supported on Databricks
  (NotImplementedError) — reviewer/date metadata lives in the companion
  eval-dataset-review.md, not in the dataset.

Merge semantics (verified from mlflow 3.12.0 source, databricks Dataset.merge_records):
records are matched by the JSON string of `inputs`; a matching record is
UPDATED in place (expectations and tags dicts merged, dataset_record_id
preserved); a non-matching record is CREATED. Rerunning this builder with
identical cases therefore updates rather than duplicates (merge keys cannot
be REMOVED, which is why the one-time C1 migration purged the legacy records
that carried provenance inside expectations).

Parameterized (defaults reproduce the workspace build):
    ds = build_eval_dataset.build(
        dataset_name="workspace.default.mlflow_demo_eval_dataset",
        experiment_id="3045828936171540",
        cases_file=None,                 # default ./test-cases.jsonl
        source_traces=None,              # {case_id: trace_hex} overrides
        tags=None,                       # extra per-record tags
    )
CLI: python build_eval_dataset.py --name ... --cases-file ... --experiment ...
"""
import argparse
import json
from pathlib import Path

from mlflow.genai.datasets import create_dataset

HERE = Path(__file__).resolve().parent
# On Databricks the dataset name MUST be a UC table name (catalog.schema.table);
# the dataset is materialized as a Unity Catalog table — this is the
# "persistent UC evaluation dataset" from the corrected architecture.
DEFAULT_NAME = "workspace.default.mlflow_demo_eval_dataset"
DEFAULT_EXPERIMENT = "3045828936171540"
DEFAULT_CASES = HERE / "test-cases.jsonl"
# Source traces from validation run eadca4e896d94fd983062aec70c5240d
# (post-fix build, meta-version 1.2) — representative real traces per case.
DEFAULT_SOURCE_TRACES = {
    "S1": "d032be33f9f842c85a3a6165aafd7462",
    "S2": "e8e7c8a1f8b90f5a2bfe28d98ec9c964",
    "S3": "8c0ecb4ea3d15c46d9fc60207898751e",
}


def build(dataset_name=DEFAULT_NAME, experiment_id=DEFAULT_EXPERIMENT,
          cases_file=None, source_traces=None, tags=None):
    """Create the dataset and merge records; returns the EvaluationDataset.

    Expectations carry ground truth only (expected_response); provenance
    (case_id, scenario, source_trace) goes into the per-record tags map,
    which IS supported on Databricks via merge_records.
    """
    cases_file = Path(cases_file) if cases_file else DEFAULT_CASES
    src = dict(DEFAULT_SOURCE_TRACES)
    src.update(source_traces or {})
    # Open-or-create: rerunning the builder must not fail (or duplicate) when
    # the dataset already exists — create_dataset raises 409 ALREADY_EXISTS
    # on the second run, so fall back to opening the existing dataset.
    try:
        ds = create_dataset(
            name=dataset_name,
            experiment_id=[experiment_id],
        )
    except Exception as e:
        if "ALREADY_EXISTS" in str(e) or "already exists" in str(e):
            from mlflow.genai.datasets import get_dataset
            ds = get_dataset(name=dataset_name)
        else:
            raise
    records = []
    for line in cases_file.read_text().splitlines():
        if not line.strip():
            continue
        c = json.loads(line)
        rec_tags = {
            "case_id": c["case_id"],
            "scenario": c["scenario"],
            "source_trace": src.get(c["case_id"], ""),
        }
        rec_tags.update(tags or {})
        records.append({
            "inputs": c["inputs"],
            # Ground truth ONLY — no provenance keys here (C1 correction).
            "expectations": {"expected_response": c["expected_response"]},
            # Provenance metadata — per-record tags map (API-supported).
            "tags": rec_tags,
        })
    ds.merge_records(records)
    return ds


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build the persistent evaluation dataset")
    parser.add_argument("--name", default=DEFAULT_NAME)
    parser.add_argument("--experiment", default=DEFAULT_EXPERIMENT)
    parser.add_argument("--cases-file", default=None)
    args = parser.parse_args()
    ds = build(dataset_name=args.name, experiment_id=args.experiment, cases_file=args.cases_file)
    print("dataset:", ds.name, "| id:", ds.dataset_id)