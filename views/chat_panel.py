"""Minimalist independent right-hand AI chat sidebar with model selector and zero greetings."""

from __future__ import annotations

from typing import Any

import streamlit as st

from client import ai_bridge_url, backend_url, execute
from planner import (
    DEFAULT_STEP_CATALOG,
    MODEL_OPTIONS,
    build_blind_ai_context,
    plan_offline,
    plan_with_bridge,
)

MODEL_BY_LABEL = {item["label"]: item for item in MODEL_OPTIONS}
MODEL_LABELS = [item["label"] for item in MODEL_OPTIONS]

STUDIO_CSS = """
<style>
div[data-testid="stMainBlockContainer"] {
    padding-top: 4.75rem !important;
    padding-bottom: 1.25rem !important;
    padding-left: 1.5rem !important;
    padding-right: 1.25rem !important;
    max-width: 100%;
}
div[data-testid="stHorizontalBlock"]:has(.st-key-ai_chat_dock) {
    align-items: flex-start;
    overflow: visible !important;
}
div[data-testid="stColumn"]:has(.st-key-ai_chat_dock) {
    position: sticky;
    top: 4.75rem;
    align-self: flex-start;
    overflow: visible !important;
}
.st-key-ai_chat_dock {
    background-color: var(--secondary-background-color, #f8fafc);
    border: 1px solid rgba(148, 163, 184, 0.32);
    border-radius: 12px;
    padding: 0.7rem 0.8rem;
}
.st-key-ai_chat_messages {
    height: calc(100vh - 265px) !important;
    min-height: 260px !important;
    max-height: 760px !important;
    overflow-y: auto !important;
    padding-right: 0.2rem;
}
</style>
"""


def inject_studio_css() -> None:
    """Inject layout CSS so the right AI chat dock remains sticky and independently scrollable."""
    st.markdown(STUDIO_CSS, unsafe_allow_html=True)


def studio_columns() -> tuple[Any, Any | None]:
    """Initialize state and split page into minimalist main canvas + right AI chat sidebar."""
    inject_studio_css()
    st.session_state.setdefault("ai_panel_open", True)
    st.session_state.setdefault("selected_model_label", MODEL_LABELS[0])
    if st.session_state["selected_model_label"] not in MODEL_BY_LABEL:
        st.session_state["selected_model_label"] = MODEL_LABELS[0]
    st.session_state.setdefault("chat_history", [])
    st.session_state.setdefault("last_ai_context", None)
    st.session_state.setdefault("last_output", None)

    if st.session_state["ai_panel_open"]:
        return st.columns([1.9, 1.0], gap="medium")
    return st.container(), None


def render_reopen_chat_button() -> None:
    """Render a minimal reopen button when the right AI chat dock is collapsed."""
    if not st.session_state.get("ai_panel_open", True):
        if st.button("💬 AI", key="reopen_ai_chat_btn", use_container_width=True):
            st.session_state["ai_panel_open"] = True
            st.rerun()


def handle_ai_prompt(user_prompt: str) -> None:
    """Run AI planner (flowchart +/or data command) without exposing raw CSV or outputs."""
    result = st.session_state["result"]
    metadata = result.get("metadata") or {}
    pipeline = st.session_state.get("pipeline") or []
    step_catalog = st.session_state.get("step_catalog") or DEFAULT_STEP_CATALOG
    model_spec = MODEL_BY_LABEL[
        st.session_state.get("selected_model_label", MODEL_LABELS[0])
    ]

    blind_context = build_blind_ai_context(metadata, pipeline, step_catalog, user_prompt)
    st.session_state["last_ai_context"] = blind_context
    st.session_state.setdefault("chat_history", []).append(
        {"role": "user", "content": user_prompt}
    )

    if model_spec["provider"] == "claude":
        ok, reply, new_pipeline, command = plan_with_bridge(
            ai_bridge_url(),
            blind_context,
            model=model_spec["model"],
        )
        if not ok or new_pipeline is None:
            st.session_state["chat_history"].append(
                {"role": "assistant", "content": reply}
            )
            return
    else:
        reply, new_pipeline, command = plan_offline(blind_context)

    ok_exec, body = execute(
        backend_url(),
        st.session_state.get("file_name", "uploaded.csv"),
        st.session_state["csv_bytes"],
        pipeline=new_pipeline,
        code=command["code"] if command else None,
        max_rows=200,
    )
    if not ok_exec or not isinstance(body, dict):
        st.session_state["chat_history"].append(
            {"role": "assistant", "content": f"執行失敗：{body}"}
        )
        return

    st.session_state["pipeline"] = new_pipeline
    st.session_state["result"] = body["analysis"]
    st.session_state["cleaned_preview"] = body.get("cleaned_preview")

    execution = body.get("execution")
    if command is not None and execution is not None:
        st.session_state["last_output"] = {
            "kind": "command",
            "label": command["label"],
            "execution": execution,
        }
    else:
        st.session_state["last_output"] = {
            "kind": "pipeline",
            "label": "清理後資料輸出",
        }

    st.session_state["chat_history"].append(
        {"role": "assistant", "content": reply}
    )


def render_blind_ai_panel(chat_col: Any, *, has_data: bool) -> None:
    """Render minimalist right-hand AI chat dock (no greetings, no quick-command buttons)."""
    with chat_col:
        with st.container(key="ai_chat_dock", border=False):
            hdr_left, hdr_right = st.columns([3.2, 1.3], vertical_alignment="center")
            with hdr_left:
                st.selectbox(
                    "AI 模型",
                    MODEL_LABELS,
                    key="selected_model_label",
                    label_visibility="collapsed",
                )
            with hdr_right:
                with st.container(horizontal=True, horizontal_alignment="right", gap="small"):
                    if st.button("🗑️", key="clear_ai_chat_btn", help="清除對話"):
                        st.session_state["chat_history"] = []
                        st.rerun()
                    if st.button("✕", key="close_ai_chat_btn", help="收合對話視窗"):
                        st.session_state["ai_panel_open"] = False
                        st.rerun()

            history = st.session_state.get("chat_history") or []
            with st.container(
                height=490,
                border=False,
                key="ai_chat_messages",
                autoscroll=True,
            ):
                for msg in history:
                    with st.chat_message(msg["role"]):
                        st.markdown(msg["content"])

            placeholder = (
                "輸入流程圖或資料指令..."
                if has_data
                else "請先至「資料檢視」匯入資料..."
            )
            user_msg = st.chat_input(
                placeholder,
                key="blind_ai_chat_input",
                disabled=not has_data,
            )
            if user_msg:
                handle_ai_prompt(user_msg)
                st.rerun()
