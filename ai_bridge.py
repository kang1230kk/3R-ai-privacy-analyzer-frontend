"""Host-side blind AI CLI bridge for the Streamlit chat room.

Runs on the host (never inside Docker), accepts ONLY privacy-safe schema,
pipeline JSON, conversation history, and optional error diagnostics (rejecting
any forbidden raw data or output keys), and invokes `claude -p --tools ""
--strict-mcp-config` in an isolated temporary directory.
"""

from __future__ import annotations

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import shutil
import subprocess
import tempfile
from urllib.parse import quote

HOST = os.environ.get("AI_BRIDGE_HOST", "0.0.0.0")
PORT = int(os.environ.get("AI_BRIDGE_PORT", "8090"))
BRIDGE_VERSION = 3
ALLOWED_TOP_KEYS = {
    "schema",
    "current_pipeline",
    "current_script",
    "allowed_steps",
    "conversation_history",
    "last_execution",
    "user_message",
    "model",
}
ALLOWED_GITHUB_PUSH_KEYS = {
    "repo",
    "branch",
    "file_path",
    "commit_message",
    "script",
    "pipeline",
    "include_pipeline_json",
    "create_pr",
}
MODEL_NAME_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")
REPO_NAME_RE = re.compile(r"^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+$")
BRANCH_NAME_RE = re.compile(r"^[a-zA-Z0-9._/-]{1,120}$")
FORBIDDEN_DATA_EXTS = (
    ".csv",
    ".tsv",
    ".xlsx",
    ".xls",
    ".parquet",
    ".feather",
    ".sqlite",
    ".db",
    ".pkl",
)


def _claude_command(model: str | None = None) -> list[str]:
    exe = shutil.which("claude.cmd") or shutil.which("claude")
    if not exe:
        raise RuntimeError("Claude CLI ('claude') was not found on PATH.")
    cmd = [exe, "-p", "--tools", "", "--strict-mcp-config"]
    if model and model != "builtin":
        if not MODEL_NAME_RE.fullmatch(model):
            raise ValueError(f"Invalid model identifier: {model!r}")
        cmd.extend(["--model", model])
    return cmd


def _build_prompt(payload: dict) -> str:
    prompt_context = {k: v for k, v in payload.items() if k != "model"}
    return (
        "You are a blind data-cleaning & data-analysis assistant.\n"
        "PRIVACY RULE: You CANNOT see raw CSV rows or execution output values. You ONLY see "
        "the table schema (column names & roles), the complete end-to-end cleaning script (`current_script`), "
        "the structured `current_pipeline` JSON, prior `conversation_history`, `last_execution` "
        "(only the code you wrote and its Python exception string if it failed), "
        "and the human user's current request.\n"
        "Note: '@column_name' in user_message refers to column 'column_name' in schema.columns.\n\n"
        "LANGUAGE RULE: Always write 'thinking', 'reply', step 'title', and step 'description' "
        "in Traditional Chinese (繁體中文) unless the user explicitly writes primarily in English.\n\n"
        "SANDBOX ENVIRONMENT (for both custom_code pipeline steps and data commands):\n"
        "- Pre-loaded variables: `df` (pandas DataFrame), `pd` (pandas), `np` (numpy), "
        "`plt` (matplotlib.pyplot, headless Agg backend), `sns` (seaborn).\n"
        "- Allowlisted imports (hard-enforced in AST + runtime): `pandas`, `numpy`, `matplotlib`, "
        "`seaborn`, `scipy`, `sklearn`, `math`, `statistics`, `re`, `datetime`, `collections`, "
        "`itertools`, `functools`, `decimal`, `fractions`, `json`, `string`, `unicodedata`.\n"
        "- Available builtins: abs, all, any, bool, chr, dict, divmod, enumerate, filter, float, "
        "format, int, isinstance, issubclass, iter, len, list, map, max, min, next, ord, pow, "
        "print, range, repr, reversed, round, set, slice, sorted, str, sum, tuple, zip.\n"
        "- Hard-forbidden: any non-allowlisted import (e.g. os, sys, subprocess, socket, requests, "
        "urllib, pathlib, io), private/dunder attributes starting with '_', open, eval, exec, compile, getattr.\n"
        "- PLOTTING / CHARTS: In `command.code`, you CAN draw real charts using `plt`, `sns`, "
        "`df.plot()`, or `pd.plotting.scatter_matrix()`. Every open matplotlib figure is automatically "
        "captured as a PNG image and rendered in the human's Output window (images remain invisible to you). "
        "Use ASCII/English chart titles and axis labels (e.g. column names) so matplotlib renders crisply.\n\n"
        "CAPABILITIES — you can do either or both in one turn:\n"
        "1. Freely build, insert, reorder, modify, or remove cleaning steps in 'pipeline'.\n"
        "   - You are NOT limited to built-in ops! For ANY transformation (dropping columns by NA ratio, "
        "dropping rows by NA count, imputing, normalizing strings, type casting, regex, feature creation, etc.), "
        "emit a custom_code step:\n"
        '     {"op": "custom_code", "title": "<簡短易懂的步驟標題>", '
        '"description": "<給人類看的一兩句自然語言白話說明>", "code": "<safe pandas code transforming df>"}\n'
        "   - Even when using a built-in op from allowed_steps, ALWAYS include clear Traditional Chinese "
        "'title' and 'description' fields so the flowchart is easy for humans to read.\n"
        "2. Set 'command' to {\"label\": \"<簡短標題>\", \"code\": \"<safe pandas code>\"} (or null) "
        "to inspect/query/summarize `df` so ONLY the human sees the result in the Output window.\n"
        "3. DEBUGGING: If `last_execution` has an `error` or the user reports an error from the previous turn, "
        "inspect `conversation_history` and `last_execution.code` to fix the exact broken code.\n\n"
        "Respond with VALID JSON ONLY (no markdown fences, no extra prose) matching:\n"
        '{"thinking": "<2-4 concise bullet/numbered lines of reasoning in Traditional Chinese>", '
        '"reply": "<short helpful reply in Traditional Chinese>", '
        '"pipeline": [<step objects>], '
        '"command": null | {"label": "<short label>", "code": "<python/pandas snippet>"}}\n\n'
        f"INPUT CONTEXT:\n{json.dumps(prompt_context, indent=2, ensure_ascii=False)}\n"
    )


def _extract_json(raw_text: str) -> dict:
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        brace_start = cleaned.find("{")
        brace_end = cleaned.rfind("}")
        if brace_start != -1 and brace_end > brace_start:
            cleaned = cleaned[brace_start : brace_end + 1]
    data = json.loads(cleaned)
    if not isinstance(data, dict) or not isinstance(data.get("pipeline"), list):
        raise ValueError("AI response must be a JSON object with a 'pipeline' list.")
    cmd = data.get("command")
    if cmd is not None:
        if not isinstance(cmd, dict) or not isinstance(cmd.get("code"), str):
            raise ValueError("AI 'command' must be null or an object with string 'code'.")
        data["command"] = {
            "label": str(cmd.get("label") or "資料指令"),
            "code": cmd["code"],
        }
    return data


def _gh_exe() -> str:
    exe = shutil.which("gh.exe") or shutil.which("gh")
    if not exe:
        raise RuntimeError("GitHub CLI ('gh') was not found on PATH.")
    return exe


def _run_gh(args: list[str], *, stdin_text: str | None = None, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_gh_exe(), *args],
        input=stdin_text,
        text=True,
        encoding="utf-8",
        capture_output=True,
        cwd=tempfile.gettempdir(),
        timeout=timeout,
        check=False,
    )


def _list_github_repos() -> dict:
    proc = _run_gh(
        ["repo", "list", "--limit", "40", "--json", "nameWithOwner,defaultBranchRef,isPrivate"],
        timeout=20,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "gh repo list failed").strip()
        raise RuntimeError(f"無法讀取 GitHub 儲存庫清單（請確認本機已執行 `gh auth login`）：{err}")
    raw_items = json.loads(proc.stdout or "[]")
    repos = []
    for item in raw_items:
        name = str(item.get("nameWithOwner") or "").strip()
        if not name:
            continue
        branch_ref = item.get("defaultBranchRef") or {}
        default_branch = str(branch_ref.get("name") or "main")
        repos.append(
            {
                "name": name,
                "default_branch": default_branch,
                "is_private": bool(item.get("isPrivate", False)),
            }
        )
    user_proc = _run_gh(["api", "user", "--jq", ".login"], timeout=10)
    user = user_proc.stdout.strip() if user_proc.returncode == 0 else ""
    return {"ok": True, "user": user, "repos": repos}


def _validate_github_push_path(raw_path: str) -> str:
    path = raw_path.strip().replace("\\", "/")
    if not path or path.startswith("/") or path.endswith("/") or ".." in path.split("/"):
        raise ValueError("檔案路徑無效，請使用相對路徑（例如 `clean_data.py` 或 `pipelines/clean_data.py`）。")
    lower = path.lower()
    if lower.endswith(FORBIDDEN_DATA_EXTS):
        raise ValueError("隱私保護限制：禁止推送資料檔（如 .csv/.xlsx），僅允許推送程式碼與流程規格。")
    if not lower.endswith(".py"):
        raise ValueError("主清理腳本檔名必須以 `.py` 結尾（例如 `clean_data.py`）。")
    return path


def _put_github_file(
    repo: str,
    branch: str,
    file_path: str,
    content_text: str,
    commit_message: str,
) -> tuple[str, str]:
    encoded_path = quote(file_path, safe="/")
    get_proc = _run_gh(
        ["api", f"repos/{repo}/contents/{encoded_path}?ref={quote(branch, safe='')}"],
        timeout=20,
    )
    existing_sha: str | None = None
    if get_proc.returncode == 0:
        try:
            existing = json.loads(get_proc.stdout)
            if isinstance(existing, dict) and existing.get("sha"):
                existing_sha = str(existing["sha"])
        except json.JSONDecodeError:
            existing_sha = None

    body: dict[str, object] = {
        "message": commit_message,
        "content": base64.b64encode(content_text.encode("utf-8")).decode("ascii"),
        "branch": branch,
    }
    if existing_sha:
        body["sha"] = existing_sha

    put_proc = _run_gh(
        ["api", "-X", "PUT", f"repos/{repo}/contents/{encoded_path}", "--input", "-"],
        stdin_text=json.dumps(body, ensure_ascii=False),
        timeout=30,
    )
    if put_proc.returncode != 0:
        err = (put_proc.stderr or put_proc.stdout or "GitHub contents API failed").strip()
        raise RuntimeError(f"推送檔案 `{file_path}` 至 GitHub 失敗：{err}")

    resp = json.loads(put_proc.stdout)
    file_url = str((resp.get("content") or {}).get("html_url") or "")
    commit_url = str((resp.get("commit") or {}).get("html_url") or "")
    return file_url, commit_url


def _push_to_github(payload: dict) -> dict:
    repo = str(payload.get("repo") or "").strip()
    if not REPO_NAME_RE.fullmatch(repo):
        raise ValueError("請提供正確格式的 Repository（例如 `owner/repo-name`）。")

    branch = str(payload.get("branch") or "").strip()
    if (
        not BRANCH_NAME_RE.fullmatch(branch)
        or branch.startswith("/")
        or branch.endswith("/")
        or ".." in branch
    ):
        raise ValueError("分支名稱格式無效。")

    file_path = _validate_github_push_path(str(payload.get("file_path") or ""))
    commit_message = str(payload.get("commit_message") or "").strip() or "feat: update data cleaning pipeline"
    script = str(payload.get("script") or "").strip()
    if not script:
        raise ValueError("沒有可推送的清理程式碼。")

    # Verify repo & fetch default branch
    repo_proc = _run_gh(["api", f"repos/{repo}"], timeout=20)
    if repo_proc.returncode != 0:
        err = (repo_proc.stderr or repo_proc.stdout or "Repo lookup failed").strip()
        raise RuntimeError(f"找不到或無權限存取 `{repo}`：{err}")
    repo_info = json.loads(repo_proc.stdout)
    default_branch = str(repo_info.get("default_branch") or "main")

    # Create branch from default branch if it doesn't exist yet
    ref_proc = _run_gh(
        ["api", f"repos/{repo}/git/ref/heads/{quote(branch, safe='/')}"],
        timeout=15,
    )
    if ref_proc.returncode != 0:
        base_proc = _run_gh(
            ["api", f"repos/{repo}/git/ref/heads/{quote(default_branch, safe='/')}", "--jq", ".object.sha"],
            timeout=15,
        )
        if base_proc.returncode != 0 or not base_proc.stdout.strip():
            err = (base_proc.stderr or base_proc.stdout or "Empty repo or missing base branch").strip()
            raise RuntimeError(f"無法從預設分支 `{default_branch}` 建立新分支 `{branch}`：{err}")
        base_sha = base_proc.stdout.strip()
        create_ref = _run_gh(
            ["api", "-X", "POST", f"repos/{repo}/git/refs", "--input", "-"],
            stdin_text=json.dumps({"ref": f"refs/heads/{branch}", "sha": base_sha}),
            timeout=20,
        )
        if create_ref.returncode != 0:
            err = (create_ref.stderr or create_ref.stdout or "Branch creation failed").strip()
            raise RuntimeError(f"建立分支 `{branch}` 失敗：{err}")

    file_url, commit_url = _put_github_file(
        repo, branch, file_path, script + "\n", commit_message
    )

    json_file_url: str | None = None
    if payload.get("include_pipeline_json") and isinstance(payload.get("pipeline"), list):
        json_path = re.sub(r"\.py$", ".pipeline.json", file_path, flags=re.IGNORECASE)
        json_text = json.dumps({"pipeline": payload["pipeline"]}, indent=2, ensure_ascii=False) + "\n"
        json_file_url, _ = _put_github_file(
            repo, branch, json_path, json_text, f"{commit_message} (pipeline spec)"
        )

    pr_url: str | None = None
    if payload.get("create_pr") and branch != default_branch:
        pr_proc = _run_gh(
            [
                "pr",
                "create",
                "--repo",
                repo,
                "--head",
                branch,
                "--base",
                default_branch,
                "--title",
                commit_message,
                "--body",
                "Push automated end-to-end data cleaning script from Blind Data Cleaning Studio (code only, 0 raw rows).",
            ],
            timeout=25,
        )
        if pr_proc.returncode == 0 and pr_proc.stdout.strip():
            pr_url = pr_proc.stdout.strip().splitlines()[-1].strip()
        else:
            view_proc = _run_gh(
                ["pr", "view", "--repo", repo, branch, "--json", "url", "--jq", ".url"],
                timeout=15,
            )
            if view_proc.returncode == 0 and view_proc.stdout.strip():
                pr_url = view_proc.stdout.strip()

    return {
        "ok": True,
        "repo": repo,
        "branch": branch,
        "default_branch": default_branch,
        "file_path": file_path,
        "file_url": file_url,
        "commit_url": commit_url,
        "json_file_url": json_file_url,
        "pr_url": pr_url,
    }


class BlindBridgeHandler(BaseHTTPRequestHandler):
    """HTTP request handler for /health, /plan, /github/repos, and /github/push."""

    def _send_json(self, status: int, body: dict) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict | None:
        length = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            self._send_json(400, {"detail": f"Invalid JSON: {error}"})
            return None
        if not isinstance(payload, dict):
            self._send_json(400, {"detail": "Payload must be a JSON object."})
            return None
        return payload

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "cli": "claude",
                    "blind": True,
                    "github": True,
                    "version": BRIDGE_VERSION,
                },
            )
            return
        if self.path == "/github/repos":
            try:
                self._send_json(200, _list_github_repos())
            except Exception as error:  # noqa: BLE001
                self._send_json(502, {"detail": str(error)})
            return
        self._send_json(404, {"detail": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/github/push":
            payload = self._read_json_body()
            if payload is None:
                return
            extra_keys = set(payload.keys()) - ALLOWED_GITHUB_PUSH_KEYS
            if extra_keys:
                self._send_json(
                    400,
                    {
                        "detail": (
                            "Privacy policy rejected disallowed keys in GitHub push payload: "
                            f"{sorted(extra_keys)}"
                        )
                    },
                )
                return
            try:
                result = _push_to_github(payload)
            except ValueError as error:
                self._send_json(400, {"detail": str(error)})
                return
            except Exception as error:  # noqa: BLE001
                self._send_json(502, {"detail": str(error)})
                return
            self._send_json(200, result)
            return

        if self.path != "/plan":
            self._send_json(404, {"detail": "Not found"})
            return

        payload = self._read_json_body()
        if payload is None:
            return

        extra_keys = set(payload.keys()) - ALLOWED_TOP_KEYS
        if extra_keys:
            self._send_json(
                400,
                {
                    "detail": (
                        "Privacy policy rejected disallowed keys in AI context: "
                        f"{sorted(extra_keys)}"
                    )
                },
            )
            return

        model = payload.get("model")
        if model is not None and not isinstance(model, str):
            self._send_json(400, {"detail": "Model must be a string if provided."})
            return

        try:
            cmd = _claude_command(model)
            proc = subprocess.run(
                cmd,
                input=_build_prompt(payload),
                text=True,
                encoding="utf-8",
                capture_output=True,
                cwd=tempfile.gettempdir(),
                timeout=90,
                check=False,
            )
        except Exception as error:  # noqa: BLE001
            self._send_json(502, {"detail": f"Failed to run Claude CLI: {error}"})
            return

        if proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout or "Unknown Claude CLI error").strip()
            self._send_json(
                502,
                {
                    "detail": (
                        f"Claude CLI error (exit {proc.returncode}): {err_msg}. "
                        "請確認本機已完成 `claude auth login` 與額度狀態，或切換為「內建盲測引擎（離線）」。"
                    )
                },
            )
            return

        try:
            parsed = _extract_json(proc.stdout)
        except (ValueError, json.JSONDecodeError) as error:
            self._send_json(
                502,
                {"detail": f"Could not parse Claude JSON output: {error}"},
            )
            return

        self._send_json(
            200,
            {
                "thinking": str(parsed.get("thinking") or "").strip(),
                "reply": str(parsed.get("reply", "已更新流程或資料指令。")),
                "pipeline": parsed["pipeline"],
                "command": parsed.get("command"),
            },
        )


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), BlindBridgeHandler)
    print(
        f"Blind AI CLI Bridge v{BRIDGE_VERSION} listening on http://{HOST}:{PORT} "
        f"(cwd={tempfile.gettempdir()})"
    )
    server.serve_forever()
