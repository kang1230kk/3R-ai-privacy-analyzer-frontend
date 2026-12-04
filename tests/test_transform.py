"""Unit tests for pure display-formatting and SVG flowchart helpers."""

from transform import (
    DEFAULT_PARAMETER_SCHEMA,
    before_after_rows,
    build_flowchart_svg,
    default_params_from_schema,
    flowchart_rows,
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


def test_default_params_from_schema():
    """default_params_from_schema extracts defaults for all parameters."""
    defaults = default_params_from_schema(DEFAULT_PARAMETER_SCHEMA)
    assert defaults["drop_duplicates"] is True
    assert defaults["max_missing_ratio"] == 0.5
    assert defaults["iqr_multiplier"] == 1.5
    assert defaults["min_value"] is None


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
    assert "1. Raw Input" in svg
    assert "Removed: -2" in svg
    assert "&lt;tag&gt;" in svg
    empty_svg = build_flowchart_svg([SAMPLE_PAYLOAD["flowchart_steps"][0]])
    assert "Empty Pipeline" in empty_svg
    assert build_flowchart_svg([]) == "<svg xmlns='http://www.w3.org/2000/svg' width='400' height='60'></svg>"
