# HEX Intel - 1-Day Build Plan

## Goal

Deliver a usable and maintainable pipeline in one day, prioritizing:

- functionality
- ease of use
- no monolith entrypoint

## Scope for 1 day

1. Split runner into modules (`hex_pipeline/`) and keep one simple launcher script.
2. Keep existing single-asset behavior intact.
3. Add practical batch mode from frozen assets file (`--assets-file`) and asset-date dictionary (`--assets-json`).
4. Persist dtree + agent graph + prompt metadata in payload and MLflow artifacts.
5. Automate MLflow->SQL sync via Databricks Job trigger.
6. Make notebook review flow work both locally and in Databricks, including per-asset `display_alarm_details(result)` loop and simplified review upsert helpers.

## What is now implemented

1. Modular architecture:
   - `hex_pipeline/arguments.py`
   - `hex_pipeline/runtime.py`
   - `hex_pipeline/pipeline.py`
   - `hex_pipeline/tracking.py`
   - `hex_pipeline/app.py`
   - launcher: `run_single_hex_pipeline.py`
2. Batch execution:
   - `--assets-file`
   - `--assets-json` (`{asset: end_date}`)
   - `--continue-on-error`
   - `--batch-summary-output`
   - outputs under `.tmp/batch_outputs/<batch_id>/`
3. Traceability metadata:
   - anomaly config (dtree and time window)
   - agent graph info (graph name, model, agent version)
   - prompt info (source/version/hash)
4. Default frozen list path added:
   - `config/assets/spc_hex_assets_64.txt`
5. Auto sync trigger:
   - `--trigger-sync-job`
   - `--sync-job-id`
   - `--wait-for-sync`
6. Notebook and review helpers:
   - `hex_pipeline/databricks_sql.py`
   - `hex_pipeline/analysis_results.py`
   - updated notebook templates under `notebooks/`
7. Drop-quality review metric:
   - `correctly_dropped` added to SQL schema/query helpers
   - migration script `sql/06_migrate_correctly_dropped.sql`
   - one-shot backfill script `scripts/backfill_correctly_dropped.py`
   - dashboard-safe field `is_failure_mode_text` in review views

## Non-goals for today

- Full direct-to-Delta writer replacement.
- New review UI product.
- Large schema migrations.

## Next practical step after this day

Implement direct Delta write for `AnalysisResult` rows and findings so MLflow sync is optional instead of required.
