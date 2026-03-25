from __future__ import annotations

import argparse
import json
import os
import shutil
import uuid

from datetime import datetime, timezone
from pathlib import Path

from .pipeline import build_feature_metadata_trace, extract_agent_response


def log_to_databricks_mlflow(
    args: argparse.Namespace,
    payload: dict,
    output_path: Path,
    analysis_result_output_path: Path,
) -> tuple[str, str, str]:
    import mlflow
    from mlflow.tracking import MlflowClient

    os.environ.setdefault("MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT", "true")

    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", "databricks")
    experiment_path = args.databricks_experiment_path or os.environ.get("DATABRICKS_EXPERIMENT_PATH")
    if not experiment_path:
        raise ValueError(
            "Databricks MLflow logging requested, but experiment path is missing. "
            "Set DATABRICKS_EXPERIMENT_PATH or use --databricks-experiment-path."
        )

    mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient(tracking_uri=tracking_uri)
    experiment = mlflow.get_experiment_by_name(experiment_path)
    if experiment is None:
        experiment_id = client.create_experiment(experiment_path)
    else:
        experiment_id = experiment.experiment_id
    mlflow.set_experiment(experiment_id=experiment_id)

    batch_id = args.batch_id or f"batch_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    default_run_name = f"hex_single_asset_{args.asset}"
    run_name = args.mlflow_run_name or default_run_name

    failing_modes = 0
    pipeline_config = payload.get("pipeline_config", {})
    anomaly_config = pipeline_config.get("anomaly_config", {})
    graph_metadata = pipeline_config.get("agent_graph", {})
    prompt_metadata = graph_metadata.get("prompt", {})
    for result in payload.get("results", []):
        response = extract_agent_response(result)
        if response.get("is_failure_mode") is True:
            failing_modes += 1

    with mlflow.start_run(run_name=run_name) as run:
        mlflow.set_tag("batch_id", batch_id)
        mlflow.set_tag("agent_model_default", "gpt-4.1-mini")
        mlflow.set_tag("asset", args.asset)
        mlflow.set_tag("pipeline_type", "hex_single_asset")
        mlflow.set_tag("analysis_start", payload.get("analysis_start", ""))
        mlflow.set_tag("analysis_end", payload.get("analysis_end", ""))
        mlflow.set_tag("prompt_source", str(prompt_metadata.get("source", "")))
        mlflow.set_tag("prompt_version", str(prompt_metadata.get("version", "")))

        mlflow.log_param("asset", args.asset)
        mlflow.log_param("past_days", anomaly_config.get("past_days", args.past_days))
        mlflow.log_param("present_days", anomaly_config.get("present_days", args.present_days))
        mlflow.log_param("past_window", anomaly_config.get("past_window", args.past_window))
        mlflow.log_param("tree_depth", anomaly_config.get("decision_tree_max_depth", args.tree_depth))
        mlflow.log_param("min_impurity_decrease", anomaly_config.get("min_impurity_decrease", args.min_impurity_decrease))
        mlflow.log_param("agent_model", args.agent_model)
        mlflow.log_param("prompt_source", prompt_metadata.get("source", ""))
        mlflow.log_param("prompt_name", prompt_metadata.get("name", ""))
        mlflow.log_param("prompt_label", prompt_metadata.get("label", ""))
        mlflow.log_param("prompt_path", prompt_metadata.get("path", ""))
        mlflow.log_param("prompt_version", prompt_metadata.get("version", ""))
        mlflow.log_param("prompt_hash", prompt_metadata.get("hash", ""))
        mlflow.log_param("graph_name", graph_metadata.get("graph_name", ""))
        mlflow.log_param("graph_agent_count", graph_metadata.get("agent_count", 0))

        mlflow.log_metric("result_count", float(payload.get("result_count", 0)))
        mlflow.log_metric("failure_mode_count", float(failing_modes))

        if output_path.exists():
            mlflow.log_artifact(str(output_path), artifact_path="pipeline_outputs")
        if analysis_result_output_path.exists():
            mlflow.log_artifact(str(analysis_result_output_path), artifact_path="pipeline_outputs")

        feature_trace = build_feature_metadata_trace(payload)
        findings_rows: list[dict[str, object]] = []
        for result in payload.get("results", []):
            response = extract_agent_response(result)
            findings_rows.append(
                {
                    "batch_id": batch_id,
                    "asset": payload.get("asset"),
                    "analysis_start": payload.get("analysis_start"),
                    "analysis_end": payload.get("analysis_end"),
                    "category_name": result.get("category_name"),
                    "anomaly_start": result.get("anomaly_start"),
                    "anomaly_end": result.get("anomaly_end"),
                    "agent_model": args.agent_model,
                    "graph_name": graph_metadata.get("graph_name"),
                    "prompt_source": prompt_metadata.get("source"),
                    "prompt_version": prompt_metadata.get("version"),
                    "prompt_hash": prompt_metadata.get("hash"),
                    "is_failure_mode": response.get("is_failure_mode"),
                    "failure_mode": response.get("failure_mode"),
                    "drop_reason": response.get("drop_reason"),
                    "feature_metadata_description": [
                        sensor.get("description")
                        for sensor in result.get("sensor_metadata", [])
                        if sensor.get("description")
                    ],
                }
            )

        staging_path = Path.cwd() / ".tmp" / f"mlflow_staging_{uuid.uuid4().hex[:8]}"
        staging_path.mkdir(parents=True, exist_ok=True)
        try:
            findings_path = staging_path / "findings_summary.json"
            findings_path.write_text(json.dumps(findings_rows, indent=2), encoding="utf-8")
            mlflow.log_artifact(str(findings_path), artifact_path="pipeline_outputs")

            feature_trace_path = staging_path / "feature_metadata_trace.json"
            feature_trace_path.write_text(json.dumps(feature_trace, indent=2), encoding="utf-8")
            mlflow.log_artifact(str(feature_trace_path), artifact_path="pipeline_outputs")

            pipeline_metadata_path = staging_path / "pipeline_metadata.json"
            pipeline_metadata_path.write_text(
                json.dumps(
                    {
                        "pipeline_config": pipeline_config,
                        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            mlflow.log_artifact(str(pipeline_metadata_path), artifact_path="pipeline_outputs")
        finally:
            shutil.rmtree(staging_path, ignore_errors=True)

        return run.info.run_id, batch_id, experiment_path

