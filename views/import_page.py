"""Import page: fetch parameter schema, upload CSV, and run blind data cleaning."""

import streamlit as st

from client import ENDPOINT, backend_url, fetch_schema, send
from transform import DEFAULT_PARAMETER_SCHEMA, default_params_from_schema
from views.controls import render_dynamic_controls

st.title("Blind Data Cleaning Studio")
st.write(
    "Upload any tabular CSV file (at least 2 columns, 5 rows, and 1 numeric column). "
    "Raw data stays isolated inside the backend container so external AI never sees your CSV "
    "or cleaning outputs—only you inspect step results and tune pipeline parameters."
)

base_url = backend_url()
st.caption(f"Backend endpoint: {base_url}{ENDPOINT}")

ok_schema, schema_or_msg = fetch_schema(base_url)
if ok_schema and isinstance(schema_or_msg, list):
    schema = schema_or_msg
else:
    schema = DEFAULT_PARAMETER_SCHEMA
    st.caption(f"Note: {schema_or_msg}")

upload = st.file_uploader("CSV file", type=["csv"])

st.subheader("Pipeline Parameters (driven by Backend /schema)")
defaults = default_params_from_schema(schema)
valid_params, params = render_dynamic_controls(
    schema, defaults, container=st, key_prefix="import"
)

if (
    st.button("Run Blind Cleaning Pipeline", type="primary", disabled=upload is None)
    and upload is not None
    and valid_params
):
    csv_bytes = upload.getvalue()
    with st.spinner("Running deterministic cleaning pipeline in backend..."):
        ok, result = send(base_url, upload.name, csv_bytes, params=params)
    if ok:
        st.session_state["result"] = result
        st.session_state["file_name"] = upload.name
        st.session_state["csv_bytes"] = csv_bytes
        st.session_state["schema"] = schema
        st.session_state["params"] = params
        st.switch_page("views/results.py")
    else:
        st.error(result)
