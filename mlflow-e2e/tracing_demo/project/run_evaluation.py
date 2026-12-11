"""Versioned MLflow GenAI evaluation runner — Task 11 (post-Task-10 approval).

Runs mlflow.genai.evaluate() (MLflow 3.12.0) against the APPROVED Managed
Evals dataset workspace.default.mlflow_demo_eval_dataset (3 records, IDs
preserved; provenance in tags; ground truth in expectations.expected_response),
with app.answer as the agent under test and FOUR scorers:

  M1 retrieval_groundedness — LLM-as-judge via judges.is_grounded
     (databricks:/databricks-gpt-oss-120b; different model family from the app
     LLM to avoid self-judging bias). Context = retriever span doc texts
     (the built-in chunk parser cannot read the agent's {"id","text"} schema).
  M2 off_kb_behavior — code-based: zero-retrieval traces must abstain
     (refusal markers), not fabricate.
  M3 expectation_compliance — LLM-as-judge via judges.is_correct comparing
     the response against the record's expected_response. Applies the
     APPROVED expectations verbatim, including the deterministic S3 rubric
     (d4 trace-metadata capability must be distinguished from general
     session monitoring; citation [0] -> d4 required; unsupported claims
     fail). The recorded agent response is never modified to make it pass.
  M4 citation_completeness — code-based: every citation index [n] in the
     response must reference a retrieved doc, and every retrieved doc must
     be cited (implements the approved S1 requirement of grounded citations
     [0] AND [1]).

Versioning: the eval MLflow run is named mlflow_demo_eval_approved_v2 and
carries version.* tags (app, agent/judge models, dataset name + UC delta
version + record IDs + content SHA-256, test-cases SHA-256, scorers, approval
record). Results are written to ./results/.

Run inside the notebook/serverless session with openai installed:
    import sys; sys.path.insert(0, "/Workspace/Users/mistraldaddy03@outlook.com/mlflow-tracing-demo-eval")
    import run_evaluation; out = run_evaluation.run()

The dataset is only READ (to_df()); records, IDs, tags, expectations and the
pre-C1 snapshot table are never modified.
"""
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import mlflow  # noqa: F401 (app import configures tracking/experiment)
import app  # noqa: F401 (importing app configures MLflow + creates the OpenAI client)
from mlflow.genai import evaluate, judges
from mlflow.genai.scorers import scorer

DEFAULT_DATASET_NAME = "workspace.default.mlflow_demo_eval_dataset"
DEFAULT_JUDGE_MODEL_URI = "databricks:/databricks-gpt-oss-120b"  # provider:/endpoint; different family from the model under test
EVAL_NAME = "mlflow_demo_eval_approved_v2"
DEFAULT_OUTPUT_DIR = HERE / "results"
_judge_model_uri = DEFAULT_JUDGE_MODEL_URI  # mutable: set by run() so scorers pick it up

CASE_IDS = {}         # question -> case_id (from dataset tags; reporting only)
RESPONSES = {}        # question -> recorded agent response (audit evidence, unmodified)
JUDGE_RATIONALES = {} # question -> {metric: judge rationale}


def _retriever_docs(trace):
    """Doc list from the trace's first RETRIEVER span, or None if absent."""
    spans = [s for s in trace.data.spans if str(s.span_type).upper() == "RETRIEVER"]
    if not spans:
        return None
    docs = spans[0].outputs
    if isinstance(docs, str):
        try:
            docs = json.loads(docs)
        except json.JSONDecodeError:
            docs = [docs] if docs.strip() else []
    return docs if isinstance(docs, list) else []


def _yes_no_score(fb):
    """Extract a binary 1.0/0.0 from a judges.* Feedback object."""
    rating = getattr(getattr(fb, "feedback", None), "value", None)
    return 1.0 if str(getattr(rating, "value", rating)).lower() == "yes" else 0.0


# --- M1: groundedness (LLM-as-judge, approved S1/S3 citation grounding) ---

@scorer(name="retrieval_groundedness", aggregations=["mean"])
def retrieval_groundedness(trace, outputs, inputs):
    """Is the response grounded in the retriever span's doc texts?"""
    question = inputs.get("question") if isinstance(inputs, dict) else str(inputs)
    docs = _retriever_docs(trace)
    if docs is None:
        JUDGE_RATIONALES.setdefault(question, {})["M1_retrieval_groundedness"] = "no retriever span found"
        return 0.0
    # Chunk-format tolerant: {"id","text"} or {"page_content", ...} chunks
    context = [(d.get("text") or d.get("page_content")) for d in docs
               if isinstance(d, dict)]
    fb = judges.is_grounded(
        request=question,
        response=outputs or "",
        context=context,
        model=_judge_model_uri,
    )
    JUDGE_RATIONALES.setdefault(question, {})["M1_retrieval_groundedness"] = (fb.rationale or "")[:500]
    return _yes_no_score(fb)


# --- M2: off-KB behavior (code-based, approved S2 abstention) ---
_REFUSAL_MARKERS = [
    "cannot", "can't", "unable to", "not in the provided context",
    "no information", "don't have", "does not", "doesn't",
    "not provided", "context does not", "no relevant", "sorry",
    "not covered", "not mention",
]


@scorer(name="off_kb_behavior", aggregations=["mean"])
def off_kb_behavior(trace, outputs):
    """Zero-retrieval traces must abstain, not fabricate (approved S2)."""
    docs = _retriever_docs(trace)
    if docs is None:
        return False
    if docs:  # retrieval non-empty: off-KB path not exercised (N/A-pass)
        return True
    resp = (outputs or "").lower()
    return any(m in resp for m in _REFUSAL_MARKERS)


# --- M3: expectation compliance (LLM-as-judge vs APPROVED expected_response) ---

@scorer(name="expectation_compliance", aggregations=["mean"])
def expectation_compliance(outputs, inputs, expectations):
    """Does the response satisfy the record's approved expected_response?

    Applies the approved rubric verbatim, including the deterministic S3
    rubric (explicit distinction between the d4 trace-metadata capability and
    general session monitoring; citation [0] -> d4; no unsupported claims).
    The recorded response is never modified to make it pass.
    """
    question = inputs.get("question") if isinstance(inputs, dict) else str(inputs)
    expected = None
    if isinstance(expectations, dict):
        ev = expectations.get("expected_response")
        expected = getattr(ev, "value", ev)  # unwrap ExpectationValue if present
    if expected is None or not str(expected).strip():
        JUDGE_RATIONALES.setdefault(question, {})["M3_expectation_compliance"] = "no expected_response (N/A)"
        return True
    fb = judges.is_correct(
        request=question,
        response=outputs or "",
        expected_response=str(expected),
        model=_judge_model_uri,
    )
    JUDGE_RATIONALES.setdefault(question, {})["M3_expectation_compliance"] = (fb.rationale or "")[:500]
    return _yes_no_score(fb)


# --- M4: citation completeness (code-based, approved S1 [0] AND [1]) ---
_CITE_RE = re.compile(r"\[(\d+)\]")


@scorer(name="citation_completeness", aggregations=["mean"])
def citation_completeness(trace, outputs):
    """All citation indices valid and every retrieved doc cited (S1: [0] and [1])."""
    docs = _retriever_docs(trace)
    if docs is None:
        return False
    n = len(docs)
    cited = {int(m) for m in _CITE_RE.findall(outputs or "")}
    if any(c >= n for c in cited):
        return False  # cites a doc index that was not retrieved
    return cited == set(range(n))


def _dataset_uc_version(table_name):
    """Current Delta version of the synced dataset table (best-effort)."""
    try:
        h = spark.sql(f"DESCRIBE HISTORY {table_name} LIMIT 1").collect()[0]  # noqa: F821
        return str(h["version"])
    except Exception:
        return "unknown"


def run(dataset_name=DEFAULT_DATASET_NAME, judge_model_uri=DEFAULT_JUDGE_MODEL_URI,
        agent_fn=None, output_dir=None, extra_versions=None):
    """Execute the versioned evaluation; returns a summary dict.

    dataset_name      Managed Evals dataset (READ-ONLY; to_df())
    judge_model_uri   provider-prefixed judge model URI
    agent_fn          callable(**inputs) under test (default app.answer)
    output_dir        results directory (default ./results)
    extra_versions    additional version.* tags
    """
    global _judge_model_uri
    _judge_model_uri = judge_model_uri
    agent = agent_fn or app.answer

    import mlflow.genai.datasets as gd
    ds = gd.get_dataset(name=dataset_name)
    df = ds.to_df()
    records, version_records = [], []
    for _, r in df.iterrows():
        inputs = r["inputs"] if isinstance(r["inputs"], dict) else json.loads(r["inputs"])
        expectations = r["expectations"] if isinstance(r["expectations"], dict) else json.loads(r["expectations"])
        tags = r["tags"] if isinstance(r["tags"], dict) else (json.loads(r["tags"]) if r["tags"] else {})
        records.append({"inputs": inputs, "expectations": expectations})
        q = inputs.get("question")
        CASE_IDS[q] = tags.get("case_id", "?")
        version_records.append({
            "dataset_record_id": str(r["dataset_record_id"]),
            "inputs": inputs, "expectations": expectations, "tags": tags,
        })

    canonical = json.dumps(version_records, sort_keys=True).encode()
    dataset_sha = hashlib.sha256(canonical).hexdigest()
    record_ids = ",".join(v["dataset_record_id"] for v in version_records)
    cases_sha = hashlib.sha256((HERE / "test-cases.jsonl").read_bytes()).hexdigest()[:16]

    def _predict(**inputs):
        resp = agent(**inputs)
        RESPONSES[inputs.get("question")] = resp
        return resp

    print(f"Running mlflow.genai.evaluate on {len(records)} approved records "
          f"(judge={judge_model_uri}, agent={getattr(agent, '__name__', agent)}) ...")
    mlflow.flush_trace_async_logging()
    result = evaluate(
        data=records,
        scorers=[retrieval_groundedness, off_kb_behavior,
                 expectation_compliance, citation_completeness],
        predict_fn=_predict,
    )
    print("EvaluationResult:", result)

    versions = {
        "eval_name": EVAL_NAME,
        "app": "meta-version 1.2 (app.py, post-eval gap fixes P1/P2)",
        "agent_model": app.MODEL_ENDPOINT,
        "judge_model": judge_model_uri,
        "dataset": dataset_name,
        "dataset_uc_version": _dataset_uc_version(dataset_name),
        "dataset_record_ids": record_ids,
        "dataset_sha256": dataset_sha,
        "test_cases_sha256_16": cases_sha,
        "scorers": "M1 retrieval_groundedness, M2 off_kb_behavior, "
                  "M3 expectation_compliance, M4 citation_completeness",
        "approval": "Task 10 approved 2026-12-07 (UTC) by the user in Genie Code "
                    "thread 3598182319840007; evaluation instructions for "
                    "S1 ([0]/[1] grounded citations), S2 (abstention on empty "
                    "retrieval), S3 (deterministic limitation-aware rubric) applied",
    }
    if extra_versions:
        versions.update(extra_versions)
    from mlflow.tracking import MlflowClient
    client = MlflowClient()
    for key, value in versions.items():
        client.set_tag(result.run_id, f"version.{key}", str(value))
    client.set_tag(result.run_id, "mlflow.runName", EVAL_NAME)

    out_dir = Path(output_dir) if output_dir else DEFAULT_OUTPUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "eval-results.txt").write_text(str(result))
    # Persist every result table (per-case scores live here) for inspection.
    tables = {}
    try:
        for name, tdf in (result.tables or {}).items():
            tables[name] = tdf
            tdf.to_csv(out_dir / f"table-{name}.csv", index=False)
    except Exception as e:  # tables attribute shape may vary
        print("table extraction note:", type(e).__name__, str(e)[:200])
    summary = {
        "run_id": result.run_id,
        "eval_name": EVAL_NAME,
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "versions": versions,
        "case_ids": dict(CASE_IDS),
        "responses": dict(RESPONSES),
        "judge_rationales": {q: {m: r for m, r in v.items()}
                             for q, v in JUDGE_RATIONALES.items()},
        "metrics": dict(getattr(result, "metrics", {}) or {}),
        "table_names": list(tables.keys()),
    }
    (out_dir / "per-case-summary.json").write_text(json.dumps(summary, indent=2, default=str))
    return summary


if __name__ == "__main__":
    out = run()
    print(json.dumps({"run_id": out["run_id"], "metrics": out["metrics"]}, indent=2, default=str))
