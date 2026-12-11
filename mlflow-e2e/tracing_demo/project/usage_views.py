"""Parameterized usage views for model serving / Unity Gateway usage tracking.

Per the corrected tracing & evaluation architecture:
- system.serving.endpoint_usage joins system.serving.served_entities on
  served_entity_id (covers the databricks-* pay-per-token foundation endpoints).
- system.ai_gateway.usage stands alone: it uses its own request_id /
  invocation_id / service_name identifiers and is NEVER joined with the
  serving tables.

All functions accept filters (time range, requester, endpoint/service name)
and fall back to unfiltered workspace defaults. Read-only queries only.
Usage (notebook or executeCode session):
    import sys; sys.path.insert(0, "/Workspace/Users/mistraldaddy03@outlook.com/mlflow-tracing-demo-eval")
    import usage_views
    df = usage_views.serving_usage(start_time="2026-12-01")
    df2 = usage_views.gateway_usage(service_name="system.ai.gpt-oss-120b")
"""


def _esc(v):
    """Escape single quotes so filter values are safe SQL string literals."""
    return str(v).replace("'", "''")


def _where(conds):
    return (" WHERE " + " AND ".join(conds)) if conds else ""


def _get_spark():
    try:
        return spark  # noqa: F821 (notebook/session spark)
    except NameError:
        from pyspark.sql import SparkSession
        return SparkSession.builder.getOrCreate()


def serving_usage(start_time=None, end_time=None, requester=None,
                  endpoint_name=None, spark=None):
    """endpoint_usage x served_entities joined on served_entity_id.

    Filters (all optional): request_time >= start_time, < end_time,
    requester (user email), endpoint_name (e.g. databricks-gpt-oss-120b).
    Returns a Spark DataFrame.
    """
    spark = spark or _get_spark()
    conds = []
    if start_time:
        conds.append(f"eu.request_time >= TIMESTAMP '{_esc(start_time)}'")
    if end_time:
        conds.append(f"eu.request_time < TIMESTAMP '{_esc(end_time)}'")
    if requester:
        conds.append(f"eu.requester = '{_esc(requester)}'")
    if endpoint_name:
        conds.append(f"se.endpoint_name = '{_esc(endpoint_name)}'")
    sql = f"""
        SELECT se.endpoint_name, se.entity_type, eu.requester, eu.status_code,
               eu.request_time, eu.input_token_count, eu.output_token_count,
               eu.databricks_request_id, eu.served_entity_id
        FROM system.serving.endpoint_usage AS eu
        JOIN system.serving.served_entities AS se
          ON eu.served_entity_id = se.served_entity_id{_where(conds)}
        ORDER BY eu.request_time DESC"""
    return spark.sql(sql)


def gateway_usage(start_time=None, end_time=None, requester=None,
                  service_name=None, spark=None):
    """system.ai_gateway.usage standalone (never joined with serving tables).

    Filters (all optional): event_time >= start_time, < end_time, requester,
    service_name (e.g. system.ai.gpt-oss-120b).
    Returns a Spark DataFrame.
    """
    spark = spark or _get_spark()
    conds = []
    if start_time:
        conds.append(f"event_time >= TIMESTAMP '{_esc(start_time)}'")
    if end_time:
        conds.append(f"event_time < TIMESTAMP '{_esc(end_time)}'")
    if requester:
        conds.append(f"requester = '{_esc(requester)}'")
    if service_name:
        conds.append(f"service_name = '{_esc(service_name)}'")
    sql = f"""
        SELECT service_name, service_type, api_type, requester, event_time,
               latency_ms, input_tokens, output_tokens, status_code,
               request_id, invocation_id
        FROM system.ai_gateway.usage{_where(conds)}
        ORDER BY event_time DESC"""
    return spark.sql(sql)


def evidence():
    """Discovery evidence: row counts and distinct endpoints/services per source."""
    spark = _get_spark()
    su = serving_usage(spark=spark)
    gu = gateway_usage(spark=spark)
    eps = [r["endpoint_name"] for r in su.select("endpoint_name").distinct().collect()]
    svcs = [r["service_name"] for r in gu.select("service_name").distinct().take(20)]
    print("serving joined rows:", su.count(), "| endpoints:", eps)
    print("gateway rows:", gu.count(), "| services:", svcs)
    return su, gu


if __name__ == "__main__":
    evidence()