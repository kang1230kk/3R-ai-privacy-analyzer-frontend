"""Data View page: standalone import button + human-only data table viewer."""

from __future__ import annotations

import streamlit as st

from client import backend_url, execute, fetch_schema
from planner import DEFAULT_STEP_CATALOG
from views.chat_panel import (
    render_blind_ai_panel,
    render_reopen_chat_button,
    studio_columns,
)


@st.dialog("匯入資料")
def _import_csv_dialog() -> None:
    """Modal upload dialog triggered by the standalone import button."""
    upload = st.file_uploader("選擇 CSV 檔案", type=["csv"])
    if (
        st.button(
            "載入",
            type="primary",
            disabled=upload is None,
            use_container_width=True,
        )
        and upload is not None
    ):
        csv_bytes = upload.getvalue()
        base_url = backend_url()
        with st.spinner("正在載入至隔離容器..."):
            ok_schema, schema_or_msg = fetch_schema(base_url)
            step_catalog = (
                schema_or_msg.get("step_catalog") or DEFAULT_STEP_CATALOG
                if ok_schema and isinstance(schema_or_msg, dict)
                else DEFAULT_STEP_CATALOG
            )
            ok, body = execute(
                base_url,
                upload.name,
                csv_bytes,
                pipeline=[],
                max_rows=200,
            )
        if ok and isinstance(body, dict):
            st.session_state["result"] = body["analysis"]
            st.session_state["raw_preview"] = body.get("cleaned_preview")
            st.session_state["cleaned_preview"] = body.get("cleaned_preview")
            st.session_state["file_name"] = upload.name
            st.session_state["csv_bytes"] = csv_bytes
            st.session_state["step_catalog"] = step_catalog
            st.session_state["pipeline"] = []
            st.session_state["chat_history"] = []
            st.session_state["last_ai_context"] = None
            st.session_state["last_output"] = None
            st.rerun()
        else:
            st.error(body)


main_col, chat_col = studio_columns()
has_data = "result" in st.session_state and "csv_bytes" in st.session_state

with main_col:
    btn_col, toggle_col = st.columns([4.5, 1.2], vertical_alignment="center")
    with btn_col:
        if st.button(
            "匯入資料",
            type="primary" if not has_data else "secondary",
            icon=":material/upload_file:",
        ):
            _import_csv_dialog()
    with toggle_col:
        render_reopen_chat_button()

    if not has_data:
        st.caption("尚未匯入資料")
    else:
        view_choice = st.radio(
            "檢視版本",
            ["清理後資料", "原始資料"],
            horizontal=True,
            label_visibility="collapsed",
        )
        preview = (
            st.session_state.get("cleaned_preview")
            if view_choice == "清理後資料"
            else st.session_state.get("raw_preview")
        ) or {}
        rows = preview.get("rows") or []
        cols = preview.get("columns") or []
        total = preview.get("total_rows", len(rows))
        st.caption(
            f"{st.session_state.get('file_name', 'data.csv')} ｜ "
            f"{total} 列 × {len(cols)} 欄"
            + ("（顯示前 200 列）" if preview.get("truncated") else "")
        )
        st.dataframe(rows, hide_index=True, use_container_width=True, height=620)

if chat_col is not None:
    render_blind_ai_panel(chat_col, has_data=has_data)
