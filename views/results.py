"""Results page: Blind AI sidebar + center empty-start SVG Flowchart + per-step output."""

from __future__ import annotations

from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from client import ai_bridge_url, backend_url, send
from planner import (
    DEFAULT_STEP_CATALOG,
    build_blind_ai_context,
    plan_offline,
    plan_with_bridge,
)
from transform import (
    before_after_rows,
    build_flowchart_svg,
    flowchart_rows,
    localize_step_name,
    metadata_rows,
    step_summary_rows,
)
from views.controls import render_pipeline_editors


def _apply_pipeline(new_pipeline: list[dict[str, Any]]) -> bool:
    """Execute new_pipeline against isolated CSV in backend and store result."""
    ok, updated = send(
        backend_url(),
        st.session_state.get("file_name", "uploaded.csv"),
        st.session_state["csv_bytes"],
        pipeline=new_pipeline,
    )
    if ok:
        st.session_state["pipeline"] = new_pipeline
        st.session_state["result"] = updated
        return True
    st.error(updated)
    return False


def _handle_ai_prompt(user_prompt: str, mode: str) -> None:
    """Build blind context (0 raw rows, 0 outputs), get AI plan, and execute in backend."""
    result = st.session_state["result"]
    metadata = result.get("metadata") or {}
    pipeline = st.session_state.get("pipeline") or []
    step_catalog = st.session_state.get("step_catalog") or DEFAULT_STEP_CATALOG

    blind_context = build_blind_ai_context(metadata, pipeline, step_catalog, user_prompt)
    st.session_state["last_ai_context"] = blind_context
    st.session_state["chat_history"].append({"role": "user", "content": user_prompt})

    if mode == "本機 Claude CLI Bridge":
        ok, reply, new_pipeline = plan_with_bridge(ai_bridge_url(), blind_context)
        if not ok or new_pipeline is None:
            st.session_state["chat_history"].append(
                {"role": "assistant", "content": reply}
            )
            return
    else:
        reply, new_pipeline = plan_offline(blind_context)

    if _apply_pipeline(new_pipeline):
        st.session_state["chat_history"].append(
            {"role": "assistant", "content": reply}
        )


st.title("盲測資料清理流程圖工作室")
if "result" not in st.session_state or "csv_bytes" not in st.session_state:
    st.info("請先在「匯入資料」頁面載入 CSV 檔案。")
    st.page_link(
        "views/import_page.py",
        label="前往匯入資料",
        icon=":material/upload_file:",
    )
    st.stop()

result = st.session_state["result"]
meta = result.get("metadata") or {}
step_catalog = st.session_state.get("step_catalog") or DEFAULT_STEP_CATALOG
pipeline = st.session_state.get("pipeline") or []
numeric_cols = [
    str(c.get("name"))
    for c in (meta.get("columns") or [])
    if c.get("role") == "numeric"
]

with st.sidebar:
    st.header("盲測 AI 助理")
    st.caption(
        "隱私隔離保護：AI 僅能看到欄位名稱與流程 JSON"
        "（0 筆原始資料、0 筆清理輸出）。"
    )
    ai_mode = st.radio(
        "AI 規劃模式",
        ["內建盲測規劃器（即時）", "本機 Claude CLI Bridge"],
        index=0,
    )

    st.caption("快捷指令：")
    q1, q2 = st.columns(2)
    if q1.button("+ 清除前後空白", use_container_width=True):
        _handle_ai_prompt("加上去除前後空白步驟", ai_mode)
        st.rerun()
    if q2.button("+ 去除重複列", use_container_width=True):
        _handle_ai_prompt("加上去除重複列步驟", ai_mode)
        st.rerun()
    q3, q4 = st.columns(2)
    if q3.button("+ 缺失比例過濾", use_container_width=True):
        _handle_ai_prompt("加上缺失比例過濾 0.5", ai_mode)
        st.rerun()
    if q4.button("+ 移除負數", use_container_width=True):
        _handle_ai_prompt("加上移除負數步驟", ai_mode)
        st.rerun()
    q5, q6 = st.columns(2)
    if q5.button("+ IQR 離群值", use_container_width=True):
        _handle_ai_prompt("加上 IQR 1.5 離群值過濾", ai_mode)
        st.rerun()
    if q6.button("清空全部步驟", use_container_width=True):
        _handle_ai_prompt("清空全部步驟", ai_mode)
        st.rerun()

    for msg in st.session_state.get("chat_history") or []:
        with st.chat_message(msg["role"]):
            st.write(msg["content"])

    user_msg = st.chat_input("請告訴盲測 AI 要新增或調整的步驟...")
    if user_msg:
        _handle_ai_prompt(user_msg, ai_mode)
        st.rerun()

    if st.session_state.get("last_ai_context"):
        with st.expander("檢視傳送給 AI 的實際內容（驗證隱私隔離）"):
            st.json(st.session_state["last_ai_context"])

st.caption(f"檔案：{st.session_state.get('file_name', 'uploaded.csv')}（僅限人類檢視）")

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
        "目前清理流程為空白。請在左側「盲測 AI 助理」輸入指令"
        "（例如：「加上去除前後空白」、「新增 IQR 1.5 離群值過濾」或「建立標準清理流程」）來新增步驟。"
    )
else:
    valid_edit, edited_pipeline, remove_idx = render_pipeline_editors(
        pipeline, step_catalog, numeric_cols
    )
    if remove_idx is not None:
        trimmed = [s for idx, s in enumerate(edited_pipeline) if idx != remove_idx]
        if _apply_pipeline(trimmed):
            st.rerun()
    if st.button("套用參數變更", type="primary"):
        if valid_edit and _apply_pipeline(edited_pipeline):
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
    selected_step = next(s for s in raw_steps if str(s.get("step")) == selected_name)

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
        if row.get("mean_before") is not None and row.get("mean_after") is not None
    ]
    if mean_chart_rows:
        st.bar_chart(mean_chart_rows, x="column", y=["mean_before", "mean_after"])

with st.expander("安全欄位結構（Schema Metadata）"):
    st.dataframe(metadata_rows(result), hide_index=True, use_container_width=True)

with st.expander("後端原始 JSON 回應（僅限人類檢視）"):
    st.json(result)
