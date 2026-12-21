"""Score and Risk module for CloudSwift AI-Native CRM.

Uses pure Python (no external packages needed) so it runs cleanly on
Python 3.14, 3.15, and older versions alike.
Matches the exact scoring and risk rules in the CloudSwift synthetic dataset.
"""

from typing import Any

# Exact weights matching data/generator/p5_deals.py
SCORE_WEIGHTS = {
    "sentiment": {"Positive": 15, "Neutral": 0, "Negative": -15},
    "budget": {"CONFIRMED": 15, "TENTATIVE": 5, "UNKNOWN": -5},
    "stage": {
        "Discovery": 0,
        "Qualified": 3,
        "Proposal Sent": 5,
        "Negotiation": 10,
        "Closed Won": 20,
        "Closed Lost": -30,
    },
    "urgent": 10,
    "delayed": -10,
    "competitor": -5,
    "budget_objection": -10,
    "missed_followup": -10,
    "high_value": 5,
}

HIGH_VALUE_THRESHOLD_INR = 1_000_000


def get_lead_tier(score: int) -> str:
    """Convert a 0-100 lead score into a Hot / Warm / Cold tier."""
    if score >= 70:
        return "Hot"
    if score >= 45:
        return "Warm"
    return "Cold"


def score_deal(score_inputs: dict[str, Any]) -> dict[str, Any]:
    """Calculate lead score, tier, sentiment, risk level, flags, and explanation.

    Args:
        score_inputs: Dictionary containing:
            sentiment (str): 'Positive', 'Neutral', or 'Negative'
            budget_status (str): 'CONFIRMED', 'TENTATIVE', or 'UNKNOWN'
            stage (str): e.g. 'Discovery', 'Qualified', 'Proposal Sent',
                         'Negotiation', 'Closed Won', 'Closed Lost'
            urgent (bool): True if there is an urgent deadline
            delayed (bool): True if client response is delayed
            competitor (bool): True if competitor comparison is mentioned
            budget_objection (bool): True if client raised a budget objection
            missed_followup (bool): True if there is an overdue follow-up task
            value (int | float | None): Deal value in INR

    Returns:
        Dictionary with lead_score, score_raw, lead_tier, sentiment,
        risk_points, risk_level, is_at_risk, risk_flags, score_breakdown,
        and explanation.
    """
    if not isinstance(score_inputs, dict):
        raise TypeError("score_inputs must be a dictionary.")

    # Safely read fields with beginner-friendly defaults for missing/blank values
    sentiment = str(score_inputs.get("sentiment") or "Neutral").strip()
    if sentiment not in SCORE_WEIGHTS["sentiment"]:
        sentiment = "Neutral"

    budget_status = str(score_inputs.get("budget_status") or "UNKNOWN").strip().upper()
    if budget_status not in SCORE_WEIGHTS["budget"]:
        budget_status = "UNKNOWN"

    stage = str(score_inputs.get("stage") or "Discovery").strip()
    if stage not in SCORE_WEIGHTS["stage"]:
        stage = "Discovery"

    urgent = bool(score_inputs.get("urgent", False))
    delayed = bool(score_inputs.get("delayed", False))
    competitor = bool(score_inputs.get("competitor", False))
    budget_objection = bool(score_inputs.get("budget_objection", False))
    missed_followup = bool(score_inputs.get("missed_followup", False))

    raw_value = score_inputs.get("value")
    try:
        value = float(raw_value) if raw_value is not None else 0.0
    except (TypeError, ValueError):
        value = 0.0

    # --- 1. Lead Score & Breakdown ---
    breakdown: list[dict[str, Any]] = [{"factor": "base", "points": 50}]

    breakdown.append({
        "factor": f"sentiment_{sentiment.lower()}",
        "points": SCORE_WEIGHTS["sentiment"][sentiment],
    })
    breakdown.append({
        "factor": f"budget_{budget_status.lower()}",
        "points": SCORE_WEIGHTS["budget"][budget_status],
    })

    if urgent:
        breakdown.append({"factor": "urgent_deadline", "points": SCORE_WEIGHTS["urgent"]})
    if delayed:
        breakdown.append({"factor": "delayed_response", "points": SCORE_WEIGHTS["delayed"]})
    if competitor:
        breakdown.append({"factor": "competitor_comparison", "points": SCORE_WEIGHTS["competitor"]})
    if budget_objection:
        breakdown.append({"factor": "budget_objection", "points": SCORE_WEIGHTS["budget_objection"]})
    if missed_followup:
        breakdown.append({"factor": "missed_followup", "points": SCORE_WEIGHTS["missed_followup"]})

    breakdown.append({
        "factor": f"stage_{stage.lower().replace(' ', '_')}",
        "points": SCORE_WEIGHTS["stage"][stage],
    })

    if value >= HIGH_VALUE_THRESHOLD_INR:
        breakdown.append({"factor": "high_value", "points": SCORE_WEIGHTS["high_value"]})

    score_raw = sum(item["points"] for item in breakdown)
    lead_score = max(0, min(100, score_raw))
    lead_tier = get_lead_tier(lead_score)

    # --- 2. Risk Points, Level & Flags ---
    risk_flags: list[str] = []
    risk_points = 0

    if delayed:
        risk_points += 2
        risk_flags.append("delayed_response")
    if sentiment == "Negative":
        risk_points += 2
        risk_flags.append("negative_sentiment")
    if missed_followup:
        risk_points += 2
        risk_flags.append("missed_followup")
    if competitor:
        risk_points += 1
        risk_flags.append("competitor_comparison")
    if budget_objection:
        risk_points += 1
        risk_flags.append("budget_objection")
    if budget_status == "UNKNOWN":
        risk_points += 1
        risk_flags.append("unknown_budget")

    if risk_points >= 4:
        risk_level = "High"
    elif risk_points >= 2:
        risk_level = "Medium"
    else:
        risk_level = "Low"

    is_at_risk = risk_level in ("Medium", "High")

    # --- 3. Plain-English Explanation ---
    factor_parts = []
    for item in breakdown[1:]:  # Skip 'base' to keep explanation short and readable
        pts = item["points"]
        if pts != 0:
            sign = "+" if pts > 0 else ""
            factor_parts.append(f"{item['factor']} {sign}{pts}")

    factors_text = ", ".join(factor_parts) if factor_parts else "no adjustments"
    flags_text = ", ".join(risk_flags) if risk_flags else "none"
    explanation = (
        f"Score {lead_score} ({lead_tier}): {factors_text}. "
        f"Risk {risk_level} (points={risk_points}); flags: {flags_text}."
    )

    return {
        "lead_score": lead_score,
        "score_raw": score_raw,
        "lead_tier": lead_tier,
        "sentiment": sentiment,
        "risk_points": risk_points,
        "risk_level": risk_level,
        "is_at_risk": is_at_risk,
        "risk_flags": risk_flags,
        "score_breakdown": breakdown,
        "explanation": explanation,
    }