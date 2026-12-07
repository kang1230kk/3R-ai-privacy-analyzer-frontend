"""Local workspace session persistence (flowchart, Output, chat history, dataset)."""

from __future__ import annotations

import base64
from datetime import datetime
import json
import os
from pathlib import Path
import re
from typing import Any, MutableMapping

SESSION_SCHEMA_VERSION = 1
_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,120}$")


# 回傳存放工作階段檔案的資料夾，不存在就建立。
def sessions_dir(base_dir: Path | None = None) -> Path:
    """Return and ensure the directory used to persist local workspace sessions."""
    target = (
        Path(base_dir)
        if base_dir is not None
        else Path(os.environ.get("SESSIONS_DIR", "/app/.sessions"))
    )
    target.mkdir(parents=True, exist_ok=True)
    return target


# 把工作階段名稱轉成安全的檔名片段。
def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name.strip()).strip("-_").lower()
    return slug[:40] or "session"


# 由 ID 算出工作階段檔案路徑，並防止路徑跳出資料夾。
def _resolve_session_path(session_id: str, base_dir: Path | None = None) -> Path:
    if not _SAFE_ID_RE.fullmatch(session_id):
        raise ValueError(f"無效的工作階段 ID：{session_id!r}")
    root = sessions_dir(base_dir).resolve()
    path = (root / f"{session_id}.json").resolve()
    if path.parent != root:
        raise ValueError(f"無效的工作階段路徑：{session_id!r}")
    return path


# 把目前工作室的狀態（資料、流程、對話）打包成可存檔的 dict。
def snapshot_from_session_state(
    state: MutableMapping[str, Any],
    name: str,
) -> dict[str, Any]:
    """Build a JSON-serializable snapshot of the current studio session."""
    csv_bytes = state.get("csv_bytes")
    if not isinstance(csv_bytes, (bytes, bytearray)) or not csv_bytes:
        raise ValueError("目前尚未匯入資料，無法儲存工作階段。")

    now = datetime.now()
    clean_name = name.strip() or f"工作階段 {now.strftime('%m-%d %H:%M')}"
    session_id = f"{now.strftime('%Y%m%d_%H%M%S_%f')}_{_slugify(clean_name)}"

    return {
        "version": SESSION_SCHEMA_VERSION,
        "id": session_id,
        "name": clean_name,
        "saved_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "file_name": str(state.get("file_name") or "uploaded.csv"),
        "csv_b64": base64.b64encode(bytes(csv_bytes)).decode("ascii"),
        "pipeline": [dict(step) for step in (state.get("pipeline") or [])],
        "result": state.get("result") or {},
        "raw_preview": state.get("raw_preview"),
        "cleaned_preview": state.get("cleaned_preview"),
        "step_catalog": list(state.get("step_catalog") or []),
        "last_output": state.get("last_output"),
        "chat_history": [dict(msg) for msg in (state.get("chat_history") or [])],
        "last_ai_exec_meta": state.get("last_ai_exec_meta"),
        "selected_model_label": state.get("selected_model_label"),
    }


# 把存檔的工作階段還原到畫面狀態。
def apply_snapshot_to_session_state(
    state: MutableMapping[str, Any],
    snapshot: dict[str, Any],
) -> None:
    """Restore a saved snapshot into Streamlit session_state."""
    if not isinstance(snapshot, dict) or not snapshot.get("csv_b64"):
        raise ValueError("工作階段檔案格式無效（缺少資料內容）。")
    try:
        csv_bytes = base64.b64decode(str(snapshot["csv_b64"]).encode("ascii"))
    except Exception as error:  # noqa: BLE001
        raise ValueError(f"工作階段資料解碼失敗：{error}") from error

    state["csv_bytes"] = csv_bytes
    state["file_name"] = str(snapshot.get("file_name") or "restored.csv")
    state["pipeline"] = [dict(s) for s in (snapshot.get("pipeline") or [])]
    state["result"] = snapshot.get("result") or {}
    state["raw_preview"] = snapshot.get("raw_preview")
    state["cleaned_preview"] = snapshot.get("cleaned_preview")
    if snapshot.get("step_catalog"):
        state["step_catalog"] = list(snapshot["step_catalog"])
    state["last_output"] = snapshot.get("last_output")
    state["chat_history"] = [dict(m) for m in (snapshot.get("chat_history") or [])]
    state["last_ai_exec_meta"] = snapshot.get("last_ai_exec_meta")
    state["last_ai_context"] = None
    state["last_chat_nonce"] = 0
    if snapshot.get("selected_model_label"):
        state["selected_model_label"] = str(snapshot["selected_model_label"])


# 從存檔取出摘要：名稱、時間、步驟數、訊息數。
def _summary_from_snapshot(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(data.get("id") or ""),
        "name": str(data.get("name") or "未命名工作階段"),
        "saved_at": str(data.get("saved_at") or ""),
        "file_name": str(data.get("file_name") or ""),
        "steps_count": len(data.get("pipeline") or []),
        "messages_count": len(data.get("chat_history") or []),
        "has_output": data.get("last_output") is not None,
    }


# 把目前工作階段存成本機 JSON 檔。
def save_session(
    name: str,
    state: MutableMapping[str, Any],
    *,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Persist the current studio session to a local JSON file and return its summary."""
    snapshot = snapshot_from_session_state(state, name)
    path = _resolve_session_path(snapshot["id"], base_dir)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    tmp_path.replace(path)
    return _summary_from_snapshot(snapshot)


# 列出所有存檔的工作階段，最新的在前面。
def list_sessions(*, base_dir: Path | None = None) -> list[dict[str, Any]]:
    """List saved local sessions sorted newest-first."""
    root = sessions_dir(base_dir)
    items: list[dict[str, Any]] = []
    for file_path in sorted(root.glob("*.json"), reverse=True):
        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or not data.get("csv_b64"):
            continue
        if not data.get("id"):
            data["id"] = file_path.stem
        items.append(_summary_from_snapshot(data))
    items.sort(key=lambda item: item.get("saved_at", ""), reverse=True)
    return items


# 依 ID 讀取一個存檔的工作階段。
def load_session(
    session_id: str,
    *,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Read and parse a persisted local session by ID."""
    path = _resolve_session_path(session_id, base_dir)
    if not path.exists():
        raise FileNotFoundError(f"找不到工作階段：{session_id}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("工作階段檔案格式無效。")
    return data


# 依 ID 刪除一個存檔的工作階段。
def delete_session(
    session_id: str,
    *,
    base_dir: Path | None = None,
) -> bool:
    """Delete a persisted local session by ID."""
    path = _resolve_session_path(session_id, base_dir)
    if path.exists():
        path.unlink()
        return True
    return False


# 把工作階段轉成 JSON bytes，用於下載。
def serialize_snapshot_bytes(snapshot: dict[str, Any]) -> bytes:
    """Encode a session snapshot dict as UTF-8 JSON bytes for download."""
    return json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")


# 解析上傳的工作階段 JSON 並檢查格式。
def parse_snapshot_bytes(raw: bytes) -> dict[str, Any]:
    """Decode uploaded UTF-8 JSON bytes into a validated session snapshot."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"無法解析工作階段 JSON 檔案：{error}") from error
    if not isinstance(data, dict) or not data.get("csv_b64"):
        raise ValueError("上傳的檔案不是有效的盲測資料清理工作階段檔。")
    return data
