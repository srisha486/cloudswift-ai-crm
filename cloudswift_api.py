"""Shared HTTP configuration and Paste-to-Record client.

Only the backend accesses the CRM database. Set CLOUDSWIFT_API_URL in
the process environment or the repository's .env (environment wins).
"""
import os
from pathlib import Path
from urllib.parse import quote, urlsplit

from dotenv import dotenv_values
import requests

ROOT = Path(__file__).resolve().parent
DEFAULT_API_URL = "http://127.0.0.1:8000"
URL_VAR = "CLOUDSWIFT_API_URL"


def get_api_url(*, env_file: Path | None = None) -> str:
    """Resolve a URL without exporting any secret values from .env."""
    if URL_VAR in os.environ:
        value = os.environ[URL_VAR]
    else:
        value = dotenv_values(env_file or ROOT / ".env", interpolate=False).get(
            URL_VAR, DEFAULT_API_URL
        )
    if not isinstance(value, str):
        raise ValueError("Set CLOUDSWIFT_API_URL to a valid HTTP(S) backend URL.")
    value = value.strip().rstrip("/")
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme in ("http", "https")
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not any(c.isspace() or ord(c) < 32 for c in value)
            and not any(c in value for c in ("?", "#", "\\"))
        )
        # Accessing port also rejects malformed or out-of-range ports.
        parsed.port
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("Set CLOUDSWIFT_API_URL to a valid HTTP(S) backend URL.")
    return value


class ReceiptUnavailable(Exception):
    """The server could not provide an authoritative saved/not-saved result."""


def backend_ready(api_url: str) -> bool:
    try:
        response = requests.get(api_url + "/health", timeout=2, allow_redirects=False)
        return response.status_code == 200 and response.json().get("status") == "ready"
    except (requests.RequestException, ValueError, AttributeError):
        return False


def post_ingestion(api_url: str, path: str, payload: dict, *, read_timeout: int):
    """Submit once; never automatically retry POST or follow redirects."""
    return requests.post(
        api_url + "/api/v1/ingestions" + path,
        json=payload,
        timeout=(4, read_timeout),
        allow_redirects=False,
    )


def fetch_receipt(api_url: str, conversation_id: str) -> tuple | None:
    """Return verified metadata, None for a 404, or raise on uncertainty."""
    url = api_url + "/api/v1/ingestions/" + quote(conversation_id, safe="") + "/receipt"
    try:
        response = requests.get(url, timeout=(4, 10), allow_redirects=False)
        if response.status_code == 404:
            # An older backend or a proxy may also return 404. Only our
            # receipt endpoint's explicit not-found result is authoritative.
            data = response.json()
            if isinstance(data, dict) and data.get("detail") == "Saved conversation not found.":
                return None
            raise ReceiptUnavailable("Receipt endpoint not available.")
        if response.status_code != 200:
            raise ReceiptUnavailable("Receipt service unavailable.")
        data = response.json()
        if (
            not isinstance(data, dict)
            or data.get("state") != "SAVED"
            or data.get("conversation_id") != conversation_id
            or not isinstance(data.get("client_id"), str)
            or not data["client_id"]
            or "client_name" not in data
            or data["client_name"] is not None and not isinstance(data["client_name"], str)
            or any(type(data.get(k)) is not int or data[k] < 0
                   for k in ("linked_deals", "follow_up_tasks"))
        ):
            raise ReceiptUnavailable("Invalid receipt from backend.")
        return (
            data["client_id"], data["client_name"],
            data["linked_deals"], data["follow_up_tasks"],
        )
    except (requests.RequestException, ValueError) as exc:
        raise ReceiptUnavailable("Receipt service unavailable.") from exc
