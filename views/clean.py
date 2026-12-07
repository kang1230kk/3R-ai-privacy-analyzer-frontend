"""Clean page: upload a CSV, send it to POST /predict, and show the results.

This page only displays what the backend returns. All cleaning happens in the
backend package, so the page, the CLI, and the API give the same answer.
Before any upload, it shows the cleaning flow from GET /schema; after
cleaning, it offers the cleaned rows from POST /clean-csv as a download.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from client import backend_url, download_cleaned_csv, fetch_schema, send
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


# 讀取後端 GET /schema（快取 60 秒），連不上就回傳空 dict。
@st.cache_data(ttl=60, show_spinner=False)
def _schema(base_url: str) -> dict:
    """Read GET /schema; an empty dict if the backend cannot be reached."""
    ok, body = fetch_schema(base_url)
    return body if ok and isinstance(body, dict) else {}


# 取出 CSV 需要的欄位，讀不到就用預設清單。
def _expected_columns(schema: dict) -> list[str]:
    """The expected input columns from GET /schema, with a fixed fallback."""
    columns = (schema.get("dataset") or {}).get("required_columns")
    return [str(col) for col in columns] if columns else FALLBACK_COLUMNS


# 上傳前要顯示的清理流程：輸入框加上每個步驟（沒有筆數）。
def _planned_steps(schema: dict) -> list[dict]:
    """The cleaning flow before any upload: the input box, then each step, no counts."""
    steps = schema.get("pipeline_steps") or []
    if not steps:
        return []
    first = {
        "title": "原始資料輸入",
        "description": "上傳的 CSV 需要這些欄位（順序不限）："
        + "、".join(_expected_columns(schema)),
    }
    return [first] + [dict(step) for step in steps]


# 畫出「清理流程」標題、說明和流程圖。
def _render_flowchart(steps: list[dict], caption: str) -> None:
    """Show the step flowchart with the full script."""
    st.subheader("清理流程")
    st.caption(caption)
    full_script = "\n\n".join(
        str(step.get("code") or "") for step in steps if step.get("code")
    )
    render_interactive_flowchart(steps, full_script)


# 顯示「下載清理後的資料」按鈕，取不到資料時顯示警告。
def _render_download() -> None:
    """Offer the cleaned rows from POST /clean-csv as a CSV download."""
    data = st.session_state.get("clean_download")
    if isinstance(data, bytes):
        st.download_button(
            "下載清理後的資料（CSV）",
            data=data,
            file_name=st.session_state.get("clean_download_name", "cleaned.csv"),
            mime="text/csv",
            icon=":material/download:",
        )
    elif data:
        st.warning(str(data))


# 顯示清理結果：筆數指標、科別摘要表、總和長條圖。
def _render_result(result: dict) -> None:
    """Show metrics, the result table, and a bar chart."""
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


st.title("正式清理")
st.markdown(
    "上傳醫院帳單 CSV。後端會用已定稿的清理流程清理資料（每一步刪了幾筆，"
    "見下方「清理流程」），再列出各科別的帳單筆數、總和、平均與中位數。"
    "缺值不會被當成 0，而是計入「缺值筆數」。"
)

address = backend_url()
schema = _schema(address)
st.caption("CSV 需要這些欄位（順序不限）：" + "、".join(_expected_columns(schema)))

upload = st.file_uploader("選擇 CSV 檔案", type=["csv"], key="clean_upload")
if st.button("開始清理", type="primary", disabled=upload is None) and upload:
    with st.spinner("後端清理中..."):
        ok, body = send(address, upload.name, upload.getvalue())
        if ok and isinstance(body, dict):
            _, cleaned, download_name = download_cleaned_csv(
                address, upload.name, upload.getvalue()
            )
    if ok and isinstance(body, dict):
        st.session_state["clean_result"] = body
        st.session_state["clean_file_name"] = upload.name
        st.session_state["clean_download"] = cleaned
        st.session_state["clean_download_name"] = download_name
        st.session_state.pop("clean_error", None)
    else:
        for key in ("clean_result", "clean_download", "clean_download_name"):
            st.session_state.pop(key, None)
        st.session_state["clean_error"] = str(body)

result = st.session_state.get("clean_result")
if st.session_state.get("clean_error"):
    st.error(st.session_state["clean_error"])
elif result:
    st.caption(f"檔案：{st.session_state.get('clean_file_name', '')}")
    _render_download()
    _render_result(result)

ran_steps = (result or {}).get("flowchart_steps") or []
if ran_steps and not st.session_state.get("clean_error"):
    _render_flowchart(ran_steps, "每一步實際刪了幾筆。點「原始程式碼」可展開每一步的程式。")
else:
    planned = _planned_steps(schema)
    if planned:
        _render_flowchart(
            planned,
            "後端會依序執行這些步驟。上傳 CSV 並開始清理後，會顯示每一步刪了幾筆。",
        )
    else:
        st.info("無法從後端讀取清理流程。請確認後端已啟動，且版本支援 GET /schema 的 pipeline_steps。")
