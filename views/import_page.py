"""Import page: upload CSV into the empty-start Blind Cleaning Flowchart Studio."""

import streamlit as st

from client import ENDPOINT, backend_url, fetch_schema, send
from planner import DEFAULT_STEP_CATALOG

st.title("Blind Data Cleaning Studio")
st.write(
    "Upload any tabular CSV file (at least 2 columns, 5 rows, and 1 numeric column). "
    "You will start with an empty cleaning flowchart—use the Blind AI in the sidebar "
    "(which sees ONLY column names, never raw rows or outputs) to build and refine steps."
)

base_url = backend_url()
st.caption(f"Backend endpoint: {base_url}{ENDPOINT}")

ok_schema, schema_or_msg = fetch_schema(base_url)
if ok_schema and isinstance(schema_or_msg, dict):
    step_catalog = schema_or_msg.get("step_catalog") or DEFAULT_STEP_CATALOG
else:
    step_catalog = DEFAULT_STEP_CATALOG
    st.caption(f"Note: {schema_or_msg}")

upload = st.file_uploader("CSV file", type=["csv"])

if (
    st.button("Open Empty Flowchart Studio", type="primary", disabled=upload is None)
    and upload is not None
):
    csv_bytes = upload.getvalue()
    with st.spinner("Isolating CSV inside backend container (empty pipeline)..."):
        ok, result = send(base_url, upload.name, csv_bytes, pipeline=[])
    if ok:
        st.session_state["result"] = result
        st.session_state["file_name"] = upload.name
        st.session_state["csv_bytes"] = csv_bytes
        st.session_state["step_catalog"] = step_catalog
        st.session_state["pipeline"] = []
        st.session_state["chat_history"] = []
        st.session_state["last_ai_context"] = None
        st.switch_page("views/results.py")
    else:
        st.error(result)
