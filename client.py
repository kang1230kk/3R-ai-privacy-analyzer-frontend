"""HTTP client for talking to the blind data cleaning backend and AI CLI bridge."""

from __future__ import annotations

import json
import os
from typing import Any

import requests

ENDPOINT = "/predict"
CLEAN_CSV_ENDPOINT = "/clean-csv"
EXECUTE_ENDPOINT = "/execute"
SCHEMA_ENDPOINT = "/schema"
EXPORT_ENDPOINT = "/export"
DEFAULT_PIPELINE_REPO = "kang1230kk/3R-ai-privacy-analyzer-backend"
TIMEOUT_SECONDS = 30


# 從環境變數 BACKEND_URL 讀取後端網址。
def backend_url() -> str:
    """Return the configured backend base address without a trailing slash."""
    return os.environ.get("BACKEND_URL", "http://127.0.0.1:8000").strip().rstrip("/")


# 從環境變數 AI_BRIDGE_URL 讀取 bridge 網址。
def ai_bridge_url() -> str:
    """Return the configured host AI CLI bridge address without a trailing slash."""
    return (
        os.environ.get("AI_BRIDGE_URL", "http://host.docker.internal:8090")
        .strip()
        .rstrip("/")
    )


# 產生呼叫 bridge 時要帶的 X-Bridge-Token 標頭。
def bridge_headers() -> dict[str, str]:
    """Return the X-Bridge-Token header that every bridge request except /health needs."""
    token = os.environ.get("AI_BRIDGE_TOKEN", "").strip()
    return {"X-Bridge-Token": token} if token else {}


# 呼叫後端 GET /schema，取得需要的欄位和清理步驟。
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
        "dataset": dict(body.get("dataset") or {}),
        # Backends before this field return no steps; the page then shows none.
        "pipeline_steps": list(body.get("pipeline_steps") or []),
    }


# 把 CSV 送到後端 POST /predict，回傳結果或可以顯示給人看的錯誤訊息。
def send(base_url: str, name: str, content: bytes) -> tuple[bool, object]:
    """POST one CSV to the backend's /predict and return (ok, body or message)."""
    address = f"{base_url}{ENDPOINT}"
    try:
        response = requests.post(
            address,
            files={"file": (name, content, "text/csv")},
            timeout=TIMEOUT_SECONDS,
        )
    except requests.ConnectionError:
        return (
            False,
            f"無法連線至後端（{address}）。請確認後端已啟動，且 BACKEND_URL 設定正確。",
        )
    except requests.Timeout:
        return (
            False,
            f"後端（{address}）超過 {TIMEOUT_SECONDS} 秒未回應。",
        )

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return (
            False,
            f"後端（{address}）回傳 HTTP {response.status_code}，但不是 JSON。",
        )

    if not response.ok:
        detail = body.get("detail", body) if isinstance(body, dict) else body
        return (
            False,
            f"後端拒絕這個檔案（HTTP {response.status_code}）：{detail}",
        )
    return True, body


# 把 CSV 送到後端 POST /clean-csv，取得清理後的資料供下載。
def download_cleaned_csv(
    base_url: str, name: str, content: bytes
) -> tuple[bool, bytes | str, str]:
    """POST one CSV to /clean-csv; return (ok, cleaned CSV bytes or message, file name)."""
    address = f"{base_url}{CLEAN_CSV_ENDPOINT}"
    stem = name.rsplit(".", 1)[0] or "data"
    fallback_name = f"{stem}_cleaned.csv"
    try:
        response = requests.post(
            address,
            files={"file": (name, content, "text/csv")},
            timeout=TIMEOUT_SECONDS,
        )
    except requests.ConnectionError:
        return False, f"無法連線至後端（{address}），無法下載清理後的資料。", fallback_name
    except requests.Timeout:
        return False, f"後端（{address}）超過 {TIMEOUT_SECONDS} 秒未回應。", fallback_name

    if response.status_code == 404:
        return (
            False,
            "這個後端版本還沒有 /clean-csv，無法下載清理後的資料。請更新後端。",
            fallback_name,
        )
    if not response.ok:
        try:
            body = response.json()
            detail = body.get("detail", body) if isinstance(body, dict) else body
        except requests.exceptions.JSONDecodeError:
            detail = response.text
        return (
            False,
            f"後端無法產生清理後的資料（HTTP {response.status_code}）：{detail}",
            fallback_name,
        )
    return True, response.content, fallback_name


# 把 CSV、清理步驟和資料指令送到後端 POST /execute（工作室用）。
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


# 讀取定稿流程要開 PR 的 repo（環境變數 PIPELINE_REPO）。
def pipeline_repo() -> str:
    """Return the repository that finalised pipelines are proposed to."""
    return os.environ.get("PIPELINE_REPO", DEFAULT_PIPELINE_REPO).strip()


# 解析後端回應：成功回傳 JSON，失敗回傳含錯誤細節的訊息。
def _response_body(
    response: requests.Response, source: str, failure: str
) -> tuple[bool, dict[str, Any] | str]:
    """Return (True, JSON body), or (False, a message with the server's detail)."""
    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return False, f"{source}回傳非 JSON 回應（HTTP {response.status_code}）。"
    if not response.ok or not isinstance(body, dict):
        detail = body.get("detail", body) if isinstance(body, dict) else body
        return False, f"{failure}（HTTP {response.status_code}）：{detail}"
    return True, body


# 把工作室的 CSV 和流程送到後端 POST /export，取得要開 PR 的檔案。
def export_pipeline(
    base_url: str,
    name: str,
    content: bytes,
    pipeline: list[dict[str, Any]],
    group_column: str,
    value_column: str,
) -> tuple[bool, dict[str, Any] | str]:
    """POST the studio's CSV and pipeline to backend /export.

    On success the body is {"files": [{"path", "content"}]}: generated code
    and column names only. The backend checks the steps on the CSV first.
    """
    address = f"{base_url}{EXPORT_ENDPOINT}"
    try:
        response = requests.post(
            address,
            files={"file": (name, content, "text/csv")},
            data={
                "pipeline": json.dumps(pipeline, ensure_ascii=False),
                "group_column": group_column,
                "value_column": value_column,
            },
            timeout=TIMEOUT_SECONDS,
        )
    except requests.ConnectionError:
        return False, f"無法連線至後端（{address}），請確認後端服務是否正常運行。"
    except requests.Timeout:
        return False, f"後端（{address}）超過 {TIMEOUT_SECONDS} 秒未回應。"

    ok, body = _response_body(response, "後端", "後端無法定稿這個流程")
    if ok and not isinstance(body.get("files"), list):
        return False, "後端 /export 回應缺少 files。"
    return ok, body


# 把 /export 產生的檔案原封不動送到 bridge 開 PR。
def open_pipeline_pr(
    bridge_url: str,
    *,
    repo: str,
    branch: str,
    commit_message: str,
    files: list[dict[str, str]],
) -> tuple[bool, dict[str, Any] | str]:
    """Send the files from /export, unchanged, to the bridge's POST /github/pr.

    The bridge commits them to a new branch in one commit and opens a pull
    request; it returns {"pr_url", "branch", "commit_url"}.
    """
    address = f"{bridge_url.rstrip('/')}/github/pr"
    payload = {
        "repo": repo.strip(),
        "branch": branch.strip(),
        "commit_message": commit_message.strip(),
        "files": files,
    }
    try:
        response = requests.post(
            address, json=payload, headers=bridge_headers(), timeout=90
        )
    except requests.ConnectionError:
        return (
            False,
            f"無法連線至本機 Bridge（{address}）。請確認本機已啟動 `python ai_bridge.py`。",
        )
    except requests.Timeout:
        return False, f"開立 Pull Request 逾時（{address}）。"

    return _response_body(response, "本機 Bridge ", "開立 Pull Request 失敗")
