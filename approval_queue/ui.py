import streamlit as st
from approval_service import (
    init_db,
    seed_demo_data,
    get_all_drafts,
    add_draft,
    update_status,
)

st.set_page_config(page_title="Approval Queue", layout="wide")
init_db()
seed_demo_data()

st.title("Approval Queue")
st.write("Review AI-drafted follow-up messages before anything is sent.")

drafts = get_all_drafts()

# 1. 3 Small Metric Cards at the top
pending_count = sum(1 for d in drafts if d["status"] == "Pending")
approved_count = sum(1 for d in drafts if d["status"] == "Approved")
rejected_count = sum(1 for d in drafts if d["status"] == "Rejected")

m1, m2, m3 = st.columns(3)
m1.metric("Pending Review", pending_count)
m2.metric("Approved", approved_count)
m3.metric("Rejected", rejected_count)

# Form to add a new draft (with Score & Risk context)
with st.expander("+ Create a New Follow-Up Draft"):
    deal_name = st.text_input("Deal Name")
    recipient = st.text_input("Client / Recipient")
    col_a, col_b, col_c = st.columns(3)
    with col_a:
        channel = st.selectbox("Channel", ["Email", "WhatsApp", "LinkedIn"])
    with col_b:
        deal_score = st.number_input("Deal Score (0–100)", min_value=0, max_value=100, value=75)
    with col_c:
        risk_status = st.selectbox("Risk Status", ["Low", "Medium", "High"])
    draft_text = st.text_area("Draft Message")
    if st.button("Add to Queue"):
        if deal_name and recipient and draft_text:
            add_draft(deal_name, recipient, draft_text, channel, int(deal_score), risk_status)
            st.success("Draft added to Approval Queue!")
            st.rerun()
        else:
            st.warning("Please fill in all fields.")

st.divider()

# Helper for colored risk badges
RISK_COLORS = {
    "Low": "🟢 Low Risk",
    "Medium": "🟡 Medium Risk",
    "High": "🔴 High Risk",
}

# Show all drafts
for item in drafts:
    with st.container(border=True):
        # 2. Deal Context Badge (Score & Risk)
        header_col, badge_col = st.columns([3, 1.2])
        with header_col:
            st.subheader(f"{item['deal_name']} — {item['recipient']} ({item['channel']})")
        with badge_col:
            risk_label = RISK_COLORS.get(item["risk_status"], item["risk_status"])
            st.markdown(f"**Score: {item['deal_score']}/100**  \n{risk_label}")

        st.caption(f"Status: **{item['status']}** | Last updated: {item['updated_at']}")

        edited_msg = st.text_area(
            "Message",
            value=item["draft_message"],
            key=f"msg_{item['id']}",
            disabled=(item["status"] != "Pending"),
        )

        # 3. Audit Trail: reviewed_by and reviewer_note
        if item["status"] == "Pending":
            r_col1, r_col2 = st.columns(2)
            with r_col1:
                reviewed_by = st.text_input(
                    "Reviewed by",
                    value=item["reviewed_by"] or "Aarav Mehta",
                    key=f"rev_by_{item['id']}",
                )
            with r_col2:
                reviewer_note = st.text_input(
                    "Reviewer note (optional)",
                    value=item["reviewer_note"],
                    placeholder="e.g., Tone looks good / Pricing needs sign-off",
                    key=f"rev_note_{item['id']}",
                )

            col1, col2, col3 = st.columns(3)
            with col1:
                if st.button("Approve", key=f"approve_{item['id']}", type="primary"):
                    update_status(item["id"], "Approved", edited_msg, reviewed_by, reviewer_note)
                    st.rerun()
            with col2:
                if st.button("Save Edit", key=f"edit_{item['id']}"):
                    update_status(item["id"], "Pending", edited_msg, reviewed_by, reviewer_note)
                    st.success("Changes saved!")
                    st.rerun()
            with col3:
                if st.button("Reject", key=f"reject_{item['id']}"):
                    update_status(item["id"], "Rejected", edited_msg, reviewed_by, reviewer_note)
                    st.rerun()
        else:
            who = item["reviewed_by"] or "Unknown"
            note = item["reviewer_note"] or "No note added"
            st.info(f"**Reviewed by:** {who}  \n**Note:** {note}")