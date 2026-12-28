"""Live score previews and explicit snapshot writes for CloudSwift."""
from pathlib import Path
import sqlite3
from fastapi import APIRouter, HTTPException

from . import score_risk_data as data
from .score_and_risk import score_deal

router = APIRouter(prefix="/scores", tags=["Score & Risk"])


def _records():
    db = Path(data.DB_PATH)
    if not db.is_file():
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
    return {key: value for key, value in row.items() if key != "raw_text"} | score_deal(row["score_inputs"])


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
            db_path=data.DB_PATH,
        )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Deal changed. Reload and calculate again.") from None
    except sqlite3.Error:
        raise HTTPException(503, "Could not save score snapshot.") from None
    return {"saved": True, "deal_id": deal_id, "conversation_id": row["conversation_id"], **result}
