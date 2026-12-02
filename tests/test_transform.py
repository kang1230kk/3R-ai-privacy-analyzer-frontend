"""Unit tests for pure display-formatting helpers."""

from transform import (
    build_ai_handoff_prompt,
    group_summary_rows,
    metadata_rows,
    numeric_summary_rows,
    regression_coef_rows,
)

SAMPLE_PAYLOAD = {
    "privacy_policy": {
        "raw_data_isolated": True,
        "fitted_values_excluded": True,
        "residuals_excluded": True,
    },
    "metadata": {
        "n_rows": 25,
        "n_cols": 7,
        "raw_rows_exposed": 0,
        "columns": [
            {"name": "smoker", "role": "categorical", "missing_count": 0, "n_unique": 2},
            {"name": "charges", "role": "numeric", "missing_count": 0, "n_unique": 25},
        ],
    },
    "numeric_summary": {
        "charges": {
            "count": 25,
            "missing_count": 0,
            "mean": 12458.79,
            "std": 10820.1,
            "median": 10797.33,
        }
    },
    "group_summary": {
        "group_column": "smoker",
        "target_column": "charges",
        "groups": [
            {"group": "no", "count": 20, "mean": 8200.0},
            {"group": "yes", "count": 5, "mean": 29400.0},
        ],
    },
    "linear_regression": {
        "target": "charges",
        "n_obs": 25,
        "intercept": -5000.0,
        "coefficients": {"age": 250.0, "bmi": 310.0},
        "r_squared": 0.45,
        "rmse": 7900.0,
    },
}


def test_metadata_and_numeric_summary_rows():
    """Metadata and numeric summary dictionaries convert to clean row lists."""
    meta = metadata_rows(SAMPLE_PAYLOAD)
    assert len(meta) == 2
    assert meta[0]["name"] == "smoker"

    nums = numeric_summary_rows(SAMPLE_PAYLOAD)
    assert nums == [
        {
            "column": "charges",
            "count": 25,
            "missing_count": 0,
            "mean": 12458.79,
            "std": 10820.1,
            "median": 10797.33,
        }
    ]


def test_group_and_regression_helpers():
    """Group summary and regression coefficient helpers handle present and empty payloads."""
    group_col, target_col, groups = group_summary_rows(SAMPLE_PAYLOAD)
    assert group_col == "smoker"
    assert target_col == "charges"
    assert [g["group"] for g in groups] == ["no", "yes"]

    coefs = regression_coef_rows(SAMPLE_PAYLOAD)
    assert coefs == [
        {"feature": "age", "coefficient": 250.0},
        {"feature": "bmi", "coefficient": 310.0},
    ]

    assert group_summary_rows({}) == (None, None, [])
    assert regression_coef_rows({}) == []


def test_build_ai_handoff_prompt():
    """AI handoff prompt embeds sanitized JSON and isolation note."""
    prompt = build_ai_handoff_prompt(SAMPLE_PAYLOAD)
    assert "strictly isolated" in prompt
    assert '"raw_rows_exposed": 0' in prompt
