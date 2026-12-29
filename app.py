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