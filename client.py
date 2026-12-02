"""HTTP client for talking to the privacy-preserving backend. Knows nothing about Streamlit."""

from __future__ import annotations

import os

import requests

ENDPOINT = "/predict"
TIMEOUT_SECONDS = 30


def backend_url() -> str:
    """Return the configured backend base address without a trailing slash."""
    return os.environ.get("BACKEND_URL", "http://127.0.0.1:8000").strip().rstrip("/")


def send(
    base_url: str,
    name: str,
    content: bytes,
    target: str | None = None,
    group_by: str | None = None,
) -> tuple[bool, object]:
    """POST one CSV to the backend; return (ok, JSON body or error message)."""
    address = f"{base_url}{ENDPOINT}"
    params: dict[str, str] = {}
    if target and target.strip():
        params["target"] = target.strip()
    if group_by and group_by.strip():
        params["group_by"] = group_by.strip()

    try:
        response = requests.post(
            address,
            files={"file": (name, content, "text/csv")},
            params=params or None,
            timeout=TIMEOUT_SECONDS,
        )
    except requests.ConnectionError:
        return (
            False,
            f"Could not connect to the backend at {address}. "
            "Is it running, and is BACKEND_URL configured correctly?",
        )
    except requests.Timeout:
        return (
            False,
            f"The backend at {address} did not respond within {TIMEOUT_SECONDS} seconds.",
        )

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return (
            False,
            f"The backend at {address} returned HTTP {response.status_code} without JSON.",
        )

    if not response.ok:
        detail = body.get("detail", body) if isinstance(body, dict) else body
        return (
            False,
            f"The backend rejected the file (HTTP {response.status_code}): {detail}",
        )
    return True, body
