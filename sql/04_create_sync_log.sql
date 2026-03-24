USE hex_intel;

CREATE TABLE IF NOT EXISTS sync_log (
  run_id STRING,
  batch_id STRING,
  sync_status STRING,
  error_message STRING,
  synced_at TIMESTAMP,
  source_experiment STRING
) USING DELTA;
