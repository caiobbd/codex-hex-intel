USE hex_intel;

CREATE OR REPLACE VIEW vw_pending_review AS
SELECT
  f.*,
  CAST(f.is_failure_mode AS STRING) AS is_failure_mode_text
FROM findings f
LEFT JOIN reviews r
  ON f.finding_id = r.finding_id
WHERE r.finding_id IS NULL OR r.review_status <> 'reviewed';

CREATE OR REPLACE VIEW vw_run_scorecard AS
SELECT
  f.batch_id,
  COUNT(*) AS findings_total,
  SUM(CASE WHEN f.is_failure_mode = true THEN 1 ELSE 0 END) AS failure_mode_total,
  SUM(CASE WHEN f.is_failure_mode = false THEN 1 ELSE 0 END) AS dropped_total,
  SUM(CASE WHEN r.useful = 'yes' THEN 1 ELSE 0 END) AS useful_yes,
  SUM(CASE WHEN f.is_failure_mode = true AND r.correct_failure_mode = 'yes' THEN 1 ELSE 0 END) AS correct_failure_mode_yes,
  SUM(CASE WHEN f.is_failure_mode = false AND r.correctly_dropped = 'yes' THEN 1 ELSE 0 END) AS correctly_dropped_yes,
  SUM(CASE WHEN f.is_failure_mode = false AND r.correctly_dropped = 'no' THEN 1 ELSE 0 END) AS incorrectly_dropped_no,
  SUM(CASE WHEN r.actionable = 'yes' THEN 1 ELSE 0 END) AS actionable_yes
FROM findings f
LEFT JOIN reviews r
  ON f.finding_id = r.finding_id
GROUP BY f.batch_id;

CREATE OR REPLACE VIEW vw_review_queue AS
SELECT
  f.finding_id,
  f.batch_id,
  f.asset,
  f.category_name,
  f.analysis_start,
  f.analysis_end,
  f.anomaly_start,
  f.anomaly_end,
  f.is_failure_mode,
  CAST(f.is_failure_mode AS STRING) AS is_failure_mode_text,
  f.failure_mode,
  f.drop_reason,
  f.agent_model,
  f.feature_metadata_description,
  r.review_status,
  r.useful,
  r.correct_failure_mode,
  r.actionable,
  r.correctly_dropped,
  r.review_notes,
  r.reviewer,
  r.reviewed_at
FROM findings f
LEFT JOIN reviews r
  ON f.finding_id = r.finding_id;
