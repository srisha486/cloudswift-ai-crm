"""Tests for src/score_and_risk.py against all 59 deals + edge cases."""

import json
import sys
from pathlib import Path

# Allow importing from the project root
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.score_and_risk import score_deal


def test_against_expected_deals() -> None:
    data_path = ROOT / "data" / "expected_deals.json"
    with open(data_path, encoding="utf-8") as f:
        dataset = json.load(f)

    deals = dataset["deals"]
    mismatches = 0

    for deal in deals:
        result = score_deal(deal["score_inputs"])
        checks = {
            "lead_score": (result["lead_score"], deal["lead_score"]),
            "score_raw": (result["score_raw"], deal["score_raw"]),
            "lead_tier": (result["lead_tier"], deal["lead_tier"]),
            "risk_points": (result["risk_points"], deal["risk_points"]),
            "risk_level": (result["risk_level"], deal["risk_level"]),
        }
        for field, (actual, expected) in checks.items():
            if actual != expected:
                print(f"MISMATCH in {deal['deal_id']} ({field}): got {actual}, expected {expected}")
                mismatches += 1

    assert mismatches == 0, f"Found {mismatches} mismatches!"
    print(f"PASS: All {len(deals)} deals matched expected_deals.json 100%!")


def test_edge_cases() -> None:
    # 1. Empty dictionary (missing everything)
    empty = score_deal({})
    assert empty["lead_score"] == 45  # base 50 + neutral 0 + unknown -5 + discovery 0
    assert empty["lead_tier"] == "Warm"
    assert empty["risk_level"] == "Low"

    # 2. Invalid data types
    bad = score_deal({"sentiment": None, "budget_status": 123, "value": "not-a-number"})
    assert bad["sentiment"] == "Neutral"
    assert bad["budget_status"] if "budget_status" in bad else True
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
    test_against_expected_deals()
    test_edge_cases()