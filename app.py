"""Entry point: register the pages and run the selected view."""

import streamlit as st

st.set_page_config(page_title="Blind Data Cleaning Studio", layout="wide")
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
            title="Cleaning Flowchart",
            icon=":material/account_tree:",
            url_path="results",
        ),
    ]
).run()
