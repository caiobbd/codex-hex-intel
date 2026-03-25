from __future__ import annotations

import argparse
import os
from pathlib import Path

from .constants import DEFAULT_ASSET


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the Heat Exchangers Intel pipeline for one asset (or batch) up to the FMEA result."
    )
    parser.add_argument("--asset", default=DEFAULT_ASSET, help="Asset name to analyze.")
    parser.add_argument(
        "--assets-file",
        type=Path,
        default=None,
        help="Optional newline-delimited assets file for batch mode.",
    )
    parser.add_argument(
        "--assets-json",
        type=Path,
        default=None,
        help="Optional JSON dictionary input for batch mode: {\"asset\": \"end_date\"}.",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Batch mode only: keep running remaining assets if one fails.",
    )
    parser.add_argument(
        "--batch-summary-output",
        type=Path,
        default=Path("batch_summary.json"),
        help="Batch mode summary JSON output.",
    )
    parser.add_argument("--past-days", type=int, default=300, help="Historical lookback before the present window.")
    parser.add_argument("--present-days", type=int, default=15, help="Recent window used to confirm current data exists.")
    parser.add_argument(
        "--analysis-end-date",
        default=None,
        help=(
            "Optional analysis end date/time. "
            "Accepted: YYYY-MM-DD, DD-MM-YYYY, or ISO datetime (e.g. 2025-12-01T18:30:00-03:00)."
        ),
    )
    parser.add_argument("--past-window", default="6h", help="Resampling window passed to IntelInputData.")
    parser.add_argument("--tree-depth", type=int, default=2, help="Decision tree max depth.")
    parser.add_argument(
        "--min-impurity-decrease",
        type=float,
        default=0.015,
        help="Decision tree min impurity decrease threshold.",
    )
    parser.add_argument("--agent-model", default="gpt-4.1-mini", help="LLM model used by the FMEA agent.")
    parser.add_argument(
        "--prompt-source",
        choices=["langfuse", "local"],
        default="langfuse",
        help="Where to load the prompt from.",
    )
    parser.add_argument(
        "--prompt-name",
        default="hex_fm_identification",
        help="Langfuse prompt name (used when --prompt-source langfuse).",
    )
    parser.add_argument(
        "--prompt-path",
        default="oil_system/hex_fm_identification",
        help="Langfuse prompt path (used when --prompt-source langfuse).",
    )
    parser.add_argument(
        "--prompt-label",
        default="production",
        help="Langfuse prompt label (used when --prompt-source langfuse).",
    )
    parser.add_argument(
        "--prompt-version",
        default="production",
        help="Prompt version identifier logged for traceability.",
    )
    parser.add_argument(
        "--local-prompt-file",
        type=Path,
        default=None,
        help="Local prompt file path (required when --prompt-source local).",
    )
    parser.add_argument("--graph-name", default="HEX_Analysis_Graph", help="Agent graph name used for this run.")
    parser.add_argument("--fmea-agent-version", default="0.1.0", help="Semantic version string for the FMEA agent spec.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("single_asset_result.json"),
        help="Single mode: raw agent result JSON output path.",
    )
    parser.add_argument(
        "--analysis-result-output",
        type=Path,
        default=Path("analysis_results_full.json"),
        help="Single mode: full serialized AnalysisResult objects JSON output path.",
    )
    parser.add_argument("--jarvis-url", default=None, help="Workspace/Jarvis URL override.")
    parser.add_argument("--jarvis-api-key", default=None, help="Workspace/Jarvis API key override.")
    parser.add_argument("--jarvis-workspace-id", default=None, help="Workspace ID used by Jarvis context loader.")
    parser.add_argument("--jarvis-target-tree-id", default=None, help="Optional target tree ID used by Jarvis context loader.")
    parser.add_argument("--azure-endpoint-url", default=None, help="Azure OpenAI endpoint URL override.")
    parser.add_argument("--azure-openai-api-key", default=None, help="Azure OpenAI API key override.")
    parser.add_argument(
        "--log-to-databricks",
        action="store_true",
        help="If set, logs run and artifacts to the Databricks MLflow experiment.",
    )
    parser.add_argument(
        "--trigger-sync-job",
        action="store_true",
        help="If set, trigger Databricks Jobs sync after MLflow logging.",
    )
    parser.add_argument(
        "--sync-job-id",
        type=int,
        default=int(os.environ["DATABRICKS_SYNC_JOB_ID"]) if os.environ.get("DATABRICKS_SYNC_JOB_ID") else None,
        help="Databricks Jobs job_id for MLflow->SQL sync (or set DATABRICKS_SYNC_JOB_ID).",
    )
    parser.add_argument(
        "--wait-for-sync",
        action="store_true",
        help="Wait for sync job completion and fail if job fails/times out.",
    )
    parser.add_argument(
        "--sync-timeout-seconds",
        type=int,
        default=900,
        help="Max wait time when --wait-for-sync is enabled.",
    )
    parser.add_argument(
        "--databricks-experiment-path",
        default=None,
        help="MLflow experiment path on Databricks. Defaults to DATABRICKS_EXPERIMENT_PATH env var.",
    )
    parser.add_argument("--batch-id", default=None, help="Optional batch id override for MLflow logging.")
    parser.add_argument("--mlflow-run-name", default=None, help="Optional MLflow run name override.")
    return parser.parse_args()
