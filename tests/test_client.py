"""Unit tests for the frontend HTTP client."""

import json
from unittest.mock import Mock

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
    }
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: mock_ok)

    ok, body = client.fetch_schema("http://backend:8000")
    assert ok is True
    assert body["parameters"] == [{"name": "drop_duplicates", "type": "bool"}]
    assert body["step_catalog"] == [{"op": "trim_whitespace"}]

    def raise_conn(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "get", raise_conn)
    ok_err, msg = client.fetch_schema("http://backend:8000")
    assert ok_err is False
    assert "Could not connect" in msg


def test_send_forwards_pipeline_and_params(monkeypatch):
    """send serializes composable pipeline JSON and optional query params."""
    mock_response = Mock()
    mock_response.ok = True
    mock_response.json.return_value = {"metadata": {"n_rows_after": 10}}

    captured = {}

    def fake_post(url, files, params, timeout):
        captured["url"] = url
        captured["files"] = files
        captured["params"] = params
        captured["timeout"] = timeout
        return mock_response

    monkeypatch.setattr(requests, "post", fake_post)

    pipeline = [{"op": "trim_whitespace"}, {"op": "drop_duplicates"}]
    ok, body = client.send(
        "http://backend:8000",
        "dirty.csv",
        b"a,b\n1,2\n",
        pipeline=pipeline,
    )

    assert ok is True
    assert body == {"metadata": {"n_rows_after": 10}}
    assert captured["url"] == "http://backend:8000/predict"
    assert json.loads(captured["params"]["pipeline"]) == pipeline


def test_send_handles_422_and_network_errors(monkeypatch):
    """HTTP 422 and network errors return clear messages without crashing."""
    mock_response = Mock()
    mock_response.ok = False
    mock_response.status_code = 422
    mock_response.json.return_value = {"detail": "bad.csv: CSV is empty"}
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: mock_response)

    ok, message = client.send("http://backend:8000", "bad.csv", b"")
    assert ok is False
    assert "422" in message

    def raise_conn(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "post", raise_conn)
    ok, message = client.send("http://backend:8000", "a.csv", b"a,b\n1,2\n")
    assert ok is False
    assert "Could not connect" in message

    def raise_timeout(*args, **kwargs):
        raise requests.Timeout("timed out")

    monkeypatch.setattr(requests, "post", raise_timeout)
    ok, message = client.send("http://backend:8000", "a.csv", b"a,b\n1,2\n")
    assert ok is False
    assert "did not respond" in message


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
