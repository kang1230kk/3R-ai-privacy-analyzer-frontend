"""Pure display-formatting and SVG flowchart helpers for backend JSON responses."""

from __future__ import annotations

import html
from typing import Any

GROUP_SUMMARY_LABELS: dict[str, str] = {
    "n_rows": "筆數",
    "count": "有值筆數",
    "missing_count": "缺值筆數",
    "total": "總和",
    "mean": "平均",
    "median": "中位數",
    "min": "最小",
    "max": "最大",
}


# 把後端的科別摘要轉成有中文表頭的表格列，缺值保留空白。
def group_summary_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn group_summary into table rows with readable headers; keep None."""
    summary = payload.get("group_summary") or {}
    group_column = str(summary.get("group_column") or "group")
    rows: list[dict[str, Any]] = []
    for row in summary.get("rows") or []:
        table_row: dict[str, Any] = {group_column: row.get(group_column)}
        for key, label in GROUP_SUMMARY_LABELS.items():
            table_row[label] = row.get(key)
        rows.append(table_row)
    return rows


# 取出各科別的總和給長條圖用，跳過沒有總和的科別。
def group_totals(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Return (group, total) pairs for the bar chart, skipping missing totals."""
    summary = payload.get("group_summary") or {}
    group_column = str(summary.get("group_column") or "group")
    return [
        {group_column: row.get(group_column), "總和": row["total"]}
        for row in summary.get("rows") or []
        if row.get("total") is not None
    ]


# 取出每個欄位的描述資訊（型別、缺值數）做成表格。
def metadata_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract per-column safe metadata rows from the backend payload."""
    metadata = payload.get("metadata") or {}
    columns = metadata.get("columns") or []
    return [dict(col) for col in columns]


# 取出每個清理步驟的筆數變化做成表格。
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


# 把一個步驟的數值統計轉成表格列。
def step_summary_rows(step: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert one step's step_summary dictionary into table-friendly rows."""
    summary = step.get("step_summary") or {}
    rows: list[dict[str, Any]] = []
    for col, stats in summary.items():
        row = {"column": col}
        row.update(stats)
        rows.append(row)
    return rows


# 把清理前後的統計並排成一張比較表。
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


# 把後端的英文步驟名稱翻成中文。
def localize_step_name(name: str) -> str:
    """Translate known backend English step titles to Traditional Chinese."""
    text = str(name)
    for en, zh in _STEP_TITLE_ZH.items():
        if en in text:
            text = text.replace(en, zh)
    return text


# 畫出顯示每一步筆數的 SVG 流程圖。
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
            'text-anchor="middle" fill="#64748b">請於右側 AI 助理輸入流程圖或資料指令</text>'
        )

    elements.append("</svg>")
    return "\n".join(elements)
