"""Independent right-hand docked Blind AI chat sidebar (Antigravity IDE style)."""

from __future__ import annotations

from typing import Any

import streamlit as st

from client import ai_bridge_url, backend_url, send
from planner import (
    DEFAULT_STEP_CATALOG,
    build_blind_ai_context,
    plan_offline,
    plan_with_bridge,
)

AI_MODES = ["內建盲測規劃器（即時）", "本機 Claude CLI Bridge"]

STUDIO_CSS = """
<style>
div[data-testid="stMainBlockContainer"] {
    padding-top: 1.5rem;
    padding-bottom: 1.5rem;
    padding-left: 1.75rem;
    padding-right: 1.25rem;
    max-width: 100%;
}
div[data-testid="stHorizontalBlock"]:has(.st-key-ai_chat_dock) {
    align-items: flex-start;
    overflow: visible !important;
}
div[data-testid="stColumn"]:has(.st-key-ai_chat_dock) {
    position: sticky;
    top: 4.25rem;
    align-self: flex-start;
    overflow: visible !important;
}
.st-key-ai_chat_dock {
    background-color: var(--secondary-background-color, #f8fafc);
    border: 1px solid rgba(148, 163, 184, 0.35);
    border-radius: 14px;
    padding: 0.75rem 0.85rem;
    box-shadow: 0 4px 16px rgba(15, 23, 42, 0.06);
}
.st-key-ai_chat_messages {
    height: calc(100vh - 255px) !important;
    min-height: 300px !important;
    max-height: 760px !important;
    overflow-y: auto !important;
    padding-right: 0.25rem;
}
.blind-ai-badge {
    display: inline-block;
    font-size: 0.72rem;
    font-weight: 600;
    color: #065f46;
    background-color: #d1fae5;
    border: 1px solid #a7f3d0;
    border-radius: 999px;
    padding: 2px 8px;
    margin-left: 6px;
    vertical-align: middle;
}
</style>
"""


def inject_studio_css() -> None:
    """Inject layout CSS so the right AI chat dock remains sticky and independently scrollable."""
    st.markdown(STUDIO_CSS, unsafe_allow_html=True)


def studio_columns() -> tuple[Any, Any | None]:
    """Initialize chat session state and split the workspace into main canvas + optional right AI dock."""
    inject_studio_css()
    st.session_state.setdefault("ai_panel_open", True)
    st.session_state.setdefault("ai_mode", AI_MODES[0])
    st.session_state.setdefault("chat_history", [])
    st.session_state.setdefault("last_ai_context", None)

    if st.session_state["ai_panel_open"]:
        return st.columns([1.9, 1.0], gap="medium")
    return st.container(), None


def render_reopen_chat_button() -> None:
    """Render a button to restore the right AI chat dock when collapsed."""
    if not st.session_state.get("ai_panel_open", True):
        if st.button("💬 開啟 AI 對話欄", key="reopen_ai_chat_btn", use_container_width=True):
            st.session_state["ai_panel_open"] = True
            st.rerun()


def apply_pipeline(new_pipeline: list[dict[str, Any]]) -> bool:
    """Execute new_pipeline against the isolated CSV inside the backend container."""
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


def handle_ai_prompt(user_prompt: str) -> None:
    """Build blind context (0 raw rows, 0 outputs), get AI plan, and execute in backend."""
    result = st.session_state["result"]
    metadata = result.get("metadata") or {}
    pipeline = st.session_state.get("pipeline") or []
    step_catalog = st.session_state.get("step_catalog") or DEFAULT_STEP_CATALOG
    mode = st.session_state.get("ai_mode", AI_MODES[0])

    blind_context = build_blind_ai_context(metadata, pipeline, step_catalog, user_prompt)
    st.session_state["last_ai_context"] = blind_context
    st.session_state.setdefault("chat_history", []).append(
        {"role": "user", "content": user_prompt}
    )

    if mode == "本機 Claude CLI Bridge":
        ok, reply, new_pipeline = plan_with_bridge(ai_bridge_url(), blind_context)
        if not ok or new_pipeline is None:
            st.session_state["chat_history"].append(
                {"role": "assistant", "content": reply}
            )
            return
    else:
        reply, new_pipeline = plan_offline(blind_context)

    if apply_pipeline(new_pipeline):
        st.session_state["chat_history"].append(
            {
                "role": "assistant",
                "content": reply,
                "step_count": len(new_pipeline),
            }
        )


def _render_quick_commands(has_data: bool) -> None:
    """Render compact quick-command buttons inside a header popover."""
    if not has_data:
        st.info("請先在左側匯入 CSV 檔案並開啟空白流程圖，即可使用快捷步驟指令。")
        return

    quick_items = [
        ("+ 清除前後空白", "加上去除前後空白步驟"),
        ("+ 去除重複列", "加上去除重複列步驟"),
        ("+ 缺失比例過濾 (0.5)", "加上缺失比例過濾 0.5"),
        ("+ 移除負數", "加上移除負數步驟"),
        ("+ IQR 離群值 (1.5)", "加上 IQR 1.5 離群值過濾"),
        ("清空全部步驟", "清空全部步驟"),
    ]
    for label, prompt in quick_items:
        if st.button(label, key=f"quick_{prompt}", use_container_width=True):
            handle_ai_prompt(prompt)
            st.rerun()


def _render_settings_popover() -> None:
    """Render planner mode switch and strict privacy-shield payload inspector."""
    st.radio("AI 規劃模式", AI_MODES, key="ai_mode")
    st.caption(
        "隱私隔離保護：AI 僅接收欄位名稱、型別與流程 JSON，完全看不到原始 CSV 或統計輸出。"
    )
    last_ctx = st.session_state.get("last_ai_context")
    if last_ctx:
        st.markdown("**最近一次傳送給 AI 的實際 JSON：**")
        st.json(last_ctx)


def _render_chat_feed(has_data: bool) -> None:
    """Render scrollable message feed (independent of left canvas)."""
    history = st.session_state.get("chat_history") or []
    with st.container(height=480, border=False, key="ai_chat_messages", autoscroll=True):
        if not history:
            with st.chat_message("assistant"):
                if not has_data:
                    st.markdown(
                        "您好！我是盲測資料清理 AI 助理。請先在左側匯入 CSV 檔案並開啟空白流程圖；"
                        "載入後我只會看到欄位名稱（0 筆原始資料），隨時陪您一步步建立清理流程。"
                    )
                else:
                    st.markdown(
                        "已讀取欄位結構（0 筆原始資料暴露）。請直接告訴我要新增或調整哪些清理步驟，"
                        "或點選下方範例開始："
                    )
                    starters = [
                        ("清除前後空白與重複列", "清除前後空白與重複列"),
                        ("移除負數並做 IQR 1.5 離群值過濾", "加上移除負數並做 IQR 1.5 離群值過濾"),
                        ("建立標準 5 步驟清理流程", "建立標準清理流程"),
                    ]
                    for label, prompt in starters:
                        if st.button(label, key=f"starter_{label}", use_container_width=True):
                            handle_ai_prompt(prompt)
                            st.rerun()
        else:
            for msg in history:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])
                    if msg["role"] == "assistant" and "step_count" in msg:
                        st.caption(f"目前流程：{msg['step_count']} 個步驟")


def render_blind_ai_panel(chat_col: Any, *, has_data: bool) -> None:
    """Render the complete independent right-hand AI chat sidebar inside chat_col."""
    with chat_col:
        with st.container(key="ai_chat_dock", border=False):
            hdr_title, hdr_tools = st.columns([3.2, 2.4], vertical_alignment="center")
            with hdr_title:
                st.markdown(
                    "**盲測 AI 助理**<span class='blind-ai-badge'>🔒 0 原始資料</span>",
                    unsafe_allow_html=True,
                )
            with hdr_tools:
                with st.container(horizontal=True, horizontal_alignment="right", gap="small"):
                    with st.popover("⚡", help="快捷指令"):
                        _render_quick_commands(has_data)
                    with st.popover("⚙️", help="AI 模式與隱私檢查"):
                        _render_settings_popover()
                    if st.button("🗑️", key="clear_ai_chat_btn", help="清除對話紀錄"):
                        st.session_state["chat_history"] = []
                        st.rerun()
                    if st.button("✕", key="close_ai_chat_btn", help="收合 AI 對話欄"):
                        st.session_state["ai_panel_open"] = False
                        st.rerun()

            _render_chat_feed(has_data)

            placeholder = (
                "請輸入指令，例如：加上去除前後空白與重複列..."
                if has_data
                else "請先在左側匯入 CSV 檔案..."
            )
            user_msg = st.chat_input(
                placeholder,
                key="blind_ai_chat_input",
                disabled=not has_data,
            )
            if user_msg:
                handle_ai_prompt(user_msg)
                st.rerun()
