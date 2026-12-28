"""Score & Risk module for CloudSwift AI-Native CRM.

Reads deal records from the common synthetic dataset under data/synthetic/
(expected_extractions.json + raw_conversations.json) and merges any
records from data_bridge.load_shared_records(), scoring every deal with
src.score_and_risk.score_deal().
"""

from __future__ import annotations

import json
import sys
from html import escape
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from data_bridge import load_shared_records, update_score_risk_record
from src.score_and_risk import score_deal

SYNTHETIC_DIR = ROOT_DIR / "data" / "synthetic"
EXPECTED_EXTRACTIONS_PATH = SYNTHETIC_DIR / "expected_extractions.json"
RAW_CONVERSATIONS_PATH = SYNTHETIC_DIR / "raw_conversations.json"

STAGES = [
    "Discovery",
    "Qualified",
    "Proposal Sent",
    "Negotiation",
    "Closed Won",
    "Closed Lost",
]
SENTIMENTS = ["Positive", "Neutral", "Negative"]
BUDGET_STATUSES = ["CONFIRMED", "TENTATIVE", "UNKNOWN"]


def _inject_module_css(theme: str) -> None:
    is_dark = str(theme).lower() == "dark"

    if is_dark:
        bg_card = "rgba(30, 27, 46, 0.92)"
        bg_card_alt = "rgba(42, 36, 66, 0.85)"
        border_lavender = "rgba(167, 139, 250, 0.35)"
        text_primary = "#f5f3ff"
        text_secondary = "#c4b5fd"
        accent = "#a78bfa"
        accent_bg = "rgba(139, 92, 246, 0.18)"

        hot_bg, hot_fg, hot_bd = "rgba(244, 63, 94, 0.22)", "#fda4af", "rgba(244, 63, 94, 0.55)"
        warm_bg, warm_fg, warm_bd = "rgba(245, 158, 11, 0.22)", "#fcd34d", "rgba(245, 158, 11, 0.55)"
        cold_bg, cold_fg, cold_bd = "rgba(56, 189, 248, 0.22)", "#7dd3fc", "rgba(56, 189, 248, 0.55)"

        high_bg, high_fg, high_bd = "rgba(239, 68, 68, 0.24)", "#fca5a5", "rgba(239, 68, 68, 0.55)"
        med_bg, med_fg, med_bd = "rgba(251, 191, 36, 0.22)", "#fde68a", "rgba(251, 191, 36, 0.55)"
        low_bg, low_fg, low_bd = "rgba(16, 185, 129, 0.22)", "#6ee7b7", "rgba(16, 185, 129, 0.55)"
    else:
        bg_card = "#faf5ff"
        bg_card_alt = "#f3e8ff"
        border_lavender = "#c4b5fd"
        text_primary = "#1e1b4b"
        text_secondary = "#5b21b6"
        accent = "#7c3aed"
        accent_bg = "rgba(124, 58, 237, 0.10)"

        hot_bg, hot_fg, hot_bd = "#ffe4e6", "#9f1239", "#fda4af"
        warm_bg, warm_fg, warm_bd = "#fef3c7", "#92400e", "#fcd34d"
        cold_bg, cold_fg, cold_bd = "#e0f2fe", "#075985", "#7dd3fc"

        high_bg, high_fg, high_bd = "#fee2e2", "#991b1b", "#fca5a5"
        med_bg, med_fg, med_bd = "#fef3c7", "#92400e", "#fbbf24"
        low_bg, low_fg, low_bd = "#d1fae5", "#065f46", "#34d399"

    st.markdown(
        f"""
<style>
.sr-hero {{
    background: linear-gradient(135deg, {accent_bg}, {bg_card});
    border: 1px solid {border_lavender};
    border-radius: 16px;
    padding: 1.15rem 1.35rem;
    margin-bottom: 1rem;
    color: {text_primary};
}}
.sr-hero h3 {{ margin: 0 0 0.25rem 0; color: {text_primary}; }}
.sr-hero p {{ margin: 0; color: {text_secondary}; font-size: 0.94rem; }}
.sr-card {{
    background: {bg_card};
    border: 1px solid {border_lavender};
    border-radius: 14px;
    padding: 1rem 1.2rem;
    margin-bottom: 0.9rem;
    color: {text_primary};
}}
.sr-ai-card {{
    background: {bg_card_alt};
    border: 1px solid {accent};
    border-left: 5px solid {accent};
    border-radius: 14px;
    padding: 1rem 1.2rem;
    margin-bottom: 0.9rem;
    color: {text_primary};
}}
.sr-muted {{ color: {text_secondary}; font-size: 0.88rem; }}
.sr-badge {{
    display: inline-block;
    padding: 0.22rem 0.65rem;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: 0.02em;
    margin-right: 0.35rem;
    margin-bottom: 0.25rem;
    border: 1px solid transparent;
}}
.sr-hot {{ background: {hot_bg}; color: {hot_fg}; border-color: {hot_bd}; }}
.sr-warm {{ background: {warm_bg}; color: {warm_fg}; border-color: {warm_bd}; }}
.sr-cold {{ background: {cold_bg}; color: {cold_fg}; border-color: {cold_bd}; }}
.sr-high {{ background: {high_bg}; color: {high_fg}; border-color: {high_bd}; }}
.sr-med {{ background: {med_bg}; color: {med_fg}; border-color: {med_bd}; }}
.sr-low {{ background: {low_bg}; color: {low_fg}; border-color: {low_bd}; }}
.sr-flag {{ background: {accent_bg}; color: {text_primary}; border-color: {border_lavender}; }}
.sr-progress-wrap {{
    width: 100%;
    height: 10px;
    border-radius: 999px;
    background: {border_lavender};
    overflow: hidden;
    margin: 0.4rem 0 0.8rem 0;
}}
.sr-progress-fill {{
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, #7c3aed, #a78bfa, #ec4899);
}}
</style>
""",
        unsafe_allow_html=True,
    )


def _tier_badge(tier: str) -> str:
    cls = {"Hot": "sr-hot", "Warm": "sr-warm", "Cold": "sr-cold"}.get(tier, "sr-flag")
    icon = {"Hot": "🔥", "Warm": "🌤️", "Cold": "❄️"}.get(tier, "•")
    return f'<span class="sr-badge {cls}">{icon} {escape(tier)}</span>'


def _risk_badge(risk_level: str) -> str:
    cls = {"High": "sr-high", "Medium": "sr-med", "Low": "sr-low"}.get(risk_level, "sr-flag")
    icon = {"High": "🔴", "Medium": "🟡", "Low": "🟢"}.get(risk_level, "•")
    return f'<span class="sr-badge {cls}">{icon} {escape(risk_level)} Risk</span>'


def _map_stage_signal(signal: Any) -> str:
    text = str(signal or "").strip()
    if text in STAGES:
        return text
    low = text.lower()
    if "won" in low:
        return "Closed Won"
    if "lost" in low:
        return "Closed Lost"
    if "negotiat" in low:
        return "Negotiation"
    if "proposal" in low or "quote" in low:
        return "Proposal Sent"
    if "qualif" in low or "demo" in low:
        return "Qualified"
    return "Discovery"


def _map_sentiment(value: Any) -> str:
    low = str(value or "").strip().lower()
    if low.startswith("pos"):
        return "Positive"
    if low.startswith("neg"):
        return "Negative"
    return "Neutral"


def _has_non_empty(val: Any) -> bool:
    if isinstance(val, list):
        return len(val) > 0
    if isinstance(val, dict):
        return len(val) > 0
    return bool(val)


def _load_common_synthetic_records() -> list[dict[str, Any]]:
    if not EXPECTED_EXTRACTIONS_PATH.exists():
        return []

    try:
        expected_doc = json.loads(EXPECTED_EXTRACTIONS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []

    extractions = expected_doc.get("extractions") if isinstance(expected_doc, dict) else []
    if not isinstance(extractions, list):
        return []

    raw_by_conv: dict[str, dict[str, Any]] = {}
    if RAW_CONVERSATIONS_PATH.exists():
        try:
            raw_doc = json.loads(RAW_CONVERSATIONS_PATH.read_text(encoding="utf-8"))
            convs = raw_doc.get("conversations") if isinstance(raw_doc, dict) else []
            if isinstance(convs, list):
                for c in convs:
                    if isinstance(c, dict) and c.get("conversation_id"):
                        raw_by_conv[str(c["conversation_id"])] = c
        except (OSError, ValueError):
            raw_by_conv = {}

    records: list[dict[str, Any]] = []
    for idx, item in enumerate(extractions):
        if not isinstance(item, dict):
            continue

        conv_id = str(
            item.get("conversation_id")
            or item.get("extraction_id")
            or f"CONV-{idx + 1}"
        )
        raw_conv = raw_by_conv.get(conv_id, {})

        contact = item.get("contact") if isinstance(item.get("contact"), dict) else {}
        company = (
            contact.get("company_name")
            or contact.get("full_name")
            or item.get("expected_client_id")
            or "Unknown Client"
        )

        sentiment = _map_sentiment(item.get("sentiment"))
        stage = _map_stage_signal(item.get("stage_signal"))
        channel = str(raw_conv.get("channel") or "Synthetic")
        recorded_at = str(raw_conv.get("conversation_datetime") or "")
        raw_text = str(raw_conv.get("text") or "")

        flags_raw = item.get("risk_flags_detected")
        flag_tokens = " ".join(
            str(f).lower() for f in (flags_raw if isinstance(flags_raw, list) else [])
        )

        has_competitor = _has_non_empty(item.get("competitors")) or ("competitor" in flag_tokens)
        has_budget_obj = _has_non_empty(item.get("objections")) or ("budget" in flag_tokens)
        has_delayed = ("delay" in flag_tokens) or ("stall" in flag_tokens)
        has_missed_fu = ("follow" in flag_tokens) or ("overdue" in flag_tokens)
        has_urgent = ("urgent" in flag_tokens)

        tasks = item.get("tasks") if isinstance(item.get("tasks"), list) else []
        summary = "; ".join(
            str(t.get("description") or t.get("title") or t.get("source_text") or "")
            for t in tasks
            if isinstance(t, dict)
        )

        deals = item.get("deals") if isinstance(item.get("deals"), list) else []
        if not deals:
            reqs = item.get("requirements") or []
            desc = str(reqs[0]) if reqs else f"{company} Inquiry"
            deals = [
                {
                    "deal_id": conv_id,
                    "description": desc,
                    "budget_inr": 0,
                    "budget_certainty": "UNKNOWN",
                    "stage_signal": stage,
                }
            ]

        for d_idx, deal in enumerate(deals, 1):
            if not isinstance(deal, dict):
                continue

            deal_code = str(deal.get("deal_id") or f"{conv_id}-D{d_idx}")
            reqs = deal.get("requirements") or item.get("requirements") or []
            req_text = ", ".join(str(r) for r in reqs[:2]) if isinstance(reqs, list) else ""
            deal_name = str(
                deal.get("description")
                or deal.get("title")
                or deal.get("deal_name")
                or req_text
                or f"{company} ({deal_code})"
            )

            budget_raw = deal.get("budget_inr", deal.get("value", 0))
            try:
                budget_val = float(budget_raw or 0)
            except (TypeError, ValueError):
                budget_val = 0.0

            certainty = str(deal.get("budget_certainty") or "").strip().upper()
            if certainty in BUDGET_STATUSES:
                budget_status = certainty
            elif budget_val > 0:
                budget_status = "CONFIRMED"
            else:
                budget_status = "UNKNOWN"

            deal_stage = _map_stage_signal(deal.get("stage_signal") or deal.get("stage") or stage)

            records.append(
                {
                    "record_id": f"{conv_id}:{deal_code}",
                    "deal_name": deal_name,
                    "company": str(company),
                    "channel": channel,
                    "stage": deal_stage,
                    "value": budget_val,
                    "sentiment": sentiment,
                    "budget_status": budget_status,
                    "urgent": bool(deal.get("urgent") or has_urgent),
                    "delayed": bool(deal.get("delayed") or has_delayed),
                    "competitor": bool(deal.get("competitors") or has_competitor),
                    "budget_objection": bool(deal.get("objections") or has_budget_obj),
                    "missed_followup": bool(deal.get("missed_followup") or has_missed_fu),
                    "summary": summary,
                    "raw_text": raw_text,
                    "recorded_at": recorded_at,
                    "outcome": (
                        deal.get("outcome")
                        or deal.get("deal_outcome")
                        or item.get("outcome")
                        or item.get("deal_outcome")
                        or ""
                    ),
                }
            )

    return records

def _normalise_outcome(value: Any, stage: str) -> str:
    """Return an explicit deal outcome without guessing."""

    text = str(value or "").strip().lower()

    if text in {"won", "closed won", "accepted", "successful"}:
        return "Accepted"

    if text in {"lost", "closed lost", "rejected", "unsuccessful"}:
        return "Rejected"

    # A closed stage is a usable recorded outcome.
    if stage == "Closed Won":
        return "Accepted"

    if stage == "Closed Lost":
        return "Rejected"

    return "Not recorded"

def _build_deal_record(
    deal_id: str,
    deal_name: str,
    company: str,
    inputs: dict[str, Any],
) -> dict[str, Any]:
    res = score_deal(inputs)

    stage = _map_stage_signal(inputs.get("stage"))
    budget_status = str(inputs.get("budget_status") or "UNKNOWN").strip().upper()
    if budget_status not in BUDGET_STATUSES:
        budget_status = "UNKNOWN"

    sentiment = _map_sentiment(res.get("sentiment"))

    try:
        value = float(inputs.get("value") or 0)
    except (TypeError, ValueError):
        value = 0.0

    return {
        "id": str(deal_id),
        "deal_name": str(deal_name),
        "company": str(company),
        "stage": stage,
        "value": value,
        "sentiment": sentiment,
        "budget_status": budget_status,
        "urgent": bool(inputs.get("urgent", False)),
        "delayed": bool(inputs.get("delayed", False)),
        "competitor": bool(inputs.get("competitor", False)),
        "budget_objection": bool(inputs.get("budget_objection", False)),
        "missed_followup": bool(inputs.get("missed_followup", False)),
        "score": res["lead_score"],
        "tier": res["lead_tier"],
        "risk_points": res["risk_points"],
        "risk_level": res["risk_level"],
        "risk_flags": res["risk_flags"],
        "explanation": res["explanation"],
        "score_breakdown": res["score_breakdown"],
        "outcome": _normalise_outcome(
    inputs.get("outcome") or inputs.get("deal_outcome"),
    stage,
),
    }


def _load_initial_deals() -> tuple[list[dict[str, Any]], str]:
    synthetic_deals = _load_common_synthetic_records()
    shared_deals = load_shared_records()

    merged: dict[str, dict[str, Any]] = {}
    sources: list[str] = []

    for rec in synthetic_deals:
        rid = str(rec.get("record_id") or rec.get("id") or "")
        if rid:
            merged[rid] = rec
    if synthetic_deals:
        sources.append(f"data/synthetic/expected_extractions.json ({len(synthetic_deals)})")

    for rec in shared_deals:
        rid = str(rec.get("record_id") or rec.get("id") or "")
        if rid:
            merged[rid] = rec
    if shared_deals:
        sources.append(f"data_bridge.load_shared_records() ({len(shared_deals)})")

    raw_deals = list(merged.values()) if merged else shared_deals
    source_label = " + ".join(sources) if sources else "No records found"

    enriched: list[dict[str, Any]] = []
    for idx, deal in enumerate(raw_deals):
        if not isinstance(deal, dict):
            continue
        deal_id = str(deal.get("record_id") or deal.get("id") or f"DEAL-{idx + 1}")
        deal_name = str(
            deal.get("deal_name")
            or deal.get("title")
            or deal.get("name")
            or f"Deal {idx + 1}"
        )
        company = str(
            deal.get("company")
            or deal.get("client")
            or deal.get("account")
            or "Unknown Client"
        )
        enriched.append(
            _build_deal_record(
                deal_id=deal_id,
                deal_name=deal_name,
                company=company,
                inputs=deal,
            )
        )
    return enriched, source_label



def generate_ai_prediction(
    selected: dict[str, Any],
    all_deals: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Transparent rule-based prediction.
    This is not a trained machine-learning model.
    """

    total = max(1, len(all_deals))

    avg_score = sum(d["score"] for d in all_deals) / total

    same_stage = [
        d for d in all_deals
        if d["stage"] == selected["stage"]
    ]

    stage_avg = (
        sum(d["score"] for d in same_stage) / len(same_stage)
        if same_stage else avg_score
    )

    # Estimate based on score and risk.
    # This is a heuristic percentage, not a statistically
    # calibrated probability.
    win_prob = int(max(
        5,
        min(
            95,
            selected["score"]
            - selected["risk_points"] * 5
            + 12
        )
    ))

    if selected["stage"] == "Closed Won":
        win_prob = 100
        outlook = "Already Won"
        summary = "This deal is recorded as Closed Won."
    elif selected["stage"] == "Closed Lost":
        win_prob = 0
        outlook = "Already Lost"
        summary = "This deal is recorded as Closed Lost."
    elif win_prob >= 75:
        outlook = "Likely to Win"
        summary = "Strong positive signals are present, but closing is not guaranteed."
    elif win_prob >= 50:
        outlook = "Uncertain / Moderate Chance"
        summary = "The deal has some positive signals, but important factors need attention."
    else:
        outlook = "At Risk of Being Lost"
        summary = "Several negative signals are reducing the estimated chance of winning."

    breakdown = selected.get("score_breakdown", [])

    positive_factors = [
        f"{item['factor'].replace('_', ' ').title()}: +{item['points']} points"
        for item in breakdown
        if item.get("points", 0) > 0
    ]

    negative_factors = [
        f"{item['factor'].replace('_', ' ').title()}: {item['points']} points"
        for item in breakdown
        if item.get("points", 0) < 0
    ]

    risk_reasons = [
        flag.replace("_", " ").title()
        for flag in selected.get("risk_flags", [])
    ]

    # Explain the score category.
    if selected["score"] >= 70:
        score_reason = (
            "High lead score: positive signals outweigh the negative "
            "signals in the scoring formula."
        )
    elif selected["score"] >= 45:
        score_reason = (
            "Medium lead score: the deal has a mixture of positive "
            "and negative signals, so it needs further development."
        )
    else:
        score_reason = (
            "Low lead score: negative signals and/or missing information "
            "are reducing the deal's strength."
        )

    # Explain the risk category separately from the score.
    if selected["risk_level"] == "High":
        risk_reason = (
            "High risk because several warning indicators have accumulated."
        )
    elif selected["risk_level"] == "Medium":
        risk_reason = (
            "Medium risk because some warning indicators are present, "
            "but the accumulated risk is not yet in the high category."
        )
    else:
        risk_reason = (
            "Low risk because relatively few risk indicators are currently recorded."
        )

    outcome = selected.get("outcome", "Not recorded")

    if outcome == "Accepted" and selected["score"] >= 70:
        outcome_explanation = (
            "The recorded accepted outcome is consistent with the high score."
        )
    elif outcome == "Accepted" and selected["score"] < 45:
        outcome_explanation = (
            "The deal was accepted despite its low score. The scoring "
            "indicators may not capture every reason behind the decision. "
            "Review the customer context and decision evidence."
        )
    elif outcome == "Accepted":
        outcome_explanation = (
            "The deal was accepted with a medium score. Some positive "
            "business factors may have outweighed its weaknesses."
        )
    elif outcome == "Rejected" and selected["score"] >= 70:
        outcome_explanation = (
            "The deal was rejected despite its high score. A strong lead "
            "score does not guarantee acceptance. Review customer objections, "
            "competition, commercial terms and the recorded rejection reason."
        )
    elif outcome == "Rejected" and selected["score"] < 45:
        outcome_explanation = (
            "The deal was rejected and its low score indicates weaknesses "
            "that may have contributed. Review the recorded rejection reason."
        )
    elif outcome == "Rejected":
        outcome_explanation = (
            "The deal was rejected despite its medium score. Review the "
            "customer's decision and any unrecorded factors."
        )
    else:
        outcome_explanation = (
            "No final accepted/rejected outcome is recorded. This is a "
            "prediction, not a confirmed business decision."
        )

    # Assess data completeness, not prediction accuracy.
    required_fields = [
        "stage",
        "sentiment",
        "budget_status",
        "value",
    ]

    available = sum(
        1 for field in required_fields
        if selected.get(field) not in (None, "", "UNKNOWN")
    )

    data_completeness = int(
        available / len(required_fields) * 100
    )

    actions = []

    if selected.get("missed_followup"):
        actions.append(
            "Complete the missed follow-up and contact the customer."
        )

    if selected.get("delayed"):
        actions.append(
            "Ask the customer about the delay and agree on a decision date."
        )

    if selected.get("budget_objection"):
        actions.append(
            "Discuss pricing concerns and offer suitable commercial options."
        )

    if selected.get("competitor"):
        actions.append(
            "Understand the competitor's offer and explain your differentiation."
        )

    if selected.get("budget_status") == "UNKNOWN":
        actions.append(
            "Confirm the customer's budget and approval process."
        )

    if selected.get("sentiment") == "Negative":
        actions.append(
            "Understand the customer's dissatisfaction and address it."
        )

    if not actions:
        actions.append(
            "Confirm the customer's requirements, decision-maker and expected closing date."
        )

    return {
        "win_prob": win_prob,
        "outlook": outlook,
        "summary": summary,
        "score_reason": score_reason,
        "risk_reason": risk_reason,
        "outcome": outcome,
        "outcome_explanation": outcome_explanation,
        "positive_factors": positive_factors,
        "negative_factors": negative_factors,
        "risk_reasons": risk_reasons,
        "data_completeness": data_completeness,
        "vs_others": (
            f"This deal scores {selected['score']}/100. "
            f"The average score across the dataset is {avg_score:.0f}/100."
        ),
        "vs_stage": (
            f"The average score for deals at the "
            f"{selected['stage']} stage is {stage_avg:.0f}/100."
        ),
        "actions": actions,
    }



def render(
    theme: str = "Dark",
    palette: dict[str, str] | None = None,
    search_query: str = "",
    deals: list[dict[str, Any]] | None = None,
    risk_filter: str = "All",
) -> None:
    _inject_module_css(theme)

    try:
        latest_deals, source_label = _load_initial_deals()
    except Exception as error:
        st.error("Could not load records from the common dataset.")
        st.caption(f"Technical details: {error}")
        return

    if "sr_deals" not in st.session_state:
        st.session_state.sr_deals = latest_deals
        st.session_state.sr_edited_ids = set()
    else:
        previous_deals = {d["id"]: d for d in st.session_state.sr_deals}
        edited_ids = st.session_state.get("sr_edited_ids", set())
        updated_deals = []
        for deal in latest_deals:
            did = deal["id"]
            if did in edited_ids and did in previous_deals:
                updated_deals.append(previous_deals[did])
            else:
                updated_deals.append(deal)
        st.session_state.sr_deals = updated_deals

    active_deals: list[dict[str, Any]] = st.session_state.sr_deals

    st.markdown(
        '<div class="sr-hero">'
        '<h3>💜 Score &amp; Risk Intelligence</h3>'
        '<p>Color-coded lead scoring, clear risk flags, easy-to-read AI suggestions, and live deal editing.</p>'
        '</div>',
        unsafe_allow_html=True,
    )

    if not active_deals:
        st.info("No deals found in the common dataset. Click Refresh Records after updating.")
        if st.button("🔄 Refresh Records", key="sr_refresh_empty"):
            st.session_state.pop("sr_deals", None)
            st.session_state.pop("sr_edited_ids", None)
            st.rerun()
        return

    refresh_col, info_col = st.columns([1, 3])
    with refresh_col:
        if st.button("🔄 Refresh Records", width="stretch", key="sr_refresh_btn"):
            st.session_state.pop("sr_deals", None)
            st.session_state.pop("sr_edited_ids", None)
            st.rerun()
    with info_col:
        st.caption(f"Source: {source_label} • {len(active_deals)} deal(s).")

    m1, m2, m3, m4 = st.columns(4)

    total_deals = len(active_deals)
    low_risk = sum(1 for d in active_deals if d["risk_level"] == "Low")
    medium_risk = sum(1 for d in active_deals if d["risk_level"] == "Medium")
    high_risk = sum(1 for d in active_deals if d["risk_level"] == "High")

    m1.metric("Total Deals", total_deals)
    m2.metric("🟢 Low Risk", low_risk)
    m3.metric("🟡 Medium Risk", medium_risk)
    m4.metric("🔴 High Risk", high_risk)
    
    f1, f2, f3 = st.columns([1, 1, 1.5])
    tier_choice = f1.selectbox("Filter by Tier", ["All", "Hot", "Warm", "Cold"], key="sr_tier_filter")
    risk_options = ["All", "High", "Medium", "Low"]
    risk_idx = risk_options.index(risk_filter) if risk_filter in risk_options else 0
    risk_choice = f2.selectbox("Filter by Risk", risk_options, index=risk_idx, key="sr_risk_filter")
    local_q = f3.text_input("Quick filter deal / company", value=search_query, key="sr_local_search")

    q = local_q.strip().lower()
    filtered = [
        d
        for d in active_deals
        if (tier_choice == "All" or d["tier"] == tier_choice)
        and (risk_choice == "All" or d["risk_level"] == risk_choice)
        and (
            not q
            or q in d["deal_name"].lower()
            or q in d["company"].lower()
            or any(q in flag.lower() for flag in d["risk_flags"])
        )
    ]

    st.markdown("#### All Deals")
    if not filtered:
        st.info("No deals match the current filters.")
        return

    df = pd.DataFrame(
        [
            {
                "Deal": d["deal_name"],
                "Company": d["company"],
                "Stage": d["stage"],
                "Score": f"{d['score']}/100",
                "Tier": d["tier"],
                "Sentiment": d["sentiment"],
                "Risk": d["risk_level"],
                "Flags": ", ".join(d["risk_flags"]) or "none",
            }
            for d in filtered
        ]
    )
    st.dataframe(df, width="stretch", hide_index=True)

    st.divider()
    st.markdown("#### Deal Inspector, AI Prediction & Edit")

    labels = [f"{d['deal_name']} ({d['company']})" for d in filtered]
    selected_label = st.selectbox("Select a deal", labels, key="sr_selected_deal")
    selected = filtered[labels.index(selected_label)]

    real_idx = next(i for i, d in enumerate(active_deals) if d["id"] == selected["id"])

    flags_html = (
        "".join(f'<span class="sr-badge sr-flag">⚑ {escape(flag)}</span>' for flag in selected["risk_flags"])
        or '<span class="sr-badge sr-low">✓ No active flags</span>'
    )

    inspector_col, ai_col = st.columns([1.05, 1.15])

    with inspector_col:
        progress_w = max(0, min(100, int(selected["score"])))
        card_html = (
            '<div class="sr-card">'
            f'<h4 style="margin:0 0 0.2rem 0;">{escape(selected["deal_name"])}</h4>'
            f'<div class="sr-muted">{escape(selected["company"])} &bull; {escape(selected["stage"])} &bull; ₹{selected["value"]:,.0f}</div>'
            f'<div style="margin:0.65rem 0;">{_tier_badge(selected["tier"])}{_risk_badge(selected["risk_level"])}</div>'
            f'<div class="sr-progress-wrap"><div class="sr-progress-fill" style="width:{progress_w}%;"></div></div>'
            f'<div style="margin-bottom:0.5rem;"><strong>Score:</strong> {selected["score"]}/100 &nbsp;|&nbsp; <strong>Sentiment:</strong> {escape(selected["sentiment"])}</div>'
            f'<div>{flags_html}</div>'
            f'<p class="sr-muted" style="margin:0.65rem 0 0 0;">{escape(selected["explanation"])}</p>'
            '</div>'
        )
        st.markdown(card_html, unsafe_allow_html=True)

    
    with ai_col:
        ai = generate_ai_prediction(selected, active_deals)

        st.markdown(
            '<div class="sr-ai-card">'
            '<h4>🤖 AI Outlook & Deal Explanation</h4>'
            '</div>',
            unsafe_allow_html=True,
        )

        st.metric(
            "Estimated Win Probability",
            f"{ai['win_prob']}%"
        )

        st.subheader(ai["outlook"])
        st.write(ai["summary"])

        st.markdown("### Why did this deal get this score?")
        st.write(ai["score_reason"])

        st.markdown("### Why is this deal at this risk level?")
        st.write(ai["risk_reason"])

        st.markdown("### Recorded Business Outcome")
        st.write(f"**Outcome:** {ai['outcome']}")
        st.write(ai["outcome_explanation"])

        st.markdown("### Positive Factors")
        if ai["positive_factors"]:
            for reason in ai["positive_factors"]:
                st.success(reason)
        else:
            st.info("No positive scoring factors were recorded.")

        st.markdown("### Negative Factors")
        if ai["negative_factors"]:
            for reason in ai["negative_factors"]:
               st.warning(reason)
        else:
            st.info("No negative scoring factors were recorded.")

        st.markdown("### Risk Warnings")
        if ai["risk_reasons"]:
            for reason in ai["risk_reasons"]:
                st.warning(reason)
        else:
            st.success("No active risk warnings were recorded.")

        st.markdown("### Comparison with Other Deals")
        st.write(ai["vs_others"])
        st.write(ai["vs_stage"])

        st.markdown("### Data Completeness")
        st.progress(ai["data_completeness"] / 100)
        st.caption(
            f"{ai['data_completeness']}% of the selected basic "
            "prediction fields are available. This measures data "
            "completeness, not prediction accuracy."
        )

        st.markdown("### Recommended Next Actions")
        for action in ai["actions"]:
            st.markdown(f"- {action}")

        st.caption(
            "Prediction method: transparent rule-based estimate. "
            "It is not yet a trained or statistically validated AI model."
        )


    with st.expander("✏️ Edit Deal & Re-run Score / AI Prediction"):
        with st.form(key=f"edit_form_{selected['id']}"):
            c1, c2, c3 = st.columns(3)
            new_stage = c1.selectbox("Stage", STAGES, index=STAGES.index(selected["stage"]))
            new_sentiment = c2.selectbox("Sentiment", SENTIMENTS, index=SENTIMENTS.index(selected["sentiment"]))
            new_budget = c3.selectbox(
                "Budget Status",
                BUDGET_STATUSES,
                index=BUDGET_STATUSES.index(selected["budget_status"]),
            )
            new_value = st.number_input("Deal Value (INR)", min_value=0.0, value=float(selected["value"]), step=25000.0)

            f_c1, f_c2, f_c3, f_c4, f_c5 = st.columns(5)
            new_urgent = f_c1.checkbox("Urgent", value=selected["urgent"])
            new_delayed = f_c2.checkbox("Delayed", value=selected["delayed"])
            new_competitor = f_c3.checkbox("Competitor", value=selected["competitor"])
            new_budget_obj = f_c4.checkbox("Budget Objection", value=selected["budget_objection"])
            new_missed = f_c5.checkbox("Missed Follow-up", value=selected["missed_followup"])

             
            if st.form_submit_button("Save & Recalculate", type="primary"):
                updated_inputs = {
                    "stage": new_stage,
                    "sentiment": new_sentiment,
                    "budget_status": new_budget,
                    "value": new_value,
                    "urgent": new_urgent,
                    "delayed": new_delayed,
                    "competitor": new_competitor,
                    "budget_objection": new_budget_obj,
                    "missed_followup": new_missed,
                }

                try:
                # Identify records stored in the shared database.
                    shared_record_ids = {
                        str(rec.get("record_id") or rec.get("id") or "")
                        for rec in load_shared_records()
                   }

                # Save permanently when this record exists in SQLite.
                    if selected["id"] in shared_record_ids:
                        saved = update_score_risk_record(
                            selected["id"],
                            updated_inputs,
                        )

                        if not saved:
                            st.error(
                                "The shared record could not be found. "
                                "No changes were saved."
                            )
                            st.stop()

        # Recalculate the score and risk.
                    updated_deal = _build_deal_record(
                        deal_id=selected["id"],
                        deal_name=selected["deal_name"],
                        company=selected["company"],
                        inputs=updated_inputs,
                    )

                    st.session_state.sr_deals[real_idx] = updated_deal

                    st.session_state.setdefault("sr_edited_ids", set()).add(
                    selected["id"]
                    )

                    st.success("Deal updated and score/risk recalculated.")
                    st.rerun()

                except Exception as error:
                    st.error(f"Could not save deal changes: {error}")



if __name__ == "__main__":
    render(theme=st.session_state.get("theme_mode", "Dark"))