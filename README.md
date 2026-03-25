# HEX Intel Pipeline (Databricks + MLflow)

This project runs the HEX pipeline for single assets or a daily asset batch, logs execution to MLflow, and supports human review in Databricks dashboards.

The runner is now modular (`hex_pipeline/`) and `run_single_hex_pipeline.py` is only a launcher.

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

To run with a fixed analysis end date:

```powershell
C:\Users\CaioBorges\_pgms\_repos\codex-heat-exchangers-intel\.venv312\Scripts\python.exe `
  C:\Users\CaioBorges\_pgms\_repos\codex-heat-exchangers-intel\run_single_hex_pipeline.py `
  --asset "MV30-HBG-1120C (CRUDE HEATER)" `
  --analysis-end-date "01-12-2025" `
  --log-to-databricks
```

`--analysis-end-date` accepts:

- `YYYY-MM-DD`
- `DD-MM-YYYY`
- ISO datetime (example: `2025-12-01T18:30:00-03:00`)

3. Run a batch from a frozen asset list:

```powershell
C:\Users\CaioBorges\_pgms\_repos\codex-heat-exchangers-intel\.venv312\Scripts\python.exe `
  C:\Users\CaioBorges\_pgms\_repos\codex-heat-exchangers-intel\run_single_hex_pipeline.py `
  --assets-file C:\Users\CaioBorges\_pgms\_repos\codex-heat-exchangers-intel\config\assets\spc_hex_assets_64.txt `
  --log-to-databricks `
  --continue-on-error
```

Batch outputs are saved under `.tmp/batch_outputs/<batch_id>/` and a summary is written to `batch_summary.json` (or `--batch-summary-output`).

You can also run batch mode with per-asset end date using a JSON dictionary:

```json
{
  "MV30-HBG-1120C (CRUDE HEATER)": "2025-12-01",
  "MV27-HZZ-1120C (CRUDE PRE-HEATER)": "2026-02-25"
}
```

Then run with:

```powershell
python run_single_hex_pipeline.py `
  --assets-json config\assets\test_set_hex.json `
  --log-to-databricks `
  --continue-on-error
```

### Prompt source options

- Langfuse prompt (default):
  - `--prompt-source langfuse`
  - `--prompt-name hex_fm_identification`
  - `--prompt-path oil_system/hex_fm_identification`
  - `--prompt-label production`
- Local prompt:
  - `--prompt-source local --local-prompt-file prompts/hex_fm_identification.txt`

Prompt metadata (`prompt_source`, `prompt_version`, `prompt_hash`) is logged to MLflow for run traceability.

### Pipeline metadata captured

Each run now captures and logs:

- Decision tree config:
  - `tree_depth`
  - `min_impurity_decrease`
  - `past_days`
  - `present_days`
  - `past_window`
- Agent graph metadata:
  - graph name
  - agent model/version
  - prompt source/version/hash

This metadata is included in run payload (`pipeline_config`) and logged as MLflow artifact `pipeline_outputs/pipeline_metadata.json`.

4. Run Databricks notebook `hex_mlflow_to_delta_sync` to sync MLflow runs into Delta tables (`hex_intel.runs`, `hex_intel.findings`).

To automate sync after each run/batch, trigger an existing Databricks Job:

```powershell
python run_single_hex_pipeline.py `
  --assets-file config\assets\spc_hex_assets_64.txt `
  --log-to-databricks `
  --trigger-sync-job `
  --sync-job-id 123456 `
  --wait-for-sync
```

Required env vars for sync trigger:

- `DATABRICKS_HOST`
- `DATABRICKS_TOKEN`
- optional default `DATABRICKS_SYNC_JOB_ID`

Required env vars for local SQL notebook mode:

- `DATABRICKS_HOST`
- `DATABRICKS_TOKEN`
- `DATABRICKS_SQL_HTTP_PATH`

## Dashboard flow

Create a dashboard with these base queries:

- `SELECT * FROM hex_intel.vw_pending_review`
- `SELECT * FROM hex_intel.vw_run_scorecard`
- `SELECT * FROM hex_intel.vw_review_queue ORDER BY anomaly_start DESC`

Add global filters `batch_id` and `asset`, mapped to each datasource field.

For filtering by failure-mode vs dropped in Databricks dashboards, use `is_failure_mode_text` (`'true'` / `'false'`) to avoid boolean/string filter mismatch in UI widgets.

## Review routine

1. Open dashboard and pick a finding.
2. Use the saved query from [`sql/03_submit_review.sql`](sql/03_submit_review.sql).
3. Fill params (`finding_id`, `batch_id`, `useful`, `correct_failure_mode`, `actionable`, `review_notes`, `suggested_fix_type`, `reviewer`).
   - For drop cases, use `correct_failure_mode = n/a`.
   - New: include `correctly_dropped` with values `yes`/`no`/`n/a`.
4. Refresh dashboard and validate scorecard updates.

Notebook template for manual investigation + review submission:

- [`notebooks/review_investigation_template.ipynb`](notebooks/review_investigation_template.ipynb)
- [`notebooks/local_mlflow_analysis_context_template.ipynb`](notebooks/local_mlflow_analysis_context_template.ipynb) for local batch `AnalysisResult` pull + per-asset plotting.

## Traceability fields

Each finding should preserve:

- `analysis_start`, `analysis_end`
- `feature_metadata_description`
- `feature_metadata_json_ref`
- `raw_result_json_ref`

## Schema migration for drop-review metric

Run this once in Databricks SQL:

1. [`sql/06_migrate_correctly_dropped.sql`](sql/06_migrate_correctly_dropped.sql)
2. Re-run [`sql/02_create_views.sql`](sql/02_create_views.sql)
3. Update saved query with [`sql/03_submit_review.sql`](sql/03_submit_review.sql)

Optional one-shot backfill from local runner (uses Databricks SQL API + your `.env`):

```powershell
python scripts\backfill_correctly_dropped.py
```

This script:

- marks reviewed dropped findings as `correctly_dropped = 'yes'`
- fills remaining null `correctly_dropped` values with `n/a`
- refreshes SQL views from `sql/02_create_views.sql`
