from __future__ import annotations

import argparse
import json
import linecache
import os
import shutil
import socket
import sys
import types
import uuid

from datetime import datetime, timedelta, timezone
from pathlib import Path, PosixPath, WindowsPath
from types import CodeType


REPO_ROOT = Path(r"C:\Users\CaioBorges\_pgms")
DOTENV_PATH = REPO_ROOT / ".env"
NOTEBOOK_PIPELINE_DIR = REPO_ROOT / "_Notebooks" / "Intel" / "HEX" / "Intel_pipeline"
AGENTIC_FENG_DIR = REPO_ROOT / "_Notebooks" / "Intel" / "Agents" / "agentic_feng"
FEATURE_CONFIG_PATH = AGENTIC_FENG_DIR / "approved_hx_features.json"

DEFAULT_ASSET = "MV27-HBG-1130C (CRUDE HEATER)"

LOCAL_IMPORT_PATHS = [
    REPO_ROOT / "azure-keyvault-connect" / "src",
    REPO_ROOT / "lighthouse-ml-core" / "src",
    REPO_ROOT / "lighthouse-ml-master" / "src",
    REPO_ROOT / "lighthouse-ml-feature-eng" / "src",
    REPO_ROOT / "lighthouse-ml-alarms" / "src",
    REPO_ROOT / "lighthouse-ml-alarms" / "schemas" / "src",
    REPO_ROOT / "lighthouse-ml-models" / "src",
    REPO_ROOT / "lighthouse-ml-metrics" / "src",
    REPO_ROOT / "lighthouse-ml-postprocessing" / "src",
    REPO_ROOT / "pandas-logic" / "src",
    REPO_ROOT / "pyloki" / "src",
    REPO_ROOT / "shape-intel" / "src",
    REPO_ROOT / "shape-workspace-api" / "src",
    REPO_ROOT / "shape-workspace-api",
    REPO_ROOT / "spark-etl" / "src",
    NOTEBOOK_PIPELINE_DIR,
    AGENTIC_FENG_DIR,
]


def patch_pathlib_for_python_314() -> None:
    """Backfill pathlib internals expected by older local repos."""
    if not hasattr(WindowsPath, "_flavour"):
        WindowsPath._flavour = object()  # type: ignore[attr-defined]
    if not hasattr(PosixPath, "_flavour"):
        PosixPath._flavour = object()  # type: ignore[attr-defined]


def patch_linecache_register_code_for_lighthouse() -> None:
    """
    lighthouse-ml-core on Python 3.14 still calls linecache._register_code
    with a filename string as first argument (pre-3.13 behavior).
    """
    original = getattr(linecache, "_register_code", None)
    if not callable(original):
        return

    def compat_register_code(code, string, name):  # type: ignore[no-untyped-def]
        if isinstance(code, str):
            linecache.cache[code] = (
                len(string),
                None,
                [line + "\n" for line in string.splitlines()],
                name,
            )
            return
        if isinstance(code, CodeType):
            return original(code, string, name)
        return original(code, string, name)

    linecache._register_code = compat_register_code  # type: ignore[attr-defined]


def bootstrap_import_paths() -> None:
    for path in reversed(LOCAL_IMPORT_PATHS):
        path_str = str(path)
        if path.exists() and path_str not in sys.path:
            sys.path.insert(0, path_str)


def install_runtime_shims() -> None:
    """
    Avoid importing the full lighthouse_ml data package when this runner only uses
    the workspace_api loader path.
    """
    module_name = "lighthouse_ml.master.data"
    if module_name in sys.modules:
        return

    data_dir = REPO_ROOT / "lighthouse-ml-master" / "src" / "lighthouse_ml" / "master" / "data"
    shim = types.ModuleType(module_name)
    shim.__path__ = [str(data_dir)]  # type: ignore[attr-defined]

    class SourceDataLoader:  # noqa: D401
        """Stubbed because this runner does not use loader='lighthouse_ml'."""

        def __init__(self, *args, **kwargs):
            raise NotImplementedError(
                "SourceDataLoader is not available in this runner. "
                "Use loader='workspace_api' only."
            )

    shim.SourceDataLoader = SourceDataLoader
    sys.modules[module_name] = shim


def load_local_env() -> None:
    if not DOTENV_PATH.exists():
        return

    for line in DOTENV_PATH.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)

def _set_if_present(target_key: str, *source_keys: str) -> None:
    for source_key in source_keys:
        value = os.environ.get(source_key)
        if value:
            os.environ.setdefault(target_key, value)
            return


def _extract_akv_scopes_from_env() -> list[str]:
    suffixes = ("TENANT_ID", "CLIENT_ID", "CLIENT_SECRET")
    scopes_by_suffix: dict[str, set[str]] = {}

    for env_key in os.environ:
        upper_key = env_key.upper()
        if not upper_key.startswith("AKV_"):
            continue

        for suffix in suffixes:
            marker = f"_{suffix}"
            if not upper_key.endswith(marker):
                continue

            raw_scope = upper_key[len("AKV_") : -len(marker)]
            if raw_scope.startswith(("AKV_", "KV_")):
                raw_scope = raw_scope.split("_", 1)[1]

            scope = raw_scope.lower().replace("_", "-")
            if scope:
                scopes_by_suffix.setdefault(scope, set()).add(suffix)
            break

    return [scope for scope, found_suffixes in scopes_by_suffix.items() if len(found_suffixes) == 3]


def _resolves_dns(hostname: str) -> bool:
    try:
        socket.getaddrinfo(hostname, 443)
    except OSError:
        return False
    return True


def infer_key_vault_scope() -> str | None:
    discovered_scopes = _extract_akv_scopes_from_env()
    if not discovered_scopes:
        return None

    ordered_scopes: list[str] = []
    for scope in discovered_scopes:
        if scope.startswith(("akv-", "kv-")):
            ordered_scopes.append(scope)
        else:
            ordered_scopes.append(f"akv-{scope}")
            ordered_scopes.append(scope)

    seen: set[str] = set()
    unique_scopes = [scope for scope in ordered_scopes if not (scope in seen or seen.add(scope))]
    for scope in unique_scopes:
        if _resolves_dns(f"{scope}.vault.azure.net"):
            return scope
    return unique_scopes[0]


def configure_runtime_env(args: argparse.Namespace) -> None:
    load_local_env()

    # Normalize local aliases used in notebooks/.env into lighthouse_ml expected keys.
    _set_if_present("LHOUSEML_MASTER_INTEL_LANGFUSE_SK", "secret_key_lang")
    _set_if_present("LHOUSEML_MASTER_INTEL_LANGFUSE_PK", "public_key_lang")
    _set_if_present("LHOUSEML_MASTER_INTEL_LANGFUSE_URL", "base_url_lang")
    _set_if_present("LHOUSEML_MASTER_INTEL_ENDPOINT_URL", "ENDPOINT_URL")
    _set_if_present("LHOUSEML_MASTER_INTEL_API_OPENAI", "API_KEY")
    _set_if_present(
        "LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_URL",
        "JARVIS_URL",
        "ROOT_URL",
    )
    _set_if_present(
        "LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_API_KEY",
        "JARVIS_API_KEY",
    )
    _set_if_present(
        "LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_WORKSPACE_ID",
        "JARVIS_WORKSPACE_ID",
        "WORKSPACE_ID",
    )
    _set_if_present(
        "LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_TARGET_TREE_ID",
        "JARVIS_TARGET_TREE_ID",
        "TARGET_TREE_ID",
    )

    # Optional explicit overrides for this run.
    if args.jarvis_url:
        os.environ["LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_URL"] = args.jarvis_url
    if args.jarvis_api_key:
        os.environ["LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_API_KEY"] = args.jarvis_api_key
    if args.jarvis_workspace_id:
        os.environ["LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_WORKSPACE_ID"] = args.jarvis_workspace_id
    if args.jarvis_target_tree_id:
        os.environ["LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_TARGET_TREE_ID"] = args.jarvis_target_tree_id
    if args.azure_endpoint_url:
        os.environ["LHOUSEML_MASTER_INTEL_ENDPOINT_URL"] = args.azure_endpoint_url
    if args.azure_openai_api_key:
        os.environ["LHOUSEML_MASTER_INTEL_API_OPENAI"] = args.azure_openai_api_key

    # Force env parser if the key scopes are present locally.
    has_env_context = bool(os.environ.get("LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_URL")) and bool(
        os.environ.get("LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_API_KEY")
    ) and bool(os.environ.get("LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_WORKSPACE_ID"))
    has_env_intel = bool(os.environ.get("LHOUSEML_MASTER_INTEL_ENDPOINT_URL")) and bool(
        os.environ.get("LHOUSEML_MASTER_INTEL_API_OPENAI")
    )
    if has_env_context and has_env_intel:
        os.environ.setdefault("LHOUSEML_CONFIG_PARSER_METHOD", "env")
        os.environ.setdefault("LHOUSEML_MASTER_CONTEXT_LOADER_MODE", "jarvis")
        return

    # Fallback to KeyVault if env-scoped values are incomplete.
    os.environ.setdefault("LHOUSEML_CONFIG_PARSER_METHOD", "keyvault")

    tenant_id = os.environ.get("AKV_PDM_MODEC_MDB_PRD_TENANT_ID")
    client_id = os.environ.get("AKV_PDM_MODEC_MDB_PRD_CLIENT_ID")
    client_secret = os.environ.get("AKV_PDM_MODEC_MDB_PRD_CLIENT_SECRET")

    if tenant_id and client_id and client_secret:
        inferred_scope = infer_key_vault_scope()
        if inferred_scope:
            os.environ.setdefault("LHOUSEML_MASTER_KEY_VAULT_SCOPE", inferred_scope)
        os.environ.setdefault("LHOUSEML_MASTER_KEY_VAULT_TENANT_ID", tenant_id)
        os.environ.setdefault("LHOUSEML_MASTER_KEY_VAULT_CLIENT_ID", client_id)
        os.environ.setdefault("LHOUSEML_MASTER_KEY_VAULT_CLIENT_SECRET", client_secret)


def disable_broken_proxy_env() -> None:
    """
    Avoid inherited proxy settings that point to a non-running local proxy.
    """
    proxy_keys = [
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ]
    for key in proxy_keys:
        if os.environ.get(key) == "http://127.0.0.1:9":
            os.environ.pop(key, None)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the Heat Exchangers Intel pipeline for one asset up to the FMEA agent result."
    )
    parser.add_argument("--asset", default=DEFAULT_ASSET, help="Asset name to analyze.")
    parser.add_argument("--past-days", type=int, default=300, help="Historical lookback before the present window.")
    parser.add_argument("--present-days", type=int, default=15, help="Recent window used to confirm current data exists.")
    parser.add_argument("--past-window", default="6h", help="Resampling window passed to IntelInputData.")
    parser.add_argument("--tree-depth", type=int, default=2, help="Decision tree max depth.")
    parser.add_argument(
        "--min-impurity-decrease",
        type=float,
        default=0.015,
        help="Decision tree min impurity decrease threshold.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("single_asset_result.json"),
        help="Where to write the raw agent result JSON.",
    )
    parser.add_argument(
        "--analysis-result-output",
        type=Path,
        default=Path("analysis_results_full.json"),
        help="Where to write the full serialized AnalysisResult objects JSON.",
    )
    parser.add_argument(
        "--jarvis-url",
        default=None,
        help="Workspace/Jarvis URL. If set, bypasses KeyVault for this key.",
    )
    parser.add_argument(
        "--jarvis-api-key",
        default=None,
        help="Workspace/Jarvis API key. If set, bypasses KeyVault for this key.",
    )
    parser.add_argument(
        "--jarvis-workspace-id",
        default=None,
        help="Workspace ID used by Jarvis context loader.",
    )
    parser.add_argument(
        "--jarvis-target-tree-id",
        default=None,
        help="Optional target tree ID used by Jarvis context loader.",
    )
    parser.add_argument(
        "--azure-endpoint-url",
        default=None,
        help="Azure OpenAI endpoint URL used by Intel agents.",
    )
    parser.add_argument(
        "--azure-openai-api-key",
        default=None,
        help="Azure OpenAI API key used by Intel agents.",
    )
    parser.add_argument(
        "--log-to-databricks",
        action="store_true",
        help="If set, logs this run and artifacts to the Databricks MLflow experiment.",
    )
    parser.add_argument(
        "--databricks-experiment-path",
        default=None,
        help="MLflow experiment path on Databricks. Defaults to DATABRICKS_EXPERIMENT_PATH env var.",
    )
    parser.add_argument(
        "--batch-id",
        default=None,
        help="Optional batch id override for MLflow logging.",
    )
    parser.add_argument(
        "--mlflow-run-name",
        default=None,
        help="Optional MLflow run name override.",
    )
    return parser.parse_args()


def load_feature_step(asset_name: str):
    from agentic_feature_engineering import AgenticFeatureStep, FeatureProposal

    if not FEATURE_CONFIG_PATH.exists():
        raise FileNotFoundError(f"Feature config not found: {FEATURE_CONFIG_PATH}")

    loaded_config = json.loads(FEATURE_CONFIG_PATH.read_text(encoding="utf-8"))
    approved_features = loaded_config.get(asset_name, [])
    if not approved_features:
        return {}

    return {
        asset_name: AgenticFeatureStep(
            [FeatureProposal(**feature) for feature in approved_features]
        )
    }


def build_graph():
    from intel.agents import AgentsGraph
    from intel.agents.base.data_models import AgentSpec, PromptLocation
    from intel.agents.failure_mode import (
        FMEAAgent,
        FailureModeClassificationResult,
        should_stop_fmea,
    )
    from intel.utils.agents.helpers import get_langfuse_client

    langfuse_client = get_langfuse_client()
    fmea_agent_spec = AgentSpec(
        agent_name="fmea_agent",
        agent_description="Agent responsible for classifying failure modes.",
        agent_version="0.1.0",
        prompt_location=PromptLocation.LANGFUSE,
        prompt_name="hex_fm_identification",
        prompt_path="oil_system/hex_fm_identification",
        prompt_label="production",
        tools=[],
        model_name="gpt-4.1-mini",
        output_format=FailureModeClassificationResult,
        stopping_condition=should_stop_fmea,
    )
    fmea_agent = FMEAAgent(agent_spec=fmea_agent_spec, langfuse_client=langfuse_client)
    return AgentsGraph.build(
        name="HEX_Analysis_Graph",
        agents=[fmea_agent],
        langfuse_client=langfuse_client,
    )


def build_runtime_config(args: argparse.Namespace) -> dict[str, object]:
    from lighthouse_ml.master.config import config
    from lighthouse_ml.master.config.default import default_timezone

    end_date = datetime.now(tz=default_timezone)
    start_date = end_date - timedelta(days=args.past_days + args.present_days)
    return {
        "root_url": config["context_loader"]["jarvis_url"],
        "api_key": config["context_loader"]["jarvis_api_key"],
        "start_date": start_date,
        "end_date": end_date,
    }


def run_pipeline(args: argparse.Namespace) -> dict:
    from intel_pipeline_utils import run_intel_hex

    runtime = build_runtime_config(args)
    dict_feature_engineering = load_feature_step(args.asset)
    graph = build_graph()

    results = run_intel_hex(
        asset_name=args.asset,
        start_date=runtime["start_date"],
        end_date=runtime["end_date"],
        past_data_window=args.past_window,
        present_days_delta=args.present_days,
        api_key=runtime["api_key"],
        root_url=runtime["root_url"],
        decision_tree_max_depth=args.tree_depth,
        min_impurity_decrease=args.min_impurity_decrease,
        graph=graph,
        dict_feature_engineering=dict_feature_engineering,
    )

    return {
        "asset": args.asset,
        "analysis_start": runtime["start_date"].isoformat(),
        "analysis_end": runtime["end_date"].isoformat(),
        "result_count": len(results),
        "results": [result.model_dump(mode="json") for result in results],
    }


def _extract_agent_response(result: dict) -> dict:
    for item in result.get("agents_execution", []):
        if item.get("agent") == "fmea_agent":
            return item.get("result", {}).get("response", {}) or {}
    return {}


def _build_feature_metadata_trace(payload: dict) -> list[dict[str, object]]:
    trace_entries: list[dict[str, object]] = []
    seen_keys: set[tuple[str, str, str]] = set()

    for result in payload.get("results", []):
        asset = result.get("asset", payload.get("asset", ""))
        category = result.get("category_name", "")
        for sensor in result.get("sensor_metadata", []):
            entry_key = (
                str(asset),
                str(sensor.get("tag", "")),
                str(category),
            )
            if entry_key in seen_keys:
                continue
            seen_keys.add(entry_key)
            trace_entries.append(
                {
                    "asset": asset,
                    "category_name": category,
                    "name": sensor.get("name"),
                    "tag": sensor.get("tag"),
                    "context_name": sensor.get("context_name"),
                    "units": sensor.get("units"),
                    "description": sensor.get("description"),
                    "feature_categories": sensor.get("category"),
                    "nested_attributes": sensor.get("nested_attributes"),
                }
            )
    return trace_entries


def log_to_databricks_mlflow(
    args: argparse.Namespace,
    payload: dict,
    output_path: Path,
    analysis_result_output_path: Path,
) -> tuple[str, str, str]:
    import mlflow
    from mlflow.tracking import MlflowClient

    # Avoid Unicode emoji printouts from mlflow client on Windows cp1252 terminals.
    os.environ.setdefault("MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT", "true")

    tracking_uri = os.environ.get("MLFLOW_TRACKING_URI", "databricks")
    experiment_path = (
        args.databricks_experiment_path
        or os.environ.get("DATABRICKS_EXPERIMENT_PATH")
    )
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

    batch_id = args.batch_id or (
        f"batch_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}"
    )
    default_run_name = f"hex_single_asset_{args.asset}"
    run_name = args.mlflow_run_name or default_run_name

    failing_modes = 0
    for result in payload.get("results", []):
        response = _extract_agent_response(result)
        if response.get("is_failure_mode") is True:
            failing_modes += 1

    with mlflow.start_run(run_name=run_name) as run:
        mlflow.set_tag("batch_id", batch_id)
        mlflow.set_tag("agent_model_default", "gpt-4.1-mini")
        mlflow.set_tag("asset", args.asset)
        mlflow.set_tag("pipeline_type", "hex_single_asset")
        mlflow.set_tag("analysis_start", payload.get("analysis_start", ""))
        mlflow.set_tag("analysis_end", payload.get("analysis_end", ""))

        mlflow.log_param("asset", args.asset)
        mlflow.log_param("past_days", args.past_days)
        mlflow.log_param("present_days", args.present_days)
        mlflow.log_param("past_window", args.past_window)
        mlflow.log_param("tree_depth", args.tree_depth)
        mlflow.log_param("min_impurity_decrease", args.min_impurity_decrease)
        mlflow.log_param("agent_model", "gpt-4.1-mini")

        mlflow.log_metric("result_count", float(payload.get("result_count", 0)))
        mlflow.log_metric("failure_mode_count", float(failing_modes))

        if output_path.exists():
            mlflow.log_artifact(str(output_path), artifact_path="pipeline_outputs")
        if analysis_result_output_path.exists():
            mlflow.log_artifact(
                str(analysis_result_output_path),
                artifact_path="pipeline_outputs",
            )

        feature_trace = _build_feature_metadata_trace(payload)
        findings_rows: list[dict[str, object]] = []
        for result in payload.get("results", []):
            response = _extract_agent_response(result)
            findings_rows.append(
                {
                    "batch_id": batch_id,
                    "asset": payload.get("asset"),
                    "analysis_start": payload.get("analysis_start"),
                    "analysis_end": payload.get("analysis_end"),
                    "category_name": result.get("category_name"),
                    "anomaly_start": result.get("anomaly_start"),
                    "anomaly_end": result.get("anomaly_end"),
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
        finally:
            shutil.rmtree(staging_path, ignore_errors=True)

        return run.info.run_id, batch_id, experiment_path


def main() -> int:
    args = parse_args()
    patch_pathlib_for_python_314()
    patch_linecache_register_code_for_lighthouse()
    disable_broken_proxy_env()
    bootstrap_import_paths()
    configure_runtime_env(args)
    install_runtime_shims()

    output_path = args.output
    if not output_path.is_absolute():
        output_path = Path.cwd() / output_path
    analysis_result_output_path = args.analysis_result_output
    if not analysis_result_output_path.is_absolute():
        analysis_result_output_path = Path.cwd() / analysis_result_output_path

    payload = run_pipeline(args)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    analysis_result_output_path.write_text(
        json.dumps(payload["results"], indent=2),
        encoding="utf-8",
    )

    if args.log_to_databricks:
        run_id, batch_id, experiment_path = log_to_databricks_mlflow(
            args=args,
            payload=payload,
            output_path=output_path,
            analysis_result_output_path=analysis_result_output_path,
        )
        print("\nDatabricks MLflow logging:")
        print(f"  Experiment: {experiment_path}")
        print(f"  Run ID: {run_id}")
        print(f"  Batch ID: {batch_id}")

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
        agent_exec = next(
            (
                item
                for item in result.get("agents_execution", [])
                if item.get("agent") == "fmea_agent"
            ),
            None,
        )
        if agent_exec:
            response = agent_exec.get("result", {}).get("response", {})
            print(f"  is_failure_mode: {response.get('is_failure_mode')}")
            print(f"  failure_mode: {response.get('failure_mode')}")
            print(f"  drop_reason: {response.get('drop_reason')}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
