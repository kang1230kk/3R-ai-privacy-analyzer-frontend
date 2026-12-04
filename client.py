"""HTTP client for talking to the blind data cleaning backend."""

from __future__ import annotations

import os

import requests

ENDPOINT = "/predict"
SCHEMA_ENDPOINT = "/schema"
TIMEOUT_SECONDS = 30


def backend_url() -> str:
    """Return the configured backend base address without a trailing slash."""
    return os.environ.get("BACKEND_URL", "http://127.0.0.1:8000").strip().rstrip("/")


def fetch_schema(base_url: str) -> tuple[bool, list[dict] | str]:
    """GET parameter descriptors from backend /schema."""
    address = f"{base_url}{SCHEMA_ENDPOINT}"
    try:
        response = requests.get(address, timeout=TIMEOUT_SECONDS)
    except requests.ConnectionError:
        return (
            False,
            f"Could not connect to {address}. Using default parameter controls.",
        )
    except requests.Timeout:
        return (
            False,
            f"Timed out reading {address}. Using default parameter controls.",
        )

    try:
        body = response.json()
    except requests.exceptions.JSONDecodeError:
        return False, f"{address} returned non-JSON response (HTTP {response.status_code})."

    if not response.ok or not isinstance(body, dict) or "parameters" not in body:
        return False, f"Invalid schema response from {address} (HTTP {response.status_code})."
    return True, list(body["parameters"])


def _serialize_params(params: dict[str, object] | None) -> dict[str, str] | None:
    """Serialize non-empty parameter values into HTTP query strings."""
    if not params:
        return None
    query: dict[str, str] = {}
    for key, value in params.items():
        if value is None:
            continue
        if isinstance(value, bool):
            query[key] = "true" if value else "false"
        elif isinstance(value, str):
            stripped = value.strip()
            if stripped:
                query[key] = stripped
        else:
            query[key] = str(value)
    return query or None


def send(
    base_url: str,
    name: str,
    content: bytes,
    params: dict[str, object] | None = None,
) -> tuple[bool, object]:
    """POST one CSV and dynamic cleaning parameters to the backend."""
    address = f"{base_url}{ENDPOINT}"
    query = _serialize_params(params)

    try:
        response = requests.post(
            address,
            files={"file": (name, content, "text/csv")},
            params=query,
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
