"""Settings for synchronous Gemini clients and privacy-conscious HTTP timings."""
import logging
import os
import time
import uuid

log = logging.getLogger("uvicorn.error")


def http_backend():
    from importlib.metadata import version
    import importlib
    major = int(version("google-genai").split(".", 1)[0])
    name = os.getenv("GOOGLE_GENAI_HTTP_CLIENT", "").strip().lower()
    if major >= 3 and name != "httpx":
        return importlib.import_module("httpx2")
    return importlib.import_module("httpx")


def provider_options():
    options = {"timeout": 22000, "retry_options": {"attempts": 1}}
    if os.getenv("CLOUDSWIFT_GEMINI_IPV4", "").strip() == "1":
        # A custom HTTPX transport overrides automatic proxy discovery.
        # Keep the standard route when a proxy may be required.
        from urllib.request import getproxies
        if any(getproxies().get(k) for k in ("all", "https")):
            log.warning("Gemini IPv4 option skipped because a proxy is configured")
            return options
        httpx = http_backend()
        options["client_args"] = {
            "transport": httpx.HTTPTransport(local_address="0.0.0.0")
        }
    return options


class RequestTiming:
    """One begin/end pair per write or AI request. Never record payloads or URLs."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in {"POST","PUT","PATCH","DELETE"}:
            return await self.app(scope, receive, send)
        name = {"/memory/ask":"memory", "/memory/query":"memory", "/copilot/ask":"copilot",
                "/api/v1/ingestions":"paste"}.get(scope["path"], "write")
        ref = uuid.uuid4().hex[:12]
        start = time.monotonic()
        state = "interrupted"
        status = 0
        log.info("crm start id=%s op=%s", ref, name)

        async def capture(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, capture)
            state = "complete"
        finally:
            ms = round((time.monotonic() - start) * 1000)
            level = logging.WARNING if status >= 400 or ms >= 10000 or state != "complete" else logging.INFO
            log.log(level, "crm end id=%s op=%s status=%s elapsed_ms=%d state=%s",
                    ref, name, status or "-", ms, state)
