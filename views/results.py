"""Main studio page: strictly minimalist Flowchart + Output window + AI Chat sidebar."""

from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

from transform import build_flowchart_svg
from views.chat_panel import (
    render_blind_ai_panel,
    render_reopen_chat_button,
    studio_columns,
)


def _render_flowchart_window(has_data: bool) -> None:
    """Render the clean SVG Flowchart window inside a bordered card."""
    with st.container(border=True):
        top_l, top_r = st.columns([5, 1], vertical_alignment="center")
        top_l.markdown("**清理流程圖**")
        with top_r:
            render_reopen_chat_button()

        if not has_data:
            st.caption("尚未匯入資料，請先至上方「資料檢視」匯入 CSV。")
            return

        result = st.session_state["result"]
        raw_steps = result.get("flowchart_steps") or []
        svg = build_flowchart_svg(raw_steps)
        node_count = 2 if len(raw_steps) == 1 else len(raw_steps)
        components.html(svg, height=max(220, node_count * 112), scrolling=True)


def _render_output_window(has_data: bool) -> None:
    """Render the single clean Output window for data commands and cleaned outputs."""
    with st.container(border=True):
        st.markdown("**Output**")
        if not has_data:
            st.caption("尚無輸出")
            return

        last_output = st.session_state.get("last_output")
        if last_output and last_output.get("kind") == "command":
            ex = last_output.get("execution") or {}
            st.caption(last_output.get("label", "資料指令輸出"))
            if ex.get("code"):
                st.code(ex["code"], language="python")
            if ex.get("stdout"):
                st.code(ex["stdout"], language="text")
            if not ex.get("ok"):
                st.error(ex.get("error") or "指令執行失敗")
                return
            result_type = ex.get("result_type")
            if result_type == "table":
                rows = ex.get("rows") or []
                shape = ex.get("shape")
                if shape:
                    st.caption(f"{shape[0]} 列 × {shape[1]} 欄")
                st.dataframe(rows, hide_index=True, use_container_width=True, height=320)
            elif result_type == "text":
                st.code(ex.get("text", ""), language="text")
            elif not ex.get("stdout"):
                st.caption("指令已完成（無回傳內容）")
            return

        preview = st.session_state.get("cleaned_preview") or {}
        rows = preview.get("rows") or []
        cols = preview.get("columns") or []
        total = preview.get("total_rows", len(rows))
        st.caption(f"目前資料：{total} 列 × {len(cols)} 欄")
        if rows:
            st.dataframe(rows, hide_index=True, use_container_width=True, height=320)
        else:
            st.caption("無符合資料列")


main_col, chat_col = studio_columns()
has_data = "result" in st.session_state and "csv_bytes" in st.session_state

with main_col:
    _render_flowchart_window(has_data)
    _render_output_window(has_data)

if chat_col is not None:
    render_blind_ai_panel(chat_col, has_data=has_data)
