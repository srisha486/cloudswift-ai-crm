# Paste-to-Record backend configuration

Both `frontend.py` and `Paste-to- record/frontend.py` use the same
`cloudswift_api.py` configuration and HTTP receipt client. The root
`api.py` is included by `central_api.py`; this update registers the
new receipt route in that existing app, without creating another server.

## Configuration

The active backend URL is resolved in this order:

1. Process environment variable `CLOUDSWIFT_API_URL`.
2. The value in the repository root's existing `.env` file.
3. Default: `http://127.0.0.1:8000`.

To set the local default explicitly, add or update just this line in
the existing project-root `.env`:

```dotenv
CLOUDSWIFT_API_URL=http://127.0.0.1:8000
```

Do not overwrite the rest of the file. No real keys or .env files should
be committed. The URL must be an HTTP(S) base URL without credentials,
query parameters or a fragment. A reverse-proxy path prefix is allowed.
Restart Streamlit after changing the URL. A review or receipt from an
old backend must be resolved on that backend before starting a new session.

A future shared server uses the same variable. Do not publish the local
unauthenticated API. Team authentication, network access, deployment and
cross-laptop validation are separate integration work. The HTTP client
does not yet implement the team's future authentication scheme.

## API workflow

- `GET /health` checks the configured backend.
- `POST /api/v1/ingestions` extracts a preview.
- `POST /api/v1/ingestions/{ingest_id}/decision` saves or cancels the review.
- `GET /api/v1/ingestions/{conversation_id}/receipt` reads the committed
  LINKED record from the server's canonical SQLite database.

Receipt example (synthetic IDs):

```json
{
  "state": "SAVED",
  "conversation_id": "CONV-ONE",
  "client_id": "CLT-ONE",
  "client_name": "Demo Person",
  "linked_deals": 1,
  "follow_up_tasks": 1
}
```

An explicit 404 means no committed linked record was found; 503 indicates
a database error. An unavailable or invalid receipt is never counted as
a successful verification. A failed decision response can be recovered
from the receipt, but an inconclusive check does not automatically retry
the POST or clear the review. Receipt requests do not mutate records,
publish changes or trigger duplicate submissions.

## Local validation (PowerShell)

Run commands from the combined `cloudswift-ai-crm` repository root.
Stop existing backend and Streamlit processes first.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_paste_api_config.py tests/test_crm_routers.py tests/test_live_sync.py
```

Backend terminal:

```powershell
.\.venv\Scripts\python.exe -m uvicorn central_api:app --host 127.0.0.1 --port 8000
```

Second terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/sync/health
Invoke-RestMethod "http://127.0.0.1:8000/api/v1/ingestions/CONV-3b3648fc0a004f0888b4a724d1d27551/receipt"
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The receipt ID above came from the previous local integration test.
If using a fresh database, substitute a known committed conversation ID.
Run the unified UI, select Paste-to-Record, paste a new synthetic conversation,
review it, and save. Confirm the UI says "Saved and verified by backend".
Check the displayed conversation ID via the receipt API. Cancel a separate
preview and verify that no receipt exists for that ID. Use /sync/health to
confirm both checkpoints advance after a save without errors.

The original standalone nested api.py is not the shared server; launch
the root central_api:app. Both frontend timeouts are retained (root 300s,
nested 100s), and no schema, live-sync worker or AI model logic is changed.
