"""Unit tests for pure display-formatting and SVG flowchart helpers."""

from transform import (
    before_after_rows,
    build_flowchart_svg,
    flowchart_rows,
    group_summary_rows,
    group_totals,
    metadata_rows,
    step_summary_rows,
)

SAMPLE_PAYLOAD = {
    "metadata": {
        "n_rows_before": 20,
        "n_rows_after": 14,
        "total_rows_removed": 6,
        "n_cols": 3,
        "raw_rows_exposed": 0,
        "columns": [
            {"name": "group", "role": "categorical", "missing_count": 0, "n_unique": 2},
            {"name": "value", "role": "numeric", "missing_count": 2, "n_unique": 15},
        ],
    },
    "flowchart_steps": [
        {
            "step": "1. Raw Input",
            "parameter": "Validated CSV",
            "rows_before": 20,
            "rows_removed": 0,
            "rows_after": 20,
            "missing_cells_after": 5,
            "step_summary": {
                "value": {
                    "count": 18,
                    "missing_count": 2,
                    "mean": 120.0,
                    "std": 80.0,
                    "median": 50.0,
                }
            },
        },
        {
            "step": "2. Deduplication",
            "parameter": "drop_duplicates=True",
            "rows_before": 20,
            "rows_removed": 2,
            "rows_after": 18,
            "missing_cells_after": 5,
            "step_summary": {},
        },
        {
            "step": "3. Outlier & Range Filter",
            "parameter": "target=value, iqr_x=1.50 & <tag>",
            "rows_before": 18,
            "rows_removed": 4,
            "rows_after": 14,
            "missing_cells_after": 0,
            "step_summary": {},
        },
    ],
    "before_summary": {
        "value": {
            "count": 18,
            "missing_count": 2,
            "mean": 120.0,
            "std": 80.0,
            "median": 50.0,
        }
    },
    "after_summary": {
        "value": {
            "count": 14,
            "missing_count": 0,
            "mean": 48.0,
            "std": 10.0,
            "median": 49.0,
        }
    },
}


GROUP_PAYLOAD = {
    "group_summary": {
        "group_column": "department",
        "value_column": "billing_amount",
        "rows": [
            {
                "department": "Cardiology",
                "n_rows": 2,
                "count": 2,
                "missing_count": 0,
                "total": 4000.0,
                "mean": 2000.0,
                "median": 2000.0,
                "min": 1000.0,
                "max": 3000.0,
            },
            {
                "department": "Neurology",
                "n_rows": 1,
                "count": 0,
                "missing_count": 1,
                "total": None,
                "mean": None,
                "median": None,
                "min": None,
                "max": None,
            },
        ],
    }
}


def test_group_summary_rows_keeps_missing_values():
    """Table rows use readable headers and keep missing statistics as None."""
    rows = group_summary_rows(GROUP_PAYLOAD)
    assert list(rows[0]) == [
        "department",
        "筆數",
        "有值筆數",
        "缺值筆數",
        "總和",
        "平均",
        "中位數",
        "最小",
        "最大",
    ]
    assert rows[0]["department"] == "Cardiology"
    assert rows[0]["總和"] == 4000.0
    assert rows[1]["缺值筆數"] == 1
    assert rows[1]["總和"] is None
    assert rows[1]["平均"] is None


def test_group_totals_skips_missing_and_keeps_order():
    """Chart data skips groups without a total and keeps the backend's order."""
    assert group_totals(GROUP_PAYLOAD) == [{"department": "Cardiology", "總和": 4000.0}]
    assert not group_totals({})


def test_metadata_flowchart_and_step_summary_helpers():
    """Metadata, flowchart rows, and per-step summary tables convert cleanly."""
    meta = metadata_rows(SAMPLE_PAYLOAD)
    assert len(meta) == 2
    assert meta[0]["name"] == "group"

    steps = flowchart_rows(SAMPLE_PAYLOAD)
    assert len(steps) == 3
    assert steps[-1]["rows_after"] == 14
    assert "step_summary" not in steps[0]

    step_rows = step_summary_rows(SAMPLE_PAYLOAD["flowchart_steps"][0])
    assert step_rows == [
        {
            "column": "value",
            "count": 18,
            "missing_count": 2,
            "mean": 120.0,
            "std": 80.0,
            "median": 50.0,
        }
    ]


def test_before_after_rows_combines_summaries():
    """before_after_rows merges before and after statistics per column."""
    rows = before_after_rows(SAMPLE_PAYLOAD)
    assert rows == [
        {
            "column": "value",
            "count_before": 18,
            "count_after": 14,
            "missing_before": 2,
            "missing_after": 0,
            "mean_before": 120.0,
            "mean_after": 48.0,
            "std_before": 80.0,
            "std_after": 10.0,
            "median_before": 50.0,
            "median_after": 49.0,
        }
    ]
    assert before_after_rows({}) == []


def test_build_flowchart_svg_renders_and_escapes():
    """build_flowchart_svg produces valid SVG with escaped parameter strings."""
    svg = build_flowchart_svg(SAMPLE_PAYLOAD["flowchart_steps"])

    assert svg.startswith("<svg")
    assert "1. 原始資料輸入" in svg
    assert "移除：-2" in svg
    assert "&lt;tag&gt;" in svg
    empty_svg = build_flowchart_svg([SAMPLE_PAYLOAD["flowchart_steps"][0]])
    assert "尚未建立清理流程" in empty_svg
    assert build_flowchart_svg([]) == "<svg xmlns='http://www.w3.org/2000/svg' width='400' height='60'></svg>"
