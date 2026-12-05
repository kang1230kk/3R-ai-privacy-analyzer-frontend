"""Clean page: upload a CSV, send it to POST /predict, and show the results.

This page only displays what the backend returns. All cleaning happens in the
backend package, so the page, the CLI, and the API give the same answer.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from client import backend_url, fetch_schema, send
from transform import group_summary_rows, group_totals
from views.flowchart import render_interactive_flowchart

FALLBACK_COLUMNS = [
    "department",
    "region",
    "age",
    "bmi",
    "stay_days",
    "billing_amount",
]


@st.cache_data(ttl=60, show_spinner=False)
def _expected_columns(base_url: str) -> list[str]:
    """Read the expected input columns from GET /schema, with a fixed fallback."""
    ok, body = fetch_schema(base_url)
    if ok and isinstance(body, dict):
        columns = (body.get("dataset") or {}).get("required_columns")
        if columns:
            return [str(col) for col in columns]
    return FALLBACK_COLUMNS


def _render_result(result: dict) -> None:
    """Show metrics, the result table, a bar chart, and the step flowchart."""
    meta = result.get("metadata") or {}
    m1, m2, m3 = st.columns(3)
    m1.metric("清理前筆數", meta.get("n_rows_before"))
    m2.metric("清理後筆數", meta.get("n_rows_after"))
    m3.metric("刪除筆數", meta.get("total_rows_removed"))

    summary = result.get("group_summary") or {}
    group_column = summary.get("group_column") or "group"
    value_column = summary.get("value_column") or "value"

    st.subheader(f"各 {group_column} 的 {value_column} 摘要")
    st.caption("缺值不會被當成 0：沒有值的列計入「缺值筆數」，統計值留白。")
    st.dataframe(
        pd.DataFrame(group_summary_rows(result)),
        hide_index=True,
        use_container_width=True,
    )

    totals = group_totals(result)
    if totals:
        st.subheader(f"各 {group_column} 的 {value_column} 總和")
        st.bar_chart(pd.DataFrame(totals), x=group_column, y="總和")

    steps = result.get("flowchart_steps") or []
    if steps:
        st.subheader("清理流程")
        full_script = "\n\n".join(
            str(step.get("code") or "") for step in steps if step.get("code")
        )
        render_interactive_flowchart(steps, full_script)


st.title("正式清理")
st.markdown(
    "上傳醫院帳單 CSV。後端會用已定稿的清理流程清理資料（每一步刪了幾筆，"
    "見下方「清理流程」），再列出各科別的帳單筆數、總和、平均與中位數。"
    "缺值不會被當成 0，而是計入「缺值筆數」。"
)

address = backend_url()
st.caption("CSV 需要這些欄位（順序不限）：" + "、".join(_expected_columns(address)))

upload = st.file_uploader("選擇 CSV 檔案", type=["csv"], key="clean_upload")
if st.button("開始清理", type="primary", disabled=upload is None) and upload:
    with st.spinner("後端清理中..."):
        ok, body = send(address, upload.name, upload.getvalue())
    if ok and isinstance(body, dict):
        st.session_state["clean_result"] = body
        st.session_state["clean_file_name"] = upload.name
        st.session_state.pop("clean_error", None)
    else:
        st.session_state.pop("clean_result", None)
        st.session_state["clean_error"] = str(body)

if st.session_state.get("clean_error"):
    st.error(st.session_state["clean_error"])
elif st.session_state.get("clean_result"):
    st.caption(f"檔案：{st.session_state.get('clean_file_name', '')}")
    _render_result(st.session_state["clean_result"])
