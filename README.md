# HEX Intel Pipeline (Databricks + MLflow)

This project runs the HEX pipeline for assets, logs execution to MLflow, syncs results to Delta tables, and supports human review in Databricks dashboards.

## Defaults

- Agent model default: `gpt-4.1-mini`
- MLflow experiment: `/Users/caio.borgescontractor@modec.com/HEX_Intel_Tracking`
- Databricks sync notebook:
  `/Workspace/Users/caio.borgescontractor@modec.com/1. Projects/Intel/codex-sql-experiments/hex_mlflow_to_delta_sync`
- SQL schema: `hex_intel` (non-Unity Catalog setup)

## One-time setup

Run these SQL files in Databricks SQL Editor:

1. [`sql/01_create_schema_and_tables.sql`](sql/01_create_schema_and_tables.sql)
2. [`sql/02_create_views.sql`](sql/02_create_views.sql)
3. [`sql/04_create_sync_log.sql`](sql/04_create_sync_log.sql)

Save this parameterized query for manual review updates:

- [`sql/03_submit_review.sql`](sql/03_submit_review.sql)

## Running experiments

1. Update local `.env` with Databricks host/token and experiment path.
2. Run one asset locally:

```powershell
C:\Users\CaioBorges\_pgms\_repos\codex-heat-exchangers-intel\.venv312\Scripts\python.exe `
  C:\Users\CaioBorges\_pgms\_repos\codex-heat-exchangers-intel\run_single_hex_pipeline.py `
  --log-to-databricks
```

3. Run Databricks notebook `hex_mlflow_to_delta_sync` to sync MLflow runs into Delta tables (`hex_intel.runs`, `hex_intel.findings`).

## Dashboard flow

Create a dashboard with these base queries:

- `SELECT * FROM hex_intel.vw_pending_review`
- `SELECT * FROM hex_intel.vw_run_scorecard`
- `SELECT * FROM hex_intel.vw_review_queue ORDER BY anomaly_start DESC`

Add global filters `batch_id` and `asset`, mapped to each datasource field.

## Review routine

1. Open dashboard and pick a finding.
2. Use the saved query from [`sql/03_submit_review.sql`](sql/03_submit_review.sql).
3. Fill params (`finding_id`, `batch_id`, `useful`, `correct_failure_mode`, `actionable`, `review_notes`, `suggested_fix_type`, `reviewer`).
4. Refresh dashboard and validate scorecard updates.

Notebook template for manual investigation + review submission:

- [`notebooks/review_investigation_template.ipynb`](notebooks/review_investigation_template.ipynb)
- [`notebooks/local_mlflow_analysis_context_template.ipynb`](notebooks/local_mlflow_analysis_context_template.ipynb) for local MLflow artifact pull + `AnalysisResult`/Analysis Context inspection.

## Traceability fields

Each finding should preserve:

- `analysis_start`, `analysis_end`
- `feature_metadata_description`
- `feature_metadata_json_ref`
- `raw_result_json_ref`
