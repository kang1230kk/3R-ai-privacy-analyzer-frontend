"""Results page: center empty-start SVG Flowchart + independent right Blind AI chat sidebar."""

from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

from planner import DEFAULT_STEP_CATALOG
from transform import (
    before_after_rows,
    build_flowchart_svg,
    flowchart_rows,
    localize_step_name,
    metadata_rows,
    step_summary_rows,
)
from views.chat_panel import (
    apply_pipeline,
    render_blind_ai_panel,
    render_reopen_chat_button,
    studio_columns,
)
from views.controls import render_pipeline_editors

main_col, chat_col = studio_columns()
has_data = "result" in st.session_state and "csv_bytes" in st.session_state

with main_col:
    title_col, toggle_col = st.columns([4, 1.4], vertical_alignment="center")
    title_col.title("盲測資料清理流程圖工作室")
    with toggle_col:
        render_reopen_chat_button()

    if not has_data:
        st.info("請先在「匯入資料」頁面載入 CSV 檔案。")
        st.page_link(
            "views/import_page.py",
            label="前往匯入資料",
            icon=":material/upload_file:",
        )
    else:
        result = st.session_state["result"]
        meta = result.get("metadata") or {}
        step_catalog = st.session_state.get("step_catalog") or DEFAULT_STEP_CATALOG
        pipeline = st.session_state.get("pipeline") or []
        numeric_cols = [
            str(c.get("name"))
            for c in (meta.get("columns") or [])
            if c.get("role") == "numeric"
        ]

        st.caption(
            f"檔案：{st.session_state.get('file_name', 'uploaded.csv')}（僅限人類檢視）"
        )

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("清理前筆數", meta.get("n_rows_before", 0))
        m2.metric("清理後筆數", meta.get("n_rows_after", 0))
        m3.metric("累計移除筆數", meta.get("total_rows_removed", 0))
        m4.metric("目前步驟數", len(pipeline))
        m5.metric("暴露給 AI 的原始筆數", meta.get("raw_rows_exposed", 0))

        raw_steps = result.get("flowchart_steps") or []
        st.subheader("即時資料清理流程圖")
        if raw_steps:
            svg = build_flowchart_svg(raw_steps)
            node_count = 2 if len(raw_steps) == 1 else len(raw_steps)
            components.html(svg, height=max(240, node_count * 115), scrolling=True)

        st.subheader("調整步驟參數（人類控制面板）")
        if not pipeline:
            st.info(
                "目前清理流程為空白。請在右側「盲測 AI 助理」對話欄輸入指令"
                "（例如：「加上去除前後空白」、「新增 IQR 1.5 離群值過濾」或「建立標準清理流程」）來新增步驟。"
            )
        else:
            valid_edit, edited_pipeline, remove_idx = render_pipeline_editors(
                pipeline, step_catalog, numeric_cols
            )
            if remove_idx is not None:
                trimmed = [
                    s for idx, s in enumerate(edited_pipeline) if idx != remove_idx
                ]
                if apply_pipeline(trimmed):
                    st.rerun()
            if st.button("套用參數變更", type="primary"):
                if valid_edit and apply_pipeline(edited_pipeline):
                    st.rerun()

        if raw_steps:
            st.subheader("檢視單一步驟輸出結果（僅限人類）")
            step_names = [str(s.get("step")) for s in raw_steps]
            selected_name = st.selectbox(
                "選擇要檢視的步驟",
                step_names,
                index=len(step_names) - 1,
                format_func=localize_step_name,
            )
            selected_step = next(
                s for s in raw_steps if str(s.get("step")) == selected_name
            )

            s1, s2, s3, s4 = st.columns(4)
            s1.metric("輸入筆數", selected_step.get("rows_before", 0))
            s2.metric("移除筆數", selected_step.get("rows_removed", 0))
            s3.metric("輸出筆數", selected_step.get("rows_after", 0))
            s4.metric("剩餘缺值儲存格", selected_step.get("missing_cells_after", 0))

            step_rows = step_summary_rows(selected_step)
            if step_rows:
                st.dataframe(step_rows, hide_index=True, use_container_width=True)

            steps_table = [
                {**row, "step": localize_step_name(str(row.get("step", "")))}
                for row in flowchart_rows(result)
            ]
            st.subheader("各步驟資料保留筆數")
            col_table, col_chart = st.columns(2)
            with col_table:
                st.dataframe(steps_table, hide_index=True, use_container_width=True)
            with col_chart:
                st.bar_chart(steps_table, x="step", y="rows_after")

        before_after = before_after_rows(result)
        st.subheader("清理前後數值統計比較")
        if before_after:
            st.dataframe(before_after, hide_index=True, use_container_width=True)
            mean_chart_rows = [
                row
                for row in before_after
                if row.get("mean_before") is not None
                and row.get("mean_after") is not None
            ]
            if mean_chart_rows:
                st.bar_chart(
                    mean_chart_rows, x="column", y=["mean_before", "mean_after"]
                )

        with st.expander("安全欄位結構（Schema Metadata）"):
            st.dataframe(
                metadata_rows(result), hide_index=True, use_container_width=True
            )

        with st.expander("後端原始 JSON 回應（僅限人類檢視）"):
            st.json(result)

if chat_col is not None:
    render_blind_ai_panel(chat_col, has_data=has_data)
