import logging
import sqlite3
from contextlib import closing, contextmanager
import json
from time import time
from typing import Literal
from uuid import uuid4

from crm_auth import ServiceKey
from security_limits import DemoLimits
from crm_capacity import QuotaPause, quota_error
from fastapi import FastAPI, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool

from database import get_connection
from extraction import Conversation
from main import preview, save_reviewed


app = FastAPI(title="CloudSwift | Paste-to-Record")
app.add_middleware(DemoLimits)
app.add_middleware(ServiceKey, public_health=True)
from crm_diagnostics import RequestTiming
app.add_middleware(RequestTiming)
logger = logging.getLogger("uvicorn.error")

PREVIEW_TTL_SECONDS = 3600
MAX_PREVIEWS = 100
NO_STORE = {"Cache-Control": "no-store"}


class Paste(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: Literal["Email", "WhatsApp", "Call Notes"]
    occurred_at: AwareDatetime
    text: str = Field(min_length=1, max_length=30000)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    confirm: StrictBool
    deal_id: str | None = None
    choice: str | None = None
    reviewer: str | None = Field(default=None, max_length=100)


@contextmanager
def review_transaction():
    """Use the same write lock as save_reviewed, across API processes."""
    try:
        with closing(get_connection()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if isinstance(db, sqlite3.Connection):
                db.execute("""CREATE TABLE IF NOT EXISTS paste_review_previews (
                    ingest_id TEXT PRIMARY KEY, expires_at INTEGER NOT NULL,
                    payload TEXT NOT NULL)""")
            now = int(time())
            db.execute("DELETE FROM paste_review_previews WHERE expires_at <= ?", (now,))
            yield db, now
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Review transaction failed (%s)", type(exc).__name__)
        raise HTTPException(503, "Review unavailable. Check the receipt before retrying.",
                            headers=NO_STORE) from None


@app.get("/health")
def health():
    with closing(get_connection()) as db:
        db.execute("SELECT 1 FROM conversations LIMIT 1")
    return {"status": "ready"}


class IngestionReceipt(BaseModel):
    state: Literal["SAVED"]
    conversation_id: str
    client_id: str
    client_name: str | None
    linked_deals: int = Field(ge=0)
    follow_up_tasks: int = Field(ge=0)


@app.get("/api/v1/ingestions/{conversation_id}/receipt", response_model=IngestionReceipt)
def ingestion_receipt(conversation_id: str, response: Response):
    """Verify a committed, linked conversation using the backend database."""
    headers = {"Cache-Control": "no-store"}
    try:
        with closing(get_connection()) as db:
            db.execute("PRAGMA query_only=ON")
            row = db.execute("""
                SELECT c.client_id, p.full_name,
                  (SELECT count(*) FROM conversation_deals d
                   WHERE d.conversation_id=c.conversation_id AND d.client_id=c.client_id),
                  (SELECT count(*) FROM tasks t
                   WHERE t.conversation_id=c.conversation_id AND t.client_id=c.client_id)
                FROM conversations c JOIN clients p ON c.client_id=p.client_id
                WHERE c.conversation_id=? AND c.state='LINKED'
            """, (conversation_id,)).fetchone()
    except sqlite3.Error:
        raise HTTPException(503, "Receipt database unavailable.", headers=headers) from None
    if row is None:
        raise HTTPException(404, "Saved conversation not found.", headers=headers)
    response.headers["Cache-Control"] = "no-store"
    return IngestionReceipt(
        state="SAVED",
        conversation_id=conversation_id,
        client_id=row[0],
        client_name=row[1],
        linked_deals=row[2],
        follow_up_tasks=row[3],
    )


@app.post("/api/v1/ingestions")
def ingest(body: Paste, response: Response):
    response.headers.update(NO_STORE)
    if not body.text.strip():
        raise HTTPException(422, "Paste a conversation first.")

    key = "CONV-" + uuid4().hex
    row = Conversation(
        conversation_id=key,
        channel=body.channel,
        conversation_datetime=body.occurred_at.isoformat(),
        text=body.text,
    )

    try:
        data = preview(row)
    except QuotaPause as exc:
        raise quota_error(exc) from None
    except ValueError:
        raise HTTPException(
            422, "Could not verify the extracted details."
        ) from None
    except sqlite3.Error:
        raise HTTPException(
            503, "Database unavailable. Check database setup."
        ) from None
    except Exception:
        logger.error("CRM preview failed for ingestion %s", key)
        raise HTTPException(
            503, "Extraction unavailable. Check Gemini configuration or retry."
        ) from None

    if data.get("action") == "SKIP_DUPLICATE_INTERACTION":
        return data

    if data["matching"]["action"] == "SKIP_DUPLICATE_INTERACTION":
        return {
            "action": "SKIP_DUPLICATE_INTERACTION",
            "original_conversation_id": data["matching"]["candidate_ids"][0],
        }

    with review_transaction() as (db, now):
        count = db.execute("SELECT COUNT(*) FROM paste_review_previews").fetchone()[0]
        if count >= MAX_PREVIEWS:
            raise HTTPException(503, "Too many pending previews.", headers=NO_STORE)
        payload = json.dumps({"row": row.model_dump(mode="json"), "data": data},
                             ensure_ascii=False, allow_nan=False)
        db.execute("""INSERT INTO paste_review_previews(ingest_id, expires_at, payload)
                      VALUES(?, ?, ?)""", (key, now + PREVIEW_TTL_SECONDS, payload))
    return {"ingest_id": key, "state": "REVIEW", "preview": data}


@app.post("/api/v1/ingestions/{ingest_id}/decision")
def decide(ingest_id: str, body: Decision, response: Response):
    response.headers.update(NO_STORE)
    with review_transaction() as (db, _):
        # A previous request may have committed before its HTTP response arrived.
        saved = db.execute("""SELECT 1 FROM conversations
                            WHERE conversation_id=? AND state='LINKED'""",
                           (ingest_id,)).fetchone()
        if saved:
            return {"state": "SAVED", "conversation_id": ingest_id,
                    "message": "Saved previously. No further changes made."}

        record = db.execute("SELECT payload FROM paste_review_previews WHERE ingest_id=?",
                            (ingest_id,)).fetchone()
        if record is None:
            # Commit the expiry cleanup before reporting a missing preview.
            return _missing_preview(response)

        db.execute("DELETE FROM paste_review_previews WHERE ingest_id=?", (ingest_id,))
        if not body.confirm:
            return {"state": "CANCELLED"}

        payload = json.loads(record[0])
        row = Conversation.model_validate(payload["row"])
        if row.conversation_id != ingest_id:
            raise RuntimeError("Review identifier mismatch")
        data = payload["data"]
        matching = data["matching"]
        decision = None

        if matching.get("candidates"):
            if not body.choice or not body.reviewer:
                raise HTTPException(
                    422,
                    "Provide a candidate client ID or NEW and your reviewer name.",
                )
            choice = "new" if body.choice.upper() == "NEW" else body.choice
            decision = (choice, body.reviewer)
        elif body.choice:
            raise HTTPException(422, "No candidate selection is available.")

        try:
            message = save_reviewed(
                row, data, decision, deal_id=body.deal_id, deal_reviewer=body.reviewer,
                transaction=db,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None

        if not message.startswith("Saved "):
            raise HTTPException(409, message, headers=NO_STORE)
        return {"state": "SAVED", "conversation_id": ingest_id, "message": message}


def _missing_preview(response):
    # Preserve the existing Streamlit receipt verification and recovery flow.
    response.status_code = 404
    return {"detail": "Preview expired, cancelled or missing. Check the receipt and extract again."}
