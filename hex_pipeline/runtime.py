from __future__ import annotations

import argparse
import linecache
import os
import socket
import sys
import types

from pathlib import PosixPath, WindowsPath
from types import CodeType

from .constants import DOTENV_PATH, LOCAL_IMPORT_PATHS, REPO_ROOT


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
    _set_if_present("LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_URL", "JARVIS_URL", "ROOT_URL")
    _set_if_present("LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_API_KEY", "JARVIS_API_KEY")
    _set_if_present("LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_WORKSPACE_ID", "JARVIS_WORKSPACE_ID", "WORKSPACE_ID")
    _set_if_present(
        "LHOUSEML_MASTER_CONTEXT_LOADER_JARVIS_TARGET_TREE_ID",
        "JARVIS_TARGET_TREE_ID",
        "TARGET_TREE_ID",
    )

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
    """Avoid inherited proxy settings that point to a non-running local proxy."""
    proxy_keys = ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"]
    for key in proxy_keys:
        if os.environ.get(key) == "http://127.0.0.1:9":
            os.environ.pop(key, None)

