# CloudSwift CRM | Paste-to-Record

Paste-to-Record helps a salesperson turn a WhatsApp message, email, or call note into a CRM record. It extracts the customer details, deal information, and promised follow-ups, then shows a preview for the salesperson to review before saving.

**Built with** Python · FastAPI · Gemini · Pydantic · SQLite

## What it looks like in practice

Imran from Greenfields Agri Tech asks for a product demonstration. The salesperson replies:

If Imran already has a matching client record and one eligible CRM deal, the preview can show:

| Field | Preview |
|---|---|
| Customer | Imran Qureshy, Greenfields Agri Tech |
| Existing deal | CRM |
| Activity | Product demonstration |
| Follow-up task | Share the product demo link |
| Task owner | Salesperson |
| Due date | 24 December 2026 |

The salesperson checks the proposed deal and confirms. The backend saves the conversation and links the follow-up task to that deal.

## Key features

- **Extract customer and deal details.** Capture names, companies, contact information, requirements, budgets, and deadlines from the conversation.
- **Keep the meaning of the original message.** “Around 40 lakh” becomes `4000000` INR with a tentative budget status. Missing details stay empty.
- **Capture commitments.** Turn a specific promise into a task with an owner and a due date when the source provides one.
- **Identify returning customers.** Use contact identifiers to find an existing client. Ambiguous matches go to the salesperson for review.
- **Prevent duplicate saves.** Submitting the same saved interaction again returns its original conversation ID.
- **Keep evidence for review.** Store supporting quotes alongside the extracted values so the team can trace a record back to its source.

## How the backend works

| Step | What happens |
|---|---|
| **1. Submit** | FastAPI receives the conversation text, channel, and timestamp. |
| **2. Extract** | Gemini identifies the contact, deals, and tasks. The backend checks the output structure and verifies quoted evidence against the original text. |
| **3. Review** | The salesperson checks the preview, resolves any client or deal match, and confirms or cancels. |
| **4. Save** | SQLite stores the confirmed conversation and links it to the relevant client, deal, tasks, and evidence. |

## Run locally on Windows

Open PowerShell in the project folder. For first-time setup, create a virtual environment and install the dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Create a `.env` file in the project root for your Gemini API key. Keep this file private.

```dotenv
GOOGLE_API_KEY=your_api_key_here
```

Initialize the local database and start the server:

```powershell
.\.venv\Scripts\python.exe database.py
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Open [Health Check](http://127.0.0.1:8000/health) to check for `{"status":"ready"}`. Open [API Docs](http://127.0.0.1:8000/docs) to try a request. Keep the server terminal open while using the API.

## Try a synthetic conversation

In a second terminal, preview the bundled sample `CONV-001`:

```powershell
.\.venv\Scripts\python.exe main.py CONV-001
```

To review the sample and confirm a save to `data/cloudswift.db`:

```powershell
.\.venv\Scripts\python.exe main.py CONV-001 --save
```

The synthetic files have three different purposes:

| File in `data/synthetic/` | Purpose |
|---|---|
| `raw_conversations.json` | The original messages used as sample inputs. |
| `expected_extractions.json` | Reference answers for checking extraction quality. |
| `duplicate_test_cases.json` | Scenarios for checking client matching and duplicate handling. |

## API reference

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/health` | Check service and database readiness. |
| `POST` | `/api/v1/ingestions` | Submit a conversation for preview or identify an existing duplicate. |
| `POST` | `/api/v1/ingestions/{ingest_id}/decision` | Confirm or cancel a pending preview. |

Accepted channels are `WhatsApp`, `Email`, and `Call Notes`. Include a timezone offset in the timestamp, for example `2026-12-21T10:30:00+05:30`.

## Main files

| File | Responsibility |
|---|---|
| `api.py` | Starts the FastAPI service and exposes the endpoints. |
| `extraction.py` | Calls Gemini, validates extracted values, and converts amounts and dates. |
| `main.py` | Coordinates previews, matching, review decisions, and saving. |
| `database.py` | Initializes SQLite and handles identity and duplicate checks. |
| `app.py` | Provides the FastAPI application used by the deal-review test. |
| `test_deal_review.py` | Tests deal confirmation, task linking, and duplicate replay. |

## Testing and current status

Run the offline regression test:

```powershell
.\.venv\Scripts\python.exe test_deal_review.py
```