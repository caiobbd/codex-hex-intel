USE hex_intel;

-- Widget 1: Pending review
SELECT * FROM vw_pending_review;

-- Widget 2: Run scorecard
SELECT * FROM vw_run_scorecard;

-- Widget 3: Review queue
SELECT * FROM vw_review_queue ORDER BY anomaly_start DESC;

-- Widget 4: Drop quality by batch
SELECT
  batch_id,
  dropped_total,
  correctly_dropped_yes,
  incorrectly_dropped_no
FROM vw_run_scorecard
ORDER BY batch_id DESC;

-- Widget 5: Failure-mode-only queue (dashboard-safe string filter)
SELECT *
FROM vw_review_queue
WHERE is_failure_mode_text = 'true'
ORDER BY anomaly_start DESC;

-- Widget 6: Dropped-only queue (dashboard-safe string filter)
SELECT *
FROM vw_review_queue
WHERE is_failure_mode_text = 'false'
ORDER BY anomaly_start DESC;
