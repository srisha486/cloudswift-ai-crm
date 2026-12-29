"""Safe provider signals shared across the three AI routes."""
from math import ceil
from fastapi import HTTPException


class QuotaPause(RuntimeError):
    def __init__(self, seconds):
        super().__init__("Gemini rate or quota limit (429).")
        self.seconds = max(1, ceil(seconds))


def quota_error(exc):
    return HTTPException(429, "Gemini rate or quota limit reached.",
                         headers={"X-CRM-Limit": "gemini", "Retry-After": str(exc.seconds),
                                  "Cache-Control": "no-store"})
