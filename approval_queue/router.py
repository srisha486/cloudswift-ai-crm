import crm_pg
"""Local, human-reviewed draft queue. No sends. Synthetic QA import is disabled by default."""
from contextlib import closing, contextmanager
from datetime import date, datetime
import os
from pathlib import Path
import sqlite3
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from . import approval_service as service

# This app uses the root CRM database. Reject a stray per-module override.
def _check_db():
    target = Path(__file__).resolve().parents[1] / "data" / "cloudswift.db"
    if Path(service.DB_PATH).resolve() != target.resolve() or (not crm_pg.enabled() and not target.is_file()):
        raise HTTPException(503, "Check CLOUDSWIFT_DB_PATH against the central CRM database.")


router = APIRouter(prefix="/approvals", tags=["Approval Queue"], dependencies=[Depends(_check_db)])
_review_lock = Lock()


class Review(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    reviewed_by: str = Field(min_length=1, max_length=100)
    reviewer_note: str = Field(default="", max_length=2000)
    expected_revision: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    draft_message: str | None = Field(default=None, min_length=1, max_length=10000)


class Rejection(Review):
    reviewer_note: str = Field(min_length=1, max_length=2000)


class Edit(Review):
    draft_message: str = Field(min_length=1, max_length=10000)


@contextmanager
def _db_errors():
    try:
        yield
    except sqlite3.Error:
        raise HTTPException(503, "Check database access and approval tables.") from None


@router.get("")
def list_drafts(deal_id: str | None = None):
    with _db_errors():
        rows = service.get_all_drafts()
    if deal_id is not None:
        rows = [r for r in rows if r["deal_id"] == deal_id]
    return {"count": len(rows), "drafts": [_with_revision(row) for row in rows]}


# Do not call sync_drafts_from_deals: it hardcodes a score and deduplicates
# by conversation alone. Serialize the duplicate check, draft and audit insert.
_CANDIDATES = """
SELECT d.deal_id, d.title, d.status, d.deadline, c.full_name, c.company_name,
       cv.conversation_id, cv.channel, s.lead_score, s.risk_level, s.explanation,
       s.conversation_id AS scored_conversation,
       (SELECT COUNT(*) FROM tasks t WHERE t.deal_id=d.deal_id
        AND t.conversation_id=cv.conversation_id AND t.status='OPEN'
        AND t.owner='SALESPERSON') AS open_tasks,
       (SELECT MIN(t.due_date) FROM tasks t WHERE t.deal_id=d.deal_id
        AND t.conversation_id=cv.conversation_id AND t.status='OPEN'
        AND t.owner='SALESPERSON') AS task_due
FROM deals d JOIN clients c ON d.client_id=c.client_id
LEFT JOIN deal_scores s ON s.deal_id=d.deal_id
LEFT JOIN conversations cv ON cv.conversation_id=(
    SELECT x.conversation_id FROM conversation_deals cd
    JOIN conversations x ON x.conversation_id=cd.conversation_id
    WHERE cd.deal_id=d.deal_id AND x.client_id=d.client_id AND x.state='LINKED'
    ORDER BY x.conversation_datetime DESC, x.conversation_id LIMIT 1)
WHERE (CAST(? AS TEXT) IS NULL OR d.deal_id=?) ORDER BY d.deal_id
"""


def _skip(db, row, allow_unset):
    if row["status"] != "OPEN":
        if row["status"] is not None:
            return "closed"
        if not allow_unset or not row["open_tasks"]:
            return "unset_status"
    if not row["conversation_id"]:
        return "no_linked_conversation"
    if db.execute("""SELECT 1 FROM approval_queue WHERE source_type='shared_deals'
                      AND deal_id=? AND conversation_id=?""",
                  (row["deal_id"], row["conversation_id"])).fetchone():
        return "already_exists"
    if row["scored_conversation"] != row["conversation_id"]:
        return "calculate_score_first"
    if not (row["full_name"] or row["company_name"] or "").strip():
        return "missing_recipient"
    return None


def _insert(db, row):
    recipient = (row["full_name"] or row["company_name"]).strip()
    title = row["title"] or "your project"
    heading = title + " - Follow-Up Draft"
    message = (f"Hi {recipient.split()[0]}, I'm following up on {title}. "
               "Please let me know a convenient time to discuss next steps.")
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    cursor = db.execute("""
        INSERT INTO approval_queue
        (deal_name,recipient,channel,draft_message,deal_score,risk_status,risk_explanation,
         status,due_date,deal_id,conversation_id,source_type,created_at,updated_at)
        VALUES (?,?,?,?,?,?,?,'Pending',?,?,?,'shared_deals',?,?)
    """, (heading, recipient, row["channel"], message, row["lead_score"],
          row["risk_level"], row["explanation"], row["task_due"] or row["deadline"] or "",
          row["deal_id"], row["conversation_id"], now, now))
    draft_id = cursor.lastrowid
    db.execute("""INSERT INTO approval_audit
        (draft_id,deal_name,action,reviewer,action_at,details,reviewer_note,old_message,new_message)
        VALUES (?,?,'Created','System',?,?,'','',?)""",
        (draft_id, heading, now, "Draft created from linked deal and saved score.", message))
    return draft_id


@router.post("/sync")
def sync(deal_id: str | None = Query(None, min_length=1), include_unset: bool = False,
         dry_run: bool = False):
    """One draft per deal and latest conversation. Unset status needs a selected deal and open sales task."""
    if include_unset and not deal_id:
        raise HTTPException(422, "Specify one deal_id to include a deal with unset status.")
    created, eligible, skipped = [], [], []
    with _db_errors(), closing(service.get_connection()) as db, db:
        db.execute("BEGIN" if dry_run else "BEGIN IMMEDIATE")
        rows = db.execute(_CANDIDATES, (deal_id, deal_id)).fetchall()
        if deal_id and not rows:
            raise HTTPException(404, "Deal not found.")
        for row in rows:
            reason = _skip(db, row, include_unset)
            if reason:
                skipped.append({"deal_id": row["deal_id"], "reason": reason})
                continue
            eligible.append(row["deal_id"])
            if not dry_run:
                created.append(_insert(db, row))
    return {"dry_run": dry_run, "created": len(created), "draft_ids": created,
            "eligible": eligible, "skipped": skipped}


def _with_revision(row):
    return dict(row) | {"revision": service.draft_revision(row)}


class ManualDraft(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    deal_name: str = Field(min_length=1, max_length=300)
    recipient: str = Field(min_length=1, max_length=300)
    channel: Literal["WhatsApp", "Email", "Call Notes"]
    draft_message: str = Field(min_length=1, max_length=10000)
    deal_score: StrictInt = Field(ge=0, le=100)
    risk_status: Literal["Low", "Medium", "High"]
    risk_explanation: str = Field(default="", max_length=2000)
    due_date: date


@router.post("", status_code=201)
def create_draft(body: ManualDraft):
    """Create a manual Pending draft; never send or approve it."""
    values = body.model_dump()
    values["due_date"] = body.due_date.isoformat()
    with _review_lock, _db_errors():
        draft_id = service.add_draft(**values)
        return _draft(draft_id)


@router.get("/audit")
def all_audit(limit: int = Query(500, ge=1, le=500)):
    with _db_errors():
        return service.get_audit_history(limit=limit)


class SyntheticImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm_synthetic_qa: StrictBool
    raw_limit: StrictInt | None = Field(default=None, ge=1, le=200)
    extractions_limit: StrictInt | None = Field(default=None, ge=1, le=200)


@router.post("/import-synthetic")
def import_synthetic(body: SyntheticImport):
    """Explicit local-only synthetic QA import, using fixed server-side paths."""
    if os.getenv("CLOUDSWIFT_ALLOW_QA_IMPORT") != "1":
        raise HTTPException(403, "Synthetic QA import is disabled on this backend.")
    if not body.confirm_synthetic_qa:
        raise HTTPException(422, "Explicit synthetic QA confirmation is required.")
    with _review_lock, _db_errors():
        # Legacy importer commits each draft separately. Never retry the batch automatically.
        try:
            return service.import_from_datasets(raw_limit=body.raw_limit,
                                                extractions_limit=body.extractions_limit)
        except (OSError, ValueError, TypeError, AttributeError):
            raise HTTPException(503, "Synthetic import could not finish. Check the queue before retrying.") from None


def _draft(draft_id):
    with closing(service.get_connection()) as db:
        row = db.execute("SELECT * FROM approval_queue WHERE id=?", (draft_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Draft not found.")
        return _with_revision(row)


@router.get("/{draft_id}/audit")
def audit(draft_id: int):
    with _db_errors():
        _draft(draft_id)
        return service.get_audit_history(draft_id=draft_id)


def _review(draft_id, body, status):
    # Check status/revision and perform the update plus audit atomically.
    with _review_lock, _db_errors():
        current = _draft(draft_id)
        if current["status"] != "Pending":
            raise HTTPException(409, "This draft has already been decided.")
        try:
            service.update_status(draft_id, status, edited_message=body.draft_message,
                reviewed_by=body.reviewed_by, reviewer_note=body.reviewer_note,
                expected_revision=body.expected_revision, require_pending=True)
        except service.ReviewConflict:
            raise HTTPException(409, "The draft changed. Reload and review again.") from None
        except ValueError:
            raise HTTPException(409, "The draft is no longer available.") from None
        return _draft(draft_id)


@router.put("/{draft_id}/edit")
def edit(draft_id: int, body: Edit):
    return _review(draft_id, body, "Pending")


@router.post("/{draft_id}/approve")
def approve(draft_id: int, body: Review):
    return _review(draft_id, body, "Approved")


@router.post("/{draft_id}/reject")
def reject(draft_id: int, body: Rejection):
    return _review(draft_id, body, "Rejected")
