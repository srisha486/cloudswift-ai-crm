# CloudSwift AI CRM — Phase 4 frontend API standard

Baseline: main commit 3d40819 (PR #19). This update is for the **local development** environment.
It adds a read-only live synchronization panel to both Paste-to-Record frontends, a reusable JSON
HTTP client, and routes the existing Copilot question UI through the central backend. It does not
change the scoring engine, database, RAG indexing, approval transitions, schema or ingestion
workflow. The remaining Score & Risk, Client Memory and Approval Queue frontend changes must
preserve each team's existing controls. Authentication, deployment and cross-laptop validation
remain separate tasks.

## 1. Single backend configuration

Use the repository-root configuration in `cloudswift_api.py`:
`get_api_url()` resolves the process environment first, then the root `.env`, then local default
`http://127.0.0.1:8000`. Set `CLOUDSWIFT_API_URL` to the eventual approved HTTPS URL once available.
Restart Streamlit after changing the URL. Do not commit the real `.env`, keys, database files,
vector data, installation packages or test backups. Do not expose the unauthenticated API to
the internet or other laptops.

## 2. Common request client

All module frontends should import from the root helper, and use the existing API contracts:

```python
from cloudswift_api import ApiError, get_api_url, request_json

api_url = get_api_url()

try:
    data = request_json("GET", "/scores", api_url=api_url)
except ApiError as exc:
    st.error(str(exc))
    # Display an explicit unavailable state; do not present zero as real data.
```

- Use relative endpoint paths; pass query parameters using `params={...}`
  and JSON payloads using `json_body={...}`. Quote dynamic path segments with
  `urllib.parse.quote(value, safe="")`. Use actual CRM IDs, not arbitrary paths.
- Requests have bounded connection/read timeouts (default 4/30 seconds, up to 300 seconds
  for long AI calls). The helper does not follow redirects or retry writes automatically.
- On exceptions, display safe error messages and preserve review/edit inputs.
  On 409 reload the record and let the user review. On ambiguous write failure, verify record
  or receipt before retrying. 401/403 do not justify bypassing authorization.
- Validate expected response keys/types before rendering. Do not expose raw backend
  exceptions or trust AI-generated prose as verified evidence.
- Keep SQLite, scoring, ChromaDB, Gemini, and all approval writes on the FastAPI server.
- Paste-to-Record's purpose-built `post_ingestion` and `fetch_receipt` remain unchanged;
  use these for ingestion/receipt semantics rather than replacing them with generic requests.
- Authentication is deliberately not added here. The team must implement approved individual
  authentication and server-side authorization, then transmit that user's credential through
  the common HTTP client. Never use the Gemini API key as a frontend access token.

## 3. Automatic frontend refresh

Only refresh read-only panels while they are open. For example, a score list can use:

```python
@st.fragment(run_every=5)
def read_only_scores():
    try:
        data = request_json("GET", "/scores", api_url=api_url)
        st.dataframe(data["scores"])
    except (ApiError, KeyError, TypeError):
        st.warning("Score list unavailable. Check the backend.")

read_only_scores()
```

Use a recent Streamlit version with `st.fragment`. The Paste-to-Record status panel has a
manual refresh fallback for older versions. References:
https://docs.streamlit.io/develop/api-reference/execution-flow/st.fragment

- Timed polling must never call POST, PUT, PATCH, extraction, index rebuilding, score
  calculation, approval, or Gemini requests.
- A fragment redraws only its own elements, not the whole page. Keep inputs, selected
  client/deal/draft IDs, editor fields and human confirmation controls outside automatic
  fragments. Do not invoke `st.rerun()` automatically on every event.
- A manual button can reload details after a user-requested write. Polling list/detail GETs
  may show updates from other sessions; use stable IDs and recheck before any write.
- No global caching of client-specific data or credentials. Show unavailable/stale data
  explicitly and do not replace failed reads with fabricated fallback records.
- Backend synchronization (processing saved events) and frontend refresh (displaying server
  responses) are different. The 5-second frontend timer is not an exact freshness guarantee.

## 4. Current API contract (verified against the uploaded routers)

Base paths are relative to the configured central server. All currently available routes are
local-only until authentication and access controls are completed.

| Module | Endpoint | Usage |
|---|---|---|
| Common | GET /health | Backend readiness |
| Common | GET /sync/health | Global background worker health and checkpoints |
| Common | GET /changes?after=N | Committed event feed; cursor is an event version |
| Paste-to-Record | POST /api/v1/ingestions | User-triggered extraction |
| Paste-to-Record | POST /api/v1/ingestions/{ingest_id}/decision | Human-reviewed save/cancel |
| Paste-to-Record | GET /api/v1/ingestions/{conversation_id}/receipt | Verify committed record |
| Scores | GET /scores | Object: count, scores |
| Scores | GET /scores/{deal_id} | Current detail and score preview |
| Scores | POST /scores/{deal_id}/calculate | Persist score snapshot; no request body |
| Memory | GET /memory/health | Memory mode/model/index state |
| Memory | GET /memory/clients | Object: source, clients |
| Memory | GET /memory/{client_id}/conversations | Client and conversations |
| Memory | POST /memory/ask or /memory/query | client_id, question, optional top_k (1–25) |
| Memory | POST /memory/sync or /memory/index | Explicit maintenance only; not frontend polling |
| Approvals | GET /approvals | Object: count, drafts; optional deal_id query |
| Approvals | POST /approvals/sync | Explicit sync; optional deal_id, include_unset, dry_run |
| Approvals | GET /approvals/{draft_id}/audit | Audit history |
| Approvals | PUT /approvals/{draft_id}/edit | draft_message, reviewed_by, reviewer_note |
| Approvals | POST /approvals/{draft_id}/approve | reviewed_by, optional reviewer_note |
| Approvals | POST /approvals/{draft_id}/reject | reviewed_by, non-empty reviewer_note |
| Copilot | POST /copilot/ask | JSON question; response answer, sql, rows |

## 5. Handover by module

**Paste-to-Record — Kirthana.** Both frontends use the new `render_sync_status(API)` helper.
While a page is open it polls GET /sync/health and displays global readiness, the event version,
deal and memory checkpoints, and last completed worker poll. A stale or invalid health response
must not appear as synced. The global checkpoint is not a per-conversation delivery receipt
or proof that every other frontend has refreshed. Save confirmation remains the separate
receipt API. The original manual Reconnect control remains for re-enabling the form after
an offline full-page check; background polling does not reset unsaved text or automatically
submit anything.

**Score & Risk — Srisha.** Read from GET /scores and GET /scores/{deal_id}. Explicitly
calculate via POST /scores/{deal_id}/calculate. The current calculator does not accept
manual score input/override writes, and the UI currently supports such controls. Define and
test a separate validated endpoint for those controls before removing their local implementation.
Preserve score breakdown, filtering, sorting and override behavior.

**Client Memory — Maria.** Read clients and conversation history through GET endpoints.
Submit the question once using POST /memory/ask. Preserve selected client, question and citations.
Do not reindex on each frontend rerun. Require actual SQLite source for the production shared
CRM rather than silently showing a synthetic fallback. Review the explicit maintenance controls,
server-side authorization and client isolation before deployment.

**Approval Queue — Katerina.** Read list and audit using GET. Use the current PUT edit and
POST decision endpoints only on explicit user actions. Reject requires a reason. Do not auto-send
messages or auto-approve. Existing manual New Draft, dataset import and other local controls have
no equivalent general endpoint yet; agree on validated APIs or intentional limitations before
replacing those controls. Test conflict handling and audit history.

**Pipeline Copilot — Sanju.** Existing Ask screen now calls the shared helper
`ask_copilot(question, api_url=API)` instead of importing the local pipeline service.
The UI still shows the answer, chart, SQL and rows. User-driven queries are not auto-repeated.
Pipeline summary endpoint, SQL allowlisting/read-only guard review, authentication and secure
deployment are still pending. An existing natural-language query success does not prove SQL
security.

## 6. Install and validate locally (PowerShell)

Follow the separate kit README to preview and install from a fresh feature branch. Then run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_frontend_api_standard.py tests/test_paste_api_config.py tests/test_crm_routers.py tests/test_live_sync.py
```

The new tests cover HTTP client behavior, status validation, panel isolation and Copilot contract.
They do not substitute for real browser/Streamlit integration tests. Set an explicit local URL
in the terminal that will launch Streamlit, and run exactly one backend worker.

Terminal 1:
```powershell
.\.venv\Scripts\python.exe -m uvicorn central_api:app --host 127.0.0.1 --port 8000
```

Terminal 2:
```powershell
$env:CLOUDSWIFT_API_URL = "http://127.0.0.1:8000"
.\.venv\Scripts\python.exe -m streamlit run app.py
```

1. Open Paste-to-Record. Check the live panel.
2. Type synthetic text without clicking Extract. Leave the screen open more than 10 seconds.
   Verify that status changes independently of the form and input remains unchanged.
3. Save a new synthetic conversation through the existing review workflow. Verify the receipt,
   then watch the global event and both checkpoint numbers catch up without a manual sync.
4. In a review with unsaved inputs, stop the local backend. The status becomes unavailable.
   The form is preserved. Restart the backend (do not change to a different database).
   The status should recover. If controls were disabled by a page-level offline check,
   use the existing Reconnect button. Do not replay a timed-out write.
5. Open Pipeline Copilot and ask about the new synthetic client. Confirm one POST
   /copilot/ask appears in the backend terminal. Verify answer, SQL and rows. Switch pages
   or wait: no new AI call should occur without an explicit click.
6. Confirm backend status, save receipts and prior behavior. Test both Paste-to-Record entry points.
   Ensure reviewer confirmation is still required; check errors are not displayed as zero or success.

After passing tests, stage **only** the listed source and standard/test files. Review git diff.
Open a PR and merge after team review; do not claim Phase 4 is complete for the other three
frontends until their local dependencies and API gaps are addressed.
