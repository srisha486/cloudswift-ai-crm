"""Streamlit UI for the CloudSwift AI-Native CRM Score & Risk module."""

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

# Ensure imports work whether run from project root or src/
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.score_and_risk import score_deal

st.set_page_config(page_title="Score & Risk Intelligence", layout="wide")

st.title("Deal Score & Risk Intelligence")
st.write("Transparent lead scoring, sentiment tracking, and risk explanations for every deal.")

EXPECTED_PATH = ROOT_DIR / "data" / "expected_deals.json"


def _build_demo_deals() -> list[dict]:
    demo = [
        {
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
    results = []
    for i, item in enumerate(demo):
        res = score_deal(item)
        results.append({
            "id": f"DEMO-{i + 1}",
            "deal_name": item["deal_name"],
            "company": item["company"],
            "stage": item["stage"],
            "value": item["value"],
            "score": res["lead_score"],
            "tier": res["lead_tier"],
            "sentiment": res["sentiment"],
            "risk_level": res["risk_level"],
            "risk_flags": res["risk_flags"],
            "explanation": res["explanation"],
            "score_breakdown": res["score_breakdown"],
        })
    return results


def load_deals() -> list[dict]:
    if EXPECTED_PATH.exists():
        with open(EXPECTED_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)

        # Handle both list ([...]) and dict ({"deals": [...]}) formats
        if isinstance(raw, dict):
            raw_deals = raw.get("deals") or next(
                (v for v in raw.values() if isinstance(v, list)), []
            )
        elif isinstance(raw, list):
            raw_deals = raw
        else:
            raw_deals = []

        deals = []
        for idx, d in enumerate(raw_deals):
            if not isinstance(d, dict):
                continue
            inputs = d.get("score_inputs") if isinstance(d.get("score_inputs"), dict) else d
            result = score_deal(inputs)
            deals.append({
                "id": d.get("id", f"DEAL-{idx + 1}"),
                "deal_name": d.get("deal_name", d.get("name", f"Deal {idx + 1}")),
                "company": d.get("company", d.get("client", "—")),
                "stage": inputs.get("stage", "Discovery"),
                "value": inputs.get("value", 0) or 0,
                "score": result["lead_score"],
                "tier": result["lead_tier"],
                "sentiment": result["sentiment"],
                "risk_level": result["risk_level"],
                "risk_flags": result["risk_flags"],
                "explanation": result["explanation"],
                "score_breakdown": result["score_breakdown"],
            })
        if deals:
            return deals

    return _build_demo_deals()


deals = load_deals()

# Top summary metrics
m1, m2, m3, m4 = st.columns(4)
m1.metric("Total Deals", len(deals))
m2.metric("Hot Deals", sum(1 for d in deals if d["tier"] == "Hot"))
m3.metric("High Risk", sum(1 for d in deals if d["risk_level"] == "High"))
m4.metric("Medium Risk", sum(1 for d in deals if d["risk_level"] == "Medium"))

st.divider()

# Two-column layout: Table on left, Detailed Deal Analysis on right
left_col, right_col = st.columns([1.6, 1])

with left_col:
    st.subheader("All Deals")
    tier_filter = st.selectbox("Filter by Tier", ["All", "Hot", "Warm", "Cold"])
    filtered = deals if tier_filter == "All" else [d for d in deals if d["tier"] == tier_filter]

    df = pd.DataFrame([
        {
            "Deal": d["deal_name"],
            "Company": d["company"],
            "Stage": d["stage"],
            "Score": f"{d['score']}/100",
            "Tier": d["tier"],
            "Sentiment": d["sentiment"],
            "Risk Status": d["risk_level"],
        }
        for d in filtered
    ])
    st.dataframe(df, use_container_width=True, hide_index=True)

with right_col:
    st.subheader("Detailed Deal Analysis")
    deal_names = [f"{d['deal_name']} ({d['company']})" for d in filtered]
    if deal_names:
        selected_label = st.selectbox("Select a deal to inspect", deal_names)
        selected = filtered[deal_names.index(selected_label)]

        with st.container(border=True):
            st.markdown(f"### {selected['deal_name']}")
            st.caption(f"{selected['company']} • Stage: {selected['stage']}")

            c1, c2, c3 = st.columns(3)
            c1.metric("Lead Score", f"{selected['score']}/100")
            c2.metric("Tier", selected["tier"])
            c3.metric("Sentiment", selected["sentiment"])

            risk_badge = (
                "🟢 Low"
                if selected["risk_level"] == "Low"
                else "🟡 Medium"
                if selected["risk_level"] == "Medium"
                else "🔴 High"
            )
            st.markdown(f"**Risk Status:** {risk_badge}")

            st.info(f"**Score & Risk Explanation:**\n\n{selected['explanation']}")

            st.markdown("**Score Breakdown:**")
            for item in selected["score_breakdown"]:
                pts = item["points"]
                sign = "+" if pts > 0 else ""
                st.write(f"- `{item['factor']}`: **{sign}{pts}**")
    else:
        st.info("No deals match the selected filter.")