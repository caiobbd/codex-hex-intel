USE hex_intel;

-- Widget 1: Pending review
SELECT * FROM vw_pending_review;

-- Widget 2: Run scorecard
SELECT * FROM vw_run_scorecard;

-- Widget 3: Review queue
SELECT * FROM vw_review_queue ORDER BY anomaly_start DESC;
