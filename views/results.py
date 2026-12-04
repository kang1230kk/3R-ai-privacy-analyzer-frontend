"""Main studio page: strictly minimalist Flowchart + Output window + AI Chat sidebar."""

from __future__ import annotations

import base64
from datetime import datetime
from pathlib import Path

import streamlit as st

from client import ai_bridge_url, fetch_github_repos, push_to_github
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

_CUSTOM_REPO_OPTION = "手動輸入其他 Repository..."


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


@st.dialog("Push 清理程式碼至 GitHub")
def _github_push_dialog(full_script: str, pipeline: list[dict]) -> None:
    """Modal dialog to push the end-to-end cleaning script to GitHub (0 raw data)."""
    if "gh_repos_cache" not in st.session_state:
        with st.spinner("正在讀取 GitHub 儲存庫清單..."):
            ok, data = fetch_github_repos(ai_bridge_url())
        if ok and isinstance(data, dict):
            st.session_state["gh_repos_cache"] = data.get("repos") or []
            st.session_state["gh_repos_error"] = None
        else:
            st.session_state["gh_repos_cache"] = []
            st.session_state["gh_repos_error"] = str(data)

    repos: list[dict] = st.session_state.get("gh_repos_cache") or []
    repos_err = st.session_state.get("gh_repos_error")
    if repos_err:
        st.warning(repos_err)

    repo_by_name = {r["name"]: r for r in repos if r.get("name")}
    repo_names = list(repo_by_name.keys())
    options = [*repo_names, _CUSTOM_REPO_OPTION]

    selected_opt = st.selectbox("目標 Repository", options=options, index=0)
    if selected_opt == _CUSTOM_REPO_OPTION:
        target_repo = st.text_input(
            "Repository 名稱",
            placeholder="owner/repo-name",
        ).strip()
        default_branch = "main"
    else:
        target_repo = selected_opt
        default_branch = str(repo_by_name[selected_opt].get("default_branch") or "main")

    push_mode = st.radio(
        "推送方式",
        ["建立新分支（可開 PR）", f"直接推送至預設分支（{default_branch}）"],
        horizontal=True,
    )
    is_new_branch = push_mode.startswith("建立新分支")
    if is_new_branch:
        branch = st.text_input(
            "新分支名稱",
            value="feat/data-cleaning-pipeline",
            help=f"系統會自動從 `{default_branch}` 建立此新分支並推送程式碼。",
        ).strip()
        st.caption(f"將自動從 `{default_branch}` 開立新分支 `{branch or '...'}`")
    else:
        branch = default_branch

    file_path = st.text_input(
        "檔案路徑（.py）",
        value="clean_data.py",
        help="相對於 Repository 根目錄的路徑，例如 clean_data.py 或 pipelines/clean_data.py。",
    ).strip()
    commit_message = st.text_input(
        "Commit 訊息",
        value="feat: update data cleaning pipeline",
    ).strip()

    opt_l, opt_r = st.columns(2)
    include_json = opt_l.checkbox(
        "同時推送流程規格檔 (.json)",
        value=False,
        help="額外推送一份結構化 .pipeline.json，紀錄每一步驟名稱、說明與程式碼，方便未來還原流程圖。",
    )
    can_pr = bool(branch) and branch != default_branch
    create_pr = opt_r.checkbox(
        "自動建立 Pull Request",
        value=is_new_branch,
        disabled=not can_pr,
        help="選擇「建立新分支」且分支名稱不同於預設分支時，推送後自動建立 PR。",
    )

    with st.expander("檢視即將推送的程式碼", expanded=False):
        st.code(full_script, language="python")
    st.caption("🔒 隱私保護：僅推送上述清理程式碼，絕不上傳任何原始資料或輸出結果。")

    btn_l, btn_r = st.columns([3, 1])
    if btn_r.button("重新整理", use_container_width=True):
        st.session_state.pop("gh_repos_cache", None)
        st.session_state.pop("gh_repos_error", None)
        st.rerun()

    if btn_l.button(
        "確認 Push 至 GitHub",
        type="primary",
        disabled=not (target_repo and branch and file_path),
        use_container_width=True,
    ):
        with st.spinner("正在推送至 GitHub..."):
            ok, resp = push_to_github(
                ai_bridge_url(),
                repo=target_repo,
                branch=branch,
                file_path=file_path,
                commit_message=commit_message or "feat: update data cleaning pipeline",
                script=full_script,
                pipeline=pipeline,
                include_pipeline_json=include_json,
                create_pr=create_pr and can_pr,
            )
        if ok and isinstance(resp, dict):
            st.success(f"已成功推送 `{resp.get('file_path')}` 至 `{resp.get('repo')}`（分支 `{resp.get('branch')}`）！")
            links: list[str] = []
            if resp.get("file_url"):
                links.append(f"[檢視程式碼檔案]({resp['file_url']})")
            if resp.get("commit_url"):
                links.append(f"[檢視 Commit]({resp['commit_url']})")
            if resp.get("json_file_url"):
                links.append(f"[檢視規格檔]({resp['json_file_url']})")
            if resp.get("pr_url"):
                links.append(f"[檢視 Pull Request]({resp['pr_url']})")
            if links:
                st.markdown(" ｜ ".join(links))
        else:
            st.error(str(resp))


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
                "Push 至 GitHub",
                key="open_github_push_btn",
                icon=":material/cloud_upload:",
                disabled=not (has_data and len(pipeline) > 0),
                use_container_width=True,
            ):
                _github_push_dialog(full_script, pipeline)
        if top_ai is not None:
            with top_ai:
                render_reopen_chat_button()

        if not has_data:
            st.caption("尚未匯入資料，請先至上方「資料檢視」匯入 CSV。")
            return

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
