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
    sync_from_paste_feed,
    NOT_FOUND_TEXT,
    ask_client_memory,
    get_gemini_model,
    has_live_gemini,
    load_clients_and_conversations,
    sync_memory_index,
)
from client_memory.memory_store import ClientMemoryStore

st.set_page_config(page_title="Cited Client Memory", layout="wide")
st.markdown(
    """
    <style>
    header[data-testid="stHeader"], #MainMenu, footer { display: none; }
    .stApp { background: #f5f7fb; color: #172440; }
    .stApp [data-testid="stMainBlockContainer"] { max-width: 1180px; padding-top: 1.5rem; padding-bottom: 3rem; }

    /* Hero Banner */
    .cs-hero {
        background: linear-gradient(135deg, #0f172a 0%, #312e81 55%, #5553ce 100%);
        color: #ffffff;
        padding: 1.5rem 1.85rem;
        border-radius: 16px;
        margin-bottom: 1.15rem;
        box-shadow: 0 12px 28px rgba(15, 23, 42, 0.14);
    }
    .cs-hero h1 { margin: 0 0 0.3rem 0; font-size: 1.75rem; font-weight: 750; letter-spacing: -0.02em; }
    .cs-hero p { margin: 0; color: rgba(255, 255, 255, 0.88); font-size: 0.98rem; }

    /* Channel Badges */
    .cs-badges { display: flex; gap: 0.5rem; margin: 0.7rem 0 1.3rem 0; flex-wrap: wrap; }
    .cs-badge { padding: 0.3rem 0.82rem; border-radius: 999px; font-size: 0.8rem; font-weight: 600; border: 1px solid transparent; }
    .cs-wa { background: #dcfce7; color: #166534; border-color: #bbf7d0; }
    .cs-em { background: #dbeafe; color: #1e40af; border-color: #bfdbfe; }
    .cs-call { background: #f3e8ff; color: #6b21a8; border-color: #e9d5ff; }

    /* KPI Metric Cards */
    [data-testid="stMetric"] {
        background: #ffffff;
        border: 1px solid #dce3ef;
        border-radius: 14px;
        padding: 14px 18px;
        box-shadow: 0 4px 14px rgba(27, 51, 80, 0.04);
    }
    [data-testid="stMetricLabel"] { font-size: 0.78rem; color: #61718b; font-weight: 600; }
    [data-testid="stMetricValue"] { font-size: 1.65rem; color: #172440; font-weight: 750; }

    /* Client Info Grid */
    .client-card {
        background: #f9fbfe;
        border: 1px solid #dce3ef;
        border-radius: 14px;
        padding: 14px 18px;
        margin: 12px 0 14px;
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 12px;
    }
    .client-card small { display: block; color: #61718b; font-size: 0.72rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 2px; }
    .client-card strong { color: #172440; font-size: 0.96rem; }

    /* Sidebar Polish */
    [data-testid="stSidebar"] {
        background: #ffffff;
        border-right: 1px solid #dce3ef;
    }
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h2 {
        font-size: 1.15rem;
        font-weight: 750;
        color: #172440;
        margin-bottom: 0.5rem;
    }
    .sb-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 8px;
        margin: 10px 0 14px;
    }
    .sb-stat {
        background: #f5f7fb;
        border: 1px solid #dce3ef;
        border-radius: 12px;
        padding: 10px 12px;
    }
    .sb-stat small { display: block; font-size: 0.7rem; color: #61718b; font-weight: 600; }
    .sb-stat strong { font-size: 0.95rem; color: #172440; word-break: break-word; }

    /* Raw Conversation Items */
    .msg-row {
        background: #ffffff;
        border: 1px solid #e6ecf5;
        border-left-width: 4px;
        border-radius: 10px;
        padding: 10px 14px;
        margin-bottom: 8px;
        font-size: 0.9rem;
        color: #172440;
    }
    .msg-meta {
        font-size: 0.75rem;
        font-weight: 700;
        color: #61718b;
        margin-bottom: 4px;
    }

    /* Section & Button Styling */
    .section-title {
        font-size: 1.05rem;
        font-weight: 700;
        color: #172440;
        margin: 0.1rem 0 0.65rem;
    }
    .answer-card {
        background: #ffffff;
        border: 1px solid #dce3ef;
        border-left: 4px solid #16a34a;
        border-radius: 12px;
        padding: 15px 18px;
        color: #172440;
        line-height: 1.65;
        box-shadow: 0 3px 10px rgba(27, 51, 80, 0.03);
        margin-bottom: 0.75rem;
    }
    .stApp button[kind="primary"] {
        background: #5553ce;
        border: 1px solid #5553ce;
        border-radius: 10px;
        font-weight: 600;
        padding: 0.55rem 1.35rem;
        margin-top: 0.25rem;
    }
    .stApp button[kind="primary"]:hover { background: #4038b8; border-color: #4038b8; }
    .stApp button[kind="secondary"] {
        background: #ffffff;
        border: 1px solid #dce3ef;
        border-radius: 10px;
        color: #172440;
        font-weight: 500;
        text-align: left;
        min-height: 3.1rem;
    }
    .stApp button[kind="secondary"]:hover {
        border-color: #5553ce;
        color: #5553ce;
        background: #f8f9ff;
    }

    @media (max-width: 768px) {
        .client-card { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    </style>
    <div class="cs-hero">
        <h1>Cited Client Memory</h1>
        <p>Source-cited answers from WhatsApp, Email, and Call Notes</p>
    </div>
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


def _inject_theme_css(theme: str) -> None:
    """Inject two distinct visual systems: Executive Daylight (light) vs. Midnight AI Obsidian (dark)."""
    common_css = """
    <style>
    header[data-testid="stHeader"], #MainMenu, footer { display: none; }
    .stApp [data-testid="stMainBlockContainer"] { max-width: 1180px; padding-top: 1.4rem; padding-bottom: 3rem; }
    .cs-badges { display: flex; gap: 0.5rem; margin: 0.65rem 0 1.25rem 0; flex-wrap: wrap; }
    .cs-badge { padding: 0.3rem 0.85rem; border-radius: 999px; font-size: 0.8rem; font-weight: 600; border: 1px solid transparent; }
    .client-card {
        border-radius: 14px;
        padding: 14px 18px;
        margin: 12px 0 14px;
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 12px;
    }
    .client-card small { display: block; font-size: 0.72rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 2px; }
    .client-card strong { font-size: 0.96rem; }
    .sb-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 10px 0 14px; }
    .sb-stat { border-radius: 12px; padding: 10px 12px; }
    .sb-stat small { display: block; font-size: 0.7rem; font-weight: 600; }
    .sb-stat strong { font-size: 0.95rem; word-break: break-word; }
    .msg-row { border-left-width: 4px; border-radius: 10px; padding: 10px 14px; margin-bottom: 8px; font-size: 0.9rem; }
    .msg-meta { font-size: 0.75rem; font-weight: 700; margin-bottom: 4px; }
    .section-title { font-size: 1.05rem; font-weight: 700; margin: 0.1rem 0 0.65rem; }
    .answer-card { border-radius: 12px; padding: 15px 18px; line-height: 1.65; margin-bottom: 0.75rem; }
    .citation-quote { border-left-width: 3px; border-left-style: solid; padding-left: 12px; line-height: 1.55; }
    @media (max-width: 768px) {
        .client-card { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    </style>
    """

    daylight_css = """
    <style>
    .stApp { background: #f6f8fc; color: #172440; }
    .cs-hero {
        background: #ffffff;
        color: #172440;
        padding: 1.35rem 1.75rem;
        border-radius: 14px;
        border: 1px solid #dce3ef;
        border-left: 6px solid #4338ca;
        margin-bottom: 1.1rem;
        box-shadow: 0 4px 16px rgba(23, 36, 64, 0.05);
    }
    .cs-hero h1 { margin: 0 0 0.25rem 0; font-size: 1.68rem; font-weight: 750; letter-spacing: -0.02em; color: #172440; }
    .cs-hero p { margin: 0; color: #52627a; font-size: 0.96rem; }
    .cs-wa { background: #dcfce7; color: #166534; border-color: #bbf7d0; }
    .cs-em { background: #dbeafe; color: #1e40af; border-color: #bfdbfe; }
    .cs-call { background: #f3e8ff; color: #6b21a8; border-color: #e9d5ff; }
    [data-testid="stMetric"] {
        background: #ffffff; border: 1px solid #dce3ef; border-radius: 12px;
        padding: 14px 18px; box-shadow: 0 3px 10px rgba(23, 36, 64, 0.04);
    }
    [data-testid="stMetricLabel"] { font-size: 0.78rem; color: #61718b; font-weight: 600; }
    [data-testid="stMetricValue"] { font-size: 1.65rem; color: #172440; font-weight: 750; }
    .client-card { background: #ffffff; border: 1px solid #dce3ef; }
    .client-card small, .sb-stat small, .msg-meta { color: #61718b; }
    .client-card strong, .sb-stat strong, .msg-row, .section-title, .answer-card, .citation-quote { color: #172440; }
    [data-testid="stSidebar"] { background: #ffffff; border-right: 1px solid #dce3ef; }
    [data-testid="stSidebar"] h2 { color: #172440; }
    .sb-stat { background: #f6f8fc; border: 1px solid #dce3ef; }
    .msg-row { background: #ffffff; border: 1px solid #e6ecf5; }
    .answer-card {
        background: #ffffff; border: 1px solid #dce3ef; border-left: 4px solid #16a34a;
        box-shadow: 0 3px 10px rgba(23, 36, 64, 0.03);
    }
    .stApp button[kind="primary"] {
        background: #4338ca; border: 1px solid #4338ca; border-radius: 10px; font-weight: 600; color: #ffffff;
    }
    .stApp button[kind="primary"]:hover { background: #3730a3; border-color: #3730a3; }
    .stApp button[kind="secondary"] {
        background: #ffffff; border: 1px solid #dce3ef; border-radius: 10px; color: #172440; min-height: 3.1rem;
    }
    .stApp button[kind="secondary"]:hover { border-color: #4338ca; color: #4338ca; background: #f5f7ff; }
    </style>
    """

    obsidian_css = """
    <style>
    .stApp {
        background: radial-gradient(circle at 12% 0%, #111b36 0%, #060913 55%, #04060d 100%);
        color: #e2e8f0;
    }
    .cs-hero {
        background: linear-gradient(125deg, rgba(15, 23, 42, 0.96) 0%, rgba(30, 27, 75, 0.92) 55%, rgba(8, 145, 178, 0.35) 100%);
        color: #f8fafc;
        padding: 1.55rem 1.85rem;
        border-radius: 18px;
        border: 1px solid rgba(56, 189, 248, 0.32);
        margin-bottom: 1.15rem;
        box-shadow: 0 18px 40px rgba(0, 0, 0, 0.45);
    }
    .cs-hero h1 { margin: 0 0 0.3rem 0; font-size: 1.78rem; font-weight: 750; letter-spacing: -0.02em; color: #f8fafc; }
    .cs-hero p { margin: 0; color: #cbd5e1; font-size: 0.96rem; }
    .cs-wa { background: rgba(22, 163, 74, 0.16); color: #86efac; border-color: rgba(74, 222, 128, 0.35); }
    .cs-em { background: rgba(37, 99, 235, 0.18); color: #93c5fd; border-color: rgba(96, 165, 250, 0.35); }
    .cs-call { background: rgba(147, 51, 234, 0.18); color: #d8b4fe; border-color: rgba(192, 132, 252, 0.35); }
    [data-testid="stMetric"] {
        background: rgba(15, 23, 42, 0.85); border: 1px solid rgba(148, 163, 184, 0.2);
        border-radius: 16px; padding: 14px 18px; box-shadow: 0 10px 24px rgba(0, 0, 0, 0.28);
    }
    [data-testid="stMetricLabel"] { font-size: 0.82rem; color: #94a3b8; font-weight: 600; }
    [data-testid="stMetricValue"] { font-size: 1.72rem; color: #f8fafc; font-weight: 750; }
    .client-card { background: rgba(15, 23, 42, 0.82); border: 1px solid rgba(56, 189, 248, 0.22); }
    .client-card small, .sb-stat small, .msg-meta { color: #94a3b8; }
    .client-card strong, .sb-stat strong, .msg-row, .section-title, .answer-card, .citation-quote { color: #f8fafc; }
    [data-testid="stSidebar"] { background: #090d18; border-right: 1px solid rgba(148, 163, 184, 0.16); }
    [data-testid="stSidebar"] h2, .stApp label, .stApp [data-testid="stWidgetLabel"] p { color: #f1f5f9 !important; }
    .sb-stat { background: rgba(15, 23, 42, 0.9); border: 1px solid rgba(148, 163, 184, 0.18); }
    .msg-row { background: rgba(15, 23, 42, 0.82); border: 1px solid rgba(148, 163, 184, 0.16); }
    .answer-card {
        background: rgba(15, 23, 42, 0.9); border: 1px solid rgba(34, 197, 94, 0.35);
        border-left: 4px solid #22c55e; box-shadow: 0 10px 26px rgba(0, 0, 0, 0.32);
    }
    [data-testid="stExpander"] details, [data-testid="stExpander"] summary, [data-testid="stExpanderDetails"] {
        background: rgba(15, 23, 42, 0.82) !important; color: #f1f5f9 !important;
        border-color: rgba(148, 163, 184, 0.2) !important;
    }
    .stApp button[kind="primary"] {
        background: linear-gradient(135deg, #06b6d4 0%, #6366f1 100%);
        border: 1px solid rgba(125, 211, 252, 0.45); border-radius: 12px; font-weight: 600; color: #ffffff;
    }
    .stApp button[kind="secondary"] {
        background: rgba(15, 23, 42, 0.88); border: 1px solid rgba(148, 163, 184, 0.24);
        border-radius: 12px; color: #e2e8f0; min-height: 3.1rem;
    }
    .stApp button[kind="secondary"]:hover {
        border-color: #38bdf8; color: #f8fafc; background: rgba(30, 41, 59, 0.95);
    }
    </style>
    """

    st.markdown(common_css, unsafe_allow_html=True)
    st.markdown(obsidian_css if theme == "Midnight AI Obsidian" else daylight_css, unsafe_allow_html=True)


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


with st.sidebar:
    st.header("Appearance")
    active_theme = st.radio(
        "Theme Mode",
        options=["Executive Daylight", "Midnight AI Obsidian"],
        key="ui_theme",
    )

_inject_theme_css(active_theme)

st.markdown(
    """
    <div class="cs-hero">
        <h1>Cited Client Memory</h1>
        <p>Source-cited answers from WhatsApp, Email, and Call Notes</p>
    </div>
    """,
    unsafe_allow_html=True,
)

store = get_cached_store()
if "paste_sync_version" not in st.session_state:
    st.session_state["paste_sync_version"] = 0
try:
    _sync_res = sync_from_paste_feed(last_version=int(st.session_state["paste_sync_version"]))
    st.session_state["paste_sync_version"] = _sync_res.get("last_version", st.session_state["paste_sync_version"])
except Exception:
    pass
clients, conversations, data_source = load_clients_and_conversations()

k1, k2, k3 = st.columns(3)
k1.metric("Clients Indexed", len(clients))
k2.metric("Conversations", len(conversations))
k3.metric("ChromaDB Chunks", store.count())

st.markdown(
    '<div class="cs-badges">'
    '<span class="cs-badge cs-wa">WhatsApp</span>'
    '<span class="cs-badge cs-em">Email</span>'
    '<span class="cs-badge cs-call">Call Notes</span>'
    '</div>',
    unsafe_allow_html=True,
)

with st.sidebar:
    st.header("Memory Status")
    if has_live_gemini():
        st.success(f"Gemini Live ({get_gemini_model()})")
    else:
        st.warning("Fallback Mode (add GEMINI_API_KEY in .env for live Gemini)")

    st.markdown(
        f"""
        <div class="sb-grid">
            <div class="sb-stat"><small>Data Source</small><strong>{escape(str(data_source))}</strong></div>
            <div class="sb-stat"><small>Clients</small><strong>{len(clients)}</strong></div>
            <div class="sb-stat"><small>Conversations</small><strong>{len(conversations)}</strong></div>
            <div class="sb-stat"><small>Chroma Chunks</small><strong>{store.count()}</strong></div>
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
    st.info("No client records found yet. Add conversations or seed synthetic data first.")
    st.stop()

client_options = {
    f"{c.get('full_name') or 'Unknown'} — {c.get('company_name') or 'Independent'} [{c['client_id']}]": c
    for c in clients
}

with st.container(border=True):
    st.markdown('<div class="section-title">Client Context</div>', unsafe_allow_html=True)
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
        <div class="client-card">
          <div><small>Company</small><strong>{escape(str(c_company))}</strong></div>
          <div><small>Role</small><strong>{escape(str(c_role))}</strong></div>
          <div><small>City</small><strong>{escape(str(c_city))}</strong></div>
          <div><small>Industry</small><strong>{escape(str(c_industry))}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.expander(f"Preview Raw Conversations for {selected_name} ({len(client_msgs)})", expanded=False):
        if not client_msgs:
            st.caption("No conversations found for this client.")
        else:
            channel_colors = {
                "WHATSAPP": "#16a34a",
                "EMAIL": "#2563eb",
                "CALL NOTES": "#9333ea",
            }
            for msg in client_msgs:
                ch = str(msg.get("channel") or "unknown").upper()
                dt = str(msg.get("conversation_date") or msg.get("conversation_datetime") or "")[:10]
                accent = channel_colors.get(ch, "#5553ce")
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

with st.container(border=True):
    st.markdown('<div class="section-title">Try a Sample Question</div>', unsafe_allow_html=True)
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
                        f'<div class="answer-card">{escape(res["answer"])}</div>',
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
                        accent = channel_colors.get(ch, "#5553ce")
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
