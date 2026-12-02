"""Pure display-formatting helpers for backend JSON responses."""

from __future__ import annotations

import json
from typing import Any


def metadata_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract per-column safe metadata rows from the backend payload."""
    metadata = payload.get("metadata") or {}
    columns = metadata.get("columns") or []
    return [dict(col) for col in columns]


def numeric_summary_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert numeric_summary dictionary into table-friendly rows."""
    summary = payload.get("numeric_summary") or {}
    rows: list[dict[str, Any]] = []
    for column, stats in summary.items():
        row = {"column": column}
        row.update(stats)
        rows.append(row)
    return rows


def group_summary_rows(
    payload: dict[str, Any],
) -> tuple[str | None, str | None, list[dict[str, Any]]]:
    """Extract (group_column, target_column, group_rows) from group_summary."""
    group_summary = payload.get("group_summary")
    if not group_summary:
        return None, None, []
    return (
        group_summary.get("group_column"),
        group_summary.get("target_column"),
        [dict(item) for item in (group_summary.get("groups") or [])],
    )


def regression_coef_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert linear_regression coefficients dictionary into chart/table rows."""
    regression = payload.get("linear_regression")
    if not regression:
        return []
    coefficients = regression.get("coefficients") or {}
    return [
        {"feature": feature, "coefficient": value}
        for feature, value in coefficients.items()
    ]


def build_ai_handoff_prompt(payload: dict[str, Any]) -> str:
    """Format a privacy-safe prompt containing only aggregate backend outputs."""
    safe_json = json.dumps(payload, indent=2, sort_keys=True)
    return (
        "You are an AI statistical advisor. The raw CSV rows, fitted values, and "
        "residuals are strictly isolated inside our backend container. Based ONLY on "
        "the privacy-safe metadata and aggregate model results below, summarize the "
        "key patterns, limitations, and practical recommendations:\n\n"
        f"{safe_json}"
    )
