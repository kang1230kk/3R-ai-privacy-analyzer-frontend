"""Entry point: register the pages and run the selected view."""

import streamlit as st

st.set_page_config(page_title="AI Privacy Analyzer", layout="wide")
st.navigation(
    [
        st.Page(
            "views/import_page.py",
            title="Import",
            icon=":material/upload_file:",
            url_path="import",
            default=True,
        ),
        st.Page(
            "views/results.py",
            title="Results",
            icon=":material/bar_chart:",
            url_path="results",
        ),
    ]
).run()
