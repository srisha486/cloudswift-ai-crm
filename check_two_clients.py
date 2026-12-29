"""Simultaneous local GET smoke test. No CRM writes or customer data output."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import perf_counter
from http.client import HTTPConnection, HTTPException
from contextlib import closing
import json
from crm_auth import service_key


def main():
    key = service_key()
    start = Barrier(2, timeout=10)

    def read(path):
        with closing(HTTPConnection("127.0.0.1", 8000, timeout=15)) as client:
            start.wait()
            t = perf_counter()
            try:
                client.request("GET", path, headers={"X-API-Key": key})
                result = client.getresponse()
                status = result.status
                if status != 200:
                    return False, f"{path} HTTP {status}"
                body = json.loads(result.read())
                ok = isinstance(body, (dict, list)) and not (
                    isinstance(body, dict) and (body.get("error") or body.get("ok") is False))
                return ok, f"{path} HTTP {status} in {perf_counter()-t:.2f}s"
            except (HTTPException, OSError, ValueError) as error:
                return False, f"{path} {type(error).__name__}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(read, ["/scores", "/memory/overview"]))
    for ok, summary in results:
        print("PASS" if ok else "CHECK", summary)
    return int(not all(ok for ok, _ in results))


if __name__ == "__main__":
    raise SystemExit(main())
