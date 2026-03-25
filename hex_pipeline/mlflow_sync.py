from __future__ import annotations

import os
import time

from typing import Any


def _require_databricks_auth() -> tuple[str, str]:
    host = os.environ.get("DATABRICKS_HOST", "").strip().rstrip("/")
    token = os.environ.get("DATABRICKS_TOKEN", "").strip()
    if not host or not token:
        raise ValueError("DATABRICKS_HOST and DATABRICKS_TOKEN are required to trigger sync job.")
    return host, token


def _request(method: str, url: str, token: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    import requests

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    response = requests.request(method, url, headers=headers, json=payload, timeout=60)
    response.raise_for_status()
    return response.json()


def trigger_sync_job(
    *,
    job_id: int,
    batch_id: str | None = None,
    wait: bool = False,
    timeout_seconds: int = 900,
    poll_interval_seconds: int = 10,
) -> dict[str, Any]:
    host, token = _require_databricks_auth()
    submit_url = f"{host}/api/2.1/jobs/run-now"
    payload: dict[str, Any] = {"job_id": job_id}
    if batch_id:
        payload["notebook_params"] = {"batch_id": batch_id}

    submit_resp = _request("POST", submit_url, token, payload)
    run_id = submit_resp.get("run_id")
    if not run_id:
        raise RuntimeError(f"Sync job submission returned no run_id: {submit_resp}")

    result = {"job_id": job_id, "run_id": run_id, "submitted": submit_resp}
    if not wait:
        return result

    get_url = f"{host}/api/2.1/jobs/runs/get"
    deadline = time.time() + timeout_seconds
    last_state: dict[str, Any] = {}
    while time.time() < deadline:
        run_resp = _request("GET", f"{get_url}?run_id={run_id}", token)
        state = run_resp.get("state", {}) or {}
        last_state = state
        life_cycle = state.get("life_cycle_state")
        result_state = state.get("result_state")

        if life_cycle in {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}:
            if result_state == "SUCCESS":
                result["completed"] = run_resp
                return result
            raise RuntimeError(f"Sync job finished with state={state}")
        time.sleep(poll_interval_seconds)

    raise TimeoutError(f"Timed out waiting for sync job run_id={run_id}. Last state={last_state}")

