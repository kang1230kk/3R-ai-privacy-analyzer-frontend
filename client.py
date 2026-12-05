"""HTTP client for talking to the blind data cleaning backend and AI CLI bridge."""

from __future__ import annotations

import json
import os
from typing import Any

import requests

ENDPOINT = "/predict"
EXECUTE_ENDPOINT = "/execute"
SCHEMA_ENDPOINT = "/schema"
TIMEOUT_SECONDS = 30


def backend_url() -> str:
    """Return the configured backend base address without a trailing slash."""
    return os.environ.get("BACKEND_URL", "http://127.0.0.1:8000").strip().rstrip("/")


def ai_bridge_url() -> str:
    """Return the configured host AI CLI bridge address without a trailing slash."""
    return (
        os.environ.get("AI_BRIDGE_URL", "http://host.docker.internal:8090")
        .strip()
        .rstrip("/")
    )


def bridge_headers() -> dict[str, str]:
    """Return the X-Bridge-Token header that every bridge request except /health needs."""
    token = os.environ.get("AI_BRIDGE_TOKEN", "").strip()
    return {"X-Bridge-Token": token} if token else {}


def fetch_schema(base_url: str) -> tuple[bool, dict[str, Any] | str]:
    """GET parameter and step_catalog descriptors from backend /schema."""
    address = f"{base_url}{SCHEMA_ENDPOINT}"
    try:
        response = requests.get(address, timeout=TIMEOUT_SECONDS)
    except requests.ConnectionError:
        return (
            False,
            f"Could not connect to {address}. Using default cleaning catalog.",
        )
    except requests.Timeout:
        return (
            False,
            f"Timed out reading {address}. Using default cleaning catalog.",
        )

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return False, f"{address} returned non-JSON response (HTTP {response.status_code})."

    if not response.ok or not isinstance(body, dict) or "parameters" not in body:
        return False, f"Invalid schema response from {address} (HTTP {response.status_code})."
    return True, {
        "parameters": list(body.get("parameters") or []),
        "step_catalog": list(body.get("step_catalog") or []),
    }


def _serialize_params(
    params: dict[str, object] | None,
    pipeline: list[dict[str, Any]] | None,
) -> dict[str, str] | None:
    """Serialize non-empty parameter values and optional pipeline JSON."""
    query: dict[str, str] = {}
    if params:
        for key, value in params.items():
            if value is None:
                continue
            if isinstance(value, bool):
                query[key] = "true" if value else "false"
            elif isinstance(value, str):
                stripped = value.strip()
                if stripped:
                    query[key] = stripped
            else:
                query[key] = str(value)
    if pipeline is not None:
        query["pipeline"] = json.dumps(pipeline)
    return query or None


def send(
    base_url: str,
    name: str,
    content: bytes,
    params: dict[str, object] | None = None,
    pipeline: list[dict[str, Any]] | None = None,
) -> tuple[bool, object]:
    """POST one CSV and dynamic cleaning parameters/pipeline to the backend."""
    address = f"{base_url}{ENDPOINT}"
    query = _serialize_params(params, pipeline)

    try:
        response = requests.post(
            address,
            files={"file": (name, content, "text/csv")},
            params=query,
            timeout=TIMEOUT_SECONDS,
        )
    except requests.ConnectionError:
        return (
            False,
            f"Could not connect to the backend at {address}. "
            "Is it running, and is BACKEND_URL configured correctly?",
        )
    except requests.Timeout:
        return (
            False,
            f"The backend at {address} did not respond within {TIMEOUT_SECONDS} seconds.",
        )

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return (
            False,
            f"The backend at {address} returned HTTP {response.status_code} without JSON.",
        )

    if not response.ok:
        detail = body.get("detail", body) if isinstance(body, dict) else body
        return (
            False,
            f"The backend rejected the file (HTTP {response.status_code}): {detail}",
        )
    return True, body


def execute(
    base_url: str,
    name: str,
    content: bytes,
    pipeline: list[dict[str, Any]] | None = None,
    code: str | None = None,
    max_rows: int = 200,
) -> tuple[bool, object]:
    """POST CSV, pipeline JSON, and optional data command to backend /execute."""
    address = f"{base_url}{EXECUTE_ENDPOINT}"
    form_data: dict[str, str] = {"max_rows": str(max_rows)}
    if pipeline is not None:
        form_data["pipeline"] = json.dumps(pipeline)
    if code is not None and code.strip():
        form_data["code"] = code

    try:
        response = requests.post(
            address,
            files={"file": (name, content, "text/csv")},
            data=form_data,
            timeout=TIMEOUT_SECONDS,
        )
    except requests.ConnectionError:
        return (
            False,
            f"無法連線至後端容器（{address}），請確認後端服務是否正常運行。",
        )
    except requests.Timeout:
        return (
            False,
            f"後端容器（{address}）超過 {TIMEOUT_SECONDS} 秒未回應。",
        )

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return (
            False,
            f"後端容器回傳非 JSON 回應（HTTP {response.status_code}）。",
        )

    if not response.ok:
        detail = body.get("detail", body) if isinstance(body, dict) else body
        return (
            False,
            f"後端拒絕執行請求（HTTP {response.status_code}）：{detail}",
        )
    return True, body


def fetch_github_repos(bridge_url: str) -> tuple[bool, dict[str, Any] | str]:
    """GET authenticated user's GitHub repositories via the host AI Bridge."""
    address = f"{bridge_url.rstrip('/')}/github/repos"
    try:
        response = requests.get(address, headers=bridge_headers(), timeout=20)
    except requests.ConnectionError:
        return (
            False,
            f"無法連線至本機 Bridge（{address}）。請確認本機已啟動 `python ai_bridge.py`。",
        )
    except requests.Timeout:
        return False, f"讀取 GitHub 儲存庫清單逾時（{address}）。"

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return False, f"本機 Bridge 回傳非 JSON 格式（HTTP {response.status_code}）。"

    if not response.ok or not isinstance(body, dict):
        detail = body.get("detail", body) if isinstance(body, dict) else body
        return False, f"無法讀取 GitHub 儲存庫（HTTP {response.status_code}）：{detail}"
    return True, body


def push_to_github(
    bridge_url: str,
    *,
    repo: str,
    branch: str,
    file_path: str,
    commit_message: str,
    script: str,
    pipeline: list[dict[str, Any]] | None = None,
    include_pipeline_json: bool = False,
    create_pr: bool = False,
) -> tuple[bool, dict[str, Any] | str]:
    """POST cleaning script only (0 raw data) to host Bridge /github/push."""
    address = f"{bridge_url.rstrip('/')}/github/push"
    payload: dict[str, Any] = {
        "repo": repo.strip(),
        "branch": branch.strip(),
        "file_path": file_path.strip(),
        "commit_message": commit_message.strip(),
        "script": script,
        "include_pipeline_json": bool(include_pipeline_json),
        "create_pr": bool(create_pr),
    }
    if include_pipeline_json and pipeline is not None:
        payload["pipeline"] = [dict(s) for s in pipeline]

    try:
        response = requests.post(
            address, json=payload, headers=bridge_headers(), timeout=45
        )
    except requests.ConnectionError:
        return (
            False,
            f"無法連線至本機 Bridge（{address}）。請確認本機已啟動 `python ai_bridge.py`。",
        )
    except requests.Timeout:
        return False, f"推送至 GitHub 逾時（{address}）。"

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return False, f"本機 Bridge 回傳非 JSON 格式（HTTP {response.status_code}）。"

    if not response.ok or not isinstance(body, dict):
        detail = body.get("detail", body) if isinstance(body, dict) else body
        return False, f"推送至 GitHub 失敗（HTTP {response.status_code}）：{detail}"
    return True, body
