import crm_pg
"""Live score previews and explicit snapshot writes for CloudSwift."""
from pathlib import Path
from typing import Literal
import sqlite3
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from . import score_risk_data as data
from .score_and_risk import score_deal

router = APIRouter(prefix="/scores", tags=["Score & Risk"])


def _records():
    db = Path(data.DB_PATH)
    if not crm_pg.enabled() and not db.is_file():
        raise HTTPException(503, "Shared CRM database missing.")
    try:
        return data.load_score_risk_records(db_path=db)
    except sqlite3.Error:
        raise HTTPException(503, "Cannot load CRM deals. Check deal_scores and database access.") from None


def _find(deal_id):
    for row in _records():
        if row["deal_id"] == deal_id:
            return row
    raise HTTPException(404, "No linked conversation for this deal ID.")


def _preview(row):
    return ({key: value for key, value in row.items() if key != "raw_text"}
            | score_deal(row["score_inputs"]) | {"revision": data.score_revision(row)})


@router.get("")
def list_scores():
    """Preview current scores for all linked deals without writing."""
    items = [_preview(row) for row in _records()]
    return {"count": len(items), "scores": items}


@router.get("/{deal_id}")
def get_score(deal_id: str):
    """Preview a live score, including its inputs and explanation."""
    return _preview(_find(deal_id))


@router.post("/{deal_id}/calculate")
def calculate_score(deal_id: str):
    """Save the current score without rewriting deal fields or manual overrides."""
    row = _find(deal_id)
    result = score_deal(row["score_inputs"])
    try:
        data.save_score_result(
            deal_id, row["conversation_id"], row["score_inputs"], result,
            manual_overrides=row["manual_overrides"], persist_deal_fields=False,
            db_path=data.DB_PATH, expected_revision=data.score_revision(row),
        )
    except (sqlite3.IntegrityError, data.ScoreConflict):
        raise HTTPException(409, "Deal changed. Reload and calculate again.") from None
    except sqlite3.Error:
        raise HTTPException(503, "Could not save score snapshot.") from None
    return {"saved": True, "deal_id": deal_id, "conversation_id": row["conversation_id"], **result}


class ScoreEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    stage: Literal["Discovery", "Qualified", "Proposal Sent", "Negotiation", "Closed Won", "Closed Lost"]
    value: StrictInt = Field(ge=0, le=9_000_000_000_000_000)
    sentiment: Literal["Positive", "Neutral", "Negative"]
    budget_status: Literal["CONFIRMED", "TENTATIVE", "UNKNOWN"]
    urgent: StrictBool
    delayed: StrictBool
    competitor: StrictBool
    budget_objection: StrictBool
    missed_followup: StrictBool


@router.put("/{deal_id}/edit")
def edit_score(deal_id: str, edit: ScoreEdit):
    """Explicitly save reviewer-entered score inputs and recalculate atomically."""
    row = _find(deal_id)
    inputs = edit.model_dump(exclude={"expected_revision"})
    if data.score_revision(row) != edit.expected_revision:
        raise HTTPException(409, "Deal changed. Reload the editor and review again.")
    result = score_deal(inputs)
    try:
        data.save_score_result(
            deal_id, row["conversation_id"], inputs, result,
            manual_overrides=list(data.MANUAL_INDICATOR_FIELDS),
            persist_deal_fields=True, db_path=data.DB_PATH,
            expected_revision=edit.expected_revision,
        )
    except (sqlite3.IntegrityError, data.ScoreConflict):
        raise HTTPException(409, "Deal changed. Reload the editor and review again.") from None
    except ValueError:
        raise HTTPException(422, "Invalid deal inputs.") from None
    except sqlite3.Error:
        raise HTTPException(503, "Could not save the score and deal fields.") from None
    return {"saved": True, **_preview(_find(deal_id))}
