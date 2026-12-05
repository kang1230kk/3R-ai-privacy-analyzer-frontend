"""Entry point: the Clean page (POST /predict) and the exploration studio pages."""

import streamlit as st

st.set_page_config(
    page_title="盲測資料清理工作室",
    layout="wide",
    initial_sidebar_state="collapsed",
)
st.navigation(
    [
        st.Page(
            "views/clean.py",
            title="正式清理",
            icon=":material/cleaning_services:",
            url_path="clean",
            default=True,
        ),
        st.Page(
            "views/data_view.py",
            title="資料檢視",
            icon=":material/table_view:",
            url_path="data",
        ),
        st.Page(
            "views/results.py",
            title="清理流程圖",
            icon=":material/account_tree:",
            url_path="studio",
        ),
    ],
    position="top",
).run()
