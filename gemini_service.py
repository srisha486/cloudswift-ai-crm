"""Shared Gemini calls. Model IDs are candidates, not guarantees of availability."""
import logging
import os
import time
from google.genai.errors import APIError

log = logging.getLogger("uvicorn.error")


def model_names():
    primary = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.5-flash-lite"
    backups = os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.8-flash,gemini-3.6-flash")
    names = [primary, *backups.split(",")]
    return tuple(dict.fromkeys(n.strip() for n in names if n.strip()))


def generate(client, *, contents, config=None, validate=None, invalid=(),
             date_error=(), repair=None):
    failures = []
    repaired = False
    for model in model_names():
        transient_retry = False
        while True:
            try:
                kwargs = dict(model=model, contents=contents)
                if config is not None:
                    kwargs["config"] = config
                response = client.models.generate_content(**kwargs)
            except APIError as exc:
                code = getattr(exc, "code", None)
                if code not in (404, 429, 500, 502, 503, 504):
                    raise RuntimeError(f"Gemini request failed ({code}). Check credentials and request settings.") from None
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
    raise RuntimeError("Gemini candidates failed: " + ", ".join(failures))
