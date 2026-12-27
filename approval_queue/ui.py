import os
import re
from html import escape
from datetime import date, datetime

import streamlit as st

try:
    from approval_queue.approval_service import (
        DB_PATH, PROJECT_ROOT, add_draft, get_all_drafts, get_audit_history, get_notifications,
        import_from_datasets, init_db, sync_drafts_from_deals, update_status,
    )
except ModuleNotFoundError:
    from approval_service import (
        DB_PATH, PROJECT_ROOT, add_draft, get_all_drafts, get_audit_history, get_notifications,
        import_from_datasets, init_db, sync_drafts_from_deals, update_status,
    )


# Dataset locations are used only when the user explicitly starts a dataset import.
_raw_candidates = [
    "data/synthetic/raw_conversations_2.json",
    "data/synthetic/raw_conversations.json",
]
_chosen_raw = next(
    (p for p in _raw_candidates if os.path.exists(os.path.join(PROJECT_ROOT, p))),
    _raw_candidates[0],
)
DATASET_PATHS = {
    "duplicate_json_path": "data/synthetic/duplicate_test_cases.json",
    "extractions_json_path": "data/synthetic/expected_extractions.json",
    "raw_conversations_path": _chosen_raw,
}

st.set_page_config(page_title="CloudSwift · Approval Queue", layout="wide")

# Safe startup: schema creation/migration only. No seed, sync, import, or row deletion.
init_db()


# ------------------------------ Styling ------------------------------
st.markdown("""
<style>
.cs-brand {font-weight:800;font-size:1.05rem;color:#6D28D9;letter-spacing:-.02em}
.cs-pill-connected {display:inline-flex;align-items:center;gap:6px;padding:4px 12px;
 border-radius:999px;background:#DCFCE7;color:#166534;border:1.5px solid #18181B;
 font-size:.8rem;font-weight:600;box-shadow:2px 2px 0 #18181B}
.cs-dot {width:8px;height:8px;border-radius:50%;background:#16A34A;display:inline-block}
.cs-title {font-size:2.2rem;font-weight:900;letter-spacing:-.03em;margin:2px 0 4px;line-height:1.1}
.cs-title span {color:#5B21B6}
.cs-subtitle {font-size:.92rem;opacity:.78;margin:0 0 12px}
.cs-steps {display:flex;align-items:center;gap:10px;margin-bottom:14px;font-size:.86rem;font-weight:600}
.cs-step-num {display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;
 border-radius:50%;border:1.5px solid #18181B;font-size:.76rem;font-weight:700;margin-right:4px}
.cs-step-active {background:#FEF08A;color:#18181B}
.cs-card-header {background:#C4B5FD;color:#18181B;padding:8px 12px;border-radius:8px;
 border:1.5px solid #18181B;margin-bottom:8px}
.cs-card-title {font-weight:800;font-size:.95rem;color:#18181B;line-height:1.3}
.cs-msg-block {background:#F9FAFB;border:1px solid #D1D5DB;border-radius:8px;padding:10px 12px;
 font-size:.86rem;line-height:1.45;color:#111827;min-height:92px;max-height:124px;
 overflow-y:auto;margin-bottom:8px;white-space:pre-wrap}
.cs-meta-grid {font-size:.8rem;line-height:1.65;color:#374151;background:#F3F4F6;
 border-radius:8px;padding:8px 10px;margin-bottom:8px}
.cs-risk-explanation {margin-top:5px;padding-top:5px;border-top:1px solid #D1D5DB}
.badge-pill {display:inline-block;padding:2px 8px;border-radius:999px;font-size:.72rem;
 font-weight:700;margin-top:4px;border:1.2px solid #18181B;white-space:nowrap}
.due-ok {background:rgba(255,255,255,.9);color:#18181B}
.cs-due-label {font-size:.8rem;color:#4B5563}
.cs-due-label.overdue {color:#B91C1C;font-weight:700}
.cs-due-label.soon {color:#C2410C;font-weight:700}
.cs-top-banner {background:#EEF2FF;border:1.5px solid #5B21B6;border-radius:10px;
 padding:8px 14px;font-size:.86rem;color:#312E81;margin-bottom:10px}
div.stButton>button[kind="primary"] {background-color:#5B21B6!important;color:#fff!important;
 border:1.5px solid #18181B!important;border-radius:8px!important;font-weight:700!important;
 box-shadow:2px 2px 0 #18181B!important}
div.stButton>button[kind="secondary"] {border:1.5px solid #18181B!important;
 border-radius:8px!important;font-weight:600!important}
</style>
""", unsafe_allow_html=True)


# ------------------------------ Helpers ------------------------------
def clean_deal_title(raw_title):
    cleaned = re.sub(r"\[[^\]]+\]\s*", "", raw_title or "")
    cleaned = re.sub(r"\s*\(CONV-[^)]+\)\s*", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -—")
    return cleaned or "Client Account — Follow-Up"


def clean_message_text(message):
    return re.sub(r"\s*\(CONV-[^)]+\)", "", message or "").strip()


def normalize_channel(value):
    value = (value or "").strip().casefold()
    if value in ("whatsapp", "whats app"):
        return "whatsapp"
    if value in ("email", "e-mail"):
        return "email"
    if value in ("call", "calls", "call notes", "call_notes", "phone"):
        return "call notes"
    return value


def starts_with_letter(value, letter):
    words = re.findall(r"[A-Za-z0-9]+", str(value or ""))
    return any(word.casefold().startswith(letter.casefold()) for word in words)


def filter_queue(drafts, query="", status_filter="All", risk_filter="All", channel_filter="All"):
    """Apply all filters locally to the same complete queue snapshot."""
    q = (query or "").strip().casefold()
    results = []
    for draft in drafts:
        if status_filter != "All" and str(draft.get("status") or "").casefold() != status_filter.casefold():
            continue
        if risk_filter != "All" and str(draft.get("risk_status") or "").casefold() != risk_filter.casefold():
            continue
        if channel_filter != "All" and normalize_channel(draft.get("channel")) != normalize_channel(channel_filter):
            continue
        fields = [
            draft.get("recipient"), draft.get("deal_name"), draft.get("draft_message"),
            draft.get("deal_id"), draft.get("conversation_id"), draft.get("channel"),
            draft.get("risk_status"), draft.get("status"),
        ]
        if q:
            if len(q) == 1:
                if not any(starts_with_letter(value, q) for value in fields):
                    continue
            else:
                searchable = " ".join(str(value or "") for value in fields).casefold()
                if q not in searchable:
                    # A small typo-tolerance fallback, without hiding exact substring matches.
                    tokens = re.findall(r"[a-z0-9-]+", searchable)
                    from difflib import SequenceMatcher
                    if not any(
                        len(token) >= 3 and SequenceMatcher(None, q, token[:max(len(q), len(token))]).ratio() >= 0.78
                        for token in tokens
                    ):
                        continue
        results.append(draft)
    return results


def render_due_line(due_str, status):
    if not due_str:
        return '<div class="cs-due-label">Due: N/A</div>'
    safe_due = escape(str(due_str))
    if status != "Pending":
        return f'<div class="cs-due-label">Due: {safe_due}</div>'
    try:
        due = datetime.strptime(str(due_str)[:10], "%Y-%m-%d").date()
        delta = (due - date.today()).days
        if delta < 0:
            return f'<div class="cs-due-label overdue">Due: {safe_due} (Overdue {abs(delta)}d)</div>'
        if delta == 0:
            return f'<div class="cs-due-label soon">Due: {safe_due} (Today)</div>'
        if delta <= 2:
            return f'<div class="cs-due-label soon">Due: {safe_due} (In {delta}d)</div>'
    except (ValueError, TypeError):
        pass
    return f'<div class="cs-due-label">Due: {safe_due}</div>'


def _reset_queue_page():
    st.session_state["queue_page"] = 0


def _on_search_change():
    st.session_state["focus_only"] = False
    st.session_state["focus_draft_id"] = None
    st.session_state["queue_page"] = 0


def _select_notification_draft(draft_id):
    st.session_state["focus_draft_id"] = int(draft_id)
    st.session_state["focus_only"] = True
    st.session_state["search_query_state"] = ""
    st.session_state["queue_page"] = 0


def _clear_focus():
    st.session_state["focus_only"] = False
    st.session_state["focus_draft_id"] = None


RISK_DOT = {"Low": "🟢 Low Risk", "Medium": "🟡 Medium Risk", "High": "🔴 High Risk"}


# ------------------------------ Session state ------------------------------
for key, default in {
    "focus_draft_id": None,
    "focus_only": False,
    "search_query_state": "",
    "queue_page": 0,
    "top_update_notice": "",
}.items():
    if key not in st.session_state:
        st.session_state[key] = default


# ------------------------------ Load queue ------------------------------
all_drafts = get_all_drafts()
alerts = get_notifications(all_drafts, days_threshold=2)
overdue_list = alerts["overdue"]
due_soon_list = alerts["due_soon"]
total_alerts = len(overdue_list) + len(due_soon_list)

current_snapshot = tuple(
    (d.get("id"), d.get("status"), d.get("updated_at")) for d in all_drafts
)
if "queue_snapshot" not in st.session_state:
    st.session_state["queue_snapshot"] = current_snapshot
elif current_snapshot != st.session_state["queue_snapshot"]:
    previous = {row[0]: (row[1], row[2]) for row in st.session_state["queue_snapshot"]}
    new_count = sum(1 for d in all_drafts if d.get("id") not in previous)
    updated_count = sum(
        1 for d in all_drafts
        if d.get("id") in previous and previous[d.get("id")] != (d.get("status"), d.get("updated_at"))
    )
    changes = []
    if new_count:
        changes.append(f"{new_count} new draft(s)")
    if updated_count:
        changes.append(f"{updated_count} updated draft(s)")
    if changes:
        st.session_state["top_update_notice"] = "Queue updated: " + " and ".join(changes) + "."
    st.session_state["queue_snapshot"] = current_snapshot


# ------------------------------ Header and notifications ------------------------------
left, pill, bell = st.columns([6.5, 1.3, 1.2])
with left:
    st.markdown('<div class="cs-brand">☁️ CloudSwift</div>', unsafe_allow_html=True)
with pill:
    st.markdown('<div class="cs-pill-connected"><span class="cs-dot"></span> DB connected</div>', unsafe_allow_html=True)
with bell:
    with st.popover(f"🔔 {total_alerts}", use_container_width=True):
        if not total_alerts:
            st.info("No pending drafts are overdue or due within the next two days.")
        for draft, days_late in overdue_list:
            label = (
                f"Overdue {days_late}d · {clean_deal_title(draft.get('deal_name'))} "
                f"({draft.get('due_date')})"
            )
            st.button(
                label, key=f"notif_ov_{draft['id']}", use_container_width=True,
                on_click=_select_notification_draft, args=(draft["id"],),
            )
        for draft, days_left in due_soon_list:
            tag = "Due today" if days_left == 0 else f"Deadline in {days_left}d"
            label = f"{tag} · {clean_deal_title(draft.get('deal_name'))} ({draft.get('due_date')})"
            st.button(
                label, key=f"notif_soon_{draft['id']}", use_container_width=True,
                on_click=_select_notification_draft, args=(draft["id"],),
            )


# ------------------------------ Update notice ------------------------------
if st.session_state.get("top_update_notice"):
    notice_col, dismiss_col = st.columns([9, 1])
    with notice_col:
        st.markdown(
            f'<div class="cs-top-banner">🔔 {escape(str(st.session_state["top_update_notice"]))}</div>',
            unsafe_allow_html=True,
        )
    with dismiss_col:
        if st.button("Dismiss", key="dismiss_notice"):
            st.session_state["top_update_notice"] = ""
            st.rerun()


# ------------------------------ Title ------------------------------
st.markdown("""
<h1 class="cs-title">Approval <span>Queue</span> ✦</h1>
<div class="cs-subtitle">Review AI-drafted follow-up messages. Confirm details. Never sent automatically.</div>
<div class="cs-steps">
 <span><span class="cs-step-num cs-step-active">1</span>Queue</span><span>—</span>
 <span><span class="cs-step-num">2</span>Review</span><span>—</span>
 <span><span class="cs-step-num">3</span>Approve</span>
</div>
""", unsafe_allow_html=True)


# ------------------------------ Sidebar: explicit sync only ------------------------------
with st.sidebar:
    st.subheader("Reviewer for this session")
    st.text_input(
        "Your name",
        key="active_reviewer",
        placeholder="Enter your name once",
        help="This name will be used for approvals, rejections, and saved edits during this dashboard session.",
    )
    if st.session_state.get("active_reviewer", "").strip():
        st.caption(f"Active reviewer: **{st.session_state['active_reviewer'].strip()}**")
    else:
        st.caption("Enter your name before approving, rejecting, or saving edits.")

    st.divider()
    st.subheader("Data & Sync")
    st.caption(f"Database file: `{os.path.basename(DB_PATH)}`")
    st.caption("The queue uses the shared CRM database. Sync actions below are manual.")

    if st.button("🔄 Sync From Shared Deals", use_container_width=True):
        try:
            created = sync_drafts_from_deals()
            if created:
                st.session_state["top_update_notice"] = f"Generated {created} new draft(s) from shared deals."
            else:
                st.info("No new shared deals were found to draft.")
        except Exception as exc:
            st.error(f"Shared-deal sync failed: {exc}")
        st.rerun()

    st.divider()
    st.caption("Synthetic datasets (seed / QA only):")
    sync_all = st.checkbox("Import all rows (no cap)", value=True)
    raw_cap = None if sync_all else st.number_input("Raw conversations limit", min_value=1, max_value=200, value=12)
    ext_cap = None if sync_all else st.number_input("Extractions limit", min_value=1, max_value=200, value=10)

    if st.button("✦ Sync All 3 Datasets", use_container_width=True, type="primary"):
        try:
            report = import_from_datasets(**DATASET_PATHS, raw_limit=raw_cap, extractions_limit=ext_cap)
            st.session_state["last_sync_report"] = report
            if report["imported"]:
                st.session_state["top_update_notice"] = f"Imported {report['imported']} synthetic QA draft(s)."
        except Exception as exc:
            st.error(f"Dataset import failed: {exc}")
        st.rerun()

    report = st.session_state.get("last_sync_report")
    if report:
        src = report["sources"]
        st.caption(
            f"+{report['imported']} imported "
            f"(duplicate tests: {src['duplicate_test_cases']}, "
            f"extractions: {src['expected_extractions']}, raw: {src['raw_conversations']})"
        )
        if report["missing_files"]:
            st.warning("Missing: " + ", ".join(report["missing_files"]))


# ------------------------------ Dashboard metrics ------------------------------
pending_count = sum(1 for d in all_drafts if d.get("status") == "Pending")
approved_count = sum(1 for d in all_drafts if d.get("status") == "Approved")
rejected_count = sum(1 for d in all_drafts if d.get("status") == "Rejected")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Pending Review", pending_count)
m2.metric("Approved", approved_count)
m3.metric("Rejected", rejected_count)
m4.metric("Deadline Alerts", total_alerts)


# ------------------------------ New draft ------------------------------
with st.expander("+ New Draft"):
    deal_name = st.text_input("Deal / Company Name", key="new_deal_name")
    recipient = st.text_input("Client / Recipient", key="new_recipient")
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        channel = st.selectbox("Channel", ["WhatsApp", "Email", "Call Notes"], key="new_channel")
    with c2:
        deal_score = st.number_input("Deal Score", min_value=0, max_value=100, value=75, key="new_score")
    with c3:
        risk_status = st.selectbox("Risk Status", ["Low", "Medium", "High"], key="new_risk")
    with c4:
        due_date_val = st.date_input("Due Date", value=date.today(), key="new_due_date")
    risk_explanation = st.text_area(
        "Risk Explanation",
        placeholder="Why is this deal classified as Low, Medium, or High risk?",
        height=65, key="new_risk_explanation",
    )
    draft_text = st.text_area("Draft Message", height=72, key="new_draft_message")
    if st.button("Add to Queue", type="primary", key="add_new_draft"):
        if not deal_name.strip() or not recipient.strip() or not draft_text.strip():
            st.warning("Fill in Deal Name, Recipient, and Draft Message.")
        else:
            try:
                new_id = add_draft(
                    deal_name.strip(), recipient.strip(), draft_text.strip(),
                    channel=channel, deal_score=int(deal_score), risk_status=risk_status,
                    risk_explanation=risk_explanation.strip(),
                    due_date=due_date_val.strftime("%Y-%m-%d"),
                )
                st.session_state["top_update_notice"] = f"New draft added for {recipient.strip()} (ID {new_id})."
                st.rerun()
            except Exception as exc:
                st.error(f"Could not add the draft: {exc}")


# ------------------------------ Search and filters ------------------------------
SEARCH_PLACEHOLDER = "Search by first letter, name, company, message or ID..."
s_col, ch_col, status_col, risk_col = st.columns([2.4, 1, 1, 1])
with s_col:
    search_query = st.text_input(
        "Search drafts", placeholder=SEARCH_PLACEHOLDER,
        label_visibility="collapsed", key="search_query_state",
        on_change=_on_search_change,
    )
with ch_col:
    channel_filter = st.selectbox(
        "Channel", ["All", "WhatsApp", "Email", "Call Notes"],
        format_func=lambda value: "Channel: All" if value == "All" else value,
        label_visibility="collapsed", key="queue_channel_filter",
        on_change=_reset_queue_page,
    )
with status_col:
    status_filter = st.selectbox(
        "Status", ["All", "Pending", "Approved", "Rejected"],
        format_func=lambda value: "Status: All" if value == "All" else value,
        label_visibility="collapsed", key="queue_status_filter",
        on_change=_reset_queue_page,
    )
with risk_col:
    risk_filter = st.selectbox(
        "Risk", ["All", "Low", "Medium", "High"],
        format_func=lambda value: "Risk: All" if value == "All" else f"{value} Risk",
        label_visibility="collapsed", key="queue_risk_filter",
        on_change=_reset_queue_page,
    )


# ------------------------------ Apply filters ------------------------------
focus_id = st.session_state.get("focus_draft_id")
focus_only = st.session_state.get("focus_only", False)
if focus_only and focus_id is not None:
    st.button("← Back to all drafts", on_click=_clear_focus, key="back_to_all_drafts")
    drafts = [draft for draft in all_drafts if int(draft.get("id", -1)) == int(focus_id)]
else:
    drafts = filter_queue(all_drafts, search_query, status_filter, risk_filter, channel_filter)

# Pagination is applied only after all filters/search have been applied.
PAGE_SIZE = 20
total_matching = len(drafts)
page_count = max(1, (total_matching + PAGE_SIZE - 1) // PAGE_SIZE)

if focus_only:
    current_page = 0
    page_drafts = drafts
else:
    current_page = min(
        max(0, int(st.session_state.get("queue_page", 0))),
        page_count - 1,
    )
    st.session_state["queue_page"] = current_page
    start_index = current_page * PAGE_SIZE
    page_drafts = drafts[start_index:start_index + PAGE_SIZE]

if focus_only:
    st.caption(f"Showing {len(page_drafts)} of {len(all_drafts)} drafts")
else:
    st.caption(
        f"Showing {len(page_drafts)} of {total_matching} matching drafts "
        f"(page {current_page + 1} of {page_count}; {len(all_drafts)} total drafts)"
    )
    prev_col, page_col, next_col = st.columns([1, 2, 1])
    with prev_col:
        st.button(
            "← Previous",
            key="queue_prev_page",
            disabled=current_page == 0,
            on_click=lambda: st.session_state.update(
                queue_page=max(0, int(st.session_state.get("queue_page", 0)) - 1)
            ),
            use_container_width=True,
        )
    with page_col:
        st.caption(f"Page {current_page + 1} / {page_count}")
    with next_col:
        st.button(
            "Next →",
            key="queue_next_page",
            disabled=current_page >= page_count - 1,
            on_click=lambda: st.session_state.update(
                queue_page=min(page_count - 1, int(st.session_state.get("queue_page", 0)) + 1)
            ),
            use_container_width=True,
        )


# ------------------------------ Draft cards ------------------------------
for index in range(0, len(page_drafts), 2):
    card_columns = st.columns(1 if focus_only else 2)
    visible = page_drafts[index:index + (1 if focus_only else 2)]

    for column_index, item in enumerate(visible):
        with card_columns[column_index]:
            title = clean_deal_title(item.get("deal_name"))
            recipient_value = item.get("recipient") or "Recipient not specified"
            header_text = title if recipient_value in title else f"{title} ({recipient_value})"
            body_text = clean_message_text(item.get("draft_message"))
            risk_status_value = item.get("risk_status") or "Unknown"
            risk_label = RISK_DOT.get(risk_status_value, "⚪ Unknown")
            due_line = render_due_line(item.get("due_date", ""), item.get("status", "Pending"))
            explanation = item.get("risk_explanation") or "No explanation available yet."
            draft_id = int(item["id"])
            edit_key = f"editing_{draft_id}"
            note_key = f"review_note_{draft_id}"
            msg_key = f"edited_message_{draft_id}"

            with st.container(border=True):
                header_html = (
                    '<div class="cs-card-header">'
                    f'<div class="cs-card-title">📋 {escape(str(header_text))}</div>'
                    f'<span class="badge-pill due-ok">{escape(str(item.get("channel") or "Unknown"))}</span>'
                    '</div><div class="cs-meta-grid">'
                    f'<b>Score: {escape(str(item.get("deal_score", "N/A")))}/100</b> · {escape(risk_label)}<br/>'
                    f'{due_line}'
                    f'<div class="cs-risk-explanation"><b>Risk Explanation:</b> {escape(str(explanation))}</div>'
                    f'<span>Status: <b>{escape(str(item.get("status") or "Unknown"))}</b>'
                    f' · Updated: {escape(str(item.get("updated_at") or "N/A"))}</span>'
                    '</div>'
                )
                st.markdown(header_html, unsafe_allow_html=True)

                if item.get("status") == "Pending":
                    if st.session_state.get(edit_key, False):
                        edited_message = st.text_area(
                            "Edit message", value=body_text, key=msg_key, height=88,
                            label_visibility="collapsed",
                        )
                    else:
                        st.markdown(
                            f'<div class="cs-msg-block">{escape(str(body_text))}</div>',
                            unsafe_allow_html=True,
                        )
                        edited_message = body_text

                    reviewer = st.session_state.get("active_reviewer", "").strip()
                    reviewer_note = st.text_input(
                        "Reason / Note", value=item.get("reviewer_note") or "",
                        placeholder="Required for rejection", key=note_key,
                    )

                    a1, a2, a3 = st.columns(3)
                    with a1:
                        if st.button("✦ Approve", key=f"approve_{draft_id}", type="primary", use_container_width=True):
                            if not reviewer.strip():
                                st.error("Enter your name once in the sidebar before approving.")
                            else:
                                try:
                                    update_status(draft_id, "Approved", edited_message, reviewer, reviewer_note)
                                    st.session_state[edit_key] = False
                                    st.session_state["top_update_notice"] = f"Approved {title} — manual send only."
                                    st.rerun()
                                except Exception as exc:
                                    st.error(f"Could not approve this draft: {exc}")

                    with a2:
                        button_label = "Save" if st.session_state.get(edit_key, False) else "Edit"
                        if st.button(button_label, key=f"edit_{draft_id}", use_container_width=True):
                            if st.session_state.get(edit_key, False):
                                if not reviewer.strip():
                                    st.error("Enter your name once in the sidebar before saving edits.")
                                else:
                                    try:
                                        update_status(draft_id, "Pending", edited_message, reviewer, reviewer_note)
                                        st.session_state[edit_key] = False
                                        st.session_state["top_update_notice"] = f"Saved changes to {title}."
                                        st.rerun()
                                    except Exception as exc:
                                        st.error(f"Could not save the draft: {exc}")
                            else:
                                st.session_state[edit_key] = True
                                st.rerun()

                    with a3:
                        if st.button("Reject", key=f"reject_{draft_id}", use_container_width=True):
                            if not reviewer.strip():
                                st.error("Enter your name once in the sidebar before rejecting.")
                            elif not reviewer_note.strip():
                                st.error("Add a rejection reason before rejecting.")
                            else:
                                try:
                                    update_status(draft_id, "Rejected", edited_message, reviewer, reviewer_note)
                                    st.session_state[edit_key] = False
                                    st.session_state["top_update_notice"] = f"Rejected {title}."
                                    st.rerun()
                                except Exception as exc:
                                    st.error(f"Could not reject this draft: {exc}")

                    st.caption("Human-in-the-loop only — messages are never sent automatically.")
                else:
                    st.markdown(
                        f'<div class="cs-msg-block">{escape(str(body_text))}</div>',
                        unsafe_allow_html=True,
                    )
                    who = item.get("reviewed_by") or "Unknown"
                    note = item.get("reviewer_note") or "No reason/note added"
                    st.info(f"**{escape(str(item.get('status')))} by:** {escape(str(who))}\n\n**Reason / Note:** {escape(str(note))}")


# ------------------------------ End of page ------------------------------
if focus_only and focus_id is not None and not drafts:
    st.warning("The selected notification draft could not be found. It may have been removed.")


    # ------------------------------ Manager Audit History ------------------------------
st.divider()
st.subheader("📋 Manager Audit History")

with st.expander("View all reviewer activity", expanded=False):
    try:
        audit_events = get_audit_history(limit=500)

        if not audit_events:
            st.info("No audit activity recorded yet. New draft activity will appear here.")
        else:
            audit_display = [
                {
                    "Draft ID": event.get("draft_id"),
                    "Deal / Company": event.get("deal_name"),
                    "Action": event.get("action"),
                    "Reviewer": event.get("reviewer"),
                    "Date & Time": event.get("action_at"),
                    "Details": event.get("details"),
                    "Reviewer Note": event.get("reviewer_note"),
                }
                for event in audit_events
            ]

            st.dataframe(
                audit_display,
                use_container_width=True,
                hide_index=True,
            )

            st.caption(f"Showing {len(audit_events)} most recent audit events.")

    except Exception as exc:
        st.error(f"Could not load audit history: {exc}")