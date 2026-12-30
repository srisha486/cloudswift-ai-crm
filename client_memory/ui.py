"""Streamlit UI for CloudSwift AI-Native CRM — Feature 3: Cited Client Memory."""

from html import escape
from pathlib import Path
import re
import sys
from urllib.parse import quote

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import streamlit as st

from cloudswift_api import ApiError, get_api_url, request_json
from crm_frontend import render_live_read

NOT_FOUND_TEXT = "Not found in client records."
CHANNEL_OPTIONS = ("All", "WhatsApp", "Email", "Call Notes")

st.set_page_config(page_title="CloudSwift — Cited Client Memory", layout="wide")


def _normalize_channel(value: object) -> str:
    """Normalize channel strings so WhatsApp/Email/Call Notes match consistently."""
    cleaned = re.sub(r"\s+", " ", str(value or "").strip()).lower()
    if cleaned in {"whatsapp", "wa"}:
        return "whatsapp"
    if cleaned in {"email", "mail"}:
        return "email"
    if cleaned in {"call notes", "call_notes", "call", "calls"}:
        return "call notes"
    return cleaned


def _display_channel(value: object) -> str:
    norm = _normalize_channel(value)
    return {
        "whatsapp": "WhatsApp",
        "email": "Email",
        "call notes": "Call Notes",
    }.get(norm, str(value or "Unknown").strip() or "Unknown")


def _get_channel_client_ids(client_ids: list[str], api_url: str, version: int) -> dict[str, set[str]]:
    """Map normalized channel -> set of client_ids with conversations in that channel."""
    cache_key = "memory_channel_client_map"
    cached = st.session_state.get(cache_key)
    if (
        isinstance(cached, dict)
        and cached.get("api_url") == api_url
        and cached.get("version") == version
        and cached.get("client_ids") == client_ids
    ):
        return cached["map"]

    channel_map: dict[str, set[str]] = {
        "whatsapp": set(),
        "email": set(),
        "call notes": set(),
    }
    for cid in client_ids:
        try:
            payload = request_json(
                "GET",
                "/memory/" + quote(cid, safe="") + "/conversations",
                api_url=api_url,
                timeout=(4, 15),
            )
            for msg in payload.get("conversations") or []:
                norm = _normalize_channel(msg.get("channel"))
                if norm in channel_map:
                    channel_map[norm].add(cid)
        except ApiError:
            return {}

    st.session_state[cache_key] = {
        "api_url": api_url,
        "version": version,
        "client_ids": list(client_ids),
        "map": channel_map,
    }
    return channel_map


def _inject_cloudswift_css() -> None:
    """Apply CloudSwift editorial styling with explicit borders & pills (no color-mix)."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Fraunces:ital,opsz,wght@0,9..144,700;0,9..144,800;1,9..144,700&family=JetBrains+Mono:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

        html {
            scroll-behavior: smooth;
        }
        .cs-anchor {
            display: block;
            position: relative;
            top: -76px;
            visibility: hidden;
            height: 0;
        }

        .stApp [data-testid="stMainBlockContainer"] {
            max-width: 1180px;
            padding-top: 1.5rem;
            padding-bottom: 3.6rem;
            margin-top: 1.1rem;
        }
        [data-testid="stHeader"] {
            background: transparent !important;
        }

        /* Brand & Display Typography */
        .cs-brand {
            display: inline-flex;
            align-items: center;
            gap: 0.55rem;
            font-family: 'Plus Jakarta Sans', sans-serif;
            font-weight: 800;
            font-size: 0.9rem;
            text-transform: uppercase;
            letter-spacing: 0.1em;
            color: #7C3AED !important;
            margin-bottom: 0.35rem;
        }
        .cs-brand-icon {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 30px;
            height: 30px;
            border-radius: 9px;
            background: #5B21B6;
            color: #FACC15;
            border: 1.5px solid #4C1D95;
            font-size: 0.95rem;
            box-shadow: 3px 3px 0px rgba(91, 33, 182, 0.35);
        }
        .cs-title {
            font-family: 'Fraunces', Georgia, serif !important;
            font-size: clamp(2.15rem, 3.6vw, 2.85rem) !important;
            font-weight: 800 !important;
            letter-spacing: -0.035em !important;
            margin: 0;
            line-height: 1.06 !important;
        }
        .cs-title-accent {
            color: #7C3AED !important;
            border-bottom: 5px solid #FACC15;
            padding-bottom: 1px;
            font-style: italic;
        }
        .cs-subtitle {
            margin: 0.45rem 0 0.9rem 0;
            font-size: 1rem;
            font-weight: 500;
            opacity: 0.85;
        }
        h2, h3, .stSubheader {
            font-family: 'Fraunces', Georgia, serif !important;
        }
        code, pre, .msg-meta, .cs-step-num, .cs-status-pill, .cs-badge {
            font-family: 'JetBrains Mono', monospace !important;
        }

        /* Status Pill */
        .cs-status-pill {
            display: inline-flex;
            align-items: center;
            gap: 0.45rem;
            background: #DCFCE7;
            color: #14532D !important;
            -webkit-text-fill-color: #14532D !important;
            border: 1.5px solid #16A34A;
            border-radius: 999px;
            padding: 0.36rem 0.95rem;
            font-size: 0.78rem;
            font-weight: 700;
            box-shadow: 0 4px 12px -6px rgba(22, 163, 74, 0.45);
        }
        .cs-status-dot {
            width: 8px;
            height: 8px;
            border-radius: 50%;
            background: #16A34A;
            display: inline-block;
        }

        /* Interactive 3-Step Jump Links */
        .cs-steps {
            display: flex;
            align-items: center;
            gap: 0.65rem;
            margin: 0.55rem 0 1rem 0;
            flex-wrap: wrap;
            font-size: 0.88rem;
            font-weight: 700;
        }
        .cs-step-link {
            display: inline-flex;
            align-items: center;
            text-decoration: none !important;
            padding: 0.34rem 0.78rem;
            border-radius: 999px;
            border: 1.5px solid rgba(124, 58, 237, 0.35);
            background: #F5F3FF;
            color: #1E1B4B !important;
            transition: transform 0.12s ease, border-color 0.12s ease;
        }
        .cs-step-link:hover {
            transform: translateY(-1px);
            border-color: #5B21B6;
        }
        .cs-step-num {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 22px;
            height: 22px;
            border-radius: 50%;
            border: 1.5px solid rgba(124, 58, 237, 0.45);
            font-size: 0.74rem;
            font-weight: 700;
            margin-right: 0.42rem;
            background: #EDE9FE;
            color: #1E1B4B !important;
        }
        .cs-step-active {
            background: #FEF9C3;
            border-color: #14121D;
        }
        .cs-step-active .cs-step-num {
            background: #FACC15;
            color: #14121D !important;
            border-color: #14121D;
        }
        .cs-step-line {
            width: 24px;
            height: 2px;
            background: rgba(124, 58, 237, 0.35);
        }

        /* Metrics */
        [data-testid="stMetric"] {
            border: 1.5px solid rgba(124, 58, 237, 0.35) !important;
            border-top: 4px solid #7C3AED !important;
            border-radius: 14px !important;
            padding: 13px 16px !important;
            box-shadow: 0 8px 20px -14px rgba(30, 27, 75, 0.35) !important;
        }
        [data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * {
            font-family: 'JetBrains Mono', monospace !important;
            font-size: 0.74rem !important;
            text-transform: uppercase;
            letter-spacing: 0.04em;
        }
        [data-testid="stMetricValue"], [data-testid="stMetricValue"] * {
            font-family: 'Fraunces', Georgia, serif !important;
            font-weight: 800 !important;
        }

        /* Card Headers (explicitly styled for Light & Dark) */
        .cs-card-header {
            background: linear-gradient(90deg, #DDD6FE 0%, #EDE9FE 100%) !important;
            color: #1E1B4B !important;
            -webkit-text-fill-color: #1E1B4B !important;
            border: 1.5px solid rgba(91, 33, 182, 0.45) !important;
            border-left: 6px solid #5B21B6 !important;
            border-radius: 14px 14px 0 0 !important;
            padding: 0.78rem 1.15rem !important;
            font-family: 'Plus Jakarta Sans', sans-serif;
            font-weight: 800;
            font-size: 1.04rem;
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-top: 0.75rem;
        }

        /* Client Profile Grid */
        .client-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 10px;
            margin: 10px 0 12px;
        }
        .client-cell {
            border: 1.5px solid rgba(124, 58, 237, 0.32);
            border-radius: 12px;
            padding: 11px 14px;
            background: rgba(124, 58, 237, 0.05);
        }
        .client-cell small {
            display: block;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.69rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            opacity: 0.75;
            margin-bottom: 3px;
        }
        .client-cell strong { font-size: 0.96rem; font-weight: 700; }

        /* Messages, Answer, Citations */
        .msg-row {
            border: 1.5px solid rgba(124, 58, 237, 0.28);
            border-left-width: 4px;
            border-radius: 10px;
            padding: 10px 14px;
            margin-bottom: 8px;
            font-size: 0.92rem;
        }
        .msg-meta { font-size: 0.73rem; font-weight: 600; opacity: 0.78; margin-bottom: 4px; }
        .answer-box {
            border: 1.5px solid rgba(22, 163, 74, 0.55);
            border-left: 6px solid #16A34A;
            border-radius: 14px;
            padding: 16px 20px;
            font-size: 1.02rem;
            line-height: 1.7;
            margin: 0.5rem 0 0.95rem 0;
        }
        .citation-quote {
            border-left-width: 4px;
            border-left-style: solid;
            padding-left: 14px;
            font-family: 'Fraunces', Georgia, serif;
            font-style: italic;
            font-size: 0.98rem;
            line-height: 1.6;
        }

        /* Sidebar stats */
        .sb-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 8px;
            margin: 8px 0 12px;
        }
        .sb-stat {
            border: 1.5px solid rgba(124, 58, 237, 0.30);
            border-radius: 10px;
            padding: 8px 10px;
        }
        .sb-stat small {
            display: block;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.67rem;
            font-weight: 600;
            opacity: 0.75;
        }
        .sb-stat strong { font-size: 0.9rem; word-break: break-word; }

        /* Buttons */
        .stApp button[kind="primary"] {
            background: linear-gradient(135deg, #5B21B6 0%, #7C3AED 100%) !important;
            border: 1.5px solid #4C1D95 !important;
            border-radius: 11px !important;
            font-family: 'Plus Jakarta Sans', sans-serif !important;
            font-weight: 700 !important;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
        }
        .stApp button[kind="secondary"] {
            border: 1.5px solid rgba(124, 58, 237, 0.38) !important;
            border-radius: 11px !important;
            font-family: 'Plus Jakarta Sans', sans-serif !important;
            font-weight: 600 !important;
            white-space: normal !important;
            height: auto !important;
            min-height: 2.9rem !important;
            line-height: 1.28 !important;
        }

        /* Channel filter buttons only (key-scoped, never sample questions) */
        [class*="st-key-channel_filter_all"] button[kind="secondary"] {
            background: #F1F5F9 !important;
            color: #0F172A !important;
            -webkit-text-fill-color: #0F172A !important;
            border: 1.5px solid #64748B !important;
        }
        [class*="st-key-channel_filter_all"] button[kind="primary"] {
            background: #334155 !important;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
            border: 2px solid #0F172A !important;
            box-shadow: 0 4px 12px -4px rgba(15, 23, 42, 0.45) !important;
        }
        [class*="st-key-channel_filter_whatsapp"] button[kind="secondary"] {
            background: #DCFCE7 !important;
            color: #14532D !important;
            -webkit-text-fill-color: #14532D !important;
            border: 1.5px solid #16A34A !important;
        }
        [class*="st-key-channel_filter_whatsapp"] button[kind="primary"] {
            background: #16A34A !important;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
            border: 2px solid #14532D !important;
            box-shadow: 0 4px 12px -4px rgba(22, 163, 74, 0.55) !important;
        }
        [class*="st-key-channel_filter_email"] button[kind="secondary"] {
            background: #DBEAFE !important;
            color: #1E3A8A !important;
            -webkit-text-fill-color: #1E3A8A !important;
            border: 1.5px solid #2563EB !important;
        }
        [class*="st-key-channel_filter_email"] button[kind="primary"] {
            background: #2563EB !important;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
            border: 2px solid #1E3A8A !important;
            box-shadow: 0 4px 12px -4px rgba(37, 99, 235, 0.55) !important;
        }
        [class*="st-key-channel_filter_call_notes"] button[kind="secondary"] {
            background: #F3E8FF !important;
            color: #581C87 !important;
            -webkit-text-fill-color: #581C87 !important;
            border: 1.5px solid #9333EA !important;
        }
        [class*="st-key-channel_filter_call_notes"] button[kind="primary"] {
            background: #9333EA !important;
            color: #FFFFFF !important;
            -webkit-text-fill-color: #FFFFFF !important;
            border: 2px solid #581C87 !important;
            box-shadow: 0 4px 12px -4px rgba(147, 51, 234, 0.55) !important;
        }

        /* Dark-mode overrides */
        @media (prefers-color-scheme: dark) {
            .cs-card-header {
                background: linear-gradient(90deg, #2D1F5E 0%, #1E173B 100%) !important;
                color: #F5F3FF !important;
                -webkit-text-fill-color: #F5F3FF !important;
                border-color: rgba(167, 139, 250, 0.45) !important;
                border-left-color: #A78BFA !important;
            }
            .cs-step-link {
                background: #231B3D;
                color: #F5F3FF !important;
            }
        }
        [data-testid="stAppViewContainer"][data-theme="dark"] .cs-card-header,
        .stApp[data-theme="dark"] .cs-card-header {
            background: linear-gradient(90deg, #2D1F5E 0%, #1E173B 100%) !important;
            color: #F5F3FF !important;
            -webkit-text-fill-color: #F5F3FF !important;
            border-color: rgba(167, 139, 250, 0.45) !important;
            border-left-color: #A78BFA !important;
        }
        [data-testid="stAppViewContainer"][data-theme="dark"] .cs-step-link {
            background: #231B3D;
            color: #F5F3FF !important;
        }
        [data-testid="stAppViewContainer"][data-theme="dark"] .client-cell,
        [data-testid="stAppViewContainer"][data-theme="dark"] .sb-stat,
        [data-testid="stAppViewContainer"][data-theme="dark"] .msg-row,
        [data-testid="stAppViewContainer"][data-theme="dark"] .answer-box {
            background: #171326;
            color: #F5F3FF;
        }
        [data-testid="stAppViewContainer"][data-theme="dark"] .citation-quote {
            color: #EDE9FE;
        }
        /* Streamlit Dark theme support (works even when OS is Light) */
        [data-testid="stAppViewContainer"][data-theme="dark"] .cs-card-header,
        .stApp[data-theme="dark"] .cs-card-header {
            background: linear-gradient(90deg, #2D1F5E 0%, #1E173B 100%) !important;
            color: #F5F3FF !important;
            -webkit-text-fill-color: #F5F3FF !important;
            border-color: rgba(167, 139, 250, 0.45) !important;
            border-left-color: #A78BFA !important;
        }
        [data-testid="stAppViewContainer"][data-theme="dark"] .client-cell,
        [data-testid="stAppViewContainer"][data-theme="dark"] .sb-stat,
        [data-testid="stAppViewContainer"][data-theme="dark"] .msg-row,
        [data-testid="stAppViewContainer"][data-theme="dark"] .answer-box {
            background: #171326;
            color: #F5F3FF;
        }
        [data-testid="stAppViewContainer"][data-theme="dark"] .citation-quote {
            color: #EDE9FE;
        }
        [data-testid="stAppViewContainer"][data-theme="dark"] .cs-wa {
            background: #14532D !important;
            color: #DCFCE7 !important;
            border-color: #22C55E !important;
        }
        [data-testid="stAppViewContainer"][data-theme="dark"] .cs-em {
            background: #1E3A8A !important;
            color: #DBEAFE !important;
            border-color: #60A5FA !important;
        }
        [data-testid="stAppViewContainer"][data-theme="dark"] .cs-call {
            background: #4C1D95 !important;
            color: #F3E8FF !important;
            border-color: #C084FC !important;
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


def _overview(api_url):
    data = request_json("GET", "/memory/overview", api_url=api_url, timeout=(4, 15))
    if (not isinstance(data, dict) or data.get("source") != "sqlite"
            or not isinstance(data.get("clients"), list)
            or any(type(data.get(k)) is not int or data[k] < 0
                   for k in ("conversation_count", "indexed_chunks"))):
        raise ApiError("Live memory records unavailable. No sample data substituted.")
    return data


def _render_overview(data):
    clients = data["clients"]
    k1, k2, k3 = st.columns(3)
    k1.metric("CRM Clients", len(clients))
    k2.metric("Linked Conversations", data["conversation_count"])
    k3.metric("ChromaDB Chunks", data["indexed_chunks"])
    with st.expander("Live client list", expanded=False):
        if not clients:
            st.info("No CRM clients yet.")
        else:
            st.dataframe([{"Client ID": c["client_id"], "Name": c.get("full_name"),
                           "Company": c.get("company_name")} for c in clients],
                         hide_index=True, width="stretch")


_inject_cloudswift_css()
try:
    API = get_api_url()
    details = _overview(API)
except (ApiError, ValueError) as exc:
    st.error(str(exc))
    st.button("Retry connection", key="memory_retry")
    st.stop()

clients = details["clients"]
data_source = details["source"]

if st.session_state.get("memory_api_url") != API:
    for key in (
        "last_selected_cid",
        "memory_question",
        "memory_selected_cid",
        "sync_notice",
        "memory_channel_filter",
        "memory_client_version",
        "memory_channel_client_map",
    ):
        st.session_state.pop(key, None)
    st.session_state["memory_api_url"] = API

st.session_state.setdefault("memory_channel_filter", "All")
st.session_state.setdefault("memory_client_version", 0)

# Top CloudSwift Header Bar
hdr_left, hdr_right = st.columns([4, 2])
with hdr_left:
    st.markdown(
        """
        <div class="cs-brand"><span class="cs-brand-icon">☁</span> CloudSwift</div>
        <h1 class="cs-title">Cited Client <span class="cs-title-accent">Memory</span></h1>
        <p class="cs-subtitle">Ask questions across WhatsApp, Email, and Call Notes with verified source citations.</p>
        """,
        unsafe_allow_html=True,
    )
with hdr_right:
    st.markdown(
        """
        <div style="display:flex; justify-content:flex-end; align-items:center; gap:8px; margin-top:0.4rem;">
            <span class="cs-status-pill"><span class="cs-status-dot"></span>API connected</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

_render_overview(details)

# Single sync action (also refreshes the client selector via memory_client_version)
if st.button("↻ Sync New Records", key="top_sync_btn", width="stretch"):
    try:
        with st.spinner("Synchronizing on the backend..."):
            report = request_json("POST", "/memory/sync", api_url=API, timeout=(4, 300))
        st.session_state["memory_client_version"] = int(st.session_state.get("memory_client_version", 0)) + 1
        st.session_state.pop("memory_channel_client_map", None)
        st.session_state["sync_notice"] = (
            f"Synced & refreshed: {report['paste_sync']['processed']} new paste event(s), "
            f"{report['index_sync']['conversations_indexed']} conversation(s) indexed."
        )
        st.rerun()
    except (ApiError, KeyError, TypeError) as exc:
        st.error(str(exc))

if st.session_state.get("sync_notice"):
    st.caption(st.session_state["sync_notice"])

# Interactive 1-2-3 Jump Links (Steps 2 & 3 both target the shared Ask & Verify block)
st.markdown(
    """
    <div class="cs-steps">
        <a class="cs-step-link cs-step-active" href="#step-select-client"><span class="cs-step-num">1</span>Select Client</a>
        <span class="cs-step-line"></span>
        <a class="cs-step-link" href="#step-ask-question"><span class="cs-step-num">2</span>Ask Question</a>
        <span class="cs-step-line"></span>
        <a class="cs-step-link" href="#step-ask-question"><span class="cs-step-num">3</span>Verify Citations</a>
    </div>
    """,
    unsafe_allow_html=True,
)

# Interactive Channel Filter Buttons (All / WhatsApp / Email / Call Notes)
active_channel = st.session_state["memory_channel_filter"]
ch_cols = st.columns(len(CHANNEL_OPTIONS))
for idx, label in enumerate(CHANNEL_OPTIONS):
    is_active = active_channel == label
    btn_label = f"✓ {label}" if is_active else label
    if ch_cols[idx].button(
        btn_label,
        key=f"channel_filter_{label.lower().replace(' ', '_')}",
        type="primary" if is_active else "secondary",
        width="stretch",
    ):
        st.session_state["memory_channel_filter"] = label
        st.rerun()

# Clean left sidebar (Data & Sync only)
with st.sidebar:
    st.subheader("Data & Sync")
    if details.get("ai_mode") == "gemini":
        st.success(f"Gemini Live ({details.get('gemini_model', 'configured')})")
    else:
        st.warning("Backend is in fallback mode. Configure its Gemini key on the server.")

    st.markdown(
        f"""
        <div class="sb-grid">
            <div class="sb-stat"><small>Source</small><strong>{escape(str(data_source))}</strong></div>
            <div class="sb-stat"><small>Clients</small><strong>{len(clients)}</strong></div>
            <div class="sb-stat"><small>Conversations</small><strong>{details["conversation_count"]}</strong></div>
            <div class="sb-stat"><small>Vectors</small><strong>{details["indexed_chunks"]}</strong></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    confirm_rebuild = st.checkbox("Confirm full index rebuild", key="memory_confirm_rebuild")
    if st.button("Rebuild ChromaDB Index", width="stretch", disabled=not confirm_rebuild):
        try:
            with st.spinner("Re-indexing on the backend..."):
                stats = request_json("POST", "/memory/index", params={"reset": True},
                                     api_url=API, timeout=(4, 300))
            st.session_state["memory_client_version"] = int(st.session_state.get("memory_client_version", 0)) + 1
            st.session_state.pop("memory_channel_client_map", None)
            st.session_state["sync_notice"] = (
                f"Indexed {stats['conversations_indexed']} conversations ({stats['chunks_indexed']} chunks).")
            st.rerun()
        except (ApiError, KeyError, TypeError) as exc:
            st.error(str(exc))

if not clients:
    st.info("No client records found yet. Add conversations in Paste-to-Record first.")
    st.stop()

try:
    live_details = _overview(API)
    clients = live_details["clients"]
    details = live_details
    data_source = live_details["source"]
except ApiError:
    st.caption("Showing last loaded client list; live selector refresh unavailable.")

client_options = {c["client_id"]: c for c in clients}
all_client_ids = list(client_options.keys())
client_version = st.session_state["memory_client_version"]
active_norm = _normalize_channel(active_channel)
if active_norm == "all":
    filtered_client_ids = all_client_ids
else:
    channel_map = _get_channel_client_ids(all_client_ids, API, client_version)
    matching_ids = channel_map.get(active_norm)
    if matching_ids:
        filtered_client_ids = [cid for cid in all_client_ids if cid in matching_ids]
    elif channel_map:
        filtered_client_ids = []
    else:
        filtered_client_ids = all_client_ids
client_options = {
    c["client_id"]: c
    for c in clients
}

# Card 1: Client Context (Step 1)
st.markdown('<span id="step-select-client" class="cs-anchor"></span>', unsafe_allow_html=True)
st.markdown(
    '<div class="cs-card-header"><span>👤 Client Context</span><span>Step 1</span></div>',
    unsafe_allow_html=True,
)
with st.container():
    if not filtered_client_ids:
        st.info(f"No clients have {active_channel} conversations yet. Switch back to All.")
        st.stop()
    selector_key = f"memory_selected_cid_v{client_version}_{active_norm.replace(' ', '_')}"
    selected_cid = st.selectbox(
        "Select Client",
        filtered_client_ids,
        format_func=lambda cid: (
            f"{client_options[cid].get('full_name') or 'Unknown'} — "
            f"{client_options[cid].get('company_name') or 'Independent'} [{cid}]"
        ),
        key=selector_key,
    )
    selected_name = client_options[selected_cid].get("full_name") or selected_cid


def _client_history():
    payload = request_json("GET", "/memory/" + quote(selected_cid, safe="") + "/conversations", api_url=API)
    if (not isinstance(payload, dict) or payload.get("source") != "sqlite"
            or payload.get("client_id") != selected_cid or not isinstance(payload.get("client"), dict)
            or payload["client"].get("client_id") != selected_cid
            or not isinstance(payload.get("conversations"), list)
            or any(not isinstance(row, dict) or row.get("client_id") != selected_cid
                   for row in payload["conversations"])):
        raise ApiError("Invalid client history response.")
    return payload


def _render_history(payload):
    selected_client = payload["client"]
    all_msgs = payload["conversations"]
    c_role = resolve_client_role(selected_client, all_msgs)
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
    current_norm = _normalize_channel(st.session_state.get("memory_channel_filter", "All"))
    if current_norm == "all":
        filtered_msgs = all_msgs
    else:
        filtered_msgs = [m for m in all_msgs if _normalize_channel(m.get("channel")) == current_norm]
    present_channels = sorted({_display_channel(m.get("channel")) for m in all_msgs if m.get("channel")})
    if present_channels:
        st.caption(f"Channels seen for {selected_name}: {', '.join(present_channels)}")
    expander_label = (
        f"Preview Linked Conversations for {selected_name} "
        f"({len(filtered_msgs)}/{len(all_msgs)})"
    )
    with st.expander(expander_label, expanded=(current_norm != "all")):
        if not filtered_msgs:
            if current_norm != "all" and all_msgs:
                st.info(
                    f"No {st.session_state['memory_channel_filter']} conversations for {selected_name}. "
                    f"Switch back to **All** to view all {len(all_msgs)}."
                )
            else:
                st.caption("No linked conversations found for this client yet.")
        else:
            channel_colors = {
                "whatsapp": "#16a34a",
                "email": "#2563eb",
                "call notes": "#9333ea",
            }
            for msg in filtered_msgs:
                ch_norm = _normalize_channel(msg.get("channel"))
                ch_label = _display_channel(msg.get("channel")).upper()
                dt = str(msg.get("conversation_date") or msg.get("conversation_datetime") or "")[:10]
                accent = channel_colors.get(ch_norm, "#4f46e5")
                body = msg.get("text") or msg.get("raw_text") or ""
                st.markdown(
                    f"""
                    <div class="msg-row" style="border-left-color:{accent};">
                        <div class="msg-meta">{escape(ch_label)} · {escape(dt)}</div>
                        <div>{escape(str(body))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )


render_live_read(_client_history, _render_history, key="memory_history_refresh")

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

# Card 2: Ask & Verify Citations (Steps 2 & 3)
st.markdown('<span id="step-ask-question" class="cs-anchor"></span>', unsafe_allow_html=True)
st.markdown(
    '<div class="cs-card-header"><span>✨ Ask & Verify Citations</span><span>Steps 2 & 3</span></div>',
    unsafe_allow_html=True,
)
btn_cols = st.columns(2)
for idx, sample_q in enumerate(samples):
    if btn_cols[idx % 2].button(sample_q, key=f"sample_mem_{idx}", width="stretch"):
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
                res = request_json(
                    "POST",
                    "/memory/ask",
                    api_url=API,
                    json_body={"client_id": selected_cid, "question": question.strip()},
                    timeout=(4, 300),
                )
                if (not isinstance(res, dict) or res.get("data_source") != "sqlite"
                        or res.get("client_id") != selected_cid or not isinstance(res.get("answer"), str)
                        or not isinstance(res.get("citations"), list)):
                    raise ApiError("Invalid client memory answer.")
            st.subheader("Answer")
            if res["answer"] == NOT_FOUND_TEXT:
                st.warning(NOT_FOUND_TEXT)
            else:
                st.markdown(
                    f'<div class="answer-box">{escape(res["answer"])}</div>',
                    unsafe_allow_html=True,
                )
            citations = res["citations"]
            current_norm = _normalize_channel(st.session_state.get("memory_channel_filter", "All"))
            if current_norm != "all":
                visible_citations = [
                    c for c in citations if _normalize_channel(c.get("channel")) == current_norm
                ]
            else:
                visible_citations = citations
            if visible_citations:
                st.subheader(f"Source Citations ({len(visible_citations)})")
                channel_colors = {
                    "whatsapp": "#16a34a",
                    "email": "#2563eb",
                    "call notes": "#9333ea",
                }
                for idx, cit in enumerate(visible_citations, 1):
                    ch_raw = cit.get("channel", "")
                    ch_disp = _display_channel(ch_raw)
                    accent = channel_colors.get(_normalize_channel(ch_raw), "#4f46e5")
                    label = (
                        f"Source {idx}: ({cit['conversation_date']}, {ch_disp}) "
                        f"[{cit['conversation_id']}]"
                    )
                    with st.expander(label, expanded=(idx == 1)):
                        quote_html = escape(str(cit.get("supporting_text") or ""))
                        st.markdown(
                            f'<div class="citation-quote" style="border-left-color:{accent};">{quote_html}</div>',
                            unsafe_allow_html=True,
                        )
            elif citations and current_norm != "all":
                st.info(
                    f"No citations matched **{st.session_state['memory_channel_filter']}** "
                    f"({len(citations)} total returned). Switch back to **All** to see them."
                )
            elif res["answer"] != NOT_FOUND_TEXT:
                st.info("No citation snippets returned.")
        except (ApiError, KeyError, TypeError, ValueError) as exc:
            st.error(f"Could not answer question: {exc}")
