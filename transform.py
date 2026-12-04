"""Pure display-formatting and SVG flowchart helpers for backend JSON responses."""

from __future__ import annotations

import html
from typing import Any

DEFAULT_PARAMETER_SCHEMA: list[dict[str, Any]] = [
    {
        "name": "drop_duplicates",
        "label": "Drop duplicate rows",
        "type": "bool",
        "default": True,
        "help": "Remove exact duplicate rows before missing-ratio filtering.",
    },
    {
        "name": "max_missing_ratio",
        "label": "Max missing ratio per row",
        "type": "slider",
        "min": 0.0,
        "max": 1.0,
        "step": 0.05,
        "default": 0.5,
        "help": "Drop rows whose missing-column fraction exceeds this limit.",
    },
    {
        "name": "iqr_multiplier",
        "label": "IQR outlier multiplier",
        "type": "slider",
        "min": 0.5,
        "max": 5.0,
        "step": 0.1,
        "default": 1.5,
        "help": "Keep non-null target values within [Q1 - k*IQR, Q3 + k*IQR].",
    },
    {
        "name": "min_value",
        "label": "Min value bound (optional)",
        "type": "number",
        "default": None,
        "help": "Optional lower bound on the target column.",
    },
    {
        "name": "max_value",
        "label": "Max value bound (optional)",
        "type": "number",
        "default": None,
        "help": "Optional upper bound on the target column.",
    },
    {
        "name": "target",
        "label": "Target numeric column (optional)",
        "type": "text",
        "default": None,
        "help": "Numeric column used for outlier filtering (defaults to last numeric column).",
    },
]


def default_params_from_schema(schema: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a default parameter dictionary from backend schema descriptors."""
    return {item["name"]: item.get("default") for item in schema if "name" in item}


def metadata_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract per-column safe metadata rows from the backend payload."""
    metadata = payload.get("metadata") or {}
    columns = metadata.get("columns") or []
    return [dict(col) for col in columns]


def flowchart_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract ordered pipeline step records (without nested dicts) for tables/charts."""
    rows: list[dict[str, Any]] = []
    for step in payload.get("flowchart_steps") or []:
        rows.append(
            {
                "step": step.get("step"),
                "parameter": step.get("parameter"),
                "rows_before": step.get("rows_before"),
                "rows_removed": step.get("rows_removed"),
                "rows_after": step.get("rows_after"),
                "missing_cells_after": step.get("missing_cells_after"),
            }
        )
    return rows


def step_summary_rows(step: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert one step's step_summary dictionary into table-friendly rows."""
    summary = step.get("step_summary") or {}
    rows: list[dict[str, Any]] = []
    for col, stats in summary.items():
        row = {"column": col}
        row.update(stats)
        rows.append(row)
    return rows


def before_after_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Combine before_summary and after_summary into side-by-side table rows."""
    before = payload.get("before_summary") or {}
    after = payload.get("after_summary") or {}
    rows: list[dict[str, Any]] = []
    for col, b_stats in before.items():
        a_stats = after.get(col) or {}
        rows.append(
            {
                "column": col,
                "count_before": b_stats.get("count"),
                "count_after": a_stats.get("count"),
                "missing_before": b_stats.get("missing_count"),
                "missing_after": a_stats.get("missing_count"),
                "mean_before": b_stats.get("mean"),
                "mean_after": a_stats.get("mean"),
                "std_before": b_stats.get("std"),
                "std_after": a_stats.get("std"),
                "median_before": b_stats.get("median"),
                "median_after": a_stats.get("median"),
            }
        )
    return rows


_STEP_TITLE_ZH: dict[str, str] = {
    "Raw Input": "原始資料輸入",
    "Trim Whitespace": "清除前後空白",
    "Deduplication": "去除重複列",
    "Drop Duplicates": "去除重複列",
    "Missing-Ratio Filter": "缺失比例過濾",
    "Drop Negative Values": "移除負數",
    "IQR Outlier Filter": "IQR 離群值過濾",
    "Numeric Range Filter": "數值範圍過濾",
}


def localize_step_name(name: str) -> str:
    """Translate known backend English step titles to Traditional Chinese."""
    text = str(name)
    for en, zh in _STEP_TITLE_ZH.items():
        if en in text:
            text = text.replace(en, zh)
    return text


def build_flowchart_svg(steps: list[dict[str, Any]]) -> str:
    """Render a self-contained SVG flowchart showing row counts at every cleaning step."""
    if not steps:
        return "<svg xmlns='http://www.w3.org/2000/svg' width='400' height='60'></svg>"

    show_empty_placeholder = len(steps) == 1
    node_count = 2 if show_empty_placeholder else len(steps)

    box_w = 580
    box_h = 74
    gap = 34
    pad_x = 30
    pad_y = 20
    width = box_w + pad_x * 2
    height = pad_y * 2 + node_count * box_h + (node_count - 1) * gap

    elements: list[str] = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="100%" height="{height}" '
            'style="font-family: Inter, system-ui, sans-serif; background: #ffffff;">'
        ),
        (
            "<defs>"
            '<marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" '
            'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            '<path d="M 0 1 L 10 5 L 0 9 z" fill="#475569" />'
            "</marker>"
            "</defs>"
        ),
    ]

    total = len(steps)
    for idx, step in enumerate(steps):
        y = pad_y + idx * (box_h + gap)
        if idx == 0:
            fill, stroke, title_color = "#eff6ff", "#3b82f6", "#1e3a8a"
        elif idx == total - 1:
            fill, stroke, title_color = "#ecfdf5", "#10b981", "#065f46"
        else:
            fill, stroke, title_color = "#fffbeb", "#f59e0b", "#92400e"

        name = html.escape(localize_step_name(str(step.get("step", f"步驟 {idx + 1}"))))
        param = html.escape(str(step.get("parameter", "")))
        before = int(step.get("rows_before", 0))
        removed = int(step.get("rows_removed", 0))
        after = int(step.get("rows_after", 0))

        badge = f"筆數：{after}" if idx == 0 else f"輸入：{before} | 移除：-{removed} | 輸出：{after}"
        badge_escaped = html.escape(badge)

        elements.append(
            f'<rect x="{pad_x}" y="{y}" width="{box_w}" height="{box_h}" '
            f'rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2" />'
        )
        elements.append(
            f'<text x="{pad_x + 16}" y="{y + 26}" font-size="15" font-weight="700" '
            f'fill="{title_color}">{name}</text>'
        )
        elements.append(
            f'<text x="{pad_x + 16}" y="{y + 49}" font-size="12" fill="#334155">'
            f"參數：{param}</text>"
        )
        elements.append(
            f'<text x="{pad_x + box_w - 16}" y="{y + 26}" font-size="13" '
            f'font-weight="600" text-anchor="end" fill="#0f172a">{badge_escaped}</text>'
        )

        if idx < total - 1 or show_empty_placeholder:
            x_mid = pad_x + box_w // 2
            y_start = y + box_h
            y_end = y + box_h + gap - 4
            elements.append(
                f'<line x1="{x_mid}" y1="{y_start}" x2="{x_mid}" y2="{y_end}" '
                f'stroke="#475569" stroke-width="2" marker-end="url(#arrow)" />'
            )

    if show_empty_placeholder:
        y2 = pad_y + (box_h + gap)
        elements.append(
            f'<rect x="{pad_x}" y="{y2}" width="{box_w}" height="{box_h}" '
            'rx="10" fill="#f8fafc" stroke="#94a3b8" stroke-width="2" stroke-dasharray="6 4" />'
        )
        elements.append(
            f'<text x="{pad_x + box_w // 2}" y="{y2 + 33}" font-size="15" font-weight="700" '
            'text-anchor="middle" fill="#475569">尚未建立清理流程（目前 0 個步驟）</text>'
        )
        elements.append(
            f'<text x="{pad_x + box_w // 2}" y="{y2 + 54}" font-size="12" '
            'text-anchor="middle" fill="#64748b">請在右側「盲測 AI 助理」對話欄逐步新增清理步驟</text>'
        )

    elements.append("</svg>")
    return "\n".join(elements)
