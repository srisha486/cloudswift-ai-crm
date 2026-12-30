import logging
import sqlite3
from contextlib import closing
from threading import Lock
from time import monotonic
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

pending = {}
lock = Lock()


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


def cleanup():
    for key, (expires, _, _) in list(pending.items()):
        if expires <= monotonic():
            del pending[key]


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
def ingest(body: Paste):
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
            503, "SQLite unavailable. Check database setup."
        ) from None
    except Exception:
        logger.exception("CRM preview failed for ingestion %s", key)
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

    with lock:
        cleanup()
        if len(pending) >= 100:
            raise HTTPException(503, "Too many pending previews.")
        pending[key] = (monotonic() + 900, row, data)

    return {"ingest_id": key, "state": "REVIEW", "preview": data}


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
                    422,
                    "Provide a candidate client ID or NEW and your reviewer name.",
                )
            choice = "new" if body.choice.upper() == "NEW" else body.choice
            decision = (choice, body.reviewer)
        elif body.choice:
            raise HTTPException(422, "No candidate selection is available.")

        try:
            message = save_reviewed(
                row, data, decision, deal_id=body.deal_id, deal_reviewer=body.reviewer
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        except sqlite3.Error:
            raise HTTPException(
                503, "SQLite save failed. Check the database."
            ) from None

        del pending[ingest_id]

        if not message.startswith("Saved "):
            raise HTTPException(409, message)

        return {
            "state": "SAVED",
            "conversation_id": ingest_id,
            "message": message,
        }