"""Run from the CloudSwift repository root. Preview by default, --apply to install."""
import argparse
import difflib
from pathlib import Path
import re
import tempfile

SERVICE = '''"""Shared Gemini calls. Model IDs are candidates, not guarantees of availability."""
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
'''

def replace(s, old, new):
    if s.count(old) != 1:
        raise SystemExit("Source differs from expected. No changes made. Check: " + old[:65])
    return s.replace(old, new, 1)

def section(s, start, end, new):
    if s.count(start)!=1 or s.count(end)!=1 or s.index(start)>=s.index(end):
        raise SystemExit("Unexpected source layout at " + start)
    return s[:s.index(start)] + new + s[s.index(end):]

def patch(memory, paste, copilot):
    memory = replace(memory, 'FALLBACK_GEMINI_MODELS = ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash")', 'from gemini_service import generate, model_names')
    memory = replace(memory, 'return os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"', 'return model_names()[0]')
    memory = section(memory, 'def _call_gemini_with_retry(', 'def _fallback_cited_answer(', '''def _call_gemini_with_retry(prompt: str) -> str:
    with genai.Client(api_key=_get_gemini_key()) as client:
        config = types.GenerateContentConfig(temperature=0.1)
        return generate(client, contents=prompt, config=config).text.strip()


''')
    paste = replace(paste, '    from google.genai.errors import APIError', '    from gemini_service import generate')
    start = '        # Tried in this order.'
    block = paste[paste.index(start):paste.index('def read_sample(')]
    if 'except TaskDateEvidenceError:' not in block or 'except ValidationError:' not in block:
        raise SystemExit('Unexpected validation code')
    prompt = block.split('config["system_instruction"] = ',1)[1].split('except ValidationError:',1)[0].strip()
    paste = section(paste, start, 'def read_sample(', '''        def repair_date(settings):
            updated = dict(settings)
            updated["system_instruction"] = ''' + prompt + '''
            return updated

        return generate(
            client, contents=contents, config=config,
            validate=lambda text: validate_preview(row, text),
            invalid=ValidationError, date_error=TaskDateEvidenceError,
            repair=repair_date,
        )


''')
    copilot = replace(copilot, 'from google import genai', 'from google import genai\nfrom gemini_service import generate')
    for target in ('sql_prompt','answer_prompt'):
        copilot = replace(copilot, 'client.models.generate_content(\n        model="gemini-3.5-flash-lite",\n        contents='+target+',\n    )', 'generate(client, contents='+target+')')
    return memory,paste,copilot

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args = parser.parse_args()
    paths = list(map(Path,['client_memory/memory_service.py','Paste-to- record/extraction.py','copilot/pipeline_copilot.py','gemini_service.py']))
    if paths[-1].exists():
        raise SystemExit("gemini_service.py already exists. Refusing to overwrite.")
    original = [p.read_bytes() for p in paths[:-1]]
    before = [b.decode('utf-8-sig').replace('\r\n','\n') for b in original]
    after = [*patch(*before), SERVICE]
    for p,old,new in zip(paths,before+[''],after):
        compile(new,str(p),'exec')
        print(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile=str(p),tofile=str(p))))
    if not args.apply:
        print('Preview only. No files changed. Use --apply after reviewing.')
        return
    backup = Path(tempfile.mkdtemp(prefix='cloudswift_backup_'))
    print('Originals saved in',backup)
    for p,b in zip(paths,original):
        (backup/p).parent.mkdir(parents=True,exist_ok=True)
        (backup/p).write_bytes(b)
        if p.read_bytes()!=b:
            raise SystemExit("Source changed during preview.")
    with paths[-1].open('x', encoding='utf-8') as f:
        f.write(SERVICE)
    try:
        for p,b,s in zip(paths,original,after):
            enc = 'utf-8-sig' if b.startswith(b'\xef\xbb\xbf') else 'utf-8'
            p.write_bytes((s.replace('\n','\r\n') if b'\r\n' in b else s).encode(enc))
    except BaseException:
        for p,b in zip(paths,original):
            p.write_bytes(b)
        paths[-1].unlink()
        raise
    print('Applied. Restart central_api from the repository root.')

if __name__ == '__main__':
    main()
