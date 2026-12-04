"""Blind AI planner helpers: strictly isolates raw data and outputs from AI."""

from __future__ import annotations

import re
from typing import Any

import requests

DEFAULT_STEP_CATALOG: list[dict[str, Any]] = [
    {
        "op": "trim_whitespace",
        "label": "Trim Whitespace",
        "description": "Strip leading/trailing spaces in text columns.",
        "params": [],
    },
    {
        "op": "drop_duplicates",
        "label": "Drop Duplicates",
        "description": "Remove exact duplicate rows.",
        "params": [],
    },
    {
        "op": "drop_missing_rows",
        "label": "Missing-Ratio Filter",
        "description": "Drop rows exceeding max missing column fraction.",
        "params": [
            {
                "name": "max_missing_ratio",
                "label": "Max missing ratio",
                "type": "slider",
                "min": 0.0,
                "max": 1.0,
                "step": 0.05,
                "default": 0.5,
            }
        ],
    },
    {
        "op": "drop_negative",
        "label": "Drop Negative Values",
        "description": "Remove rows where numeric target < 0 (preserves nulls).",
        "params": [
            {
                "name": "target",
                "label": "Target column",
                "type": "text",
                "default": None,
            }
        ],
    },
    {
        "op": "filter_outliers_iqr",
        "label": "IQR Outlier Filter",
        "description": "Keep non-null target values within [Q1 - k*IQR, Q3 + k*IQR].",
        "params": [
            {
                "name": "iqr_multiplier",
                "label": "IQR multiplier",
                "type": "slider",
                "min": 0.5,
                "max": 5.0,
                "step": 0.1,
                "default": 1.5,
            },
            {
                "name": "target",
                "label": "Target column",
                "type": "text",
                "default": None,
            },
        ],
    },
    {
        "op": "filter_range",
        "label": "Numeric Range Filter",
        "description": "Keep non-null target values within [min_value, max_value].",
        "params": [
            {
                "name": "min_value",
                "label": "Min value",
                "type": "number",
                "default": None,
            },
            {
                "name": "max_value",
                "label": "Max value",
                "type": "number",
                "default": None,
            },
            {
                "name": "target",
                "label": "Target column",
                "type": "text",
                "default": None,
            },
        ],
    },
]


def build_blind_ai_context(
    metadata: dict[str, Any],
    current_pipeline: list[dict[str, Any]],
    step_catalog: list[dict[str, Any]],
    user_message: str,
) -> dict[str, Any]:
    """Construct an AI-safe context containing ONLY schema, ops, pipeline, and request.

    Raw CSV rows, missing counts, unique counts, and cleaning outputs are strictly omitted.
    """
    safe_columns = [
        {"name": str(col.get("name")), "role": str(col.get("role"))}
        for col in (metadata.get("columns") or [])
    ]
    return {
        "schema": {
            "n_rows": int(metadata.get("n_rows_before", 0)),
            "n_cols": int(metadata.get("n_cols", len(safe_columns))),
            "columns": safe_columns,
        },
        "current_pipeline": [dict(step) for step in current_pipeline],
        "allowed_steps": [
            {
                "op": item["op"],
                "description": item.get("description", ""),
                "params": item.get("params", []),
            }
            for item in step_catalog
        ],
        "user_message": user_message.strip(),
    }


def validate_planned_pipeline(
    pipeline: list[dict[str, Any]], allowed_ops: set[str]
) -> list[dict[str, Any]]:
    """Verify every planned step uses an allowlisted operation."""
    sanitized: list[dict[str, Any]] = []
    for step in pipeline:
        if not isinstance(step, dict) or step.get("op") not in allowed_ops:
            raise ValueError(f"Disallowed or invalid AI pipeline step: {step!r}")
        sanitized.append(dict(step))
    return sanitized


def plan_with_bridge(
    bridge_url: str, blind_context: dict[str, Any]
) -> tuple[bool, str, list[dict[str, Any]] | None]:
    """Send blind context to the host AI CLI bridge and validate the returned pipeline."""
    address = f"{bridge_url.rstrip('/')}/plan"
    try:
        response = requests.post(address, json=blind_context, timeout=60)
    except requests.ConnectionError:
        return (
            False,
            f"Could not reach Host AI Bridge at {address}. "
            "Run `python ai_bridge.py` on host or switch to Built-in Blind Planner.",
            None,
        )
    except requests.Timeout:
        return False, f"Host AI Bridge at {address} timed out.", None

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return False, f"Host AI Bridge returned non-JSON HTTP {response.status_code}.", None

    if not response.ok:
        detail = body.get("detail", body) if isinstance(body, dict) else body
        return False, f"Host AI Bridge error (HTTP {response.status_code}): {detail}", None

    allowed_ops = {item["op"] for item in blind_context.get("allowed_steps", [])}
    try:
        pipeline = validate_planned_pipeline(body.get("pipeline", []), allowed_ops)
    except ValueError as error:
        return False, str(error), None
    return True, str(body.get("reply", "Updated cleaning pipeline.")), pipeline


def _find_target_column(text: str, schema: dict[str, Any]) -> str | None:
    """Detect a numeric column name explicitly mentioned in the user message."""
    lowered = text.lower()
    for col in schema.get("columns") or []:
        if col.get("role") == "numeric":
            name = str(col.get("name", ""))
            if name and name.lower() in lowered:
                return name
    return None


def _upsert_step(
    pipeline: list[dict[str, Any]], new_step: dict[str, Any]
) -> list[dict[str, Any]]:
    """Update existing step with same op (and target if applicable), or append it."""
    updated = [dict(step) for step in pipeline]
    for idx, existing in enumerate(updated):
        if existing.get("op") == new_step.get("op") and existing.get("target") == new_step.get("target"):
            updated[idx] = dict(new_step)
            return updated
    updated.append(dict(new_step))
    return updated


def plan_offline(blind_context: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """Deterministically plan/update the cleaning pipeline from natural language (blind)."""
    message = str(blind_context.get("user_message", "")).strip()
    lower = message.lower()
    pipeline = [dict(step) for step in (blind_context.get("current_pipeline") or [])]
    schema = blind_context.get("schema") or {}
    target_col = _find_target_column(message, schema)
    numbers = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", message)]

    if any(k in lower for k in ["清空", "重置", "歸零", "空白流程", "clear", "reset"]):
        return "Cleared all cleaning steps back to an empty pipeline.", []

    if any(k in lower for k in ["標準", "全部", "一鍵", "full", "standard"]):
        full_steps: list[dict[str, Any]] = [
            {"op": "trim_whitespace"},
            {"op": "drop_duplicates"},
            {"op": "drop_missing_rows", "max_missing_ratio": 0.5},
            {"op": "drop_negative", **({"target": target_col} if target_col else {})},
            {
                "op": "filter_outliers_iqr",
                "iqr_multiplier": 1.5,
                **({"target": target_col} if target_col else {}),
            },
        ]
        return (
            "Built a standard 5-step blind cleaning pipeline "
            "(trim whitespace -> deduplicate -> missing filter -> drop negative -> IQR outliers).",
            full_steps,
        )

    is_remove = (
        any(k in lower for k in ["取消", "拿掉", "撤銷", "delete step", "remove step"])
        or (
            any(k in lower for k in ["刪除", "移除", "remove", "delete"])
            and any(k in lower for k in ["步驟", "step", "#"])
        )
    )
    if is_remove:
        remove_map = {
            "trim_whitespace": ["空白", "trim", "whitespace"],
            "drop_duplicates": ["重複", "dup"],
            "drop_missing_rows": ["缺失", "缺值", "missing"],
            "drop_negative": ["負", "negative"],
            "filter_outliers_iqr": ["異常", "離群", "極端", "iqr", "outlier"],
            "filter_range": ["範圍", "區間", "上下界", "range"],
        }
        for op, kws in remove_map.items():
            if any(kw in lower for kw in kws):
                new_pipe = [s for s in pipeline if s.get("op") != op]
                return f"Removed step `{op}` from the pipeline.", new_pipe
        if numbers and 1 <= int(numbers[0]) <= len(pipeline):
            idx = int(numbers[0]) - 1
            removed = pipeline.pop(idx)
            return f"Removed step #{idx + 1} (`{removed.get('op')}`).", pipeline
        if pipeline:
            removed = pipeline.pop()
            return f"Removed the last step (`{removed.get('op')}`).", pipeline

    added: list[str] = []
    if any(k in lower for k in ["空白", "前後空白", "trim", "whitespace"]):
        pipeline = _upsert_step(pipeline, {"op": "trim_whitespace"})
        added.append("trim_whitespace")

    if any(k in lower for k in ["重複", "去重", "duplicate", "dedup"]):
        pipeline = _upsert_step(pipeline, {"op": "drop_duplicates"})
        added.append("drop_duplicates")

    if any(k in lower for k in ["缺失", "缺值", "遺漏", "missing"]):
        ratio = numbers[0] if numbers and 0.0 <= numbers[0] <= 1.0 else 0.5
        pipeline = _upsert_step(
            pipeline, {"op": "drop_missing_rows", "max_missing_ratio": ratio}
        )
        added.append(f"drop_missing_rows(max_missing_ratio={ratio})")

    if any(k in lower for k in ["負數", "負值", "小於0", "小於 0", "negative"]):
        step: dict[str, Any] = {"op": "drop_negative"}
        if target_col:
            step["target"] = target_col
        pipeline = _upsert_step(pipeline, step)
        added.append("drop_negative")

    if any(k in lower for k in ["異常", "離群", "極端", "iqr", "outlier"]):
        k_val = numbers[0] if numbers and numbers[0] > 0 else 1.5
        step = {"op": "filter_outliers_iqr", "iqr_multiplier": k_val}
        if target_col:
            step["target"] = target_col
        pipeline = _upsert_step(pipeline, step)
        added.append(f"filter_outliers_iqr(iqr_multiplier={k_val})")

    if any(k in lower for k in ["範圍", "區間", "上下界", "介於", "range", "bound"]):
        step = {"op": "filter_range"}
        if len(numbers) >= 2:
            step["min_value"] = min(numbers[0], numbers[1])
            step["max_value"] = max(numbers[0], numbers[1])
        elif len(numbers) == 1:
            if any(k in lower for k in ["最大", "上限", "小於", "max", "below"]):
                step["max_value"] = numbers[0]
            else:
                step["min_value"] = numbers[0]
        if target_col:
            step["target"] = target_col
        pipeline = _upsert_step(pipeline, step)
        added.append("filter_range")

    if added:
        return (
            "Blind AI updated the pipeline with: " + ", ".join(added) + ".",
            pipeline,
        )

    return (
        "I cannot see your raw CSV, only the column schema. Ask me to add or edit "
        "allowlisted steps such as: trim whitespace, drop duplicates, missing filter (e.g. 0.5), "
        "drop negative, IQR outlier filter (e.g. 1.5), numeric range filter, or 'standard pipeline'.",
        pipeline,
    )
