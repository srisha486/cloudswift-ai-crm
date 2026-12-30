"""Shared HTTP configuration and Paste-to-Record client.

Only the backend accesses the CRM database. Set CLOUDSWIFT_API_URL in
the process environment or the repository's .env (environment wins).
"""
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from dotenv import dotenv_values
import requests
from crm_auth import service_key

ROOT = Path(__file__).resolve().parent
DEFAULT_API_URL = "http://127.0.0.1:8000"
URL_VAR = "CLOUDSWIFT_API_URL"
API_KEY_VAR = "CLOUDSWIFT_API_KEY"


def get_auth_headers() -> dict[str, str]:
    """Return the backend authentication header; never send an empty key."""
    key = os.environ.get(API_KEY_VAR, "").strip()
    if not key or key == "REPLACE_WITH_A_RANDOM_SECRET":
        raise ApiError("Backend access is not configured. Check application secrets.")
    return {"X-API-Key": key}


def get_api_url(*, env_file: Path | None = None) -> str:
    """Resolve a URL without exporting any secret values from .env."""
    if URL_VAR in os.environ:
        value = os.environ[URL_VAR]
    else:
        value = dotenv_values(env_file or ROOT / ".env", interpolate=False).get(
            URL_VAR, DEFAULT_API_URL
        )
    return _validate_api_url(value)


def _validate_api_url(value) -> str:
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


def _headers(base):
    # The server operator selects the sole trusted destination.
    if base != get_api_url():
        raise ValueError("Backend URL differs from the configured service.")
    parsed = urlsplit(base)
    if parsed.scheme != "https" and parsed.hostname not in ("127.0.0.1", "::1", "localhost"):
        raise ValueError("Use HTTPS for remote CRM services.")
    return {"X-API-Key": service_key()}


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
    if path and (not path.startswith("/") or any(x in path for x in ("?", "#", chr(92), ".."))):
        raise ValueError("Invalid ingestion path.")
    return requests.post(
        api_url + "/api/v1/ingestions" + path,
        headers=_headers(api_url), json=payload,
        timeout=(4, read_timeout),
        allow_redirects=False,
        headers=get_auth_headers(),
    )


def fetch_receipt(api_url: str, conversation_id: str) -> tuple | None:
    """Return verified metadata, None for a 404, or raise on uncertainty."""
    url = api_url + "/api/v1/ingestions/" + quote(conversation_id, safe="") + "/receipt"
    try:
        response = requests.get(url, headers=_headers(api_url), timeout=(4, 10), allow_redirects=False)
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


def limit_message(response):
    headers = getattr(response, "headers", {})
    try:
        delay = min(3600, max(1, int(headers.get("Retry-After", 60))))
    except (TypeError, ValueError):
        delay = 60
    cause = {"minute": "Shared CRM minute limit reached.",
             "busy": "All CRM processing slots are busy.",
             "gemini": "Gemini rate or quota limit reached."}.get(
                 headers.get("X-CRM-Limit"), "Service temporarily busy.")
    return f"{cause} Wait {delay} seconds before trying again. Check saved records before resubmitting."


class ApiError(Exception):
    """Safe UI-facing API failure; raw response bodies are not exposed."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _validate_endpoint(path: str) -> str:
    # The base URL alone determines the server. Query values use params.
    if (not isinstance(path, str) or not path.startswith("/") or path.startswith("//")
            or any(c.isspace() or ord(c) < 32 or c in "?#\\" for c in path)):
        raise ValueError("Use a relative API endpoint and pass query parameters separately.")
    for segment in path.strip("/").split("/"):
        decoded = unquote(segment)
        if (not segment or decoded in (".", "..")
                or any(c in "/\\?#%" or ord(c) < 32 for c in decoded)):
            raise ValueError("Invalid API endpoint path.")
    return path


def request_json(method: str, path: str, *, api_url: str | None = None,
                 params: dict | None = None, json_body: dict | None = None,
                 timeout: tuple[float, float] = (4, 30)) -> dict | list:
    """Common frontend HTTP client. One request, no redirects or automatic retries.

    Service credentials are attached only for the configured backend.
    """
    method = method.upper()
    if method not in {"GET", "POST", "PUT", "PATCH"}:
        raise ValueError("Unsupported API request method.")
    if method == "GET" and json_body is not None:
        raise ValueError("GET must not contain a request body.")
    if (not isinstance(timeout, tuple) or len(timeout) != 2
            or any(type(t) not in (int, float) or not 0 < t <= 300 for t in timeout)):
        raise ValueError("Set finite positive connection and read timeouts (up to 300 seconds).")
    base = get_api_url() if api_url is None else _validate_api_url(api_url)
    endpoint = _validate_endpoint(path)
    try:
        response = requests.request(
            method, base + endpoint, headers=_headers(base), params=params, json=json_body,
            timeout=timeout, allow_redirects=False,
            headers=get_auth_headers(),
        )
    except ValueError:
        raise ApiError("Check the CRM service configuration on the server.") from None
    except requests.RequestException:
        if method == "GET":
            raise ApiError("Could not reach the configured backend.") from None
        raise ApiError("Request result could not be confirmed. Check the server and record before retrying.") from None

    status = response.status_code
    if not 200 <= status < 300:
        messages = {
            400: "The backend rejected this request. Check the supplied values.",
            401: "CRM service key rejected. Ask the server owner to check both services.",
            403: "Access denied. Check your backend permissions.",
            404: "The requested record or endpoint was not found.",
            409: "The record changed. Reload and review it before retrying.",
            422: "Check the required fields and their values.",
            429: limit_message(response) if status == 429 else "",
        }
        if 300 <= status < 400:
            message = "Unexpected backend redirect. Check the configured API URL."
        elif status >= 500 and method != "GET":
            message = "Request result could not be confirmed. Check the server and record before retrying."
        else:
            message = messages.get(status, "Backend service unavailable. Check the server.")
        raise ApiError(message, status)

    try:
        result = response.json()
    except ValueError:
        raise ApiError("Invalid backend response. Check the server before retrying.", status) from None
    if not isinstance(result, (dict, list)):
        raise ApiError("Unexpected backend response format. Check the server.", status)
    return result


def get_sync_snapshot(api_url: str) -> dict:
    """Read and validate current global worker health; never start synchronization."""
    data = request_json("GET", "/sync/health", api_url=api_url, timeout=(2, 3))
    states = {"starting", "ready", "catching_up", "retrying", "stopped"}
    if not isinstance(data, dict):
        raise ApiError("Invalid synchronization status.")
    status = data.get("status")
    running = data.get("running")
    latest = data.get("latest_version")
    checkpoints = data.get("checkpoints")
    errors = data.get("errors")
    interval = data.get("interval_seconds")
    last_poll = data.get("last_poll")
    if (not isinstance(status, str) or status not in states
            or type(running) is not bool
            or latest is not None and (type(latest) is not int or latest < 0)
            or not isinstance(checkpoints, dict)
            or any(type(v) is not int or v < 0 for v in checkpoints.values())
            or not isinstance(errors, dict)
            or type(interval) not in (int, float) or not 0 < interval <= 3600
            or last_poll is not None and not isinstance(last_poll, str)):
        raise ApiError("Invalid synchronization status.")
    poll_time = None
    if last_poll is not None:
        try:
            poll_time = datetime.fromisoformat(last_poll)
            if poll_time.tzinfo is None:
                raise ValueError()
        except ValueError:
            raise ApiError("Invalid synchronization timestamp.") from None
    if status == "ready" and (not running or errors or latest is None or poll_time is None
                              or any(checkpoints.get(key) != latest for key in ("deals", "memory"))):
        raise ApiError("Inconsistent synchronization status.")

    stale = False
    if poll_time is not None:
        age = (datetime.now(timezone.utc) - poll_time).total_seconds()
        stale = age > max(30, interval * 3) or age < -30
    return {
        "status": status, "running": running, "latest_version": latest,
        "checkpoints": {key: checkpoints.get(key) for key in ("deals", "memory")},
        "last_poll": last_poll, "stale": stale, "has_errors": bool(errors),
    }


def ask_copilot(question: str, *, api_url: str | None = None) -> dict:
    """Send one user-triggered question to the central Copilot API."""
    result = request_json("POST", "/copilot/ask", api_url=api_url,
                          json_body={"question": question.strip()}, timeout=(4, 300))
    if (not isinstance(result, dict) or not isinstance(result.get("answer"), str)
            or not isinstance(result.get("sql"), str) or not isinstance(result.get("rows"), list)
            or any(not isinstance(row, dict) for row in result["rows"])):
        raise ApiError("Invalid Copilot response. Check the server.")
    return result
