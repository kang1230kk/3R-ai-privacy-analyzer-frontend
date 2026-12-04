"""Entry point: register the minimalist Data Cleaning Studio and Data View pages."""

import streamlit as st

st.set_page_config(
    page_title="盲測資料清理工作室",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.navigation(
    [
        st.Page(
            "views/results.py",
            title="清理流程圖",
            icon=":material/account_tree:",
            url_path="studio",
            default=True,
        ),
        st.Page(
            "views/data_view.py",
            title="資料檢視",
            icon=":material/table_view:",
            url_path="data",
        ),
    ],
    position="top",
).run()
