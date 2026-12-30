"""Shared Gemini calls. Model IDs are candidates, not guarantees of availability."""
from threading import Lock
from crm_capacity import QuotaPause
import logging
import os
import time
from google.genai.errors import APIError

log = logging.getLogger("uvicorn.error")


_lock = Lock()
_cooldown = {}


def http_options():
    # Milliseconds per SDK request. The application owns retry decisions.
    from crm_diagnostics import provider_options
    return provider_options()


def model_names():
    primary = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite"
    backups = os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.8-flash,gemini-3.6-flash")
    names = [primary, *backups.split(",")]
    return tuple(dict.fromkeys(n.strip() for n in names if n.strip()))


def generate(client, *, contents, config=None, validate=None, invalid=(),
             date_error=(), repair=None, shared=False):
    failures = []
    repaired = False
    attempts = 0
    pauses = []
    started = time.monotonic()
    for model in model_names():
        transient_retry = False
        while True:
            if shared:
                with _lock:
                    remaining = _cooldown.get(model, 0) - time.monotonic()
                if remaining > 0:
                    pauses.append(remaining)
                    break
            if attempts >= 3 or time.monotonic() - started >= 50:
                break
            attempts += 1
            try:
                kwargs = dict(model=model, contents=contents)
                if config is not None:
                    kwargs["config"] = config
                before = time.monotonic()
                try:
                    response = client.models.generate_content(**kwargs)
                finally:
                    if shared: log.info("Gemini attempt=%d elapsed_ms=%d", attempts, int((time.monotonic()-before)*1000))
            except APIError as exc:
                code = getattr(exc, "code", None)
                if code not in (404, 429, 500, 502, 503, 504):
                    raise RuntimeError(f"Gemini request failed ({code}). Check credentials and request settings.") from None
                if shared and code == 429:
                    with _lock:
                        _cooldown[model] = time.monotonic() + 60
                    pauses.append(60)
                reason = str(code)
                if code in (500, 502, 503, 504) and not transient_retry:
                    transient_retry = True
                    time.sleep(1)
                    continue
            else:
                feedback = getattr(response, "prompt_feedback", None)
                if getattr(feedback, "block_reason", None):
                    raise ValueError("Gemini blocked this prompt.")
                for candidate in getattr(response, "candidates", None) or ():
                    finish = getattr(candidate, "finish_reason", None)
                    if finish and getattr(finish, "value", finish) not in ("STOP", "MAX_TOKENS"):
                        raise ValueError("Gemini stopped generation. Review the request.")
                if validate is None:
                    if not (response.text or "").strip():
                        raise ValueError("Gemini returned no text.")
                    result = response
                else:
                    try:
                        result = validate(response.text or "")
                    except date_error:
                        if repaired:
                            raise
                        repaired = True
                        config = repair(config)
                        continue
                    except invalid:
                        reason = "invalid schema"
                    else:
                        log.info("Gemini succeeded with %s", model)
                        return result
                if validate is None:
                    log.info("Gemini succeeded with %s", model)
                    return result
            failures.append(f"{model} ({reason})")
            log.warning("Gemini attempt failed: %s", failures[-1])
            break
    if pauses:
        raise QuotaPause(min(pauses))
    raise RuntimeError("Gemini candidates failed: " + ", ".join(failures))
