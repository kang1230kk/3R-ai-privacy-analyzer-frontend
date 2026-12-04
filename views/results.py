"""Results page: dynamic parameter sidebar, SVG flowchart, and per-step human inspector."""

import streamlit as st
import streamlit.components.v1 as components

from client import backend_url, fetch_schema, send
from transform import (
    DEFAULT_PARAMETER_SCHEMA,
    before_after_rows,
    build_flowchart_svg,
    flowchart_rows,
    metadata_rows,
    step_summary_rows,
)
from views.controls import render_dynamic_controls

st.title("Blind Data Cleaning Flowchart & Results")
if "result" not in st.session_state or "csv_bytes" not in st.session_state:
    st.info("Upload a CSV on the Import page first.")
    st.page_link(
        "views/import_page.py",
        label="Go to Import",
        icon=":material/upload_file:",
    )
    st.stop()

base_url = backend_url()
schema = st.session_state.get("schema") or DEFAULT_PARAMETER_SCHEMA
saved_params = st.session_state.get("params") or {}

with st.sidebar:
    st.header("Tune Cleaning Parameters")
    valid_params, new_params = render_dynamic_controls(
        schema, saved_params, container=st.sidebar, key_prefix="sidebar"
    )
    if st.button("Update Cleaning Pipeline", type="primary", use_container_width=True):
        if valid_params:
            ok_schema, latest_schema = fetch_schema(base_url)
            if ok_schema and isinstance(latest_schema, list):
                st.session_state["schema"] = latest_schema
            ok, updated = send(
                base_url,
                st.session_state.get("file_name", "uploaded.csv"),
                st.session_state["csv_bytes"],
                params=new_params,
            )
            if ok:
                st.session_state["result"] = updated
                st.session_state["params"] = new_params
            else:
                st.error(updated)

result = st.session_state["result"]
st.caption(f"File: {st.session_state.get('file_name', 'uploaded.csv')}")

meta = result.get("metadata") or {}
m1, m2, m3, m4 = st.columns(4)
m1.metric("Rows Before", meta.get("n_rows_before", 0))
m2.metric("Rows After", meta.get("n_rows_after", 0))
m3.metric("Total Removed", meta.get("total_rows_removed", 0))
m4.metric("Raw Rows Exposed to AI", meta.get("raw_rows_exposed", 0))

raw_steps = result.get("flowchart_steps") or []
steps_table = flowchart_rows(result)

st.subheader("Data Cleaning Flowchart")
if raw_steps:
    svg = build_flowchart_svg(raw_steps)
    svg_height = max(240, len(raw_steps) * 115)
    components.html(svg, height=svg_height, scrolling=True)

    st.subheader("Inspect Individual Step Output (Human Only)")
    step_names = [str(s.get("step")) for s in raw_steps]
    selected_name = st.selectbox("Select step to inspect", step_names, index=len(step_names) - 1)
    selected_step = next(s for s in raw_steps if str(s.get("step")) == selected_name)

    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Rows In", selected_step.get("rows_before", 0))
    s2.metric("Rows Removed", selected_step.get("rows_removed", 0))
    s3.metric("Rows Out", selected_step.get("rows_after", 0))
    s4.metric("Missing Cells After", selected_step.get("missing_cells_after", 0))

    step_rows = step_summary_rows(selected_step)
    if step_rows:
        st.dataframe(step_rows, hide_index=True, use_container_width=True)

    st.subheader("Step-by-Step Row Retention")
    col_table, col_chart = st.columns(2)
    with col_table:
        st.dataframe(steps_table, hide_index=True, use_container_width=True)
    with col_chart:
        st.bar_chart(steps_table, x="step", y="rows_after")

before_after = before_after_rows(result)
st.subheader("Before vs. After Numeric Summary")
if before_after:
    st.dataframe(before_after, hide_index=True, use_container_width=True)
    mean_chart_rows = [
        row
        for row in before_after
        if row.get("mean_before") is not None and row.get("mean_after") is not None
    ]
    if mean_chart_rows:
        st.bar_chart(mean_chart_rows, x="column", y=["mean_before", "mean_after"])

with st.expander("Safe Schema Metadata"):
    st.dataframe(metadata_rows(result), hide_index=True, use_container_width=True)

with st.expander("Raw JSON response (human inspection only)"):
    st.json(result)
