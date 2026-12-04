"""Import page: upload CSV into the empty-start Blind Cleaning Flowchart Studio."""

import streamlit as st

from client import ENDPOINT, backend_url, fetch_schema, send
from planner import DEFAULT_STEP_CATALOG
from views.chat_panel import (
    render_blind_ai_panel,
    render_reopen_chat_button,
    studio_columns,
)

main_col, chat_col = studio_columns()

with main_col:
    title_col, toggle_col = st.columns([4, 1.4], vertical_alignment="center")
    title_col.title("盲測資料清理工作室")
    with toggle_col:
        render_reopen_chat_button()

    st.write(
        "請上傳任意表格型 CSV 檔案（至少 2 個欄位、5 筆資料列，且包含 1 個數值欄位）。"
        "進入主畫面後，中間的清理流程圖預設為全空白——您可以透過右側獨立「盲測 AI 助理」對話欄"
        "（AI 僅能看到欄位名稱與資料型別，完全看不到任何原始資料列或清理輸出）逐步建立與微調清理步驟。"
    )

    base_url = backend_url()
    st.caption(f"後端容器端點：{base_url}{ENDPOINT}")

    ok_schema, schema_or_msg = fetch_schema(base_url)
    if ok_schema and isinstance(schema_or_msg, dict):
        step_catalog = schema_or_msg.get("step_catalog") or DEFAULT_STEP_CATALOG
    else:
        step_catalog = DEFAULT_STEP_CATALOG
        st.caption(f"提示：{schema_or_msg}")

    upload = st.file_uploader("選擇 CSV 檔案", type=["csv"])

    if (
        st.button("開啟空白清理流程圖工作室", type="primary", disabled=upload is None)
        and upload is not None
    ):
        csv_bytes = upload.getvalue()
        with st.spinner("正在將 CSV 送入隔離的後端容器（初始為空白流程）..."):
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

if chat_col is not None:
    render_blind_ai_panel(chat_col, has_data=False)
