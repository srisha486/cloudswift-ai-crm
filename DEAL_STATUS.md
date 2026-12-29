# Deal status correction | CloudSwift

This patch leaves the shared schema unchanged. New deals created in Paste-to-Record start at Discovery with status OPEN. This assumes a newly created sales opportunity is active. Existing linked deals keep their current values. Other import paths must still set their own status.

## Local check

From the cloudswift-ai-crm root in PowerShell run these separately.

    .\.venv\Scripts\python.exe -m pytest -q tests/test_deal_reports.py
    .\.venv\Scripts\python.exe review_deal_status.py

The second command lists unclassified deals locally. It makes no changes. Keep this list private. If the tests fail, stop before applying any data correction.

## Optional correction after review

Check the original interaction and current business outcome for each ID. Only select deals independently confirmed to be OPEN at Discovery. Skip closed, ambiguous or more advanced deals. During a maintenance window stop the CRM services and other writers first. Replace the example ID with the full reviewed ID. Additional IDs may be separated by spaces.

    .\.venv\Scripts\python.exe review_deal_status.py --confirm-open-discovery DEAL-REPLACE-ME

The tool backs up the root data/cloudswift.db to CloudSwiftBackups under your home folder, runs quick_check and updates only rows whose status and stage are both NULL. A missing, repeated or classified ID rolls back the batch. Protect the backup like the original database. It covers SQLite only. To recover, stop all writers and have the database owner restore the verified snapshot to a fresh location before swapping databases. Do not overwrite active database files.

## Retest

Restart the original FastAPI server with the repository virtual environment.

    .\.venv\Scripts\python.exe -m uvicorn central_api:app --host 127.0.0.1 --port 8000

Keep Streamlit on port 8501. Ask these two questions exactly.

- Show me all open deals and their lead scores
- How many deals are currently in the pipeline? Show the highest-value deals.

These questions use fixed read-only SQL. The summary counts all deals, confirmed open deals and missing statuses separately. Details show up to 100 open deals by lead score or five by current budget. Missing scores remain visible. Other questions still use generated SQL and require provider access.

With 19 unclassified deals and no other changes, expect 19 total, 0 confirmed open and 19 missing status. After correcting one verified open Discovery deal, expect 19 total, 1 confirmed open and 18 missing status. Check approval drafts and sync separately. This correction does not publish new interaction events, backfill draft dates or change the theme.
