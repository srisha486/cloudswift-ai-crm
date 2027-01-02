# CloudSwift AI CRM — Frontend API standard

Local development baseline: main commit c19b57a (PR #20), extended by the remaining frontend migration.
Paste-to-Record, Copilot, Score & Risk, Cited Client Memory, and Approval Queue now use the common
configured central API for their module operations. Backend synchronization and frontend refresh
remain separate. Authentication, secure shared connectivity, deployment and cross-laptop validation
are not included.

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

Use a recent Streamlit version with `st.fragment`. The shared status and read-only data panels have a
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
| Scores | PUT /scores/{deal_id}/edit | Validated score inputs and expected_revision |
| Memory | GET /memory/overview | CRM clients, linked conversation count, index count, AI mode |
| Memory | GET /memory/health | Memory mode/model/index state |
| Memory | GET /memory/clients | Object: source, clients |
| Memory | GET /memory/{client_id}/conversations | Client and conversations |
| Memory | POST /memory/ask or /memory/query | client_id, question, optional top_k (1–25) |
| Memory | POST /memory/sync or /memory/index | Explicit maintenance only; not frontend polling |
| Approvals | GET /approvals | Object: count, drafts; optional deal_id query |
| Approvals | POST /approvals | Create a manual Pending draft |
| Approvals | GET /approvals/audit | Latest audit events; limit 1–500 |
| Approvals | POST /approvals/import-synthetic | Explicit QA import; disabled by default |
| Approvals | POST /approvals/sync | Explicit sync; optional deal_id, include_unset, dry_run |
| Approvals | GET /approvals/{draft_id}/audit | Audit history |
| Approvals | PUT /approvals/{draft_id}/edit | draft_message, reviewed_by, reviewer_note, expected_revision |
| Approvals | POST /approvals/{draft_id}/approve | reviewed_by, optional reviewer_note, expected_revision; optional edited draft_message |
| Approvals | POST /approvals/{draft_id}/reject | reviewed_by, non-empty reviewer_note, expected_revision; optional edited draft_message |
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

**Score & Risk — Srisha.** The metrics and filtered score list poll GET /scores every 5 seconds
while displayed. The Deal Inspector and edit form use a fixed revision snapshot. Refresh Records
reloads the editor; switching deals discards the previous editor's inputs. Save & Recalculate sends
one PUT /scores/{deal_id}/edit. The backend validates and atomically writes the stage, current
whole-INR value, budget status, and saved score indicators using the existing schema. The scoring
engine and rule-based prediction presentation remain; no training or new AI model is claimed.
The revision is checked in the database write transaction, including automatic recalculation, and
a conflict returns 409. A change to score fields does not automatically change the deal status or
rewrite already-created approval drafts.

**Client Memory — Maria.** Counts/client list and selected client's history poll GET
/memory/overview and GET /memory/{client_id}/conversations. Refresh client selector loads new
options without a timed rerun of the question widget. Questions are sent once to POST /memory/ask
on explicit click; responses include conversation citations. Central queries and index operations
use SQLite only, not a dataset/sample substitute. Retrieved chunks are checked against live linked
client conversations. Explicit Sync New Records and confirmed Rebuild ChromaDB Index are retained;
no reindex is triggered by GET polling. The backend may sync on an explicit ask, as before.
Sidebar status and selector options refresh on a normal full page rerun, not by polling.

**Approval Queue — Katerina.** Metrics and a read-only overview poll GET /approvals. Click Refresh
review cards to reload the queue's editable controls, filters and notification snapshot. New Draft
uses POST /approvals, and saving edits, approval and rejection use the existing API with the
expected revision. The backend checks status/revision plus records an audit event in one write
transaction; reject needs a reason. An edited message can be committed atomically with a decision.
Older API callers can omit the revision for compatibility; the migrated UI always supplies it.
Global audit now comes from GET /approvals/audit. Explicit Sync From Shared Deals retains backend
eligibility and duplicate checks; the background worker handles eligible new saved deals.
The old synthetic dataset import is now a confirmed server-side QA operation: disabled unless
CLOUDSWIFT_ALLOW_QA_IMPORT=1 is set on a local synthetic-only server. Do not enable on a shared
or real-customer DB. The existing legacy importer commits each draft separately; check results before
retrying a failed batch. No email or WhatsApp is sent by approving a draft.

**Pipeline Copilot — Sanju.** Existing Ask screen now calls the shared helper
`ask_copilot(question, api_url=API)` instead of importing the local pipeline service.
The UI still shows the answer, chart, SQL and rows. User-driven queries are not auto-repeated.
Pipeline summary endpoint, SQL allowlisting/read-only guard review, authentication and secure
deployment are still pending. An existing natural-language query success does not prove SQL
security.

## 6. Install and validate locally (PowerShell)

Follow the separate kit README to preview and install from a fresh feature branch. Then run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_remaining_frontend_api.py tests/test_frontend_api_standard.py tests/test_paste_api_config.py tests/test_crm_routers.py tests/test_live_sync.py
```

Tests cover API client behavior, revision conflicts, score persistence, approval audit and validation, SQLite-only citations, and read-only refresh.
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

7. Use two Streamlit tabs on localhost. In tab A, save a new synthetic conversation with a
   confirmed budget and an open salesperson follow-up. In tab B, leave each live panel open
   in turn (repeat with a fresh synthetic conversation for each panel). Confirm new deals,
   linked clients/history and eligible Pending drafts appear without manually syncing the backend.
   Polling is best effort, not an exact time guarantee; wait for both backend checkpoints.
8. Score & Risk: click Refresh Records, select the new deal, compare the score to GET /scores/{id},
   edit one synthetic field, save, and verify it persists. In a second session update the same deal
   before the first saves; the stale save must be rejected or disabled. Refresh and review.
9. Memory: refresh client selector, choose the new client, ask its approved budget, and verify
   the source text matches the saved conversation. When another conversation is added to that
   client, history should update while the question input is untouched.
10. Approval: refresh review cards, inspect the generated draft, check score and due date;
    test manual creation, editing, approving one synthetic draft and rejecting a different
    synthetic draft with a reason. Verify audit history and check another stale reviewer cannot
    overwrite a newer decision. No message should be sent. Leave QA dataset import disabled.
11. Stop/restart the backend while leaving a panel open; it should show unavailable rather than
    real-looking zero counts and recover after restart. Do not automatically retry uncertain writes.

Stage only the installer-listed source files. Run tests and real local browser checks before
opening a PR. Merge after team review. Even after merging, remote authentication, network
access, deployment and cross-laptop integration testing remain unfinished.
