-- Save in Databricks SQL as a parameterized query.
-- Expected parameters:
-- :finding_id, :batch_id, :useful, :correct_failure_mode,
-- :actionable, :correctly_dropped, :review_notes, :suggested_fix_type, :reviewer

USE hex_intel;

MERGE INTO reviews t
USING (
  SELECT
    :finding_id AS finding_id,
    :batch_id AS batch_id,
    'reviewed' AS review_status,
    :useful AS useful,
    :correct_failure_mode AS correct_failure_mode,
    :actionable AS actionable,
    :correctly_dropped AS correctly_dropped,
    :review_notes AS review_notes,
    array(:suggested_fix_type) AS suggested_fix_type,
    :reviewer AS reviewer,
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
  finding_id,
  batch_id,
  review_status,
  useful,
  correct_failure_mode,
  actionable,
  correctly_dropped,
  review_notes,
  suggested_fix_type,
  reviewer,
  reviewed_at
) VALUES (
  s.finding_id,
  s.batch_id,
  s.review_status,
  s.useful,
  s.correct_failure_mode,
  s.actionable,
  s.correctly_dropped,
  s.review_notes,
  s.suggested_fix_type,
  s.reviewer,
  s.reviewed_at
);
