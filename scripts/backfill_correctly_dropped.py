from __future__ import annotations

import json
import os
import time

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DOTENV_PATH = REPO_ROOT.parent.parent / ".env"
VIEWS_SQL_PATH = REPO_ROOT / "sql" / "02_create_views.sql"


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def disable_broken_proxy_env() -> None:
    proxy_keys = ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"]
    for key in proxy_keys:
        if os.environ.get(key) == "http://127.0.0.1:9":
            os.environ.pop(key, None)


def _request(method: str, url: str, token: str, payload: dict | None = None) -> dict:
    import requests

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    response = requests.request(method=method, url=url, headers=headers, json=payload, timeout=90)
    response.raise_for_status()
    return response.json()


def execute_statement(
    host: str,
    token: str,
    warehouse_id: str,
    statement: str,
    timeout_seconds: int = 300,
    schema: str | None = None,
    catalog: str | None = None,
) -> dict:
    submit_url = f"{host}/api/2.0/sql/statements"
    submit_payload = {
        "warehouse_id": warehouse_id,
        "statement": statement,
        "wait_timeout": "10s",
    }
    if schema:
        submit_payload["schema"] = schema
    if catalog:
        submit_payload["catalog"] = catalog
    submit_resp = _request("POST", submit_url, token, submit_payload)
    statement_id = submit_resp.get("statement_id")
    if not statement_id:
        raise RuntimeError(f"No statement_id returned for SQL: {statement}")

    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        status = submit_resp.get("status", {}) or {}
        state = status.get("state")
        if state == "SUCCEEDED":
            return submit_resp
        if state in {"FAILED", "CANCELED", "CLOSED"}:
            raise RuntimeError(f"SQL failed ({state}): {submit_resp}")
        time.sleep(2)
        get_url = f"{host}/api/2.0/sql/statements/{statement_id}"
        submit_resp = _request("GET", get_url, token)

    raise TimeoutError(f"Timed out waiting for SQL statement: {statement[:120]}...")


def split_sql_statements(sql_text: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    for line in sql_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        current.append(line)
        if stripped.endswith(";"):
            full = "\n".join(current).strip()
            if full.endswith(";"):
                full = full[:-1].strip()
            if full:
                statements.append(full)
            current = []
    trailing = "\n".join(current).strip()
    if trailing:
        statements.append(trailing)
    return statements


def main() -> int:
    load_dotenv(DOTENV_PATH)
    disable_broken_proxy_env()

    host = os.environ.get("DATABRICKS_HOST", "").rstrip("/")
    token = os.environ.get("DATABRICKS_TOKEN", "")
    http_path = os.environ.get("DATABRICKS_SQL_HTTP_PATH", "")
    if not host or not token or not http_path:
        raise ValueError("DATABRICKS_HOST, DATABRICKS_TOKEN and DATABRICKS_SQL_HTTP_PATH must be set.")
    if not host.startswith("http"):
        host = f"https://{host}"
    warehouse_id = http_path.rstrip("/").split("/")[-1]
    if not warehouse_id:
        raise ValueError(f"Could not parse warehouse id from DATABRICKS_SQL_HTTP_PATH={http_path}")
    schema = os.environ.get("HEX_SQL_SCHEMA", "hex_intel")
    catalog = os.environ.get("DATABRICKS_CATALOG")

    steps = [
        "USE hex_intel",
        "ALTER TABLE reviews ADD COLUMNS (correctly_dropped STRING)",
        """
MERGE INTO reviews t
USING (
  SELECT r.finding_id
  FROM reviews r
  INNER JOIN findings f
    ON f.finding_id = r.finding_id
  WHERE f.is_failure_mode = false
    AND r.review_status = 'reviewed'
) s
ON t.finding_id = s.finding_id
WHEN MATCHED THEN UPDATE SET
  t.correctly_dropped = 'yes'
""".strip(),
        "UPDATE reviews SET correctly_dropped = 'n/a' WHERE correctly_dropped IS NULL",
    ]

    print("Applying backfill for correctly_dropped...")
    for statement in steps:
        try:
            execute_statement(host, token, warehouse_id, statement, schema=schema, catalog=catalog)
            print(f"  OK: {statement.splitlines()[0][:80]}")
        except RuntimeError as exc:
            message = str(exc).lower()
            if "already exists" in message and "alter table" in statement.lower():
                print("  SKIP: correctly_dropped already exists.")
            else:
                raise

    print("Refreshing views from sql/02_create_views.sql ...")
    for statement in split_sql_statements(VIEWS_SQL_PATH.read_text(encoding="utf-8")):
        execute_statement(host, token, warehouse_id, statement, schema=schema, catalog=catalog)
    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
