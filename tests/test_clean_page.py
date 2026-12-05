"""The 正式清理 page shows the cleaning flow before any CSV is uploaded."""

import streamlit as st
from streamlit.testing.v1 import AppTest

import client

STEPS = [
    {"title": "去除重複列", "description": "移除重複資料", "code": "def step_1(df): ..."},
    {"title": "移除負值", "description": "刪除負的金額", "code": "def step_2(df): ..."},
]


def _run_page(monkeypatch, schema_result):
    st.cache_data.clear()
    monkeypatch.setattr(client, "fetch_schema", lambda base_url: schema_result)
    page = AppTest.from_file("../views/clean.py", default_timeout=30)
    page.run()
    assert not page.exception
    return page


def test_flow_is_shown_before_upload(monkeypatch):
    """With no upload yet, the page lists the steps from GET /schema."""
    page = _run_page(
        monkeypatch,
        (True, {"dataset": {"required_columns": ["a", "b"]}, "pipeline_steps": STEPS}),
    )
    assert [h.value for h in page.subheader] == ["清理流程"]
    assert "上傳 CSV 並開始清理後" in page.caption[-1].value
    assert not page.info


def test_page_explains_when_the_flow_is_unavailable(monkeypatch):
    """A backend that is down or too old gives a message instead of a flowchart."""
    page = _run_page(monkeypatch, (False, "Could not connect"))
    assert not page.subheader
    assert "無法從後端讀取清理流程" in page.info[0].value
