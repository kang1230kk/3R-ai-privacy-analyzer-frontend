"""Host-side blind AI CLI bridge for the Streamlit chat room.

Runs on the host (never inside Docker), accepts ONLY privacy-safe schema,
pipeline JSON, conversation history, and optional error diagnostics (rejecting
any forbidden raw data or output keys), and invokes `claude -p --tools ""
--strict-mcp-config` in an isolated temporary directory.

Security:
- Listens on 127.0.0.1 by default. Docker Desktop containers still reach it
  through http://host.docker.internal:8090.
- Refuses to start without AI_BRIDGE_TOKEN. Every request except
  GET /health must send the same value in the X-Bridge-Token header.
- POST /github/pr only writes the generated pipeline files to a new branch of
  a repository listed in AI_BRIDGE_ALLOWED_REPOS, and always opens a pull
  request; it never pushes to the default branch.
"""

from __future__ import annotations

import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote

HOST = os.environ.get("AI_BRIDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("AI_BRIDGE_PORT", "8090"))
BRIDGE_VERSION = 4
TOKEN_ENV = "AI_BRIDGE_TOKEN"
TOKEN_HEADER = "X-Bridge-Token"
DEFAULT_ALLOWED_REPOS = "kang1230kk/3R-ai-privacy-analyzer-backend"
# The only files the studio may change: the pipeline spec and the two modules
# generated from it by the backend's POST /export.
ALLOWED_PR_PATHS = (
    "clean_data.pipeline.json",
    "src/ai_privacy_analyzer/dataset.py",
    "src/ai_privacy_analyzer/pipeline_steps.py",
)
MAX_FILE_BYTES = 200_000
PR_CHECKLIST = (
    "Opened by the Blind Data Cleaning Studio. It contains generated code and "
    "column names only, no data rows.\n\n"
    "Review checklist:\n"
    "- [ ] 步驟說明和程式碼符合預期\n"
    "- [ ] `make test-all` 通過（含一致性與同步測試）\n"
    "- [ ] 若結果改變，已更新 `tests/data/hospital_sample_expected.json`\n"
    "- [ ] 若欄位改變，已更新 `tests/data/` 的範例 CSV 和 README 的欄位表\n"
)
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
ALLOWED_GITHUB_PR_KEYS = {"repo", "branch", "commit_message", "files"}
MODEL_NAME_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")
BRANCH_NAME_RE = re.compile(r"^[a-zA-Z0-9._/-]{1,120}$")
PROTECTED_BRANCHES = {"main", "master"}


def _expected_token() -> str:
    return os.environ.get(TOKEN_ENV, "").strip()


def _token_ok(sent: str | None) -> bool:
    """Compare the request's token with AI_BRIDGE_TOKEN in constant time."""
    expected = _expected_token()
    if not expected or sent is None:
        return False
    return hmac.compare_digest(sent.encode("utf-8"), expected.encode("utf-8"))


def _allowed_repos() -> set[str]:
    raw = os.environ.get("AI_BRIDGE_ALLOWED_REPOS", DEFAULT_ALLOWED_REPOS)
    return {item.strip() for item in raw.split(",") if item.strip()}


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
    allowed = _allowed_repos()
    for item in raw_items:
        name = str(item.get("nameWithOwner") or "").strip()
        if name not in allowed:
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


def _gh_error(proc: subprocess.CompletedProcess[str], fallback: str) -> str:
    return (proc.stderr or proc.stdout or fallback).strip()


def _gh_api_json(
    endpoint: str, *, method: str = "GET", body: dict | None = None, timeout: int = 30
) -> dict:
    """Call `gh api` and return the JSON response, or raise RuntimeError."""
    args = ["api", endpoint]
    if method != "GET":
        args[1:1] = ["-X", method]
    if body is not None:
        args.extend(["--input", "-"])
    proc = _run_gh(
        args,
        stdin_text=json.dumps(body, ensure_ascii=False) if body is not None else None,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"GitHub API {method} {endpoint} 失敗：{_gh_error(proc, 'gh api failed')}")
    return json.loads(proc.stdout or "{}")


def _validate_pr_request(payload: dict) -> tuple[str, str, str, list[dict[str, str]]]:
    """Check repo, branch and files against the allowlists, before any GitHub call."""
    extra_keys = set(payload) - ALLOWED_GITHUB_PR_KEYS
    if extra_keys:
        raise ValueError(f"Privacy policy rejected disallowed keys in GitHub PR payload: {sorted(extra_keys)}")

    repo = str(payload.get("repo") or "").strip()
    allowed = _allowed_repos()
    if repo not in allowed:
        raise ValueError(f"Repository `{repo}` 不在允許清單內（AI_BRIDGE_ALLOWED_REPOS：{', '.join(sorted(allowed))}）。")

    branch = str(payload.get("branch") or "").strip()
    if (
        not BRANCH_NAME_RE.fullmatch(branch)
        or branch.startswith(("/", "-", "."))
        or branch.endswith(("/", ".", ".lock"))
        or ".." in branch
        or "//" in branch
    ):
        raise ValueError(f"分支名稱 `{branch}` 格式無效。")
    if branch in PROTECTED_BRANCHES:
        raise ValueError(f"不能推送到 `{branch}`，請使用新的分支名稱。")

    commit_message = str(payload.get("commit_message") or "").strip()
    if not commit_message:
        commit_message = "feat: update cleaning pipeline from studio"
    if len(commit_message) > 200 or "\n" in commit_message:
        raise ValueError("Commit message 必須是一行、200 字以內。")

    files = payload.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError("`files` 必須是非空的清單（後端 /export 回傳的 files）。")
    checked: list[dict[str, str]] = []
    for item in files:
        if not isinstance(item, dict) or set(item) != {"path", "content"}:
            raise ValueError("`files` 的每一項必須只有 `path` 與 `content`。")
        path, content = item["path"], item["content"]
        if path not in ALLOWED_PR_PATHS:
            raise ValueError(f"不允許修改 `{path}`；只能修改：{', '.join(ALLOWED_PR_PATHS)}。")
        if not isinstance(content, str) or len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise ValueError(f"`{path}` 的內容必須是 {MAX_FILE_BYTES} bytes 以內的文字。")
        if any(prev["path"] == path for prev in checked):
            raise ValueError(f"`{path}` 重複出現。")
        checked.append({"path": path, "content": content})
    return repo, branch, commit_message, checked


def _branch_exists(repo: str, branch: str) -> bool:
    proc = _run_gh(["api", f"repos/{repo}/git/ref/heads/{quote(branch, safe='/')}"], timeout=15)
    if proc.returncode == 0:
        return True
    if "404" in _gh_error(proc, ""):
        return False
    raise RuntimeError(f"無法確認分支 `{branch}` 是否存在：{_gh_error(proc, 'gh api failed')}")


def _open_pipeline_pr(payload: dict) -> dict:
    """Commit all files to a new branch in ONE commit and open a pull request.

    Validation errors raise ValueError before anything is written to GitHub.
    The branch ref is created last, so a failure part-way leaves no branch.
    """
    repo, branch, commit_message, files = _validate_pr_request(payload)

    repo_info = _gh_api_json(f"repos/{repo}", timeout=20)
    default_branch = str(repo_info.get("default_branch") or "main")
    if branch == default_branch:
        raise ValueError(f"不能推送到預設分支 `{default_branch}`，請使用新的分支名稱。")
    if _branch_exists(repo, branch):
        raise ValueError(f"分支 `{branch}` 已存在；為避免覆蓋別人的工作，請換一個分支名稱。")

    base_ref = _gh_api_json(f"repos/{repo}/git/ref/heads/{quote(default_branch, safe='/')}")
    base_sha = str(base_ref["object"]["sha"])
    base_commit = _gh_api_json(f"repos/{repo}/git/commits/{base_sha}")

    entries = []
    for item in files:
        blob = _gh_api_json(
            f"repos/{repo}/git/blobs",
            method="POST",
            body={"content": item["content"], "encoding": "utf-8"},
        )
        entries.append({"path": item["path"], "mode": "100644", "type": "blob", "sha": blob["sha"]})
    tree = _gh_api_json(
        f"repos/{repo}/git/trees",
        method="POST",
        body={"base_tree": base_commit["tree"]["sha"], "tree": entries},
    )
    commit = _gh_api_json(
        f"repos/{repo}/git/commits",
        method="POST",
        body={"message": commit_message, "tree": tree["sha"], "parents": [base_sha]},
    )
    _gh_api_json(
        f"repos/{repo}/git/refs",
        method="POST",
        body={"ref": f"refs/heads/{branch}", "sha": commit["sha"]},
    )
    pull = _gh_api_json(
        f"repos/{repo}/pulls",
        method="POST",
        body={"title": commit_message, "head": branch, "base": default_branch, "body": PR_CHECKLIST},
    )
    return {
        "ok": True,
        "pr_url": str(pull.get("html_url") or ""),
        "branch": branch,
        "commit_url": str(commit.get("html_url") or ""),
    }


class BlindBridgeHandler(BaseHTTPRequestHandler):
    """HTTP request handler for /health, /plan, /github/repos, and /github/pr."""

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

    def _authorized(self) -> bool:
        """Send 401 and return False unless X-Bridge-Token matches AI_BRIDGE_TOKEN."""
        if _token_ok(self.headers.get(TOKEN_HEADER)):
            return True
        self._send_json(401, {"detail": f"Missing or wrong {TOKEN_HEADER} header."})
        return False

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
        if not self._authorized():
            return
        if self.path == "/github/repos":
            try:
                self._send_json(200, _list_github_repos())
            except Exception as error:  # noqa: BLE001
                self._send_json(502, {"detail": str(error)})
            return
        self._send_json(404, {"detail": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            return
        if self.path == "/github/pr":
            payload = self._read_json_body()
            if payload is None:
                return
            try:
                result = _open_pipeline_pr(payload)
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


def main() -> int:
    if not _expected_token():
        sys.stderr.write(
            f"Refusing to start: set {TOKEN_ENV} to a random secret, and give the "
            "frontend the same value (see README).\n"
        )
        return 1
    server = ThreadingHTTPServer((HOST, PORT), BlindBridgeHandler)
    print(
        f"Blind AI CLI Bridge v{BRIDGE_VERSION} listening on http://{HOST}:{PORT} "
        f"(cwd={tempfile.gettempdir()}, allowed repos: {', '.join(sorted(_allowed_repos()))})"
    )
    server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
