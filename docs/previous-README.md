# CloudSwift AI-CRM — integrated demo entry point

**Start here** — [Windows setup, two-session checks and team handover](TEAM_HANDOVER.md).

For the current five-module workspace, initialize the shared database using the
existing repository setup, then start **central_api:app** and **app.py**, not
the legacy one-module examples below. On Windows, use `start.bat` after setting
up the virtual environment and database. See [SECURITY.md](SECURITY.md) for
local regression commands, secure hosting constraints and demo limitations.
Synthetic data only. Do not commit keys or databases.

The original Paste-to-Record module notes follow for historical context.

CloudSwift AI CRM – Paste-to-Record
Overview
Paste-to-Record is a CRM module that converts unstructured client conversations into structured business records using AI. Instead of manually entering client details, deals and follow-up tasks, users can paste an email, WhatsApp conversation or call note, review the extracted information and save it to the CRM.

The module focuses on accurate recording, duplicate prevention and human approval before business records are saved.
Key Features
- AI-powered extraction: Identifies client details, company names, deals, budgets, deadlines and follow-up tasks from conversations.
- Source evidence: Retains supporting conversation text for extracted information. Unknown values are not invented.
- Client and deal matching: Checks existing records and supports review of ambiguous matches.
- Duplicate detection: Uses SHA-256 fingerprints to prevent repeated conversations from creating duplicate records.
- Human review: Allows users to review extracted information and confirm or cancel the proposed changes.
- Database recording: Stores approved business records in SQLite and preserves source conversation information for traceability.
How It Works
```mermaid
flowchart TD
    A[Paste client conversation] --> B[FastAPI backend]
    B --> C{Duplicate check}
    C -->|Duplicate| D[Skip duplicate]
    C -->|New| E[Gemini AI extraction]
    E --> F[Validate and match existing records]
    F --> G[Review extracted information]
    G -->|Confirm| H[Save business records to SQLite]
    G -->|Cancel| I[Discard proposed business changes]
```
Technology Stack
Technology	Purpose
Python	Core processing and business logic
Google Gemini	Extracts structured information from conversations
Pydantic	Validates structured data and API requests
FastAPI	Connects the user interface to backend logic
Streamlit	User interface for pasting and reviewing conversations
SQLite	Persistent storage for CRM records
SHA-256	Conversation fingerprinting for duplicate detection
User Interface
The following is an illustrative layout of the two-stage interface, not a screenshot of the application.

1. Paste conversation
+------------------------------------------------------+
| CloudSwift CRM  /  Paste-to-Record                    |
|                                                      |
| Channel: [ Email / WhatsApp / Call Notes ]            |
| Conversation date and time: [ Select date/time ]      |
|                                                      |
| Paste client conversation                            |
| +--------------------------------------------------+ |
| | Paste email, message or call notes here...        | |
| +--------------------------------------------------+ |
|                                                      |
|                    [ Extract Information ]           |
+------------------------------------------------------+
2. Review and record
+------------------------------------------------------+
| Review Extracted Information                         |
|                                                      |
| Client: Kavya Menon                                  |
| Company: Nexora Solutions                            |
| Deal: CRM system                                     |
| Budget: INR 12,00,000                                 |
| Deadline: 20 March 2027                              |
|                                                      |
| Follow-up: Prepare proposal                          |
| Due date: 28 December 2026                            |
|                                                      |
| Review source evidence and any matching conflicts.   |
|                                                      |
|       [ Cancel ]             [ Confirm & Save ]      |
+------------------------------------------------------+
Project Structure
File	Responsibility
api.py	FastAPI endpoints and review decisions
main.py	Extraction preview and approved-record saving workflow
extraction.py	AI extraction and structured conversation models
database.py	SQLite connection and database initialization
frontend.py	Streamlit user interface
requirements.txt	Python dependencies
data/	Local database storage
.env	Local API key configuration (not committed)
Setup and Run
1. Install dependencies
Open PowerShell in the project directory.
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
2. Configure the Gemini API key
Create a .env file in the project root:
GOOGLE_API_KEY=your_api_key_here
Create the separate local service credential once with python crm_auth.py --init-local
before starting both services. See SECURITY.md for hosting and checks.
Keep the API key private. Do not commit .env or .venv/ to GitHub.
3. Initialize the database and start the backend
python database.py
python -m uvicorn central_api:app --host 127.0.0.1 --port 8000
API documentation requires the internal service key.
4. Start the user interface
Open a second PowerShell terminal in the same project directory:
.\.venv\Scripts\Activate.ps1
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
Open http://localhost:8501 in your browser.
API Endpoints
Method	Endpoint	Purpose
GET	/health	Check backend availability
POST	/api/v1/ingestions	Submit a conversation and obtain a review preview
POST	/api/v1/ingestions/{ingest_id}/decision	Confirm or cancel the proposed record changes
Example Result
The end-to-end workflow was verified using a conversation involving Kavya Menon from Nexora Solutions. The approved records included a CRM system deal with a budget of INR 12,00,000, a deadline of 20 March 2027 and a proposal follow-up due on 28 December 2026.
Current Status
The core Paste-to-Record workflow is operational, including AI extraction, review, duplicate handling and SQLite recording. The Streamlit-to-FastAPI-to-database flow has been verified. Full regression coverage and production CRM integration are not claimed as complete.
Module Purpose
Paste-to-Record reduces manual CRM data entry while keeping users in control of what is recorded. It is designed as a recording module within CloudSwift AI CRM, rather than a complete CRM application.

## Paste-to-Record integration

Use one backend on the host that owns `data/cloudswift.db`. A schema ZIP creates the same
tables on another machine, but separate database copies do not share writes. Keep credentials
and database files out of Git. Use synthetic records for integration tests.

### What happens after approval

The save transaction now appends one row to `paste_changes` with a version, UTC time,
conversation ID, client ID, linked deal IDs and task IDs. The table and its unique save index
are created on first use. Existing records are preserved and do not get historical events.
A cancelled preview, duplicate replay or failed transaction should produce no save event.

### How other modules can read updates

Each trusted backend consumer on the same host can import the helper below. It returns up to
100 committed changes in ascending order. It does not start scoring, generate drafts, send
messages or update another computer by itself.

```python
from paste_sync import changes_after
events = changes_after(0)  # Replace 0 with this consumer's last successful version.
for event in events:
    print(event["version"], event["action"], event["conversation_id"])
```

On first connection, load existing records too. On each page open or background poll,
read changes after your own saved version until caught up. For SAVED events read the current
rows by client_id, conversation_id, deal_ids and task_ids. A list can be empty. For
refresh_required reload affected data from SQLite. Store the version only after successful
processing. Use stable IDs to prevent duplicate work on retry. Keep human approval mandatory.

### Local checks

Run from the project root in the activated virtual environment.

```powershell
python test_paste_sync.py
python check_module1.py
python test_deal_review.py
```

The duplicate suite checks 25 matching decisions, four review decisions and five corrective
operations using synthetic fixtures. AI is simulated. Corrections are local Python functions
in paste_review.py, not public routes or UI controls. Use them only after human verification
and a database backup. A current revision, explicit confirmation, reason and reviewer are
required. Review how extra tables reference clients and deals before applying any corrections
on an integrated database. Conflicting foreign keys can prevent a correction.

### Team acceptance test — pending until demonstrated

Use the combined app on one host. Record the initial total budget. Save one new synthetic
chat with a confirmed INR 12 lakh deal and one salesperson commitment. Check the client,
deal and task IDs and the SAVED version. Without running manual sync scripts, verify a
score with reasons, a cited answer restricted to that client, one unsent draft for approval
and a budget increase of INR 12 lakh. Replay the identical channel, time and text. Verify
no new event, client, task, draft or budget increase. Record team results before claiming
end-to-end completion.
