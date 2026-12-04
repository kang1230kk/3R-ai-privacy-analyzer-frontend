"""Unit tests for the frontend HTTP client."""

from unittest.mock import Mock

import requests

import client


def test_backend_url_default_and_override(monkeypatch):
    """backend_url reads BACKEND_URL and strips trailing slashes."""
    monkeypatch.delenv("BACKEND_URL", raising=False)
    assert client.backend_url() == "http://127.0.0.1:8000"

    monkeypatch.setenv("BACKEND_URL", " http://backend:8000/ ")
    assert client.backend_url() == "http://backend:8000"


def test_fetch_schema_success_and_failure(monkeypatch):
    """fetch_schema parses parameter descriptors and handles errors cleanly."""
    mock_ok = Mock()
    mock_ok.ok = True
    mock_ok.json.return_value = {"parameters": [{"name": "drop_duplicates", "type": "bool"}]}
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: mock_ok)

    ok, params = client.fetch_schema("http://backend:8000")
    assert ok is True
    assert params == [{"name": "drop_duplicates", "type": "bool"}]

    def raise_conn(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "get", raise_conn)
    ok_err, msg = client.fetch_schema("http://backend:8000")
    assert ok_err is False
    assert "Could not connect" in msg


def test_send_forwards_dynamic_cleaning_parameters(monkeypatch):
    """send serializes dynamic parameter dictionaries into query params."""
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

    ok, body = client.send(
        "http://backend:8000",
        "dirty.csv",
        b"a,b\n1,2\n",
        params={
            "drop_duplicates": False,
            "max_missing_ratio": 0.25,
            "iqr_multiplier": 2.0,
            "min_value": 0.0,
            "max_value": None,
            "target": " b ",
        },
    )

    assert ok is True
    assert body == {"metadata": {"n_rows_after": 10}}
    assert captured["url"] == "http://backend:8000/predict"
    assert captured["params"] == {
        "drop_duplicates": "false",
        "max_missing_ratio": "0.25",
        "iqr_multiplier": "2.0",
        "min_value": "0.0",
        "target": "b",
    }


def test_send_handles_422_error(monkeypatch):
    """HTTP 422 from backend returns (False, readable detail message)."""
    mock_response = Mock()
    mock_response.ok = False
    mock_response.status_code = 422
    mock_response.json.return_value = {"detail": "bad.csv: CSV is empty"}
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: mock_response)

    ok, message = client.send("http://backend:8000", "bad.csv", b"")

    assert ok is False
    assert "422" in message
    assert "CSV is empty" in message


def test_send_handles_connection_error_and_timeout(monkeypatch):
    """Network errors return clear messages instead of raising exceptions."""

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
