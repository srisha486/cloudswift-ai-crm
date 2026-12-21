import sqlite3
from contextlib import closing
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import uuid4
from fastapi import FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool
from database import get_connection
from extraction import Conversation
from main import preview, save_reviewed

app = FastAPI(title="CloudSwift | Paste-to-Record")
pending = {}
lock = Lock()

# 1. Conversation input
class Paste(BaseModel):
    model_config = ConfigDict(extra="forbid")
    channel: Literal["Email", "WhatsApp", "Call Notes"]
    occurred_at: AwareDatetime
    text: str = Field(min_length=1, max_length=30000)

# 2. Salesperson confirmation
class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    confirm: StrictBool
    deal_id: str | None = None
    choice: str | None = None
    reviewer: str | None = Field(default=None, max_length=100)

# 3. Remove expired previews
def cleanup():
    for key, (expires, _, _) in list(pending.items()):
        if expires <= monotonic():
            del pending[key]

# 4. Check backend connection
@app.get("/health")
def health():
    with closing(get_connection()) as db:
        db.execute("SELECT 1 FROM conversations LIMIT 1")
    return {"status": "ready"}

# 5. Extract conversation and detect duplicates
@app.post("/api/v1/ingestions")
def ingest(body: Paste):
    if not body.text.strip():
        raise HTTPException(422, "Paste a conversation first.")

    key = "CONV-" + uuid4().hex
    row = Conversation(
        conversation_id=key,
        channel=body.channel,
        conversation_datetime=body.occurred_at.isoformat(),
        text=body.text
    )

    try:
        data = preview(row)
    except ValueError:
        raise HTTPException(422, "Could not verify the extracted details.") from None
    except sqlite3.Error:
        raise HTTPException(503, "SQLite unavailable. Check database setup.") from None
    except Exception:
        raise HTTPException(503, "Extraction unavailable. Check Gemini configuration or retry.") from None

    if data.get("action") == "SKIP_DUPLICATE_INTERACTION":
        return data

    if data["matching"]["action"] == "SKIP_DUPLICATE_INTERACTION":
        return {
            "action": "SKIP_DUPLICATE_INTERACTION",
            "original_conversation_id": data["matching"]["candidate_ids"][0]
        }

    with lock:
        cleanup()
        if len(pending) >= 100:
            raise HTTPException(503, "Too many pending previews.")
        pending[key] = (monotonic() + 900, row, data)

    return {
        "ingest_id": key,
        "state": "REVIEW",
        "preview": data
    }

# 6. Confirm or cancel database saving
@app.post("/api/v1/ingestions/{ingest_id}/decision")
def decide(ingest_id: str, body: Decision):
    with lock:
        cleanup()

        if ingest_id not in pending:
            raise HTTPException(404, "Preview expired or already handled.")

        _, row, data = pending[ingest_id]

        if not body.confirm:
            del pending[ingest_id]
            return {"state": "CANCELLED"}

        matching = data["matching"]
        decision = None

        if matching.get("candidates"):
            if not body.choice or not body.reviewer:
                raise HTTPException(
                    422, "Provide a candidate client ID or NEW and your reviewer name."
                )
            key = "new" if body.choice.upper() == "NEW" else body.choice
            decision = (key, body.reviewer)

        elif body.choice:
            raise HTTPException(422, "No candidate selection is available.")

        try:
            message = save_reviewed(
                row, data, decision, deal_id=body.deal_id, deal_reviewer=body.reviewer
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        except sqlite3.Error:
            raise HTTPException(503, "SQLite save failed. Check the database.") from None

        del pending[ingest_id]

        if not message.startswith("Saved "):
            raise HTTPException(409, message)

        return {
            "state": "SAVED",
            "conversation_id": ingest_id,
            "message": message
        }