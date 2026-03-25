from __future__ import annotations

import argparse
import json
import re
import uuid

from datetime import datetime, timezone
from pathlib import Path

from .arguments import parse_args
from .mlflow_sync import trigger_sync_job
from .pipeline import extract_agent_response, run_pipeline
from .runtime import (
    bootstrap_import_paths,
    configure_runtime_env,
    disable_broken_proxy_env,
    install_runtime_shims,
    patch_linecache_register_code_for_lighthouse,
    patch_pathlib_for_python_314,
)
from .tracking import log_to_databricks_mlflow


def _resolve_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    return Path.cwd() / path


def _safe_filename(text: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")
    return safe or "asset"


def _print_payload(payload: dict, output_path: Path, analysis_result_output_path: Path) -> None:
    print(f"Asset: {payload['asset']}")
    print(f"Analysis start: {payload['analysis_start']}")
    print(f"Analysis end: {payload['analysis_end']}")
    print(f"Agent results: {payload['result_count']}")
    print(f"Output written to: {output_path}")
    print(f"AnalysisResult export written to: {analysis_result_output_path}")
    for idx, result in enumerate(payload["results"], start=1):
        print(f"\nResult {idx}:")
        print(f"  Category: {result.get('category_name')}")
        print(f"  Anomaly start: {result.get('anomaly_start')}")
        response = extract_agent_response(result)
        print(f"  is_failure_mode: {response.get('is_failure_mode')}")
        print(f"  failure_mode: {response.get('failure_mode')}")
        print(f"  drop_reason: {response.get('drop_reason')}")


def _run_single_asset(
    args: argparse.Namespace,
    asset_name: str,
    output_path: Path,
    analysis_result_output_path: Path,
) -> dict:
    local_args = argparse.Namespace(**vars(args))
    local_args.asset = asset_name

    payload = run_pipeline(local_args)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    analysis_result_output_path.write_text(json.dumps(payload["results"], indent=2), encoding="utf-8")

    mlflow_info: dict[str, str] | None = None
    if local_args.log_to_databricks:
        run_id, batch_id, experiment_path = log_to_databricks_mlflow(
            args=local_args,
            payload=payload,
            output_path=output_path,
            analysis_result_output_path=analysis_result_output_path,
        )
        mlflow_info = {
            "run_id": run_id,
            "batch_id": batch_id,
            "experiment_path": experiment_path,
        }

    return {
        "asset": asset_name,
        "output_path": str(output_path),
        "analysis_result_output_path": str(analysis_result_output_path),
        "result_count": payload.get("result_count", 0),
        "status": "ok",
        "mlflow": mlflow_info,
        "payload": payload,
    }


def _load_assets_from_file(path: Path) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(f"Assets file not found: {path}")
    assets: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        assets.append(stripped)
    if not assets:
        raise ValueError(f"No assets found in file: {path}")
    return assets


def _load_assets_with_dates_from_json(path: Path) -> dict[str, str]:
    if not path.exists():
        raise FileNotFoundError(f"Assets JSON file not found: {path}")
    content = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(content, dict):
        raise ValueError("assets-json must be a dictionary: {\"asset\": \"end_date\"}.")
    output: dict[str, str] = {}
    for key, value in content.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ValueError("assets-json entries must be string:string pairs.")
        output[key.strip()] = value.strip()
    if not output:
        raise ValueError(f"No assets found in JSON file: {path}")
    return output


def _trigger_sync_if_requested(args: argparse.Namespace, batch_id: str) -> dict | None:
    if not args.trigger_sync_job:
        return None
    if not args.log_to_databricks:
        raise ValueError("--trigger-sync-job requires --log-to-databricks.")
    if args.sync_job_id is None:
        raise ValueError("--trigger-sync-job requires --sync-job-id (or env DATABRICKS_SYNC_JOB_ID).")
    print(f"Triggering Databricks sync job {args.sync_job_id} for batch_id={batch_id}...")
    sync_resp = trigger_sync_job(
        job_id=args.sync_job_id,
        batch_id=batch_id,
        wait=args.wait_for_sync,
        timeout_seconds=args.sync_timeout_seconds,
    )
    print(f"Sync job submitted. run_id={sync_resp.get('run_id')}")
    return sync_resp


def _run_batch(args: argparse.Namespace) -> int:
    asset_end_dates: dict[str, str] = {}
    if args.assets_json is not None:
        assets_json = _resolve_path(args.assets_json)
        asset_end_dates = _load_assets_with_dates_from_json(assets_json)
        assets = list(asset_end_dates.keys())
        asset_source = str(assets_json)
    elif args.assets_file is not None:
        assets_file = _resolve_path(args.assets_file)
        assets = _load_assets_from_file(assets_file)
        asset_source = str(assets_file)
    else:
        raise ValueError("Batch mode requires --assets-file or --assets-json.")

    shared_batch_id = args.batch_id or f"batch_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    results_dir = Path.cwd() / ".tmp" / "batch_outputs" / shared_batch_id
    results_dir.mkdir(parents=True, exist_ok=True)

    summary: dict[str, object] = {
        "batch_id": shared_batch_id,
        "asset_source": asset_source,
        "asset_count": len(assets),
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "items": [],
    }

    for idx, asset_name in enumerate(assets, start=1):
        requested_end_date = asset_end_dates.get(asset_name, args.analysis_end_date)
        print(f"[{idx}/{len(assets)}] Running asset: {asset_name}")
        if requested_end_date:
            print(f"  Using analysis end date: {requested_end_date}")
        safe_name = _safe_filename(asset_name)
        output_path = results_dir / f"{safe_name}_result.json"
        analysis_result_output_path = results_dir / f"{safe_name}_analysis_results.json"
        local_args = argparse.Namespace(**vars(args))
        local_args.batch_id = shared_batch_id
        local_args.mlflow_run_name = local_args.mlflow_run_name or f"hex_{safe_name}"
        local_args.analysis_end_date = requested_end_date
        try:
            run_result = _run_single_asset(local_args, asset_name, output_path, analysis_result_output_path)
            summary["items"].append({k: v for k, v in run_result.items() if k != "payload"})
        except Exception as exc:
            item = {
                "asset": asset_name,
                "status": "error",
                "error": str(exc),
            }
            summary["items"].append(item)
            print(f"  ERROR: {exc}")
            if not args.continue_on_error:
                break

    summary["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    summary["success_count"] = sum(1 for item in summary["items"] if item.get("status") == "ok")
    summary["error_count"] = sum(1 for item in summary["items"] if item.get("status") == "error")
    if summary["success_count"] > 0:
        summary["sync"] = _trigger_sync_if_requested(args, shared_batch_id)

    summary_output = _resolve_path(args.batch_summary_output)
    summary_output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nBatch summary written to: {summary_output}")
    print(f"Success: {summary['success_count']} | Errors: {summary['error_count']}")
    return 0 if summary["error_count"] == 0 else 1


def main() -> int:
    args = parse_args()
    patch_pathlib_for_python_314()
    patch_linecache_register_code_for_lighthouse()
    disable_broken_proxy_env()
    bootstrap_import_paths()
    configure_runtime_env(args)
    install_runtime_shims()

    if args.assets_file is not None or args.assets_json is not None:
        return _run_batch(args)

    output_path = _resolve_path(args.output)
    analysis_result_output_path = _resolve_path(args.analysis_result_output)
    run_result = _run_single_asset(args, args.asset, output_path, analysis_result_output_path)
    if run_result.get("mlflow"):
        print("\nDatabricks MLflow logging:")
        print(f"  Experiment: {run_result['mlflow']['experiment_path']}")
        print(f"  Run ID: {run_result['mlflow']['run_id']}")
        print(f"  Batch ID: {run_result['mlflow']['batch_id']}")
        _trigger_sync_if_requested(args, run_result["mlflow"]["batch_id"])
    _print_payload(run_result["payload"], output_path, analysis_result_output_path)
    return 0
