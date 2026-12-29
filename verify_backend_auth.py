"""Local read-only smoke check. Never prints secrets or record data."""
import requests
from cloudswift_api import DEFAULT_API_URL, ApiError, get_api_url, request_json


def main():
    if get_api_url() != DEFAULT_API_URL:
        raise SystemExit("This check requires CLOUDSWIFT_API_URL=http://127.0.0.1:8000")
    url = DEFAULT_API_URL + "/sync/health"
    for label, headers in [("Missing", {}), ("Incorrect", {"X-API-Key": "invalid"})]:
        response = requests.get(url, headers=headers, allow_redirects=False, timeout=(3, 10))
        print(label, "key", response.status_code)
        if response.status_code != 401:
            raise SystemExit("STOP. Expected 401. Check which backend is running.")
    data = request_json("GET", "/sync/health", timeout=(3, 15))
    if not isinstance(data, dict) or "running" not in data:
        raise SystemExit("Unexpected sync response.")
    print("Configured key accepted. Sync status", data.get("status", "unknown"))


if __name__ == "__main__":
    try:
        main()
    except (ApiError, ValueError, requests.RequestException):
        raise SystemExit("Check the running backend and local key configuration.") from None
