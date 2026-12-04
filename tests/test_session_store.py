"""Unit tests for local workspace session save/restore/delete/export."""

import pytest

from session_store import (
    apply_snapshot_to_session_state,
    delete_session,
    list_sessions,
    load_session,
    parse_snapshot_bytes,
    save_session,
    serialize_snapshot_bytes,
    snapshot_from_session_state,
)


def _sample_state() -> dict:
    return {
        "file_name": "messy_hospital_billing.csv",
        "csv_bytes": b"dept,age\nCardiology,45\nOncology,60\n",
        "pipeline": [
            {
                "op": "custom_code",
                "title": "移除負數",
                "description": "移除小於 0 的年齡列。",
                "code": "df = df[df['age'] >= 0]",
            }
        ],
        "result": {
            "metadata": {"n_rows_before": 2, "n_rows_after": 2, "n_cols": 2},
            "flowchart_steps": [{"title": "原始資料輸入"}, {"title": "移除負數"}],
        },
        "raw_preview": {"columns": ["dept", "age"], "rows": [{"dept": "Cardiology", "age": 45}]},
        "cleaned_preview": {"columns": ["dept", "age"], "rows": [{"dept": "Cardiology", "age": 45}]},
        "step_catalog": [{"op": "trim_whitespace"}],
        "last_output": {
            "kind": "command",
            "label": "Pair Plot",
            "execution": {"ok": True, "result_type": "image", "images": ["iVBORw0KGgo="]},
        },
        "chat_history": [
            {"role": "user", "content": "畫一下 pair plot"},
            {"role": "assistant", "content": "已繪製圖表。", "thinking": "使用 sns.pairplot", "duration_s": 3.2},
        ],
        "last_ai_exec_meta": {"kind": "command", "code": "sns.pairplot(df)", "error": None},
        "selected_model_label": "Claude Sonnet 5.5",
    }


def test_save_list_load_restore_and_delete_session(tmp_path):
    """Saving and restoring preserves flowchart, Output (with images), chat, and CSV."""
    state = _sample_state()
    summary = save_session("醫院帳單 Demo", state, base_dir=tmp_path)
    assert summary["name"] == "醫院帳單 Demo"
    assert summary["steps_count"] == 1
    assert summary["messages_count"] == 2
    assert summary["has_output"] is True

    listed = list_sessions(base_dir=tmp_path)
    assert len(listed) == 1
    assert listed[0]["id"] == summary["id"]

    loaded = load_session(summary["id"], base_dir=tmp_path)
    fresh_state: dict = {}
    apply_snapshot_to_session_state(fresh_state, loaded)

    assert fresh_state["file_name"] == "messy_hospital_billing.csv"
    assert fresh_state["csv_bytes"] == state["csv_bytes"]
    assert fresh_state["pipeline"] == state["pipeline"]
    assert fresh_state["result"] == state["result"]
    assert fresh_state["last_output"]["execution"]["images"] == ["iVBORw0KGgo="]
    assert len(fresh_state["chat_history"]) == 2
    assert fresh_state["chat_history"][1]["thinking"] == "使用 sns.pairplot"
    assert fresh_state["selected_model_label"] == "Claude Sonnet 5.5"

    assert delete_session(summary["id"], base_dir=tmp_path) is True
    assert list_sessions(base_dir=tmp_path) == []


def test_portable_export_import_and_path_safety(tmp_path):
    """Export/import bytes roundtrip cleanly and path traversal IDs are rejected."""
    snap = snapshot_from_session_state(_sample_state(), "portable")
    raw = serialize_snapshot_bytes(snap)
    parsed = parse_snapshot_bytes(raw)
    assert parsed["name"] == "portable"
    assert parsed["last_output"]["label"] == "Pair Plot"

    with pytest.raises(ValueError, match="無效"):
        load_session("../escape", base_dir=tmp_path)

    with pytest.raises(ValueError, match="無法解析"):
        parse_snapshot_bytes(b"not-json")
