# CloudSwift CRM demo hardening

This is a synthetic-data, no-login sales workspace. Subdomain ownership is not
access control: every visitor who can use the frontend may read and change demo
records. Do not use real customer data or describe this as production security.
No user accounts, JWTs or role checks are introduced.

## Internal service key

Before starting the backend and frontend, run this once from the repository root.

    .\.venv\Scripts\python.exe crm_auth.py --init-local

The command checks that .env is ignored and appends a random 32-byte URL-safe
credential if absent. Keep the root .env private. Do not reuse a Gemini key.
To configure separate hosts, set CLOUDSWIFT_API_KEY in each server's secret
manager to the same independently generated random value (43 to 128 URL-safe
letters, numbers, underscores or hyphens). Environment variables override .env.
Use CLOUDSWIFT_API_URL for the trusted FastAPI origin. Remote connections
require HTTPS. Restart both processes after changing or rotating secrets.

The API requires exactly one X-API-Key header on all HTTP routes including
docs, OpenAPI and sync health except GET /health on the central/Paste app.
An absent or malformed server key stops startup. Requests without a matching
key receive 401 before body processing. The Streamlit Python process adds the
header automatically. Leave the browser login-free. Never place this key in
URLs, browser code, logs, source control, screenshots or support messages.
A shared service key cannot identify reviewers or protect the public UI from
visitors. Keep FastAPI on loopback. Tunnel only Streamlit. Demo data only.

Test against your local central server without displaying secrets.

    .\.venv\Scripts\python.exe verify_backend_auth.py

## What changed

- Central FastAPI applies a process-wide limit of 30 mutating requests per rolling
  minute and three concurrent mutating requests, across all clients. Up to six
  more can wait eight seconds. A full queue or expired wait returns 429 with
  Retry-After. X-CRM-Limit distinguishes busy, minute and gemini. Gemini
  models returning 429 pause for 60 seconds across this server process.
  These waits do not guarantee that a provider quota will reset. Maximum
  request body is 512 KiB with a 15-second body-read deadline. GET polling and
  in-process live synchronization are not counted. HTTP 429 means stop and check
  the record before retrying; 413 means reduce the input; 408 means body timeout.
  These are demo defaults, not per-user quotas or a defense against all DoS.
  One backend worker only; multiple workers multiply these limits and cannot
  share the existing in-memory Paste-to-Record preview state.
- Pipeline Copilot now opens the existing SQLite file read-only and uses SQLite's
  authorizer to allow only SELECT operations on listed CRM columns and selected
  safe functions. It rejects oversized, disallowed, expensive or multi-statement
  queries. Results are bounded to 100 rows and 256 KiB; larger results are
  rejected, not silently truncated. A 2-second progress deadline and approximate
  VM step budget limit query work; these are not a hard OS-level resource sandbox.
- The Copilot entry point no longer runs demo seeding while answering a question.
  It does not use the old sql_guard.py or db_loader.py. Legacy tools using those
  files are not modified. Gemini generates the SQL once (plus existing model
  fallback behavior); the displayed answer is a plain-text rendering of actual
  returned rows. This removes the second AI answer generation and avoids that
  source of invented numbers. AI-generated SQL can still be semantically wrong;
  inspect the executed SQL and validate against known fixtures.
- Copilot and Memory questions are limited to 2,000 characters. Copilot errors
  return generic messages, not raw provider exceptions. Gemini keys stay server-side.
  Copilot prefers GEMINI_API_KEY and falls back to GOOGLE_API_KEY. No secret values
  are created, copied, printed or included in the kit.
- start.bat launches central_api:app and app.py, bound to loopback. The existing
  five module UIs, data schema, live sync and manual approval remain in place.

## Local verification (Windows PowerShell)

From the project root in the activated virtual environment, stop old backend and
Streamlit processes. Run:

    .\.venv\Scripts\python.exe -m pytest -q tests/test_backend_auth.py tests/test_security_hardening.py tests/test_remaining_frontend_api.py tests/test_frontend_api_standard.py tests/test_paste_api_config.py tests/test_crm_routers.py tests/test_live_sync.py

Then in terminal A:

    .\.venv\Scripts\python.exe -m uvicorn central_api:app --host 127.0.0.1 --port 8000

In terminal B:

    $env:CLOUDSWIFT_API_URL = "http://127.0.0.1:8000"
    .\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501

Verify /health and /sync/health. Save one unique synthetic conversation, check
scores, cited memory, approval draft and Copilot. Compare a budget SUM to known
SQL rows and the approved synthetic input. Verify that approval does not send
anything. No live Gemini request is made by the new security unit tests.

## Deployment gate (hosting owner)

Use one persistent host, one Uvicorn worker, and one shared SQLite/ChromaDB data
directory. Keep the backend on loopback port 8000 and Streamlit on loopback port
8501 behind the owner's HTTPS reverse proxy. The browser connects only to the
frontend subdomain; Streamlit's server calls FastAPI on localhost. Do not forward
8000 or publish /docs or a second backend service. Streamlit uses WebSockets;
configure the proxy accordingly and keep its origin/XSRF protections enabled.
Restrict the app to a private network or trusted source IPs if practical; a public
no-login demo is open to any visitor. Keep the demo time-bounded and remove or
reset it afterwards. This is not app-level authentication.

Configure TLS/HTTPS, firewall, proxy-level rate/body/connection limits, provider
quota and spend limits, persistent storage/backups and least-privilege OS file
permissions. Never expose data directories or .env through static hosting.
Do not set CLOUDSWIFT_ALLOW_QA_IMPORT=1 on the shared server. Keep logs free of
conversation text and keys. Confirm no real data exists before publishing.
These settings depend on the hosting platform and are not applied by the kit.

Run cross-laptop test: a saved synthetic deal from one browser should appear in
a second browser's relevant live read views. Confirm same backend, no duplicate
draft and correct SQL total. Verify only HTTPS frontend is reachable externally.
Record results before declaring deployment complete.
