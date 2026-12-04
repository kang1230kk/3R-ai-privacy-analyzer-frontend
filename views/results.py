"""Main studio page: strictly minimalist Flowchart + Output window + AI Chat sidebar."""

from __future__ import annotations

import streamlit as st

from planner import build_end_to_end_script
from views.chat_panel import (
    render_blind_ai_panel,
    render_reopen_chat_button,
    studio_columns,
)
from views.flowchart import render_interactive_flowchart


def _render_flowchart_window(has_data: bool) -> None:
    """Render the interactive AI-described Flowchart window inside a bordered card."""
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
        pipeline = st.session_state.get("pipeline") or []
        full_script = build_end_to_end_script(raw_steps, pipeline)
        render_interactive_flowchart(raw_steps, full_script)


def _render_output_window(has_data: bool) -> None:
    """Render the single clean Output window for AI-executed command results."""
    with st.container(border=True):
        st.markdown("**Output**")
        if not has_data:
            st.caption("尚無輸出")
            return

        last_output = st.session_state.get("last_output")
        if not last_output:
            st.caption("尚無輸出")
            return

        if last_output.get("kind") == "step_error":
            err = last_output.get("step_error") or {}
            st.caption(last_output.get("label", "清理步驟執行錯誤"))
            st.error(err.get("error") or "清理步驟執行失敗")
            if err.get("code"):
                with st.expander("發生錯誤的步驟程式碼", expanded=True):
                    st.code(err["code"], language="python")
            return

        if last_output.get("kind") == "command":
            ex = last_output.get("execution") or {}
            st.caption(last_output.get("label", "資料指令輸出"))
            if not ex.get("ok"):
                st.error(ex.get("error") or "指令執行失敗")
            else:
                if ex.get("stdout"):
                    st.code(ex["stdout"], language="text")
                result_type = ex.get("result_type")
                if result_type == "table":
                    rows = ex.get("rows") or []
                    shape = ex.get("shape")
                    if shape:
                        st.caption(f"{shape[0]} 列 × {shape[1]} 欄")
                    st.dataframe(rows, hide_index=True, use_container_width=True, height=300)
                elif result_type == "text":
                    st.code(ex.get("text", ""), language="text")
                elif not ex.get("stdout"):
                    st.caption("指令已完成（無回傳內容）")
            if ex.get("code"):
                with st.expander("執行程式碼", expanded=False):
                    st.code(ex["code"], language="python")
            return

        meta = (st.session_state.get("result") or {}).get("metadata") or {}
        n_before = meta.get("n_rows_before", 0)
        n_after = meta.get("n_rows_after", 0)
        raw_steps = (st.session_state.get("result") or {}).get("flowchart_steps") or []
        n_cols_before = (
            raw_steps[0].get("cols_after", meta.get("n_cols", 0))
            if raw_steps
            else meta.get("n_cols", 0)
        )
        n_cols_after = meta.get("n_cols", n_cols_before)
        steps_count = len(st.session_state.get("pipeline") or [])
        st.code(
            f"流程已更新：共 {steps_count} 個步驟｜資料列 {n_before} → {n_after}｜欄位 {n_cols_before} → {n_cols_after}",
            language="text",
        )


main_col, chat_col = studio_columns()
has_data = "result" in st.session_state and "csv_bytes" in st.session_state

with main_col:
    _render_flowchart_window(has_data)
    _render_output_window(has_data)

if chat_col is not None:
    render_blind_ai_panel(chat_col, has_data=has_data)
