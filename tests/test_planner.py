"""Unit tests for blind AI planner and strict data-isolation context builder."""

from unittest.mock import Mock

import requests

from planner import (
    DEFAULT_STEP_CATALOG,
    build_blind_ai_context,
    plan_offline,
    plan_with_bridge,
)

SAMPLE_META = {
    "n_rows_before": 281,
    "n_rows_after": 281,
    "total_rows_removed": 0,
    "n_cols": 6,
    "raw_rows_exposed": 0,
    "columns": [
        {"name": "department", "role": "categorical", "missing_count": 0, "n_unique": 5},
        {"name": "billing_amount", "role": "numeric", "missing_count": 22, "n_unique": 240},
    ],
}


def test_build_blind_ai_context_strips_counts_and_outputs():
    """AI context includes ONLY column name/role and pipeline, never counts or stats."""
    ctx = build_blind_ai_context(
        SAMPLE_META, [], DEFAULT_STEP_CATALOG, "remove negative billing_amount"
    )
    assert set(ctx.keys()) == {
        "schema",
        "current_pipeline",
        "allowed_steps",
        "user_message",
    }
    assert ctx["schema"]["columns"] == [
        {"name": "department", "role": "categorical"},
        {"name": "billing_amount", "role": "numeric"},
    ]
    serialized = str(ctx)
    assert "missing_count" not in serialized
    assert "n_unique" not in serialized
    assert "before_summary" not in serialized


def test_plan_offline_incremental_chinese_and_english():
    """Offline planner builds, updates, removes, and resets steps incrementally."""
    ctx1 = build_blind_ai_context(
        SAMPLE_META, [], DEFAULT_STEP_CATALOG, "先加上去除前後空白與重複列"
    )
    _, pipe1 = plan_offline(ctx1)
    assert [s["op"] for s in pipe1] == ["trim_whitespace", "drop_duplicates"]

    ctx2 = build_blind_ai_context(
        SAMPLE_META, pipe1, DEFAULT_STEP_CATALOG, "移除 billing_amount 的負數"
    )
    _, pipe2 = plan_offline(ctx2)
    assert pipe2[-1] == {"op": "drop_negative", "target": "billing_amount"}

    ctx3 = build_blind_ai_context(
        SAMPLE_META, pipe2, DEFAULT_STEP_CATALOG, "加上 billing_amount IQR 2.0 異常值過濾"
    )
    _, pipe3 = plan_offline(ctx3)
    assert pipe3[-1] == {
        "op": "filter_outliers_iqr",
        "iqr_multiplier": 2.0,
        "target": "billing_amount",
    }

    ctx4 = build_blind_ai_context(SAMPLE_META, pipe3, DEFAULT_STEP_CATALOG, "清空")
    _, pipe4 = plan_offline(ctx4)
    assert pipe4 == []


def test_plan_with_bridge_validates_and_handles_errors(monkeypatch):
    """Bridge client validates allowlisted ops and handles offline bridge cleanly."""
    ctx = build_blind_ai_context(
        SAMPLE_META, [], DEFAULT_STEP_CATALOG, "add trim whitespace"
    )

    mock_ok = Mock()
    mock_ok.ok = True
    mock_ok.json.return_value = {
        "reply": "Added trim_whitespace.",
        "pipeline": [{"op": "trim_whitespace"}],
    }
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: mock_ok)
    ok, reply, pipe = plan_with_bridge("http://host.docker.internal:8090", ctx)
    assert ok is True
    assert pipe == [{"op": "trim_whitespace"}]
    assert "trim_whitespace" in reply

    mock_bad_op = Mock()
    mock_bad_op.ok = True
    mock_bad_op.json.return_value = {
        "reply": "Hack",
        "pipeline": [{"op": "exec_python"}],
    }
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: mock_bad_op)
    ok2, msg2, pipe2 = plan_with_bridge("http://host.docker.internal:8090", ctx)
    assert ok2 is False
    assert pipe2 is None
    assert "Disallowed" in msg2
