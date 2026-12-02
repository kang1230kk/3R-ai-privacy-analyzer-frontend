"""Results page: render privacy isolation summary, tables, charts, and AI handoff."""

import streamlit as st

from transform import (
    build_ai_handoff_prompt,
    group_summary_rows,
    metadata_rows,
    numeric_summary_rows,
    regression_coef_rows,
)

st.title("Privacy-Safe Analysis Results")
if "result" not in st.session_state:
    st.info("Upload a CSV on the Import page first.")
    st.page_link(
        "views/import_page.py",
        label="Go to Import",
        icon=":material/upload_file:",
    )
    st.stop()

result = st.session_state["result"]
st.caption(f"File: {st.session_state.get('file_name', 'uploaded.csv')}")

meta = result.get("metadata") or {}
policy = result.get("privacy_policy") or {}

m1, m2, m3, m4 = st.columns(4)
m1.metric("Rows Isolated", meta.get("n_rows", 0))
m2.metric("Columns", meta.get("n_cols", 0))
m3.metric("Raw Rows Exposed", meta.get("raw_rows_exposed", 0))
m4.metric(
    "Residuals Excluded",
    "Yes" if policy.get("residuals_excluded") else "No",
)

st.subheader("Safe Schema Metadata")
st.dataframe(metadata_rows(result), hide_index=True, use_container_width=True)

st.subheader("Numeric Column Summary")
st.dataframe(numeric_summary_rows(result), hide_index=True, use_container_width=True)

group_col, target_col, group_rows = group_summary_rows(result)
if group_rows:
    st.subheader(f"Group Summary: `{target_col}` by `{group_col}`")
    st.dataframe(group_rows, hide_index=True, use_container_width=True)
    chart_rows = [row for row in group_rows if row.get("mean") is not None]
    if chart_rows:
        st.bar_chart(chart_rows, x="group", y="mean")

regression = result.get("linear_regression")
if regression:
    st.subheader(f"Linear Regression Summary (target: `{regression['target']}`)")
    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Observations", regression.get("n_obs", 0))
    r2.metric("Intercept", f"{regression.get('intercept', 0.0):.4f}")
    r_sq = regression.get("r_squared")
    r3.metric("R-squared", f"{r_sq:.4f}" if r_sq is not None else "N/A")
    r4.metric("RMSE", f"{regression.get('rmse', 0.0):.4f}")

    coef_rows = regression_coef_rows(result)
    if coef_rows:
        st.dataframe(coef_rows, hide_index=True, use_container_width=True)
        st.bar_chart(coef_rows, x="feature", y="coefficient")

with st.expander("AI-Safe Handoff Prompt (for Claude / Codex / Gemini CLI)"):
    st.caption(
        "Copy this sanitized prompt into your local AI CLI. "
        "It contains zero raw rows, fitted values, or residuals."
    )
    st.code(build_ai_handoff_prompt(result), language="text")

with st.expander("Raw JSON response"):
    st.json(result)
