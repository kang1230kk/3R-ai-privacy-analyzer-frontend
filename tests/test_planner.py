"""Unit tests for blind AI planner and strict data-isolation context builder."""

from unittest.mock import Mock

import requests

from planner import (
    DEFAULT_STEP_CATALOG,
    build_blind_ai_context,
    build_end_to_end_script,
    build_offline_thinking,
    plan_offline,
    plan_with_bridge,
    plan_with_bridge_full,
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

    ctx_full = build_blind_ai_context(
        SAMPLE_META,
        [],
        DEFAULT_STEP_CATALOG,
        "修一下錯誤",
        conversation_history=[{"role": "user", "content": "看一下各欄位"}],
        last_execution={"kind": "command", "code": "df['bad']", "error": "KeyError: 'bad'"},
        current_script="def clean_data(df):\n    return df",
    )
    assert len(ctx_full["conversation_history"]) == 1
    assert ctx_full["last_execution"]["error"] == "KeyError: 'bad'"
    assert "clean_data" in ctx_full["current_script"]
    assert any(s["op"] == "custom_code" for s in ctx_full["allowed_steps"])


def test_plan_offline_incremental_chinese_and_english():
    """Offline planner builds, updates, removes, resets, and emits data commands."""
    ctx1 = build_blind_ai_context(
        SAMPLE_META, [], DEFAULT_STEP_CATALOG, "先加上去除前後空白與重複列"
    )
    _, pipe1, cmd1 = plan_offline(ctx1)
    assert [s["op"] for s in pipe1] == ["trim_whitespace", "drop_duplicates"]
    assert cmd1 is None

    ctx2 = build_blind_ai_context(
        SAMPLE_META, pipe1, DEFAULT_STEP_CATALOG, "移除 billing_amount 的負數"
    )
    _, pipe2, cmd2 = plan_offline(ctx2)
    assert pipe2[-1] == {"op": "drop_negative", "target": "billing_amount"}
    assert cmd2 is None

    ctx3 = build_blind_ai_context(
        SAMPLE_META, pipe2, DEFAULT_STEP_CATALOG, "加上 billing_amount IQR 2.0 異常值過濾"
    )
    _, pipe3, cmd3 = plan_offline(ctx3)
    assert pipe3[-1] == {
        "op": "filter_outliers_iqr",
        "iqr_multiplier": 2.0,
        "target": "billing_amount",
    }
    assert cmd3 is None

    ctx_exec = build_blind_ai_context(
        SAMPLE_META, pipe3, DEFAULT_STEP_CATALOG, "檢查各欄位缺失值"
    )
    _, pipe_same, cmd_missing = plan_offline(ctx_exec)
    assert pipe_same == pipe3
    assert cmd_missing is not None
    assert "isna()" in cmd_missing["code"]

    ctx_mean = build_blind_ai_context(
        SAMPLE_META, pipe3, DEFAULT_STEP_CATALOG, "算billing_amount的mean"
    )
    _, pipe_same2, cmd_mean = plan_offline(ctx_mean)
    assert pipe_same2 == pipe3
    assert cmd_mean is not None
    assert "billing_amount" in cmd_mean["code"] and ".mean()" in cmd_mean["code"]

    ctx_na = build_blind_ai_context(
        SAMPLE_META, pipe3, DEFAULT_STEP_CATALOG, "看一下department有多少NA"
    )
    _, pipe_same3, cmd_na = plan_offline(ctx_na)
    assert pipe_same3 == pipe3
    assert cmd_na is not None
    assert "department" in cmd_na["code"] and ".isna().sum()" in cmd_na["code"]

    ctx_summary_mention = build_blind_ai_context(
        SAMPLE_META, pipe3, DEFAULT_STEP_CATALOG, "summary一下@department 這個變數"
    )
    _, pipe_same4, cmd_sum = plan_offline(ctx_summary_mention)
    assert pipe_same4 == pipe3
    assert cmd_sum is not None
    assert "'department'" in cmd_sum["code"] and "value_counts" in cmd_sum["code"]
    thinking_trace = build_offline_thinking(ctx_summary_mention, pipe3, pipe_same4, cmd_sum)
    assert "@department" in thinking_trace and "0 筆原始資料暴露" in thinking_trace

    ctx4 = build_blind_ai_context(SAMPLE_META, pipe3, DEFAULT_STEP_CATALOG, "清空")
    _, pipe4, cmd4 = plan_offline(ctx4)
    assert pipe4 == []
    assert cmd4 is None


def test_plan_offline_custom_code_na_column_prepend_and_script():
    """Offline planner supports custom_code NA column drop prepended before existing steps."""
    existing = [{"op": "drop_missing_rows", "max_missing_ratio": 0.5}]
    ctx = build_blind_ai_context(
        SAMPLE_META,
        existing,
        DEFAULT_STEP_CATALOG,
        "在最一開始，刪除NA超過3個的樣本前，加入一個步驟，刪除NA超過8成的變數",
    )
    reply, pipe, cmd = plan_offline(ctx)
    assert cmd is None
    assert len(pipe) == 2
    assert pipe[0]["op"] == "custom_code"
    assert "80%" in pipe[0]["title"]
    assert "df.isna().mean() <= 0.80" in pipe[0]["code"]
    assert pipe[1]["op"] == "drop_missing_rows"
    assert "最前面" in reply

    script = build_end_to_end_script(None, pipe)
    assert "def clean_data(df: pd.DataFrame) -> pd.DataFrame:" in script
    assert "df.isna().mean() <= 0.80" in script
    assert "return df" in script

    ctx_plot = build_blind_ai_context(
        SAMPLE_META, pipe, DEFAULT_STEP_CATALOG, "畫一下 pair plot"
    )
    _, pipe_same, cmd_plot = plan_offline(ctx_plot)
    assert pipe_same == pipe
    assert cmd_plot is not None
    assert "sns.pairplot" in cmd_plot["code"]


def test_plan_with_bridge_validates_and_handles_errors(monkeypatch):
    """Bridge client forwards selected model, validates ops/commands, and handles errors."""
    monkeypatch.setenv("AI_BRIDGE_TOKEN", "secret")
    ctx = build_blind_ai_context(
        SAMPLE_META, [], DEFAULT_STEP_CATALOG, "add trim whitespace"
    )

    mock_ok = Mock()
    mock_ok.ok = True
    mock_ok.json.return_value = {
        "thinking": "先清除前後空白，再看前 5 筆資料。",
        "reply": "Added trim_whitespace.",
        "pipeline": [{"op": "trim_whitespace"}],
        "command": {"label": "查看前5筆", "code": "df.head(5)"},
    }
    captured = {}

    def fake_post(url, json, headers, timeout):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return mock_ok

    monkeypatch.setattr(requests, "post", fake_post)
    ok, reply, pipe, cmd, thinking = plan_with_bridge_full(
        "http://host.docker.internal:8090", ctx, model="opus"
    )
    assert ok is True
    assert pipe == [{"op": "trim_whitespace"}]
    assert cmd == {"label": "查看前5筆", "code": "df.head(5)"}
    assert "清除前後空白" in thinking
    assert captured["json"]["model"] == "opus"
    assert captured["headers"] == {"X-Bridge-Token": "secret"}
    assert "trim_whitespace" in reply

    mock_bad_op = Mock()
    mock_bad_op.ok = True
    mock_bad_op.json.return_value = {
        "reply": "Hack",
        "pipeline": [{"op": "exec_python"}],
    }
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: mock_bad_op)
    ok2, msg2, pipe2, cmd2 = plan_with_bridge("http://host.docker.internal:8090", ctx)
    assert ok2 is False
    assert pipe2 is None
    assert cmd2 is None
    assert "Disallowed" in msg2
