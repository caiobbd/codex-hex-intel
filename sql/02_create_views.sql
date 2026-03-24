USE hex_intel;

CREATE OR REPLACE VIEW vw_pending_review AS
SELECT f.*
FROM findings f
LEFT JOIN reviews r
  ON f.finding_id = r.finding_id
WHERE r.finding_id IS NULL OR r.review_status <> 'reviewed';

CREATE OR REPLACE VIEW vw_run_scorecard AS
SELECT
  f.batch_id,
  COUNT(*) AS findings_total,
  SUM(CASE WHEN r.useful = 'yes' THEN 1 ELSE 0 END) AS useful_yes,
  SUM(CASE WHEN r.correct_failure_mode = 'yes' THEN 1 ELSE 0 END) AS correct_yes,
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
  f.failure_mode,
  f.drop_reason,
  f.agent_model,
  f.feature_metadata_description,
  r.review_status,
  r.useful,
  r.correct_failure_mode,
  r.actionable,
  r.review_notes,
  r.reviewer,
  r.reviewed_at
FROM findings f
LEFT JOIN reviews r
  ON f.finding_id = r.finding_id;
