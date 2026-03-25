-- Non-Unity Catalog setup
CREATE SCHEMA IF NOT EXISTS hex_intel;
USE hex_intel;

CREATE TABLE IF NOT EXISTS runs (
  batch_id STRING,
  parent_run_id STRING,
  analysis_start TIMESTAMP,
  analysis_end TIMESTAMP,
  anomaly_model STRING,
  anomaly_params_json STRING,
  agent_model STRING,
  prompt_version STRING,
  filter_version STRING,
  status STRING,
  created_at TIMESTAMP
) USING DELTA;

CREATE TABLE IF NOT EXISTS findings (
  finding_id STRING,
  batch_id STRING,
  parent_run_id STRING,
  asset_run_id STRING,
  asset STRING,
  category_name STRING,
  analysis_start TIMESTAMP,
  analysis_end TIMESTAMP,
  anomaly_start TIMESTAMP,
  anomaly_end TIMESTAMP,
  anomaly_precision DOUBLE,
  anomaly_recall DOUBLE,
  is_anomaly BOOLEAN,
  is_failure_mode BOOLEAN,
  failure_mode STRING,
  drop_reason STRING,
  agent_model STRING,
  feature_metadata_description STRING,
  feature_metadata_json_ref STRING,
  raw_result_json_ref STRING,
  created_at TIMESTAMP
) USING DELTA;

CREATE TABLE IF NOT EXISTS reviews (
  finding_id STRING,
  batch_id STRING,
  review_status STRING,
  useful STRING,
  correct_failure_mode STRING,
  actionable STRING,
  correctly_dropped STRING,
  review_notes STRING,
  suggested_fix_type ARRAY<STRING>,
  reviewer STRING,
  reviewed_at TIMESTAMP
) USING DELTA;

CREATE TABLE IF NOT EXISTS tuning_cycles (
  cycle_id STRING,
  base_batch_id STRING,
  candidate_batch_id STRING,
  change_summary STRING,
  decision STRING,
  decided_by STRING,
  decided_at TIMESTAMP
) USING DELTA;
