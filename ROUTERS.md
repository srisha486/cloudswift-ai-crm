# CloudSwift local router setup

Built against commit defe6e0. Keep the server bound to 127.0.0.1 and use one worker. This package does not add login or network access. Reviewer names are supplied by the caller. Use synthetic data only.

Extract into the combined repository beside central_api.py. The ZIP adds src/router.py, approval_queue/router.py, tests/test_crm_routers.py and this guide. If a teammate has added any of those files, compare them before replacing anything. No dependencies beyond the current FastAPI, Pydantic 2, pytest and TestClient environment are needed.

## Check and start

Run from the combined project in PowerShell. The tests create temporary databases using database_schema.sql and the existing approval initializer. They do not use your CRM records.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_crm_routers.py
```

After the tests pass, stop the current Uvicorn process with Ctrl+C in Terminal 1 and restart it. Leave Streamlit running.

```powershell
.\.venv\Scripts\python.exe -m uvicorn central_api:app --host 127.0.0.1 --port 8000
```

In Terminal 2, list the nine operations. Some FastAPI versions defer router expansion, so central_api.py can report pending routes even when they work. Check the actual HTTP responses too.

```powershell
$base = 'http://127.0.0.1:8000'
(Invoke-RestMethod "$base/openapi.json").paths.PSObject.Properties.Name | Where-Object { $_ -match '^/(scores|approvals)' }
$deal = 'DEAL-439c275736db4e2aa3dcfc3b3d34be96'
Invoke-RestMethod "$base/scores/$deal"
Invoke-RestMethod "$base/approvals?deal_id=$deal"
```

## Test Rohan's synthetic deal

GET /scores previews all linked deals. GET /scores/{deal_id} previews one. POST calculate writes one snapshot to deal_scores, keeping manual overrides and leaving the stage, budget and status in deals unchanged. A blank stage may display as Discovery in the scoring inputs. Run the following only if you intend to save that score. The sync preview does not create a draft.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/scores/$deal/calculate"
$sync = "$base/approvals/sync?deal_id=$deal&include_unset=true"
Invoke-RestMethod -Method Post -Uri "$sync&dry_run=true" | ConvertTo-Json -Depth 5
```

Check eligible for Rohan's deal ID. His status was null. By default sync processes only OPEN deals. The explicit include_unset option requires a single deal ID, an open salesperson task on the latest conversation, and a saved score for that conversation. WON and LOST are excluded. If no deal is eligible, inspect skipped for the reason.

To create one pending draft and check its audit trail, run this once after reviewing the preview.

```powershell
$result = Invoke-RestMethod -Method Post -Uri $sync
$result | ConvertTo-Json -Depth 5
(Invoke-RestMethod "$base/approvals?deal_id=$deal").drafts | Format-List
if ($result.created -eq 1) {
    $id = $result.draft_ids[0]
    Invoke-RestMethod "$base/approvals/$id/audit"
}
```

A repeat sync skips an existing shared_deals draft for the same deal and conversation, even after a review. It does not overwrite edits or update old placeholders. Drafts use the saved score and risk at creation, plus the earliest open salesperson task date for that conversation or the deal deadline. Recalculate first if inputs changed. One draft covers the deal and latest conversation, not each task.

## Review operations

Use Swagger at http://127.0.0.1:8000/docs for a synthetic pending draft. Replace {draft_id} with its numeric ID. Approval and rejection are final in this API. No messages are sent.

| Operation | JSON body |
| --- | --- |
| PUT /approvals/{draft_id}/edit | `{"reviewed_by":"Kirthana","draft_message":"Hi Rohan, can we review the proposal?"}` |
| POST /approvals/{draft_id}/approve | `{"reviewed_by":"Kirthana"}` |
| POST /approvals/{draft_id}/reject | `{"reviewed_by":"Kirthana","reviewer_note":"Please correct the proposal date."}` |

Review actions call approval_service.update_status. The review lock protects one API process only. Avoid simultaneous direct UI writes. The new API sync uses its own transaction for draft and audit creation because the older service sync uses placeholder scores. Existing Streamlit buttons still run their existing logic. These endpoints run on request. Background scheduling, UI rewiring and cross-laptop authentication remain separate work.

The existing combined database must have deal_scores, approval_queue and approval_audit. Do not run seeders. If approvals return 503, verify CLOUDSWIFT_DB_PATH is unset or resolves to the central data/cloudswift.db and check the tables. Keep .env and database files out of Git.
