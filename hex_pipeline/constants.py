from pathlib import Path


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

