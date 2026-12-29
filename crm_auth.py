"""Server-side service credential. Never use this value as a user's identity."""
from pathlib import Path
import os
import re
import secrets

from dotenv import dotenv_values
from starlette.responses import JSONResponse

ENV_FILE = Path(__file__).resolve().parent / ".env"
NAME = "CLOUDSWIFT_API_KEY"


def service_key():
    value = os.environ.get(NAME)
    if value is None:
        value = dotenv_values(ENV_FILE, encoding="utf-8-sig", interpolate=False).get(NAME)
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43,128}", value):
        raise ValueError("Configure CLOUDSWIFT_API_KEY on the server. See SECURITY.md.")
    return value


class ServiceKey:
    def __init__(self, app, public_health=False):
        self.app = app
        self.public_health = public_health
        self.expected = service_key().encode("ascii")

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        if kind == "lifespan":
            return await self.app(scope, receive, send)
        if kind == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        if kind != "http":
            raise RuntimeError("Unsupported backend protocol")
        if self.public_health and scope["method"] == "GET" and scope["path"] == "/health":
            return await self.app(scope, receive, send)
        values = [value for name, value in scope["headers"] if name.lower() == b"x-api-key"]
        if len(values) != 1 or not secrets.compare_digest(values[0], self.expected):
            response = JSONResponse({"detail": "Invalid or missing service credential."},
                                    status_code=401, headers={"Cache-Control": "no-store",
                                                             "WWW-Authenticate": "ApiKey"})
            return await response(scope, receive, send)
        return await self.app(scope, receive, send)


def init_local():
    """Append one new random value only when there is no previous key."""
    if NAME in os.environ:
        service_key()
        print("Using existing process environment. Ensure both processes inherit it.")
        return
    if ENV_FILE.is_symlink():
        raise SystemExit("Refusing to edit a linked .env.")
    with os.fdopen(
            os.open(ENV_FILE, os.O_CREAT | os.O_RDWR | os.O_APPEND, 0o600), "a+b") as f:
        f.seek(0)
        data = f.read()
        text = data.decode("utf-8-sig")
        if NAME in dotenv_values(ENV_FILE, encoding="utf-8-sig", interpolate=False):
            service_key()
            print("Existing key retained.")
            return
        if NAME in text or "\0" in text:
            raise SystemExit("Review .env manually. No key added.")
        token = secrets.token_urlsafe(32)
        line = (b"\n" if data and not data.endswith(b"\n") else b"")
        f.write(line + (NAME + "=" + token + "\n").encode("ascii"))
    if service_key() != token:
        raise SystemExit("Check the root .env file privately.")
    print("Local service key created. Restart FastAPI and Streamlit.")


if __name__ == "__main__":
    import argparse
    import subprocess
    parser = argparse.ArgumentParser()
    parser.add_argument("--init-local", action="store_true", required=True)
    parser.parse_args()
    if subprocess.run(["git", "check-ignore", "-q", "--", ".env"], cwd=ENV_FILE.parent).returncode:
        raise SystemExit("Stop. Verify the root .env is untracked and ignored.")
    try:
        init_local()
    except (ValueError, OSError):
        raise SystemExit("Check the existing environment and UTF-8 .env privately.") from None
