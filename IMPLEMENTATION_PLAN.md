# HEX Intel - Implementation Plan

## Project constraints (fixed)

- Keep anomaly stage on the current baseline decision tree logic and parameters.
- Default agent model stays `gpt-4.1-mini` (cost control).
- Prioritize correctness and review quality for ~60 assets before optimization work.
- Human-in-the-loop review is required before accepting tuning changes.

## Current status

### Completed

- Single-asset pipeline execution works end-to-end locally.
- Databricks MLflow logging from local runner is implemented and validated.
- Delta schema and core tables are set (`hex_intel.runs`, `hex_intel.findings`, `hex_intel.reviews`, `hex_intel.tuning_cycles`, `hex_intel.sync_log`).
- Review views and dashboard flow are defined and validated.
- Manual review upsert query is defined and documented.
- Sync notebook is in Databricks:
  `/Workspace/Users/caio.borgescontractor@modec.com/1. Projects/Intel/codex-sql-experiments/hex_mlflow_to_delta_sync`

### In progress

- Stabilize and operationalize MLflow -> Delta sync as permanent job.

### Not started

- Full 60-asset baseline run cycle with review KPI tracking.
- Agent-focused tuning cycles based on reviewed data.

## Target architecture

1. Pipeline run (local/script) logs to MLflow.
2. Sync job reads MLflow runs and upserts Delta tables.
3. Dashboard reads Delta tables for review.
4. Reviewer labels usefulness/correctness/actionability.
5. KPI comparison decides if agent/filter/prompt changes are accepted.

## Phase plan

## Phase 1 - Baseline execution for 60 assets

- Run baseline pipeline with fixed anomaly parameters for all target assets.
- Capture `batch_id`, `run_id`, and artifacts for each execution.
- Ensure each run has `analysis_start`, `analysis_end`, and feature trace metadata.

## Phase 2 - Review operations

- Keep dashboard as primary review surface.
- Review fields:
  - `useful`
  - `correct_failure_mode`
  - `actionable`
  - `review_notes`
  - `suggested_fix_type`
- Keep status flow:
  - `running`
  - `ready_for_review`
  - `reviewed`

## Phase 3 - Quality evaluation

- Track per-batch KPIs:
  - findings total
  - useful yes count/rate
  - correct yes count/rate
  - actionable yes count/rate
- Compare against previous baseline/tuning batches before promoting changes.

## Phase 4 - Agent pipeline improvements (after enough reviewed data)

- Tune only agent-side logic first:
  - pre-agent filtering rules
  - prompt updates
  - context packaging
  - routing/triage behavior
- Do not change anomaly baseline until agent-side quality is stable.

## Immediate next steps

1. Finalize sync notebook idempotency and failure logging to `hex_intel.sync_log`.
2. Create scheduled Databricks Workflow job for sync notebook.
3. Execute first controlled multi-asset baseline batch.
4. Start review cycle and collect first KPI baseline.
5. Define first tuning candidate only from reviewed evidence.
