from __future__ import annotations

import argparse
import hashlib
import json

from datetime import datetime, time, timedelta
from pathlib import Path

from .constants import FEATURE_CONFIG_PATH


def load_feature_step(asset_name: str):
    from agentic_feature_engineering import AgenticFeatureStep, FeatureProposal

    if not FEATURE_CONFIG_PATH.exists():
        raise FileNotFoundError(f"Feature config not found: {FEATURE_CONFIG_PATH}")

    loaded_config = json.loads(FEATURE_CONFIG_PATH.read_text(encoding="utf-8"))
    approved_features = loaded_config.get(asset_name, [])
    if not approved_features:
        return {}

    return {asset_name: AgenticFeatureStep([FeatureProposal(**feature) for feature in approved_features])}


def _sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def build_graph(args: argparse.Namespace):
    from intel.agents import AgentsGraph
    from intel.agents.base.data_models import AgentSpec, PromptLocation
    from intel.agents.failure_mode import (
        FMEAAgent,
        FailureModeClassificationResult,
        should_stop_fmea,
    )
    from intel.utils.agents.helpers import get_langfuse_client

    langfuse_client = get_langfuse_client()
    prompt_metadata: dict[str, object]
    common_agent_spec_args = dict(
        agent_name="fmea_agent",
        agent_description="Agent responsible for classifying failure modes.",
        agent_version=args.fmea_agent_version,
        tools=[],
        model_name=args.agent_model,
        output_format=FailureModeClassificationResult,
        stopping_condition=should_stop_fmea,
    )

    if args.prompt_source == "local":
        if args.local_prompt_file is None:
            raise ValueError("--local-prompt-file is required when --prompt-source local.")
        local_prompt_file = args.local_prompt_file
        if not local_prompt_file.is_absolute():
            local_prompt_file = Path.cwd() / local_prompt_file
        if not local_prompt_file.exists():
            raise FileNotFoundError(f"Local prompt file not found: {local_prompt_file}")

        prompt_text = local_prompt_file.read_text(encoding="utf-8")
        prompt_hash = _sha256_hex(prompt_text)
        fmea_agent_spec = AgentSpec(
            **common_agent_spec_args,
            prompt_text=prompt_text,
        )
        prompt_metadata = {
            "source": "local",
            "version": args.prompt_version,
            "hash": prompt_hash,
            "file": str(local_prompt_file),
            "name": local_prompt_file.stem,
            "label": "",
            "path": "",
        }
    else:
        prompt_descriptor = "|".join(
            [str(args.prompt_name), str(args.prompt_path), str(args.prompt_label), str(args.prompt_version)]
        )
        fmea_agent_spec = AgentSpec(
            **common_agent_spec_args,
            prompt_location=PromptLocation.LANGFUSE,
            prompt_name=args.prompt_name,
            prompt_path=args.prompt_path,
            prompt_label=args.prompt_label,
        )
        prompt_metadata = {
            "source": "langfuse",
            "version": args.prompt_version,
            "hash": _sha256_hex(prompt_descriptor),
            "file": "",
            "name": args.prompt_name,
            "label": args.prompt_label,
            "path": args.prompt_path,
        }

    fmea_agent = FMEAAgent(agent_spec=fmea_agent_spec, langfuse_client=langfuse_client)
    graph = AgentsGraph.build(
        name=args.graph_name,
        agents=[fmea_agent],
        langfuse_client=langfuse_client,
    )
    graph_metadata = {
        "graph_name": args.graph_name,
        "agent_count": 1,
        "agents": [
            {
                "agent_name": "fmea_agent",
                "agent_version": args.fmea_agent_version,
                "model_name": args.agent_model,
            }
        ],
        "prompt": prompt_metadata,
    }
    return graph, graph_metadata


def build_runtime_config(args: argparse.Namespace) -> dict[str, object]:
    from lighthouse_ml.master.config import config
    from lighthouse_ml.master.config.default import default_timezone

    end_date = _resolve_analysis_end_date(args.analysis_end_date, default_timezone)
    start_date = end_date - timedelta(days=args.past_days + args.present_days)
    return {
        "root_url": config["context_loader"]["jarvis_url"],
        "api_key": config["context_loader"]["jarvis_api_key"],
        "start_date": start_date,
        "end_date": end_date,
    }


def _resolve_analysis_end_date(raw_end_date: str | None, default_timezone) -> datetime:
    if not raw_end_date:
        return datetime.now(tz=default_timezone)

    raw = raw_end_date.strip()
    # Date-only modes default to end-of-day to include the selected date.
    for date_fmt in ("%Y-%m-%d", "%d-%m-%Y"):
        try:
            parsed_date = datetime.strptime(raw, date_fmt).date()
            return datetime.combine(parsed_date, time(23, 59, 59), tzinfo=default_timezone)
        except ValueError:
            continue

    normalized = raw.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(
            "Invalid --analysis-end-date. Use YYYY-MM-DD, DD-MM-YYYY, "
            "or ISO datetime (e.g. 2025-12-01T18:30:00-03:00)."
        ) from exc

    if dt.tzinfo is None:
        return dt.replace(tzinfo=default_timezone)
    return dt.astimezone(default_timezone)


def run_pipeline(args: argparse.Namespace) -> dict:
    from intel_pipeline_utils import run_intel_hex

    runtime = build_runtime_config(args)
    dict_feature_engineering = load_feature_step(args.asset)
    graph, graph_metadata = build_graph(args)
    anomaly_config = {
        "decision_tree_max_depth": args.tree_depth,
        "min_impurity_decrease": args.min_impurity_decrease,
        "past_window": args.past_window,
        "past_days": args.past_days,
        "present_days": args.present_days,
    }

    results = run_intel_hex(
        asset_name=args.asset,
        start_date=runtime["start_date"],
        end_date=runtime["end_date"],
        past_data_window=anomaly_config["past_window"],
        present_days_delta=args.present_days,
        api_key=runtime["api_key"],
        root_url=runtime["root_url"],
        decision_tree_max_depth=anomaly_config["decision_tree_max_depth"],
        min_impurity_decrease=anomaly_config["min_impurity_decrease"],
        graph=graph,
        dict_feature_engineering=dict_feature_engineering,
    )

    return {
        "asset": args.asset,
        "analysis_start": runtime["start_date"].isoformat(),
        "analysis_end": runtime["end_date"].isoformat(),
        "result_count": len(results),
        "pipeline_config": {
            "anomaly_config": anomaly_config,
            "agent_graph": graph_metadata,
        },
        "results": [result.model_dump(mode="json") for result in results],
    }


def extract_agent_response(result: dict) -> dict:
    for item in result.get("agents_execution", []):
        if item.get("agent") == "fmea_agent":
            return item.get("result", {}).get("response", {}) or {}
    return {}


def build_feature_metadata_trace(payload: dict) -> list[dict[str, object]]:
    trace_entries: list[dict[str, object]] = []
    seen_keys: set[tuple[str, str, str]] = set()

    for result in payload.get("results", []):
        asset = result.get("asset", payload.get("asset", ""))
        category = result.get("category_name", "")
        for sensor in result.get("sensor_metadata", []):
            entry_key = (str(asset), str(sensor.get("tag", "")), str(category))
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
