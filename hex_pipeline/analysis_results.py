from __future__ import annotations

import json
import os

from pathlib import Path
from typing import Any


def load_analysis_results_from_run_ids(
    run_ids: list[str],
    *,
    local_tmp_dir: Path,
) -> dict[str, list[Any]]:
    import mlflow
    from mlflow.tracking import MlflowClient
    from intel.agents.base.data_models import AnalysisResult

    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "databricks"))
    client = MlflowClient()

    out: dict[str, list[Any]] = {}
    for run_id in run_ids:
        run_tmp_dir = local_tmp_dir / run_id
        run_tmp_dir.mkdir(parents=True, exist_ok=True)
        artifact_path = client.download_artifacts(
            run_id=run_id,
            path="pipeline_outputs/analysis_results_full.json",
            dst_path=str(run_tmp_dir),
        )
        raw_items = json.loads(Path(artifact_path).read_text(encoding="utf-8"))
        out[run_id] = [AnalysisResult.model_validate(item) for item in raw_items]
    return out


def find_run_ids_by_batch_id(
    *,
    experiment_path: str,
    batch_id: str,
    max_results: int = 1000,
) -> list[str]:
    import mlflow
    from mlflow.tracking import MlflowClient

    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "databricks"))
    client = MlflowClient()
    exp = mlflow.get_experiment_by_name(experiment_path)
    if exp is None:
        raise ValueError(f"Experiment not found: {experiment_path}")

    filter_string = f"tags.batch_id = '{batch_id}' and attributes.status = 'FINISHED'"
    runs = client.search_runs(
        [exp.experiment_id],
        filter_string=filter_string,
        order_by=["attributes.start_time DESC"],
        max_results=max_results,
    )
    return [r.info.run_id for r in runs]

