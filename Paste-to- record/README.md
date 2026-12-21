CloudSwift CRM · Paste-to-Record
Turn a WhatsApp chat, email, or call note into a CRM record. A salesperson can review the customer, deal, and next action alongside the original conversation before saving.

Streamlit · FastAPI · Google Gemini · SQLite

Run locally · Try a sample · API · Database · Troubleshooting
Local demo — Use synthetic customer data only. The app sends conversation text to Gemini for extraction. Confirmed CRM records are stored locally in SQLite.

How it works
1. Paste — Choose WhatsApp, Email, or Call Notes. Enter the original conversation date and time in IST and paste the text.
2. Extract — Select Extract details. FastAPI checks for a previously saved conversation. For a new interaction, Gemini extracts the contact, deal details, and commitments.
3. Review — The second screen shows the original conversation beside the record preview. Check the customer, budget, deadlines, and follow-ups. Resolve any suggested client or deal matches.
4. Decide — Select Save record to write the approved information to SQLite. Choose Cancel review to return to the conversation without creating CRM records.
What the module handles
Feature	What to check in the preview
Contact matching	Name, company, role, email, and phone. Two people with the same name may belong to different companies.
Deal details	Requirements, objections, competitors, budget in INR, budget certainty, and implementation deadline
Activities	A product demo request can appear as an activity on an existing deal.
Follow-ups	The promised action, who owns it, and when it is due. Relative dates use the conversation date.
Duplicate protection	Repeating the same saved interaction should show Already saved. A later message from the same client can still be a new interaction.
Review history	Manual matching decisions can record the reviewer, reason, and time. Source evidence helps trace extracted fields back to the conversation.
Run locally
Open the module folder in VS Code. Run these commands in PowerShell from the folder containing frontend.py, api.py, and database.py. Use the same folder for both servers so they read the same database.
1. Set up the environment once
The local demo used Python 3.14 and Streamlit 1.68.0. Skip the first command if you already have a working .venv.
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install streamlit==1.68.0 requests fastapi uvicorn
Create a local .env file beside api.py and replace the placeholder with your Gemini API key.
GOOGLE_API_KEY=your_api_key_here
Keep the key private. Exclude .env, .venv/, local databases, backups, and Python caches from Git.
2. Start the backend in Terminal 1
.\.venv\Scripts\python.exe database.py
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000
Leave this terminal running. Open API health and look for {"status":"ready"}. This confirms the API is reachable. Live extraction also requires Gemini access.
3. Start the frontend in Terminal 2
In VS Code, select Terminal → New Terminal and run the following command.
.\.venv\Scripts\python.exe -m streamlit run frontend.py --server.address 127.0.0.1 --server.port 8501 --theme.base light --theme.primaryColor "#524bd4"
Open Paste-to-Record. Keep both terminals running while using the app. Press Ctrl+C in each terminal when finished.
Try a sample
Choose WhatsApp, set 21 December 2026 and 10:30 IST for this example, then paste the following synthetic conversation.
Customer number: +91 00000 10876

Kavya Menon: Hi, I am Kavya Menon, Director at Nexora Solutions.
My email is kavya.menon@example.org.
We need a CRM system with automated lead management.
Our approved budget is INR 12,00,000.
We want implementation completed by 20 March 2027.

CloudSwift: I will send the detailed proposal by 28 December 2026.
Select Extract details and compare the preview with the source.
Field	Expected result
Customer	Kavya Menon · Nexora Solutions
Deal	CRM system with automated lead management
Approved budget	₹12,00,000, stored as 1200000
Implementation deadline	20 March 2027
Follow-up	Send the detailed proposal
Owner	Salesperson
Follow-up due	28 December 2026
The proposal is due in December. The customer's implementation deadline is in March. Check both dates before saving.

To test duplicate protection, save once in a test database, then select Extract details again with the exact same channel, date, time, and message. Expect Already saved. If the sample already exists, use its original timestamp for this check. Changing the time can create a separate interaction.
Validation and review
- Enter a channel, date, time, and meaningful text of up to 30,000 characters.
- A new client needs a name and at least one contact method. The UI checks email format and supports 10-digit Indian phone numbers with an optional +91 prefix.
- Check tentative budgets, missing dates, and unclear task assignments against the original text. A missing date can remain unknown.
- When several matches are possible, select only a verified client and deal. Enter your reviewer name or ID when prompted. Create a separate client only when the option is available and the customer is distinct.
- If a commitment is missing or incorrect, cancel the review and check the source before saving.
API
Open Swagger UI to inspect request schemas and try the endpoints.
Method	Endpoint	Purpose
GET	/health	Check API availability
POST	/api/v1/ingestions	Submit a conversation for extraction or identify a duplicate
POST	/api/v1/ingestions/{ingest_id}/decision	Confirm or cancel a specific preview
Example request for a new preview
{
  "channel": "Email",
  "occurred_at": "2026-12-21T10:30:00+05:30",
  "text": "I am Asha Rao at Example Textiles. My email is asha@example.org. We need a CRM for our sales team."
}
For a new preview, expect ingest_id, state set to REVIEW, and preview. Use the returned ID in the decision URL. Send {"confirm": false} to cancel. For approval, set confirm to true and supply any required choice, reviewer, or deal_id from the review. A saved duplicate can return SKIP_DUPLICATE_INTERACTION with its original conversation ID.
Database
The local SQLite database is data/cloudswift.db. A client can have several conversations and deals. Each follow-up belongs to a conversation and can link to a deal.
Table	Purpose
clients	Customer names, companies, and roles
client_identifiers	Original and normalized phone numbers and email addresses used for matching
conversations	Original text, channel, timestamp, duplicate fingerprint, and review details
deals	Sales opportunities, budgets, status, and deadlines
conversation_deals	Links between conversations and deals
tasks	Follow-up actions, owners, due dates, and date confidence
extraction_evidence	Extracted values and supporting text
Verify a saved follow-up
Run this read-only check in a third PowerShell terminal after saving the sample. It displays each matching conversation and any linked deals and tasks.
@'
from pathlib import Path
import sqlite3
from database import DB_PATH

uri = Path(DB_PATH).resolve().as_uri() + "?mode=ro"
db = sqlite3.connect(uri, uri=True)
db.row_factory = sqlite3.Row
rows = db.execute("""
    SELECT v.conversation_id, c.full_name, c.company_name,
           d.title, d.current_budget_inr, d.deadline,
           t.description, t.due_date, t.owner
    FROM conversations v
    JOIN clients c ON c.client_id = v.client_id
    LEFT JOIN conversation_deals cd ON cd.conversation_id = v.conversation_id
    LEFT JOIN deals d ON d.deal_id = cd.deal_id
    LEFT JOIN tasks t ON t.conversation_id = v.conversation_id
        AND (t.deal_id = d.deal_id OR t.deal_id IS NULL)
    WHERE c.full_name = ? AND c.company_name = ?
""", ("Kavya Menon", "Nexora Solutions")).fetchall()
print([dict(row) for row in rows])
db.close()
'@ | .\.venv\Scripts\python.exe -
Project files
File	Responsibility
frontend.py	Streamlit input, review, validation, and save confirmation
api.py	FastAPI entry point used by the UI
main.py	Preview, matching, follow-up handling, review, and saving
extraction.py	Gemini requests and extraction validation
database.py	SQLite schema, connections, and duplicate checks
app.py	Application entry point imported by the deal-review test
test_deal_review.py	Automated review and replay test
requirements.txt	Python dependencies
data/synthetic/raw_conversations.json	Sample conversations used as input
data/synthetic/expected_extractions.json	Reference answers for comparing extraction results
data/synthetic/duplicate_test_cases.json	Example client records and expected matching decisions
Verification status
The local Kavya Menon test confirmed that the UI saved the client, CRM deal, ₹12 lakh budget, implementation deadline, and salesperson follow-up together in SQLite. The automated deal-review and replay test also passed. Run it from the project folder with this command.
.\.venv\Scripts\python.exe .\test_deal_review.py
The follow-up recovery change applies to qualifying new previews. It does not backfill previously saved records. Review older conversations separately if a promised task is missing. AI results can vary, so compare each preview with its source.
Troubleshooting
Symptom	What to do
Extract details is disabled	Check the text and API health. Start FastAPI if needed, then refresh the UI.
Browser refuses the connection	Check which terminal stopped. FastAPI uses port 8000 and Streamlit uses 8501.
Windows reports error 10048	A process already uses the port. Check the health endpoint and confirm the running server belongs to this project before starting another copy.
Gemini returns 503	Keep the original conversation and retry later. If the save outcome is unclear, check SQLite before resubmitting.
An expected client is missing	Verify both terminals use the same project folder and inspect its data/cloudswift.db before creating another client.
Backend edits have no effect	Restart FastAPI after editing Python files. The launch command above runs without automatic reload.