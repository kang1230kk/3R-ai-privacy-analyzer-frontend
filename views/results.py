"""Main studio page: strictly minimalist Flowchart + Output window + AI Chat sidebar."""

from __future__ import annotations

import base64
import io
import json
import re
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import streamlit as st

from client import ai_bridge_url, backend_url, export_pipeline, open_pipeline_pr, pipeline_repo
from planner import build_end_to_end_script
from session_store import (
    apply_snapshot_to_session_state,
    delete_session,
    list_sessions,
    load_session,
    parse_snapshot_bytes,
    save_session,
    serialize_snapshot_bytes,
    snapshot_from_session_state,
)
from views.chat_panel import (
    render_blind_ai_panel,
    render_reopen_chat_button,
    studio_columns,
)
from views.flowchart import render_interactive_flowchart

# 工作階段管理對話框：存檔、讀取、刪除、匯出、匯入。
@st.dialog("工作階段管理")
def _session_manager_dialog(has_data: bool) -> None:
    """Modal dialog to save, load, delete, export, or import full studio sessions."""
    tab_save, tab_load = st.tabs(["儲存目前進度", "載入已儲存工作階段"])

    with tab_save:
        if not has_data:
            st.caption("尚未匯入資料。請先至「資料檢視」匯入 CSV，或切換至「載入已儲存工作階段」還原紀錄。")
        else:
            file_name = str(st.session_state.get("file_name") or "data.csv")
            steps_cnt = len(st.session_state.get("pipeline") or [])
            msgs_cnt = len(st.session_state.get("chat_history") or [])
            has_out = st.session_state.get("last_output") is not None
            st.caption(
                f"將完整保存：流程圖（{steps_cnt} 步驟）、對話紀錄（{msgs_cnt} 則）、"
                f"Output 視窗（{'含輸出' if has_out else '尚無輸出'}）與資料集（{file_name}）。"
            )
            default_name = f"{Path(file_name).stem} · {datetime.now().strftime('%m-%d %H:%M')}"
            sess_name = st.text_input("工作階段名稱", value=default_name).strip()

            col_s, col_d = st.columns(2)
            if col_s.button(
                "儲存工作階段",
                type="primary",
                icon=":material/save:",
                use_container_width=True,
            ):
                try:
                    saved = save_session(sess_name or default_name, st.session_state)
                    st.success(f"已儲存工作階段「{saved['name']}」！")
                except Exception as error:  # noqa: BLE001
                    st.error(f"儲存失敗：{error}")

            try:
                snap = snapshot_from_session_state(
                    st.session_state, sess_name or default_name
                )
                snap_bytes = serialize_snapshot_bytes(snap)
                dl_name = f"{snap['id']}.json"
                col_d.download_button(
                    "下載備份檔 (.json)",
                    data=snap_bytes,
                    file_name=dl_name,
                    mime="application/json",
                    icon=":material/download:",
                    use_container_width=True,
                )
            except Exception:  # noqa: BLE001
                pass

            st.caption("🔒 所有工作階段僅儲存於你的本機資料夾，絕不會傳送給 AI 或上傳至雲端。")

    with tab_load:
        saved_items = list_sessions()
        if not saved_items:
            st.caption("目前尚無已儲存的本機工作階段。")
        else:
            for item in saved_items:
                with st.container(border=True):
                    info_col, act_l, act_r = st.columns(
                        [3.2, 1.0, 0.9], vertical_alignment="center"
                    )
                    out_tag = " · 含 Output" if item.get("has_output") else ""
                    info_col.markdown(f"**{item['name']}**")
                    info_col.caption(
                        f"{item['saved_at']} ｜ {item['file_name']} ｜ "
                        f"{item['steps_count']} 步驟 · {item['messages_count']} 則對話{out_tag}"
                    )
                    if act_l.button(
                        "載入",
                        key=f"load_sess_{item['id']}",
                        type="primary",
                        use_container_width=True,
                    ):
                        try:
                            snap = load_session(item["id"])
                            apply_snapshot_to_session_state(st.session_state, snap)
                            st.rerun()
                        except Exception as error:  # noqa: BLE001
                            st.error(f"載入失敗：{error}")
                    if act_r.button(
                        "刪除",
                        key=f"del_sess_{item['id']}",
                        use_container_width=True,
                    ):
                        delete_session(item["id"])
                        st.rerun()

        st.divider()
        uploaded = st.file_uploader(
            "或從本機匯入工作階段檔（.json）",
            type=["json"],
            key="import_session_json_uploader",
        )
        if (
            st.button(
                "從檔案還原工作階段",
                disabled=uploaded is None,
                use_container_width=True,
            )
            and uploaded is not None
        ):
            try:
                snap = parse_snapshot_bytes(uploaded.getvalue())
                apply_snapshot_to_session_state(st.session_state, snap)
                st.rerun()
            except Exception as error:  # noqa: BLE001
                st.error(str(error))


# 回傳偏好選項在清單中的位置，找不到就選第一個。
def _pick_index(options: list[str], preferred: str) -> int:
    return options.index(preferred) if preferred in options else 0


# 依檔名和日期產生預設的 PR 分支名稱。
def _default_branch_name(file_name: str) -> str:
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", Path(file_name).stem).strip("-.") or "data"
    return f"pipeline/{date.today().isoformat()}-{stem.lower()}"


# 定稿並開 PR：預覽 /export 產生的程式碼，再透過 bridge 開 PR。
@st.dialog("定稿清理流程並開 PR", width="large")
def _finalize_pipeline_dialog(pipeline: list[dict]) -> None:
    """Turn the studio pipeline into package code and propose it as a pull request.

    The backend's /export checks the steps on the current CSV and generates the
    files; the bridge commits them unchanged and opens a PR. No data rows are
    sent to GitHub.
    """
    csv_bytes = st.session_state["csv_bytes"]
    file_name = str(st.session_state.get("file_name") or "data.csv")
    frame = pd.read_csv(io.BytesIO(csv_bytes), nrows=1000)
    columns = [str(col) for col in frame.columns]
    numeric = [str(col) for col in frame.select_dtypes("number").columns]
    repo = pipeline_repo()

    st.caption(
        f"把目前 {len(pipeline)} 個步驟寫成 backend 套件的程式碼，並在 `{repo}` 開一個 PR。"
        "組員審查、CI 通過並 merge 後，正式清理頁面才會使用新流程。"
    )
    left, right = st.columns(2)
    group_column = left.selectbox(
        "分組欄位",
        columns,
        index=_pick_index(columns, "department"),
        help="結果表依這個欄位分組。",
    )
    if not numeric:
        st.error("目前資料沒有數值欄位，無法選擇統計欄位。")
        return
    value_column = right.selectbox(
        "統計欄位",
        numeric,
        index=_pick_index(numeric, "billing_amount"),
        help="結果表統計這個欄位的總和、平均、中位數等。",
    )
    branch = st.text_input("分支名稱", value=_default_branch_name(file_name)).strip()
    commit_message = st.text_input(
        "Commit 訊息", value="feat: update cleaning pipeline from studio"
    ).strip()

    # The preview belongs to the exact choices it was made from.
    request_key = json.dumps([pipeline, group_column, value_column], ensure_ascii=False)
    if st.session_state.get("export_request") != request_key:
        st.session_state["export_request"] = request_key
        st.session_state["export_files"] = None
        st.session_state["export_error"] = None

    if st.button("預覽產生的程式碼", icon=":material/preview:"):
        with st.spinner("後端正在檢查步驟並產生程式碼..."):
            ok, body = export_pipeline(
                backend_url(), file_name, csv_bytes, pipeline, group_column, value_column
            )
        st.session_state["export_files"] = body["files"] if ok else None
        st.session_state["export_error"] = None if ok else str(body)

    if st.session_state.get("export_error"):
        st.error(st.session_state["export_error"])
    files = st.session_state.get("export_files")
    if not files:
        return

    tabs = st.tabs([item["path"].rsplit("/", 1)[-1] for item in files])
    for tab, item in zip(tabs, files):
        with tab:
            language = "json" if item["path"].endswith(".json") else "python"
            st.caption(item["path"])
            st.code(item["content"], language=language)
    st.caption("🔒 隱私保護：PR 只包含上面這些程式碼與欄位名稱，不含任何資料列。")

    if branch in {"main", "master"}:
        st.error("分支名稱不能是 main 或 master。")
    if st.button(
        "開 PR",
        type="primary",
        icon=":material/merge:",
        disabled=not branch or branch in {"main", "master"},
        use_container_width=True,
    ):
        with st.spinner("正在建立分支、commit 並開 PR..."):
            ok, resp = open_pipeline_pr(
                ai_bridge_url(),
                repo=repo,
                branch=branch,
                commit_message=commit_message,
                files=files,
            )
        if ok and isinstance(resp, dict):
            st.success(f"已開 PR：{resp.get('pr_url')}")
            st.markdown(
                f"[檢視 Pull Request]({resp.get('pr_url')}) ｜ [檢視 Commit]({resp.get('commit_url')})"
            )
            st.info(
                "請組員審查後再 merge；merge 後在 backend 執行 `git pull` 與 `docker compose up --build`，"
                "正式清理頁面才會用到新流程。"
            )
        else:
            st.error(str(resp))


# 畫出工作室的流程圖視窗。
def _render_flowchart_window(has_data: bool) -> None:
    """Render the interactive AI-described Flowchart window inside a bordered card."""
    pipeline = st.session_state.get("pipeline") or []
    result = st.session_state.get("result") or {}
    raw_steps = result.get("flowchart_steps") or []
    full_script = build_end_to_end_script(raw_steps, pipeline) if has_data else ""

    with st.container(border=True):
        panel_closed = not st.session_state.get("ai_panel_open", True)
        if panel_closed:
            top_l, top_sess, top_gh, top_ai = st.columns(
                [3.1, 1.15, 1.4, 0.85], vertical_alignment="center"
            )
        else:
            top_l, top_sess, top_gh = st.columns(
                [3.4, 1.2, 1.4], vertical_alignment="center"
            )
            top_ai = None

        top_l.markdown("**清理流程圖**")
        with top_sess:
            if st.button(
                "工作階段",
                key="open_session_manager_btn",
                icon=":material/bookmarks:",
                use_container_width=True,
            ):
                _session_manager_dialog(has_data)
        with top_gh:
            if st.button(
                "定稿並開 PR",
                key="open_finalize_pipeline_btn",
                icon=":material/merge:",
                disabled=not (has_data and len(pipeline) > 0),
                use_container_width=True,
            ):
                _finalize_pipeline_dialog(pipeline)
        if top_ai is not None:
            with top_ai:
                render_reopen_chat_button()

        if not has_data:
            st.caption("尚未匯入資料，請先至上方「資料檢視」匯入 CSV。")
            return

        render_interactive_flowchart(raw_steps, full_script)


# 畫出 Output 視窗，顯示資料指令的執行結果（只給人看）。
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
                images = ex.get("images") or []
                for img_b64 in images:
                    try:
                        st.image(base64.b64decode(img_b64), use_container_width=True)
                    except Exception:  # noqa: BLE001
                        st.warning("圖片解碼失敗")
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
                elif result_type != "image" and not images and not ex.get("stdout"):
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
