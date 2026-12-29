"""Single-process demo resource bounds; not authentication or a firewall."""
import asyncio
import json
import time
from collections import deque

class DemoLimits:
    def __init__(self, app, max_body=512 * 1024, per_minute=30, concurrency=3):
        self.app = app
        self.max_body = max_body
        self.per_minute = per_minute
        self.concurrency = concurrency
        self.events = deque()
        self.active = 0

    async def reject(self, send, status, message, retry=None):
        payload = json.dumps({"detail": message}).encode()
        headers = [(b"content-type", b"application/json"), (b"cache-control", b"no-store")]
        if retry is not None:
            headers.append((b"retry-after", str(retry).encode()))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        method = scope.get("method", "").upper()
        # Automatic frontend GET polling is not counted against this budget.
        if method not in ("POST", "PUT", "PATCH", "DELETE"):
            return await self.app(scope, receive, send)
        now = time.monotonic()
        while self.events and now - self.events[0] >= 60:
            self.events.popleft()
        if self.active >= self.concurrency or len(self.events) >= self.per_minute:
            return await self.reject(send, 429, "Demo write/AI request limit reached. Check the record before retrying.", 60)
        self.events.append(now)
        self.active += 1
        try:
            chunks = bytearray()
            deadline = time.monotonic() + 15
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    return await self.reject(send, 408, "Request body timed out.")
                try:
                    message = await asyncio.wait_for(receive(), left)
                except asyncio.TimeoutError:
                    return await self.reject(send, 408, "Request body timed out.")
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(chunks) + len(chunk) > self.max_body:
                    return await self.reject(send, 413, "Request body is too large.")
                chunks.extend(chunk)
                if not message.get("more_body", False):
                    break
            # Replay exactly once; retain real disconnect behavior afterwards.
            body = bytes(chunks)
            del chunks
            delivered = False
            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()
            await self.app(scope, replay, send)
        finally:
            self.active -= 1
