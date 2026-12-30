from contextlib import nullcontext
import os
import runpy
import sys
import streamlit as st

st.set_page_config(
    page_title="CloudSwift AI-CRM",
    page_icon="☁️",
    layout="wide",
)

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
# Load the backend API key from Streamlit Secrets.
# An environment variable takes precedence over Streamlit Secrets.
try:
    configured_api_key = st.secrets.get("CLOUDSWIFT_API_KEY", "")
except (FileNotFoundError, KeyError):
    configured_api_key = ""

if configured_api_key:
    os.environ.setdefault("CLOUDSWIFT_API_KEY", str(configured_api_key))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from theme_styles import (  # noqa: E402
    apply_unified_theme,
    get_palette,
)

MODULE_PATHS = {
    "Paste-to-Record": os.path.join(ROOT_DIR, "Paste-to- record", "frontend.py"),
    "Score & Risk": os.path.join(ROOT_DIR, "src", "score_risk_ui.py"),
    "Cited Client Memory": os.path.join(ROOT_DIR, "client_memory", "ui.py"),
    "Approval Queue": os.path.join(ROOT_DIR, "approval_queue", "ui.py"),
    "Pipeline Copilot": os.path.join(ROOT_DIR, "copilot", "ui.py"),
}

if "active_page" not in st.session_state:
    st.session_state.active_page = "Home"
if "theme_mode" not in st.session_state:
    st.session_state.theme_mode = "Dark"

# --- Sidebar Navigation & Theme Toggle ---
st.sidebar.title("☁️ CloudSwift AI-CRM")
st.sidebar.caption("Unified CRM Workspace")

selected_theme = st.sidebar.radio(
    "Theme Mode",
    ["Dark", "Light"],
    index=0 if st.session_state.theme_mode == "Dark" else 1,
    horizontal=True,
)
st.session_state.theme_mode = selected_theme
apply_unified_theme(st.session_state.theme_mode)
palette = get_palette(st.session_state.theme_mode)

# Keep card content and editable fields readable across native Streamlit themes.
_dark_ui = st.session_state.theme_mode == "Dark"
if _dark_ui:
    st.html("""<style>
    html body .stApp [data-testid="stMain"] :is(.cs-meta-grid,.cs-msg-block,.cs-card-header,.cs-top-banner) {
        background:#20263b !important; border-color:#58617b !important;
    }
    html body .stApp [data-testid="stMain"] :is(.cs-meta-grid,.cs-msg-block,.cs-card-header,.cs-top-banner,.cs-brand,.cs-title span),
    html body .stApp [data-testid="stMain"] :is(.cs-meta-grid,.cs-card-header,.cs-msg-block,.cs-top-banner) * {
        color:#f4f5ff !important; -webkit-text-fill-color:currentColor !important;
        opacity:1 !important; overflow-wrap:anywhere;
    }
    html body .stApp [data-testid="stMain"] .cs-card-header .badge-pill {background:#393056 !important}
    html body .stApp [data-testid="stMain"] .cs-meta-grid .cs-risk-explanation {border-color:#58617b !important}
    html body .stApp [data-testid="stMain"] .cs-meta-grid .cs-due-label.overdue {color:#ffaaaa !important}
    html body .stApp [data-testid="stMain"] .cs-meta-grid .cs-due-label.soon {color:#ffd18d !important}
    </style>""")
else:
    st.html("""<style>
    html body .stApp [data-testid="stMain"] :is(.cs-meta-grid,.cs-msg-block,.cs-card-header) {
        background:#f5f6fc !important; color:#20253f !important;
    }
    html body .stApp [data-testid="stMain"] :is(.cs-meta-grid,.cs-msg-block,.cs-card-header) :is(span,b,.cs-card-title,.cs-risk-explanation) {
        color:#20253f !important; -webkit-text-fill-color:currentColor !important;
    }
    </style>""")
st.html("""<style>
html body .stApp [data-testid="stMain"] .st-key-csp [data-testid="stTextArea"] textarea,
html body .stApp [data-testid="stMain"] .st-key-csp [data-testid="stTextInput"] input {
    background:var(--field) !important; color:var(--ink) !important;
    -webkit-text-fill-color:var(--ink) !important; caret-color:var(--ink) !important;
    opacity:1 !important;
}
html body .stApp [data-testid="stMain"] .st-key-csp [data-testid] :is(textarea,input)::placeholder {
    color:var(--muted) !important; -webkit-text-fill-color:var(--muted) !important;
}
html body .stApp [data-testid="stMain"] button[kind="primary"]:enabled {
    background:#5931bd !important; border-color:#9376ea !important;
}
html body .stApp [data-testid="stMain"] button[kind="primary"]:enabled,
html body .stApp [data-testid="stMain"] button[kind="primary"]:enabled * {
    color:white !important; -webkit-text-fill-color:white !important;
}
html body .stApp [data-testid="stMain"] button[kind="primary"]:enabled:hover {
    background:#47249e !important;
}
html body .stApp [class*="st-key-approve_"] button p {
    white-space:normal !important; overflow-wrap:anywhere; text-overflow:clip !important;
}
</style>""")

st.sidebar.divider()

pages = ["Home"] + list(MODULE_PATHS.keys())
choice = st.sidebar.radio(
    "Go to module:",
    pages,
    index=pages.index(st.session_state.active_page),
)
st.session_state.active_page = choice

st.sidebar.divider()
st.sidebar.caption("All 5 team modules connected.")


def run_module_ui(file_path: str):
    """Run a module UI while preserving unified theme & safe page config."""
    if not os.path.exists(file_path):
        st.error(f"Could not find module file at: `{file_path}`")
        return

    original_set_page_config = st.set_page_config
    st.set_page_config = lambda *args, **kwargs: None

    module_dir = os.path.dirname(file_path)
    added_path = False
    if module_dir not in sys.path:
        sys.path.insert(0, module_dir)
        added_path = True

    try:
        apply_unified_theme(st.session_state.theme_mode)
        runpy.run_path(file_path, run_name="__main__")
    except Exception as e:
        st.error(f"Error running `{os.path.basename(file_path)}`: {e}")
    finally:
        st.set_page_config = original_set_page_config
        if added_path and module_dir in sys.path:
            sys.path.remove(module_dir)


# Keep the search and quick links accessible without crowding the capture form.
with (st.expander("Workspace search & shortcuts") if st.session_state.active_page == "Paste-to-Record" else nullcontext()):
    # --- Top Search Bar & Quick Navigation ---
    st.markdown(
        '<h1 class="cs-hero-title">☁️ CloudSwift <span class="cs-marker-highlight">AI-CRM</span></h1>',
        unsafe_allow_html=True,
    )

    search_query = st.text_input(
        "Search clients, deals, or ask a quick question...",
        placeholder="Try: Aarav Mehta, Brightwave Logistics, High risk deals...",
    )
    if search_query:
        st.info(f"🔎 Active search: **{search_query}**")

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        if st.button("📝 Paste-to-Record", width="stretch"):
            st.session_state.active_page = "Paste-to-Record"
            st.rerun()
    with c2:
        if st.button("📊 Score & Risk", width="stretch"):
            st.session_state.active_page = "Score & Risk"
            st.rerun()
    with c3:
        if st.button("🧠 Client Memory", width="stretch"):
            st.session_state.active_page = "Cited Client Memory"
            st.rerun()
    with c4:
        if st.button("✅ Approval Queue", width="stretch"):
            st.session_state.active_page = "Approval Queue"
            st.rerun()
    with c5:
        if st.button("🤖 Pipeline Copilot", width="stretch"):
            st.session_state.active_page = "Pipeline Copilot"
            st.rerun()

    st.divider()

# --- Render Selected Page ---
page = st.session_state.active_page

if page == "Home":
    st.markdown(
        '<h2>Unified <span class="cs-marker-highlight">Workspace</span></h2>',
        unsafe_allow_html=True,
    )
    st.caption(
        f"Active mode: {st.session_state.theme_mode} • Select a module from the sidebar or quick buttons above."
    )

    modules_info = [
        ("1. Paste-to-Record", "Turn raw chats, emails, and call notes into structured records."),
        ("2. Score & Risk", "Track deal scores, tiers, and high-risk flags across your pipeline."),
        ("3. Cited Client Memory", "Query client history with dated source citations."),
        ("4. Approval Queue", "Review, edit, approve, or reject drafted follow-ups."),
        ("5. Pipeline Copilot", "Ask natural-language questions backed by live pipeline data."),
    ]

    row1 = st.columns(3)
    for idx, (title, desc) in enumerate(modules_info[:3]):
        with row1[idx]:
            st.markdown(
                f"""
                <div class="cs-module-card">
                    <div class="cs-module-header-bar">{title}</div>
                    <p style="margin:0; font-size:0.95rem;">{desc}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.write("")
    row2 = st.columns(2)
    for idx, (title, desc) in enumerate(modules_info[3:]):
        with row2[idx]:
            st.markdown(
                f"""
                <div class="cs-module-card">
                    <div class="cs-module-header-bar">{title}</div>
                    <p style="margin:0; font-size:0.95rem;">{desc}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
else:
    run_module_ui(MODULE_PATHS[page])