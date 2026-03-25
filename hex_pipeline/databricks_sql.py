from __future__ import annotations

import os

from typing import Any


ALLOWED_USEFUL = {"yes", "no"}
ALLOWED_CORRECT = {"yes", "partial", "no", "n/a"}
ALLOWED_ACTIONABLE = {"yes", "no"}
ALLOWED_CORRECTLY_DROPPED = {"yes", "no", "n/a"}
ALLOWED_FIX = {"filter", "prompt", "context", "routing"}


def validate_reviews_input(reviews_input: list[dict[str, Any]]) -> None:
    if not reviews_input:
        raise ValueError("reviews_input is empty.")

    required = [
        "finding_id",
        "batch_id",
        "useful",
        "correct_failure_mode",
        "actionable",
        "correctly_dropped",
        "review_notes",
        "suggested_fix_type",
        "reviewer",
    ]
    for i, row in enumerate(reviews_input, start=1):
        missing = [k for k in required if k not in row]
        if missing:
            raise ValueError(f"Row {i} missing fields: {missing}")
        if row["useful"] not in ALLOWED_USEFUL:
            raise ValueError(f"Row {i} invalid useful: {row['useful']}")
        if row["correct_failure_mode"] not in ALLOWED_CORRECT:
            raise ValueError(f"Row {i} invalid correct_failure_mode: {row['correct_failure_mode']}")
        if row["actionable"] not in ALLOWED_ACTIONABLE:
            raise ValueError(f"Row {i} invalid actionable: {row['actionable']}")
        if row["correctly_dropped"] not in ALLOWED_CORRECTLY_DROPPED:
            raise ValueError(f"Row {i} invalid correctly_dropped: {row['correctly_dropped']}")
        if not isinstance(row["suggested_fix_type"], list):
            raise ValueError(f"Row {i} suggested_fix_type must be a list.")
        bad_fix = set(row["suggested_fix_type"]) - ALLOWED_FIX
        if bad_fix:
            raise ValueError(f"Row {i} invalid suggested_fix_type values: {sorted(bad_fix)}")


def review_upsert_sql_from_temp_view(temp_view_name: str = "tmp_reviews_submit", review_table: str = "hex_intel.reviews") -> str:
    return f"""
MERGE INTO {review_table} t
USING (
  SELECT
    finding_id,
    batch_id,
    'reviewed' AS review_status,
    useful,
    correct_failure_mode,
    actionable,
    correctly_dropped,
    review_notes,
    suggested_fix_type,
    reviewer,
    current_timestamp() AS reviewed_at
  FROM {temp_view_name}
) s
ON t.finding_id = s.finding_id
WHEN MATCHED THEN UPDATE SET
  t.batch_id = s.batch_id,
  t.review_status = s.review_status,
  t.useful = s.useful,
  t.correct_failure_mode = s.correct_failure_mode,
  t.actionable = s.actionable,
  t.correctly_dropped = s.correctly_dropped,
  t.review_notes = s.review_notes,
  t.suggested_fix_type = s.suggested_fix_type,
  t.reviewer = s.reviewer,
  t.reviewed_at = s.reviewed_at
WHEN NOT MATCHED THEN INSERT (
  finding_id, batch_id, review_status, useful, correct_failure_mode,
  actionable, correctly_dropped, review_notes, suggested_fix_type, reviewer, reviewed_at
) VALUES (
  s.finding_id, s.batch_id, s.review_status, s.useful, s.correct_failure_mode,
  s.actionable, s.correctly_dropped, s.review_notes, s.suggested_fix_type, s.reviewer, s.reviewed_at
)
""".strip()


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _sql_array(values: list[str]) -> str:
    if not values:
        return "array()"
    return "array(" + ", ".join(_sql_literal(v) for v in values) + ")"


def _databricks_sql_connect():
    try:
        from databricks import sql
    except ImportError as exc:
        try:
            import importlib

            sql = importlib.import_module("databricks.sql")
        except Exception as inner_exc:  # pragma: no cover - dependency/runtime specific
            raise ImportError(
                "databricks-sql-connector is required for local SQL review operations.\n"
                "Install it in the active notebook environment:\n"
                "  pip install -U databricks-sql-connector\n"
                "Then restart the kernel and retry.\n"
                f"Original import errors: {exc} | {inner_exc}"
            ) from inner_exc

    host = os.environ.get("DATABRICKS_HOST", "").replace("https://", "").strip("/")
    token = os.environ.get("DATABRICKS_TOKEN", "").strip()
    http_path = os.environ.get("DATABRICKS_SQL_HTTP_PATH", "").strip()
    if not host or not token or not http_path:
        raise ValueError(
            "DATABRICKS_HOST, DATABRICKS_TOKEN and DATABRICKS_SQL_HTTP_PATH are required."
        )
    return sql.connect(server_hostname=host, http_path=http_path, access_token=token)


def query_review_queue_local(
    *,
    batch_id: str | None = None,
    asset: str | None = None,
    only_pending: bool = False,
    limit: int = 500,
) -> list[dict[str, Any]]:
    where = ["1=1"]
    if batch_id:
        where.append(f"batch_id = {_sql_literal(batch_id)}")
    if asset:
        where.append(f"asset = {_sql_literal(asset)}")
    base_view = "hex_intel.vw_pending_review" if only_pending else "hex_intel.vw_review_queue"
    query = f"""
SELECT *
FROM {base_view}
WHERE {' AND '.join(where)}
ORDER BY asset ASC, anomaly_start DESC
LIMIT {int(limit)}
""".strip()

    with _databricks_sql_connect() as conn:
        with conn.cursor() as cursor:
            cursor.execute(query)
            cols = [c[0] for c in cursor.description]
            return [dict(zip(cols, row)) for row in cursor.fetchall()]


def upsert_reviews_local(reviews_input: list[dict[str, Any]], review_table: str = "hex_intel.reviews") -> int:
    validate_reviews_input(reviews_input)
    with _databricks_sql_connect() as conn:
        with conn.cursor() as cursor:
            for row in reviews_input:
                merge_sql = f"""
MERGE INTO {review_table} t
USING (
  SELECT
    {_sql_literal(str(row["finding_id"]))} AS finding_id,
    {_sql_literal(str(row["batch_id"]))} AS batch_id,
    'reviewed' AS review_status,
    {_sql_literal(str(row["useful"]))} AS useful,
    {_sql_literal(str(row["correct_failure_mode"]))} AS correct_failure_mode,
    {_sql_literal(str(row["actionable"]))} AS actionable,
    {_sql_literal(str(row["correctly_dropped"]))} AS correctly_dropped,
    {_sql_literal(str(row["review_notes"]))} AS review_notes,
    {_sql_array([str(v) for v in row["suggested_fix_type"]])} AS suggested_fix_type,
    {_sql_literal(str(row["reviewer"]))} AS reviewer,
    current_timestamp() AS reviewed_at
) s
ON t.finding_id = s.finding_id
WHEN MATCHED THEN UPDATE SET
  t.batch_id = s.batch_id,
  t.review_status = s.review_status,
  t.useful = s.useful,
  t.correct_failure_mode = s.correct_failure_mode,
  t.actionable = s.actionable,
  t.correctly_dropped = s.correctly_dropped,
  t.review_notes = s.review_notes,
  t.suggested_fix_type = s.suggested_fix_type,
  t.reviewer = s.reviewer,
  t.reviewed_at = s.reviewed_at
WHEN NOT MATCHED THEN INSERT (
  finding_id, batch_id, review_status, useful, correct_failure_mode,
  actionable, correctly_dropped, review_notes, suggested_fix_type, reviewer, reviewed_at
) VALUES (
  s.finding_id, s.batch_id, s.review_status, s.useful, s.correct_failure_mode,
  s.actionable, s.correctly_dropped, s.review_notes, s.suggested_fix_type, s.reviewer, s.reviewed_at
)
""".strip()
                cursor.execute(merge_sql)
        conn.commit()
    return len(reviews_input)
