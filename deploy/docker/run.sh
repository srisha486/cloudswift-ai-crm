#!/bin/bash
set -euo pipefail
export PORT="${PORT:-10000}" CLOUDSWIFT_API_URL=http://127.0.0.1:8000
: "${GOOGLE_API_KEY:?Missing GOOGLE_API_KEY}" "${CLOUDSWIFT_API_KEY:?Missing CLOUDSWIFT_API_KEY}"
export GEMINI_API_KEY="${GEMINI_API_KEY:-$GOOGLE_API_KEY}"
caddy validate --config /opt/Caddyfile --adapter caddyfile
export CLOUDSWIFT_DB=postgres CLOUDSWIFT_PG_ROLE=crm_app
: "${CLOUDSWIFT_PG_PASSWORD:?Missing runtime database password}"
python -m uvicorn central_api:app --host 127.0.0.1 --port 8000 &
api=$!
unset CLOUDSWIFT_PG_PASSWORD
python - "$api" <<'PY'
import urllib.request,time,sys,json,os
for _ in range(120):
    os.kill(int(sys.argv[1]),0)
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/health",timeout=2) as r:
            if json.load(r).get("status")=="ready": break
    except OSError: pass
    time.sleep(1)
else: sys.exit("API readiness failed")
PY
python -m streamlit run app.py --server.headless true --server.address 127.0.0.1 --server.port 8501 &
caddy run --config /opt/Caddyfile --adapter caddyfile &
wait -n
exit 1
