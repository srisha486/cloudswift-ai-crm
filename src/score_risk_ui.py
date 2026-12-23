"""Upgraded Score & Risk UI for CloudSwift AI-CRM.

Features:
- Purple / lavender aesthetic compatible with both Dark and Light modes.
- High-contrast color badges for Tier (Hot/Warm/Cold) and Risk (High/Medium/Low).
- Plain-English AI Prediction & Recommendation engine (easy for non-technical users).
- Inline Edit option to tweak deal inputs and immediately re-score & re-predict.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.score_and_risk import score_deal

EXPECTED_PATH = ROOT_DIR / "data" / "expected_deals.json"
STAGES = ["Discovery", "Qualified", "Proposal Sent", "Negotiation", "Closed Won", "Closed Lost"]
SENTIMENTS = ["Positive", "Neutral", "Negative"]
BUDGET_STATUSES = ["CONFIRMED", "TENTATIVE", "UNKNOWN"]


# --- Theme-aware CSS (Purple / Lavender + High Contrast Badges) ---
def _inject_module_css(theme: str) -> None:
    is_dark = theme.lower() == "dark"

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
            .sr-hero h3 {{
                margin: 0 0 0.25rem 0;
                color: {text_primary};
            }}
            .sr-hero p {{
                margin: 0;
                color: {text_secondary};
                font-size: 0.94rem;
            }}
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
            .sr-muted {{
                color: {text_secondary};
                font-size: 0.88rem;
            }}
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
            .sr-flag {{
                background: {accent_bg};
                color: {text_primary};
                border-color: {border_lavender};
            }}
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
    return f'<span class="sr-badge {cls}">{icon} {tier}</span>'


def _risk_badge(risk_level: str) -> str:
    cls = {"High": "sr-high", "Medium": "sr-med", "Low": "sr-low"}.get(risk_level, "sr-flag")
    icon = {"High": "🔴", "Medium": "🟡", "Low": "🟢"}.get(risk_level, "•")
    return f'<span class="sr-badge {cls}">{icon} {risk_level} Risk</span>'


# --- Data Loading & Demo Fallback ---
def _load_initial_deals() -> list[dict[str, Any]]:
    demo = [
        {
            "id": "DEAL-1",
            "deal_name": "Payment Gateway CRM Sync",
            "company": "Kaveri FinTech Pvt Ltd",
            "stage": "Negotiation",
            "value": 850000,
            "sentiment": "Positive",
            "budget_status": "CONFIRMED",
            "urgent": True,
            "delayed": False,
            "competitor": False,
            "budget_objection": False,
            "missed_followup": False,
        },
        {
            "id": "DEAL-2",
            "deal_name": "Fleet Tracking Portal",
            "company": "Vindhya Logistics",
            "stage": "Proposal Sent",
            "value": 1200000,
            "sentiment": "Neutral",
            "budget_status": "CONFIRMED",
            "urgent": False,
            "delayed": True,
            "competitor": False,
            "budget_objection": False,
            "missed_followup": False,
        },
        {
            "id": "DEAL-3",
            "deal_name": "Website Development Project",
            "company": "Narmada MedTech",
            "stage": "Qualified",
            "value": 500000,
            "sentiment": "Positive",
            "budget_status": "CONFIRMED",
            "urgent": False,
            "delayed": False,
            "competitor": False,
            "budget_objection": True,
            "missed_followup": True,
        },
    ]

    raw_deals: list[Any] = []
    if EXPECTED_PATH.exists():
        with open(EXPECTED_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            raw_deals = raw.get("deals") or next(
                (v for v in raw.values() if isinstance(v, list)), []
            )
        elif isinstance(raw, list):
            raw_deals = raw

    source = raw_deals if raw_deals else demo
    enriched: list[dict[str, Any]] = []
    for idx, d in enumerate(source):
        if not isinstance(d, dict):
            continue
        inputs = d.get("score_inputs") if isinstance(d.get("score_inputs"), dict) else d
        enriched.append(
            _build_deal_record(
                deal_id=d.get("id", f"DEAL-{idx + 1}"),
                deal_name=d.get("deal_name", d.get("name", f"Deal {idx + 1}")),
                company=d.get("company", d.get("client", "—")),
                inputs=inputs,
            )
        )
    return enriched


def _build_deal_record(
    deal_id: str,
    deal_name: str,
    company: str,
    inputs: dict[str, Any],
) -> dict[str, Any]:
    res = score_deal(inputs)
    stage = inputs.get("stage", "Discovery")
    if stage not in STAGES:
        stage = "Discovery"
    budget_status = str(inputs.get("budget_status") or "UNKNOWN").upper()
    if budget_status not in BUDGET_STATUSES:
        budget_status = "UNKNOWN"
    sentiment = res["sentiment"] if res["sentiment"] in SENTIMENTS else "Neutral"

    return {
        "id": deal_id,
        "deal_name": deal_name,
        "company": company,
        "stage": stage,
        "value": float(inputs.get("value") or 0),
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
    }


# --- Plain-English AI Prediction & Recommendation Engine ---
def generate_ai_prediction(selected: dict[str, Any], all_deals: list[dict[str, Any]]) -> dict[str, Any]:
    """Explain how this deal compares to the whole table in simple, non-technical language."""
    total = max(1, len(all_deals))
    avg_score = sum(d["score"] for d in all_deals) / total

    same_stage = [d for d in all_deals if d["stage"] == selected["stage"]]
    stage_avg = sum(d["score"] for d in same_stage) / max(1, len(same_stage))

    company_deals = [d for d in all_deals if d["company"] == selected["company"]]
    company_value = sum(d["value"] for d in company_deals)
    high_risk_count = sum(1 for d in all_deals if d["risk_level"] == "High")

    win_prob = int(max(5, min(96, selected["score"] - (selected["risk_points"] * 5) + 12)))

    # Plain-English likelihood label
    if win_prob >= 75:
        outlook = "Very likely to win"
        summary = "This deal looks strong and ready to move toward closing."
    elif win_prob >= 50:
        outlook = "Fair chance of winning"
        summary = "This deal is in decent shape, but a few small fixes will improve your odds."
    else:
        outlook = "At risk of slipping away"
        summary = "This deal needs quick attention so the customer doesn't lose interest."

    # Simple comparison sentence
    if selected["score"] > avg_score + 5:
        vs_others = f"Stronger than most of your other deals (this deal is {selected['score']}/100, while your typical deal is around {avg_score:.0f}/100)."
    elif selected["score"] < avg_score - 5:
        vs_others = f"Weaker than most of your other deals (this deal is {selected['score']}/100, while your typical deal is around {avg_score:.0f}/100)."
    else:
        vs_others = f"About average compared to your other deals (typical deal is around {avg_score:.0f}/100)."

    if selected["score"] > stage_avg + 5:
        vs_stage = f"Doing better than other deals currently in the '{selected['stage']}' step."
    elif selected["score"] < stage_avg - 5:
        vs_stage = f"Slightly behind other deals currently in the '{selected['stage']}' step."
    else:
        vs_stage = f"Right in line with other deals in the '{selected['stage']}' step."

    actions: list[str] = []
    if selected["missed_followup"]:
        actions.append("Reach back out today — a missed follow-up is currently slowing this deal down.")
    if selected["delayed"]:
        actions.append("Book a quick 15-minute call to check in and get things moving again.")
    if selected["budget_objection"]:
        actions.append("Offer smaller payment steps or a flexible plan to make the price easier to approve.")
    if selected["competitor"]:
        actions.append("Share a simple comparison showing why your solution is the better value.")
    if selected["budget_status"] == "UNKNOWN":
        actions.append("Ask who approves the budget and when funds will be ready.")
    if not actions:
        actions.append("Confirm a final decision date and send the agreement to close the deal.")

    return {
        "win_prob": win_prob,
        "outlook": outlook,
        "summary": summary,
        "vs_others": vs_others,
        "vs_stage": vs_stage,
        "company_deal_count": len(company_deals),
        "company_value": company_value,
        "high_risk_count": high_risk_count,
        "actions": actions,
    }


def render(
    theme: str = "Dark",
    palette: dict[str, str] | None = None,
    search_query: str = "",
    deals: list[dict[str, Any]] | None = None,
    risk_filter: str = "All",
) -> None:
    """Main entry point called by app.py (also works standalone)."""
    _inject_module_css(theme)

    if "sr_deals" not in st.session_state:
        st.session_state.sr_deals = _load_initial_deals()

    active_deals: list[dict[str, Any]] = st.session_state.sr_deals

    st.markdown(
        """
        <div class="sr-hero">
            <h3>💜 Score &amp; Risk Intelligence</h3>
            <p>Color-coded lead scoring, clear risk flags, easy-to-read AI suggestions, and live deal editing.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Summary KPI row
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Deals", len(active_deals))
    m2.metric("🔥 Hot Deals", sum(1 for d in active_deals if d["tier"] == "Hot"))
    m3.metric("🔴 High Risk", sum(1 for d in active_deals if d["risk_level"] == "High"))
    m4.metric("🟡 Medium Risk", sum(1 for d in active_deals if d["risk_level"] == "Medium"))

    # Filters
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
            or any(q in fl.lower() for fl in d["risk_flags"])
        )
    ]

    # --- All Deals Table (Full Width) ---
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

    # --- Deal Inspector, AI Prediction & Edit (Below Table) ---
    st.markdown("#### Deal Inspector, AI Prediction & Edit")
    labels = [f"{d['deal_name']} ({d['company']})" for d in filtered]
    selected_label = st.selectbox("Select a deal", labels, key="sr_selected_deal")
    selected = filtered[labels.index(selected_label)]
    real_idx = next(i for i, d in enumerate(active_deals) if d["id"] == selected["id"])

    flags_html = "".join(
        f'<span class="sr-badge sr-flag">⚑ {fl}</span>' for fl in selected["risk_flags"]
    ) or '<span class="sr-badge sr-low">✓ No active flags</span>'

    inspector_col, ai_col = st.columns([1.05, 1.15])

    with inspector_col:
        st.markdown(
            f"""
            <div class="sr-card">
                <h4 style="margin:0 0 0.2rem 0;">{selected['deal_name']}</h4>
                <div class="sr-muted">{selected['company']} • {selected['stage']} • ₹{selected['value']:,.0f}</div>
                <div style="margin:0.65rem 0;">{_tier_badge(selected['tier'])}{_risk_badge(selected['risk_level'])}</div>
                <div class="sr-progress-wrap">
                    <div class="sr-progress-fill" style="width:{max(0, min(100, selected['score']))}%;"></div>
                </div>
                <div style="margin-bottom:0.5rem;"><strong>Score:</strong> {selected['score']}/100 &nbsp;|&nbsp; <strong>Sentiment:</strong> {selected['sentiment']}</div>
                <div>{flags_html}</div>
                <p class="sr-muted" style="margin:0.65rem 0 0 0;">{selected['explanation']}</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with ai_col:
        ai = generate_ai_prediction(selected, active_deals)
        actions_html = "".join(f"<li>{a}</li>" for a in ai["actions"])
        st.markdown(
            f"""
            <div class="sr-ai-card">
                <h4 style="margin:0 0 0.35rem 0;">🤖 AI Outlook &amp; Simple Advice</h4>
                <div class="sr-muted">Checked against all <strong>{len(active_deals)}</strong> deals on this page ({ai['high_risk_count']} currently need urgent attention).</div>
                <p style="margin:0.6rem 0 0.25rem 0;">
                    <strong>Chance of Winning:</strong> {ai['win_prob']}% — <strong>{ai['outlook']}</strong><br/>
                    <span class="sr-muted">{ai['summary']}</span>
                </p>
                <p style="margin:0.45rem 0;">
                    <strong>How it compares:</strong><br/>
                    • {ai['vs_others']}<br/>
                    • {ai['vs_stage']}<br/>
                    • Total business with this customer: <strong>{ai['company_deal_count']} deal(s)</strong> worth <strong>₹{ai['company_value']:,.0f}</strong>.
                </p>
                <strong>What to do next:</strong>
                <ul style="margin:0.35rem 0 0 1.2rem; padding:0;">{actions_html}</ul>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # --- Live Edit Form ---
    with st.expander("✏️ Edit Deal & Re-run Score / AI Prediction"):
        with st.form(key=f"edit_form_{selected['id']}"):
            new_stage = st.selectbox(
                "Stage",
                STAGES,
                index=STAGES.index(selected["stage"]),
            )
            new_value = st.number_input(
                "Deal Value (INR)",
                min_value=0.0,
                value=float(selected["value"]),
                step=50000.0,
            )
            c1, c2 = st.columns(2)
            new_sentiment = c1.selectbox(
                "Sentiment",
                SENTIMENTS,
                index=SENTIMENTS.index(selected["sentiment"]),
            )
            new_budget = c2.selectbox(
                "Budget Status",
                BUDGET_STATUSES,
                index=BUDGET_STATUSES.index(selected["budget_status"]),
            )
            f_c1, f_c2 = st.columns(2)
            new_urgent = f_c1.checkbox("Urgent deadline", value=selected["urgent"])
            new_delayed = f_c2.checkbox("Delayed response", value=selected["delayed"])
            new_comp = f_c1.checkbox("Competitor comparison", value=selected["competitor"])
            new_obj = f_c2.checkbox("Budget objection", value=selected["budget_objection"])
            new_missed = f_c1.checkbox("Missed follow-up", value=selected["missed_followup"])

            if st.form_submit_button("💾 Save & Recalculate", type="primary"):
                updated_inputs = {
                    "stage": new_stage,
                    "value": new_value,
                    "sentiment": new_sentiment,
                    "budget_status": new_budget,
                    "urgent": new_urgent,
                    "delayed": new_delayed,
                    "competitor": new_comp,
                    "budget_objection": new_obj,
                    "missed_followup": new_missed,
                }
                st.session_state.sr_deals[real_idx] = _build_deal_record(
                    deal_id=selected["id"],
                    deal_name=selected["deal_name"],
                    company=selected["company"],
                    inputs=updated_inputs,
                )
                st.success("Deal updated! Score, badges, and AI prediction refreshed.")
                st.rerun()


if __name__ == "__main__":
    st.set_page_config(page_title="Score & Risk Intelligence", layout="wide")
    render(theme="Dark")