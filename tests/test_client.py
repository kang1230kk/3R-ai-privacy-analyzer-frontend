"""Unit tests for the frontend HTTP client."""

import json
from unittest.mock import Mock

import pytest
import requests

import client


def test_backend_and_bridge_urls(monkeypatch):
    """URL helpers read env vars and strip trailing slashes."""
    monkeypatch.delenv("BACKEND_URL", raising=False)
    monkeypatch.delenv("AI_BRIDGE_URL", raising=False)
    assert client.backend_url() == "http://127.0.0.1:8000"
    assert client.ai_bridge_url() == "http://host.docker.internal:8090"

    monkeypatch.setenv("BACKEND_URL", " http://backend:8000/ ")
    monkeypatch.setenv("AI_BRIDGE_URL", " http://localhost:8090/ ")
    assert client.backend_url() == "http://backend:8000"
    assert client.ai_bridge_url() == "http://localhost:8090"


def test_fetch_schema_success_and_failure(monkeypatch):
    """fetch_schema parses parameters and step_catalog and handles errors."""
    mock_ok = Mock()
    mock_ok.ok = True
    mock_ok.json.return_value = {
        "parameters": [{"name": "drop_duplicates", "type": "bool"}],
        "step_catalog": [{"op": "trim_whitespace"}],
        "dataset": {"required_columns": ["department", "billing_amount"]},
    }
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: mock_ok)

    ok, body = client.fetch_schema("http://backend:8000")
    assert ok is True
    assert body["parameters"] == [{"name": "drop_duplicates", "type": "bool"}]
    assert body["step_catalog"] == [{"op": "trim_whitespace"}]
    assert body["dataset"]["required_columns"] == ["department", "billing_amount"]

    def raise_conn(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "get", raise_conn)
    ok_err, msg = client.fetch_schema("http://backend:8000")
    assert ok_err is False
    assert "Could not connect" in msg


def test_send_posts_only_the_file_to_predict(monkeypatch):
    """send posts the CSV to /predict with no cleaning parameters."""
    mock_response = Mock()
    mock_response.ok = True
    mock_response.json.return_value = {"metadata": {"n_rows_after": 10}}

    captured = {}

    def fake_post(url, files, timeout):
        captured["url"] = url
        captured["files"] = files
        captured["timeout"] = timeout
        return mock_response

    monkeypatch.setattr(requests, "post", fake_post)

    ok, body = client.send("http://backend:8000", "dirty.csv", b"a,b\n1,2\n")

    assert ok is True
    assert body == {"metadata": {"n_rows_after": 10}}
    assert captured["url"] == "http://backend:8000/predict"
    assert captured["files"] == {"file": ("dirty.csv", b"a,b\n1,2\n", "text/csv")}


def test_send_handles_422_and_network_errors(monkeypatch):
    """HTTP 422 shows the backend's detail; network errors do not crash."""
    mock_response = Mock()
    mock_response.ok = False
    mock_response.status_code = 422
    mock_response.json.return_value = {
        "detail": "bad.csv: Missing required column(s): bmi"
    }
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: mock_response)

    ok, message = client.send("http://backend:8000", "bad.csv", b"")
    assert ok is False
    assert "422" in message
    assert "Missing required column(s): bmi" in message

    def raise_conn(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "post", raise_conn)
    ok, message = client.send("http://backend:8000", "a.csv", b"a,b\n1,2\n")
    assert ok is False
    assert "無法連線至後端" in message

    def raise_timeout(*args, **kwargs):
        raise requests.Timeout("timed out")

    monkeypatch.setattr(requests, "post", raise_timeout)
    ok, message = client.send("http://backend:8000", "a.csv", b"a,b\n1,2\n")
    assert ok is False
    assert "未回應" in message


def test_execute_forwards_pipeline_and_code(monkeypatch):
    """execute posts multipart file plus pipeline JSON and optional code to /execute."""
    mock_response = Mock()
    mock_response.ok = True
    mock_response.json.return_value = {
        "analysis": {"metadata": {"raw_rows_exposed": 0}},
        "cleaned_preview": {"columns": ["a"], "rows": [], "total_rows": 0, "truncated": False},
        "execution": {"ok": True, "result_type": "table", "columns": ["a"], "rows": []},
    }
    captured = {}

    def fake_post(url, files, data, timeout):
        captured["url"] = url
        captured["files"] = files
        captured["data"] = data
        captured["timeout"] = timeout
        return mock_response

    monkeypatch.setattr(requests, "post", fake_post)
    ok, body = client.execute(
        "http://backend:8000",
        "dirty.csv",
        b"a,b\n1,2\n",
        pipeline=[{"op": "trim_whitespace"}],
        code="df.head(5)",
    )
    assert ok is True
    assert body["execution"]["ok"] is True
    assert captured["url"] == "http://backend:8000/execute"
    assert json.loads(captured["data"]["pipeline"]) == [{"op": "trim_whitespace"}]
    assert captured["data"]["code"] == "df.head(5)"


EXPORTED_FILES = [
    {"path": "clean_data.pipeline.json", "content": "{}\n"},
    {"path": "src/ai_privacy_analyzer/dataset.py", "content": "X = 1\n"},
    {"path": "src/ai_privacy_analyzer/pipeline_steps.py", "content": "STEPS = ()\n"},
]


def _response(status, body):
    mock = Mock()
    mock.ok = status < 400
    mock.status_code = status
    mock.json.return_value = body
    return mock


def test_pipeline_repo_defaults_to_backend(monkeypatch):
    """Finalised pipelines go to the backend repo unless PIPELINE_REPO says otherwise."""
    monkeypatch.delenv("PIPELINE_REPO", raising=False)
    assert client.pipeline_repo() == "kang1230kk/3R-ai-privacy-analyzer-backend"
    monkeypatch.setenv("PIPELINE_REPO", " team/other ")
    assert client.pipeline_repo() == "team/other"


def test_export_pipeline_success_and_422(monkeypatch):
    """export_pipeline sends CSV, pipeline JSON and columns; shows the 422 detail."""
    captured = {}

    def fake_post(url, files, data, timeout):
        captured.update(url=url, files=files, data=data)
        return _response(200, {"files": EXPORTED_FILES})

    monkeypatch.setattr(requests, "post", fake_post)
    pipeline = [{"op": "custom_code", "title": "去重", "code": "df = df.drop_duplicates()"}]
    ok, body = client.export_pipeline(
        "http://backend:8000", "h.csv", b"a,b\n1,2\n", pipeline, "a", "b"
    )
    assert ok is True
    assert body["files"] == EXPORTED_FILES
    assert captured["url"] == "http://backend:8000/export"
    assert captured["files"]["file"] == ("h.csv", b"a,b\n1,2\n", "text/csv")
    assert json.loads(captured["data"]["pipeline"]) == pipeline
    assert captured["data"]["group_column"] == "a"
    assert captured["data"]["value_column"] == "b"

    detail = "Step 1 (去重) failed on this CSV: KeyError: 'x'"
    monkeypatch.setattr(
        requests, "post", lambda *a, **k: _response(422, {"detail": detail})
    )
    ok, message = client.export_pipeline("http://backend:8000", "h.csv", b"", [], "a", "b")
    assert ok is False
    assert "HTTP 422" in message and detail in message


def test_export_pipeline_connection_error(monkeypatch):
    """A backend that cannot be reached gives a readable message."""

    def raise_conn(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "post", raise_conn)
    ok, message = client.export_pipeline("http://backend:8000", "h.csv", b"", [], "a", "b")
    assert ok is False
    assert "無法連線至後端" in message


def test_open_pipeline_pr_sends_files_unchanged_with_token(monkeypatch):
    """open_pipeline_pr forwards /export's files as-is, with X-Bridge-Token."""
    monkeypatch.setenv("AI_BRIDGE_TOKEN", "secret")
    captured = {}
    result = {"ok": True, "pr_url": "https://github.com/o/r/pull/7", "branch": "p/x", "commit_url": "c"}

    def fake_post(url, json, headers, timeout):
        captured.update(url=url, json=json, headers=headers)
        return _response(200, result)

    monkeypatch.setattr(requests, "post", fake_post)
    ok, body = client.open_pipeline_pr(
        "http://host.docker.internal:8090/",
        repo="o/r",
        branch=" p/x ",
        commit_message="feat: update",
        files=EXPORTED_FILES,
    )
    assert ok is True
    assert body["pr_url"] == "https://github.com/o/r/pull/7"
    assert captured["url"] == "http://host.docker.internal:8090/github/pr"
    assert captured["headers"] == {"X-Bridge-Token": "secret"}
    assert captured["json"] == {
        "repo": "o/r",
        "branch": "p/x",
        "commit_message": "feat: update",
        "files": EXPORTED_FILES,
    }


@pytest.mark.parametrize(
    ("status", "detail"),
    [(400, "分支 `p/x` 已存在"), (401, "Missing or wrong X-Bridge-Token header.")],
)
def test_open_pipeline_pr_shows_bridge_errors(monkeypatch, status, detail):
    """Bridge refusals are shown with their status and detail."""
    monkeypatch.setattr(
        requests, "post", lambda *a, **k: _response(status, {"detail": detail})
    )
    ok, message = client.open_pipeline_pr(
        "http://b:8090", repo="o/r", branch="p/x", commit_message="m", files=[]
    )
    assert ok is False
    assert f"HTTP {status}" in message and detail in message


def test_open_pipeline_pr_connection_error(monkeypatch):
    """A bridge that is not running gives a hint to start it."""

    def raise_conn(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "post", raise_conn)
    ok, message = client.open_pipeline_pr(
        "http://b:8090", repo="o/r", branch="p/x", commit_message="m", files=[]
    )
    assert ok is False
    assert "python ai_bridge.py" in message


def test_fetch_schema_returns_the_cleaning_steps(monkeypatch):
    """fetch_schema passes on pipeline_steps, or an empty list from older backends."""
    steps = [{"title": "去除重複列", "description": "d", "code": "def step_2(df): ..."}]
    mock_ok = Mock()
    mock_ok.ok = True
    mock_ok.json.return_value = {"parameters": [], "pipeline_steps": steps}
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: mock_ok)
    assert client.fetch_schema("http://backend:8000")[1]["pipeline_steps"] == steps

    mock_ok.json.return_value = {"parameters": []}
    assert client.fetch_schema("http://backend:8000")[1]["pipeline_steps"] == []


def test_download_cleaned_csv_posts_the_file_to_clean_csv(monkeypatch):
    """download_cleaned_csv returns the cleaned CSV bytes and a file name."""
    mock_response = Mock()
    mock_response.ok = True
    mock_response.status_code = 200
    mock_response.content = b"department,age\nA,30\n"
    captured = {}

    def fake_post(url, files, timeout):
        captured["url"] = url
        captured["files"] = files
        return mock_response

    monkeypatch.setattr(requests, "post", fake_post)
    ok, data, name = client.download_cleaned_csv(
        "http://backend:8000", "bills.csv", b"raw"
    )

    assert ok is True
    assert data == b"department,age\nA,30\n"
    assert name == "bills_cleaned.csv"
    assert captured["url"] == "http://backend:8000/clean-csv"
    assert captured["files"] == {"file": ("bills.csv", b"raw", "text/csv")}


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (404, {"detail": "Not Found"}, "還沒有 /clean-csv"),
        (422, {"detail": "bad.csv: Missing required column(s): bmi"}, "bmi"),
    ],
)
def test_download_cleaned_csv_reports_errors(monkeypatch, status, body, expected):
    """An old backend (404) or invalid CSV (422) gives a message, not bytes."""
    mock_response = Mock()
    mock_response.ok = False
    mock_response.status_code = status
    mock_response.json.return_value = body
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: mock_response)

    ok, message, _ = client.download_cleaned_csv("http://b:8000", "bad.csv", b"")
    assert ok is False
    assert expected in message


def test_download_cleaned_csv_connection_error(monkeypatch):
    """A backend that is down gives a message instead of raising."""

    def raise_conn(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "post", raise_conn)
    ok, message, _ = client.download_cleaned_csv("http://b:8000", "a.csv", b"")
    assert ok is False
    assert "無法連線至後端" in message
