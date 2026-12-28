"""Tests for the Score & Risk scoring formula and output contract."""

import sys
from pathlib import Path

# Allow importing from the project root
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.score_and_risk import score_deal
from src.score_risk_data import MANUAL_INDICATOR_FIELDS


def test_score_output_and_six_risk_indicators() -> None:
    result = score_deal({
        "sentiment": "Negative",
        "budget_status": "UNKNOWN",
        "stage": "Negotiation",
        "urgent": True,
        "delayed": True,
        "competitor": True,
        "budget_objection": True,
        "missed_followup": True,
    })
    assert 0 <= result["lead_score"] <= 100
    assert result["lead_tier"] in {"Hot", "Warm", "Cold"}
    assert result["sentiment"] == "Negative"
    assert result["risk_level"] == "High"
    assert set(result["risk_flags"]) == {
        "delayed_response",
        "negative_sentiment",
        "missed_followup",
        "competitor_comparison",
        "budget_objection",
        "unknown_budget",
    }
    assert set(MANUAL_INDICATOR_FIELDS) == {
        "sentiment",
        "urgent",
        "delayed",
        "competitor",
        "budget_objection",
        "missed_followup",
    }
    assert isinstance(result["explanation"], str) and result["explanation"].strip()


def test_edge_cases() -> None:
    # 1. Empty dictionary (missing everything)
    empty = score_deal({})
    assert empty["lead_score"] == 45  # base 50 + neutral 0 + unknown -5 + discovery 0
    assert empty["lead_tier"] == "Warm"
    assert empty["risk_level"] == "Low"

    # 2. Invalid data types
    bad = score_deal({"sentiment": None, "budget_status": 123, "value": "not-a-number"})
    assert bad["sentiment"] == "Neutral"
    assert bad["lead_score"] == 45

    # 3. High-risk deal
    risky = score_deal({
        "sentiment": "Negative",
        "budget_status": "UNKNOWN",
        "stage": "Closed Lost",
        "delayed": True,
        "missed_followup": True,
    })
    assert risky["lead_score"] == 0  # clamped to minimum 0
    assert risky["lead_tier"] == "Cold"
    assert risky["risk_level"] == "High"
    assert risky["is_at_risk"] is True

    # 4. Non-dict input raises TypeError
    try:
        score_deal("not a dict")  # type: ignore[arg-type]
        raise AssertionError("Expected TypeError for non-dict input")
    except TypeError:
        pass

    print("PASS: All 4 edge-case tests passed!")


if __name__ == "__main__":
    test_score_output_and_six_risk_indicators()
    test_edge_cases()