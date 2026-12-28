"""Streamlit UI for CloudSwift AI-Native CRM — Feature 3: Cited Client Memory."""

from html import escape
from pathlib import Path
import re
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import streamlit as st

from client_memory.memory_service import (
    NOT_FOUND_TEXT,
    ask_client_memory,
    get_gemini_model,
    has_live_gemini,
    load_clients_and_conversations,
    sync_from_paste_feed,
    sync_memory_index,
)
from client_memory.memory_store import ClientMemoryStore

if "cs_page_config_set" not in st.session_state:
    try:
        st.set_page_config(page_title="CloudSwift — Cited Client Memory", layout="wide")
    except st.errors.StreamlitAPIException:
        pass
    st.session_state["cs_page_config_set"] = True


def _inject_cloudswift_css() -> None:
    """Evidence Vault aesthetic: refined glass/violet surfaces, crisp hierarchy, adaptive theme."""
    st.markdown(
        """
        <style>
        .stApp [data-testid="stMainBlockContainer"] {
            max-width: 1180px;
            padding-top: 1.25rem;
            padding-bottom: 3.5rem;
        }
        .cm-hero {
            background: linear-gradient(135deg, #1e1b4b 0%, #4338ca 55%, #6d28d9 100%);
            color: #ffffff;
            border-radius: 20px;
            padding: 24px 28px;
            margin-bottom: 16px;
            box-shadow: 0 18px 40px -22px rgba(30, 27, 75, 0.65);
            border: 1px solid rgba(255, 255, 255, 0.16);
        }
        .cm-hero-top {
            display: flex;
            justify-content: space-between;
            align-items: center;
            gap: 12px;
            flex-wrap: wrap;
            margin-bottom: 10px;
        }
        .cm-eyebrow {
            font-size: 0.75rem;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: #fde047;
        }
        .cm-pill {
            display: inline-flex;
            align-items: center;
            gap: 7px;
            background: rgba(16, 185, 129, 0.18);
            color: #d1fae5;
            border: 1px solid rgba(110, 231, 183, 0.45);
            border-radius: 999px;
            padding: 5px 12px;
            font-size: 0.8rem;
            font-weight: 700;
        }
        .cm-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #34d399;
        }
        .cm-title {
            font-size: 2.05rem;
            font-weight: 850;
            letter-spacing: -0.03em;
            margin: 0 0 6px 0;
            line-height: 1.15;
        }
        .cm-sub {
            margin: 0;
            color: rgba(255, 255, 255, 0.86);
            font-size: 0.96rem;
        }
        .cm-steps {
            display: flex;
            gap: 10px;
            flex-wrap: wrap;
            margin-top: 14px;
        }
        .cm-step {
            font-size: 0.8rem;
            font-weight: 700;
            padding: 5px 12px;
            border-radius: 999px;
            background: rgba(255, 255, 255, 0.12);
            color: #f5f3ff;
            border: 1px solid rgba(255, 255, 255, 0.2);
        }
        .cm-step.active {
            background: #fde047;
            color: #1e1b4b;
            border-color: #fde047;
        }
        [data-testid="stMetric"] {
            background: linear-gradient(180deg, #faf8ff 0%, #ffffff 100%);
            border: 1px solid #ddd6fe;
            border-top: 3px solid #6d28d9;
            border-radius: 14px;
            padding: 14px 16px;
            box-shadow: 0 8px 24px -18px rgba(76, 29, 149, 0.35);
        }
        .cm-section-bar {
            display: flex;
            justify-content: space-between;
            align-items: center;
            background: #f5f3ff;
            border: 1px solid #ddd6fe;
            border-left: 4px solid #6d28d9;
            border-radius: 12px;
            padding: 10px 16px;
            margin: 18px 0 12px 0;
            font-weight: 800;
            color: #1e1b4b;
        }
        .cm-section-tag {
            font-size: 0.75rem;
            font-weight: 700;
            color: #5b21b6;
            background: #ede9fe;
            padding: 3px 10px;
            border-radius: 999px;
        }
        .client-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 12px;
            margin: 12px 0 14px;
        }
        .client-cell {
            background: #ffffff;
            border: 1px solid #e5e7eb;
            border-radius: 12px;
            padding: 11px 14px;
            box-shadow: 0 4px 14px -12px rgba(15, 23, 42, 0.25);
        }
        .client-cell small {
            display: block;
            font-size: 0.7rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: #6b7280;
            margin-bottom: 3px;
        }
        .client-cell strong {
            font-size: 0.96rem;
            color: #111827;
        }
        .cs-badges {
            display: flex;
            gap: 0.5rem;
            margin: 0.5rem 0 1rem 0;
            flex-wrap: wrap;
        }
        .cs-badge {
            padding: 0.26rem 0.8rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 700;
            border: 1px solid transparent;
        }
        .cs-wa { background: #ecfdf5; color: #065f46; border-color: #a7f3d0; }
        .cs-em { background: #eff6ff; color: #1e40af; border-color: #bfdbfe; }
        .cs-call { background: #faf5ff; color: #6b21a8; border-color: #e9d5ff; }
        .msg-row {
            background: #ffffff;
            border: 1px solid #e5e7eb;
            border-left-width: 4px;
            border-radius: 12px;
            padding: 10px 14px;
            margin-bottom: 9px;
            font-size: 0.9rem;
            color: #1f2937;
        }
        .msg-meta {
            font-size: 0.75rem;
            font-weight: 700;
            color: #6b7280;
            margin-bottom: 4px;
        }
        .answer-box {
            background: linear-gradient(180deg, #f0fdf4 0%, #ffffff 100%);
            border: 1px solid #bbf7d0;
            border-left: 5px solid #16a34a;
            border-radius: 14px;
            padding: 16px 18px;
            line-height: 1.65;
            color: #111827;
            box-shadow: 0 10px 24px -18px rgba(22, 163, 74, 0.35);
            margin: 0.5rem 0 1rem 0;
        }
        .citation-quote {
            border-left-width: 3px;
            border-left-style: solid;
            padding: 4px 0 4px 12px;
            line-height: 1.6;
            color: #1f2937;
        }
        .sb-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 8px;
            margin: 8px 0 12px;
        }
        .sb-stat {
            border: 1px solid #e5e7eb;
            border-radius: 10px;
            padding: 8px 10px;
            background: #fafafa;
        }
        .sb-stat small { display: block; font-size: 0.68rem; font-weight: 700; color: #6b7280; }
        .sb-stat strong { font-size: 0.92rem; color: #111827; word-break: break-word; }
        .stApp button[kind="primary"] {
            background: linear-gradient(135deg, #4f46e5 0%, #6d28d9 100%);
            border: none;
            border-radius: 12px;
            font-weight: 700;
            color: #ffffff;
            padding: 0.55rem 1.15rem;
            box-shadow: 0 10px 22px -12px rgba(79, 70, 229, 0.75);
        }
        .stApp button[kind="secondary"] {
            border: 1px solid #d1d5db;
            border-radius: 12px;
            font-weight: 600;
            background: #ffffff;
        }
        @media (max-width: 768px) {
            .client-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def resolve_client_role(client: dict, msgs: list[dict]) -> str:
    """Resolve client role/designation from profile fields or conversation text."""
    for key in (
        "role",
        "title",
        "designation",
        "job_title",
        "position",
        "contact_role",
        "client_role",
    ):
        val = str(client.get(key) or "").strip()
        if val and val.lower() not in {"none", "null", "n/a", "not listed"}:
            return val

    full_name = str(client.get("full_name") or "").strip()
    escaped_name = re.escape(full_name) if full_name else ""

    patterns: list[str] = []
    if escaped_name:
        patterns.extend(
            [
                rf"Contact:\s*{escaped_name}\s*,\s*([^,\n|]+)",
                rf"Contact:\s*{escaped_name}\s*[-–—]\s*([^,\n|]+)",
                rf"{escaped_name}\s*\(([^()\n|]+)\)",
            ]
        )
    patterns.extend(
        [
            r"(?:Role|Title|Designation|Position)\s*:\s*([^,\n|]+)",
            r"Contact:\s*[^,\n|]+\s*,\s*([A-Za-z][A-Za-z &/]+?)(?:\s*,\s*[^|\n]+|\s*\||$)",
        ]
    )

    for m in msgs:
        txt = str(m.get("text") or m.get("raw_text") or m.get("supporting_text") or "")
        for pat in patterns:
            match = re.search(pat, txt, re.IGNORECASE)
            if match:
                candidate = re.sub(r"\s+", " ", match.group(1)).strip(" .:-")
                if candidate and len(candidate) <= 60 and candidate.lower() not in {"phone", "email", "notes"}:
                    return candidate

    return "Stakeholder"


@st.cache_resource
def get_cached_store() -> ClientMemoryStore:
    store = ClientMemoryStore()
    if store.count() == 0:
        sync_memory_index(store=store)
    return store


_inject_cloudswift_css()

store = get_cached_store()
if "paste_sync_version" not in st.session_state:
    st.session_state["paste_sync_version"] = 0

sync_error: str | None = None
try:
    _sync_res = sync_from_paste_feed(
        last_version=int(st.session_state["paste_sync_version"]),
        store=store,
    )
    st.session_state["paste_sync_version"] = _sync_res.get(
        "last_version", st.session_state["paste_sync_version"]
    )
except Exception as exc:
    sync_error = str(exc)

clients, conversations, data_source = load_clients_and_conversations()

# Hero Bar + Action Row
st.markdown(
    f"""
    <div class="cm-hero">
        <div class="cm-hero-top">
            <span class="cm-eyebrow">CloudSwift AI-CRM · Evidence Vault</span>
            <span class="cm-pill"><span class="cm-dot"></span>DB connected · {len(clients)} clients</span>
        </div>
        <h1 class="cm-title">Cited Client Memory</h1>
        <p class="cm-sub">Grounded answers across WhatsApp, Email, and Call Notes with verifiable source citations.</p>
        <div class="cm-steps">
            <span class="cm-step active">1 · Select Client</span>
            <span class="cm-step">2 · Ask Question</span>
            <span class="cm-step">3 · Verify Citations</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

action_left, action_right = st.columns([3, 1.2])
with action_left:
    st.markdown(
        '<div class="cs-badges">'
        '<span class="cs-badge cs-wa">WhatsApp</span>'
        '<span class="cs-badge cs-em">Email</span>'
        '<span class="cs-badge cs-call">Call Notes</span>'
        '</div>',
        unsafe_allow_html=True,
    )
with action_right:
    if st.button("↻ Sync New Records", key="top_sync_btn", use_container_width=True):
        feed_res = sync_from_paste_feed(
            last_version=int(st.session_state["paste_sync_version"]),
            store=store,
        )
        st.session_state["paste_sync_version"] = feed_res.get(
            "last_version", st.session_state["paste_sync_version"]
        )
        idx_res = sync_memory_index(store=store, force_reset=False)
        st.session_state["sync_notice"] = (
            f"Synced: {feed_res.get('processed', 0)} new paste event(s), "
            f"{idx_res.get('conversations_indexed', 0)} conversation(s) indexed."
        )
        st.rerun()

if st.session_state.get("sync_notice"):
    st.caption(st.session_state["sync_notice"])

if sync_error:
    st.warning(f"Paste-feed sync notice: {sync_error}")

k1, k2, k3 = st.columns(3)
k1.metric("Clients Indexed", len(clients))
k2.metric("Linked Conversations", len(conversations))
k3.metric("ChromaDB Chunks", store.count())

with st.sidebar:
    st.subheader("Data & Sync")
    if has_live_gemini():
        st.success(f"Gemini Live ({get_gemini_model()})")
    else:
        st.warning("Fallback Mode (set GEMINI_API_KEY in .env)")

    st.markdown(
        f"""
        <div class="sb-grid">
            <div class="sb-stat"><small>Source</small><strong>{escape(str(data_source))}</strong></div>
            <div class="sb-stat"><small>Clients</small><strong>{len(clients)}</strong></div>
            <div class="sb-stat"><small>Conversations</small><strong>{len(conversations)}</strong></div>
            <div class="sb-stat"><small>Vectors</small><strong>{store.count()}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.button("Rebuild ChromaDB Index", use_container_width=True):
        with st.spinner("Re-indexing client conversations into ChromaDB..."):
            stats = sync_memory_index(store=store, force_reset=True)
            st.success(
                f"Indexed {stats['conversations_indexed']} conversations ({stats['chunks_indexed']} chunks)."
            )
            st.rerun()

if not clients:
    st.info("No client records found yet. Add conversations in Paste-to-Record first.")
    st.stop()

client_options = {
    f"{c.get('full_name') or 'Unknown'} — {c.get('company_name') or 'Independent'} [{c['client_id']}]": c
    for c in clients
}

st.markdown(
    '<div class="cm-section-bar"><span>👤 Client Context</span><span class="cm-section-tag">Step 1</span></div>',
    unsafe_allow_html=True,
)
with st.container(border=True):
    selected_label = st.selectbox("Select Client", list(client_options.keys()))
    selected_client = client_options[selected_label]
    selected_cid = selected_client["client_id"]
    selected_name = selected_client.get("full_name") or selected_cid
    client_msgs = [c for c in conversations if c.get("client_id") == selected_cid]

    c_role = resolve_client_role(selected_client, client_msgs)
    c_company = selected_client.get("company_name") or "Independent"
    c_city = selected_client.get("city") or selected_client.get("location") or "Not listed"
    c_industry = selected_client.get("industry") or "Not listed"

    st.markdown(
        f"""
        <div class="client-grid">
          <div class="client-cell"><small>Company</small><strong>{escape(str(c_company))}</strong></div>
          <div class="client-cell"><small>Role</small><strong>{escape(str(c_role))}</strong></div>
          <div class="client-cell"><small>City</small><strong>{escape(str(c_city))}</strong></div>
          <div class="client-cell"><small>Industry</small><strong>{escape(str(c_industry))}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.expander(f"Preview Linked Conversations for {selected_name} ({len(client_msgs)})", expanded=False):
        if not client_msgs:
            st.caption("No linked conversations found for this client yet.")
        else:
            channel_colors = {
                "WHATSAPP": "#16a34a",
                "EMAIL": "#2563eb",
                "CALL NOTES": "#9333ea",
            }
            for msg in client_msgs:
                ch = str(msg.get("channel") or "unknown").upper()
                dt = str(msg.get("conversation_date") or msg.get("conversation_datetime") or "")[:10]
                accent = channel_colors.get(ch, "#4f46e5")
                body = msg.get("text") or msg.get("raw_text") or ""
                st.markdown(
                    f"""
                    <div class="msg-row" style="border-left-color:{accent};">
                        <div class="msg-meta">{escape(ch)} · {escape(dt)}</div>
                        <div>{escape(str(body))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

samples = [
    f"What is {selected_name}'s current budget?",
    f"Has {selected_name}'s budget changed?",
    f"What are {selected_name}'s project requirements?",
    f"What was discussed during the previous sales call with {selected_name}?",
    f"What is {selected_name}'s home address?",
]
if st.session_state.get("last_selected_cid") != selected_cid:
    st.session_state["last_selected_cid"] = selected_cid
    st.session_state["memory_question"] = samples[0]

if "memory_question" not in st.session_state:
    st.session_state.memory_question = samples[0]

st.markdown(
    '<div class="cm-section-bar"><span>✨ Ask &amp; Verify Citations</span><span class="cm-section-tag">Steps 2 &amp; 3</span></div>',
    unsafe_allow_html=True,
)
with st.container(border=True):
    btn_cols = st.columns(3)
    for idx, sample_q in enumerate(samples):
        if btn_cols[idx % 3].button(sample_q, key=f"sample_mem_{idx}", use_container_width=True):
            st.session_state.memory_question = sample_q

    question = st.text_input(
        "Ask a question about this client",
        key="memory_question",
        placeholder="e.g., What objections did they raise?",
    )

    if st.button("Ask Client Memory", type="primary"):
        if not question.strip():
            st.warning("Please enter a question.")
        else:
            try:
                with st.spinner("Searching ChromaDB records and verifying citations..."):
                    res = ask_client_memory(
                        client_id=selected_cid,
                        question=question.strip(),
                        store=store,
                    )

                st.subheader("Answer")
                if res["answer"] == NOT_FOUND_TEXT:
                    st.warning(NOT_FOUND_TEXT)
                else:
                    st.markdown(
                        f'<div class="answer-box">{escape(res["answer"])}</div>',
                        unsafe_allow_html=True,
                    )

                if res["citations"]:
                    st.subheader(f"Source Citations ({len(res['citations'])})")
                    channel_colors = {
                        "WhatsApp": "#16a34a",
                        "Email": "#2563eb",
                        "Call Notes": "#9333ea",
                    }
                    for idx, cit in enumerate(res["citations"], 1):
                        ch = cit.get("channel", "")
                        accent = channel_colors.get(ch, "#4f46e5")
                        label = (
                            f"Source {idx}: ({cit['conversation_date']}, {ch}) "
                            f"[{cit['conversation_id']}]"
                        )
                        with st.expander(label, expanded=(idx == 1)):
                            st.markdown(
                                f"""
                                <div class="citation-quote" style="border-left-color:{accent};">
                                  {escape(cit["supporting_text"])}
                                </div>
                                """,
                                unsafe_allow_html=True,
                            )
                elif res["answer"] != NOT_FOUND_TEXT:
                    st.info("No citation snippets returned.")
            except Exception as exc:
                st.error(f"Could not answer question: {exc}")
