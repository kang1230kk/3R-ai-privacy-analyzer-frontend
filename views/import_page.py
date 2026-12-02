"""Import page: upload a CSV, send it to the backend API, and open Results."""

import streamlit as st

from client import ENDPOINT, backend_url, send

st.title("AI Privacy Analyzer")
st.write(
    "Upload any tabular CSV file (at least 2 columns, 5 rows, and 1 numeric column). "
    "The backend isolates raw records and returns only safe schema metadata, "
    "group summaries, and linear regression coefficients without fitted values or residuals."
)

base_url = backend_url()
st.caption(f"Backend endpoint: {base_url}{ENDPOINT}")

upload = st.file_uploader("CSV file", type=["csv"])

with st.expander("Optional analysis columns"):
    col_a, col_b = st.columns(2)
    target_col = col_a.text_input(
        "Target column (optional)",
        placeholder="Defaults to last numeric column",
    )
    group_col = col_b.text_input(
        "Group-by column (optional)",
        placeholder="Defaults to first low-cardinality category",
    )

if (
    st.button("Analyze safely", type="primary", disabled=upload is None)
    and upload is not None
):
    with st.spinner("Running privacy-preserving analysis in backend..."):
        ok, result = send(
            base_url,
            upload.name,
            upload.getvalue(),
            target=target_col,
            group_by=group_col,
        )
    if ok:
        st.session_state["result"] = result
        st.session_state["file_name"] = upload.name
        st.switch_page("views/results.py")
    else:
        st.error(result)
