"""Entry point: register the pages and run the selected view."""

import streamlit as st

st.set_page_config(
    page_title="盲測資料清理工作室",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.navigation(
    [
        st.Page(
            "views/import_page.py",
            title="匯入資料",
            icon=":material/upload_file:",
            url_path="import",
            default=True,
        ),
        st.Page(
            "views/results.py",
            title="清理流程圖",
            icon=":material/account_tree:",
            url_path="results",
        ),
    ],
    position="top",
).run()
