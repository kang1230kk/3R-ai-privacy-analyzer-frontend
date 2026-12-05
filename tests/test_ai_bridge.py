"""Unit tests for the host AI bridge: token check, allowlists, and /github/pr.

GitHub is never called: _run_gh is replaced by a fake that records every
`gh` call, so the tests can check that rejected requests write nothing.
"""

from __future__ import annotations

import importlib
import json
import subprocess
import threading
from http.server import ThreadingHTTPServer

import pytest
import requests

import ai_bridge
import client

TOKEN = "test-token"
REPO = "kang1230kk/3R-ai-privacy-analyzer-backend"
FILES = [{"path": path, "content": f"# {path}\n"} for path in ai_bridge.ALLOWED_PR_PATHS]


class FakeGitHub:
    """Stands in for `gh api`: answers the calls /github/pr makes and records them."""

    def __init__(self, default_branch: str = "main", existing_branches: tuple = ()):
        self.default_branch = default_branch
        self.existing_branches = set(existing_branches)
        self.calls: list[tuple[list[str], dict | None]] = []

    @staticmethod
    def _ok(body: dict) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 0, json.dumps(body), "")

    def __call__(self, args, *, stdin_text=None, timeout=30):
        body = json.loads(stdin_text) if stdin_text else None
        self.calls.append((list(args), body))
        method = args[args.index("-X") + 1] if "-X" in args else "GET"
        endpoint = next(a for a in args[1:] if a.startswith("repos/"))
        if method == "GET":
            if endpoint == f"repos/{REPO}":
                return self._ok({"default_branch": self.default_branch})
            if "/git/ref/heads/" in endpoint:
                branch = endpoint.split("/git/ref/heads/", 1)[1]
                if branch == self.default_branch:
                    return self._ok({"object": {"sha": "base-sha"}})
                if branch in self.existing_branches:
                    return self._ok({"object": {"sha": "other"}})
                return subprocess.CompletedProcess([], 1, "", "gh: Not Found (HTTP 404)")
            if endpoint.endswith("/git/commits/base-sha"):
                return self._ok({"tree": {"sha": "base-tree"}})
        if endpoint.endswith("/git/blobs"):
            return self._ok({"sha": f"blob-{len(self.writes)}"})
        if endpoint.endswith("/git/trees"):
            return self._ok({"sha": "new-tree"})
        if endpoint.endswith("/git/commits"):
            return self._ok({"sha": "new-commit", "html_url": "https://github.com/c/new-commit"})
        if endpoint.endswith("/git/refs"):
            return self._ok({"ref": body["ref"]})
        if endpoint.endswith("/pulls"):
            return self._ok({"html_url": f"https://github.com/{REPO}/pull/99"})
        raise AssertionError(f"unexpected gh call: {args}")

    @property
    def writes(self) -> list[tuple[list[str], dict | None]]:
        return [call for call in self.calls if "-X" in call[0]]


@pytest.fixture(name="bridge")
def fixture_bridge(monkeypatch):
    """Run the bridge on a free local port with a fake GitHub."""
    monkeypatch.setenv("AI_BRIDGE_TOKEN", TOKEN)
    monkeypatch.delenv("AI_BRIDGE_ALLOWED_REPOS", raising=False)
    fake = FakeGitHub()
    monkeypatch.setattr(ai_bridge, "_run_gh", fake)
    server = ThreadingHTTPServer(("127.0.0.1", 0), ai_bridge.BlindBridgeHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", fake
    server.shutdown()
    server.server_close()


def _pr(url, payload, token=TOKEN):
    headers = {"X-Bridge-Token": token} if token is not None else {}
    return requests.post(f"{url}/github/pr", json=payload, headers=headers, timeout=5)


def _payload(**changes):
    return {
        "repo": REPO,
        "branch": "pipeline/2026-12-05-hospital",
        "commit_message": "feat: update cleaning pipeline from studio",
        "files": FILES,
        **changes,
    }


def test_defaults_are_local_only(monkeypatch):
    """The bridge listens on localhost and only allows the backend repo by default."""
    monkeypatch.delenv("AI_BRIDGE_HOST", raising=False)
    monkeypatch.delenv("AI_BRIDGE_ALLOWED_REPOS", raising=False)
    assert importlib.reload(ai_bridge).HOST == "127.0.0.1"
    assert ai_bridge._allowed_repos() == {REPO}  # pylint: disable=protected-access


def test_main_refuses_to_start_without_token(monkeypatch):
    """Without AI_BRIDGE_TOKEN the bridge exits before opening a port."""
    monkeypatch.delenv("AI_BRIDGE_TOKEN", raising=False)
    monkeypatch.setattr(ai_bridge, "ThreadingHTTPServer", None)
    assert ai_bridge.main() == 1


def test_health_needs_no_token(bridge):
    """GET /health stays open so the page can show whether the bridge runs."""
    url, _ = bridge
    response = requests.get(f"{url}/health", timeout=5)
    assert response.status_code == 200
    assert response.json()["version"] == ai_bridge.BRIDGE_VERSION


@pytest.mark.parametrize("token", [None, "", "wrong-token"])
@pytest.mark.parametrize(
    ("method", "path"),
    [("post", "/plan"), ("post", "/github/pr"), ("get", "/github/repos")],
)
def test_missing_or_wrong_token_returns_401(bridge, method, path, token):
    """Every request except /health needs the right X-Bridge-Token."""
    url, fake = bridge
    headers = {"X-Bridge-Token": token} if token is not None else {}
    kwargs = {"json": _payload()} if method == "post" else {}
    response = getattr(requests, method)(f"{url}{path}", headers=headers, timeout=5, **kwargs)
    assert response.status_code == 401
    assert fake.calls == []


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"repo": "someone/else"}, "不在允許清單"),
        ({"branch": "main"}, "不能推送"),
        ({"branch": "bad..name"}, "格式無效"),
        ({"files": [{"path": "data/patients.csv", "content": "a,b\n"}]}, "不允許修改"),
        ({"files": [{"path": ".github/workflows/ci.yml", "content": ""}]}, "不允許修改"),
        ({"files": FILES + FILES[:1]}, "重複"),
        ({"files": []}, "非空"),
        ({"script": "print(1)"}, "disallowed keys"),
    ],
)
def test_invalid_pr_requests_return_400_and_write_nothing(bridge, changes, detail):
    """Requests outside the allowlists are rejected before any GitHub call."""
    url, fake = bridge
    response = _pr(url, _payload(**changes))
    assert response.status_code == 400
    assert detail in response.json()["detail"]
    assert fake.calls == []


def test_default_branch_and_existing_branch_are_rejected(bridge):
    """The default branch and existing branches are refused; nothing is written."""
    url, fake = bridge
    fake.default_branch = "develop"
    fake.existing_branches = {"pipeline/taken"}

    response = _pr(url, _payload(branch="develop"))
    assert response.status_code == 400
    assert "預設分支" in response.json()["detail"]

    response = _pr(url, _payload(branch="pipeline/taken"))
    assert response.status_code == 400
    assert "已存在" in response.json()["detail"]
    assert fake.writes == []


def test_pr_puts_all_files_in_one_commit_and_opens_a_pr(bridge):
    """A valid request makes one commit with every file, a new branch, and a PR."""
    url, fake = bridge
    response = _pr(url, _payload())

    assert response.status_code == 200
    assert response.json() == {
        "ok": True,
        "pr_url": f"https://github.com/{REPO}/pull/99",
        "branch": "pipeline/2026-12-05-hospital",
        "commit_url": "https://github.com/c/new-commit",
    }
    endpoints = [next(a for a in args if a.startswith("repos/")) for args, _ in fake.writes]
    assert endpoints == [f"repos/{REPO}/git/blobs"] * 3 + [
        f"repos/{REPO}/git/trees",
        f"repos/{REPO}/git/commits",
        f"repos/{REPO}/git/refs",
        f"repos/{REPO}/pulls",
    ]
    bodies = {endpoint: body for endpoint, (_, body) in zip(endpoints, fake.writes)}
    assert [blob for _, blob in fake.writes[:3]] == [
        {"content": item["content"], "encoding": "utf-8"} for item in FILES
    ]
    tree = bodies[f"repos/{REPO}/git/trees"]
    assert tree["base_tree"] == "base-tree"
    assert [entry["path"] for entry in tree["tree"]] == list(ai_bridge.ALLOWED_PR_PATHS)
    assert bodies[f"repos/{REPO}/git/commits"]["parents"] == ["base-sha"]
    assert bodies[f"repos/{REPO}/git/refs"] == {
        "ref": "refs/heads/pipeline/2026-12-05-hospital",
        "sha": "new-commit",
    }
    pull = bodies[f"repos/{REPO}/pulls"]
    assert pull["base"] == "main"
    assert pull["head"] == "pipeline/2026-12-05-hospital"
    assert "make test-all" in pull["body"]


def test_allowed_repos_come_from_the_environment(bridge, monkeypatch):
    """AI_BRIDGE_ALLOWED_REPOS replaces the default allowlist."""
    url, fake = bridge
    monkeypatch.setenv("AI_BRIDGE_ALLOWED_REPOS", "team/other-repo")
    response = _pr(url, _payload())
    assert response.status_code == 400
    assert fake.calls == []


def test_client_sends_the_token_header(monkeypatch):
    """Frontend requests to the bridge carry X-Bridge-Token from the environment."""
    monkeypatch.delenv("AI_BRIDGE_TOKEN", raising=False)
    assert client.bridge_headers() == {}
    monkeypatch.setenv("AI_BRIDGE_TOKEN", " secret ")
    assert client.bridge_headers() == {"X-Bridge-Token": "secret"}
