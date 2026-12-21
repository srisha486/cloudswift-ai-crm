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
Keep the API key private. Do not commit .env or .venv/ to GitHub.
3. Initialize the database and start the backend
python database.py
python -m uvicorn api:app --reload
API documentation: http://127.0.0.1:8000/docs
4. Start the user interface
Open a second PowerShell terminal in the same project directory:
.\.venv\Scripts\Activate.ps1
python -m streamlit run frontend.py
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