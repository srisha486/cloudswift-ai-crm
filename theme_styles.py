import streamlit as st

PALETTES = {
    "Dark": {
        "bg": "#090C14",
        "sidebar_bg": "#0E1320",
        "panel_bg": "#131929",
        "text_on_dark": "#F8FAFC",
        "muted_on_dark": "#CBD5E1",
        "border_dark": "#1E293B",
        "accent": "#7C3AED",
        "highlight": "#FACC15",
        "highlight_text": "#0F172A",
    },
    "Light": {
        "bg": "#F2EDFF",
        "sidebar_bg": "#FFFFFF",
        "panel_bg": "#F8F6FF",
        "text_on_dark": "#241D39",
        "muted_on_dark": "#514762",
        "border_dark": "#CBD5E1",
        "accent": "#6D28D9",
        "highlight": "#FACC15",
        "highlight_text": "#0F172A",
    },
}


def get_palette(mode: str | None = None) -> dict:
    current = mode or st.session_state.get("theme_mode", "Dark")
    return PALETTES.get(current, PALETTES["Dark"])


def apply_unified_theme(mode: str | None = None) -> None:
    """Apply CloudSwift theme with high-contrast text in both Dark and Light mode."""
    current = mode or st.session_state.get("theme_mode", "Dark")
    p = get_palette(current)
    is_dark = current == "Dark"

    shell_text = "#F8FAFC" if is_dark else "#241D39"
    shell_muted = "#CBD5E1" if is_dark else "#514762"
    shell_border = "#283248" if is_dark else "#CBD5E1"
    input_bg = "#131929" if is_dark else "#FFFFFF"

    st.markdown(
        f"""
        <style id="cs-unified-theme">
            .stApp,
            [data-testid="stAppViewContainer"],
            [data-testid="stHeader"] {{
                background-color: {p["bg"]} !important;
                color: {shell_text} !important;
            }}

            [data-testid="stSidebar"] {{
                background-color: {p["sidebar_bg"]} !important;
                border-right: 1px solid {shell_border} !important;
            }}

            [data-testid="stSidebar"] h1,
            [data-testid="stSidebar"] h2,
            [data-testid="stSidebar"] h3,
            [data-testid="stSidebar"] label,
            [data-testid="stSidebar"] p,
            [data-testid="stSidebar"] span {{
                color: {shell_text} !important;
                -webkit-text-fill-color: {shell_text} !important;
            }}

            .cs-hero-title {{
                color: {shell_text} !important;
                -webkit-text-fill-color: {shell_text} !important;
                font-weight: 800;
                letter-spacing: -0.02em;
            }}

            .cs-marker-highlight {{
                background-color: {p["highlight"]} !important;
                color: {p["highlight_text"]} !important;
                -webkit-text-fill-color: {p["highlight_text"]} !important;
                padding: 0 6px;
                border-radius: 4px;
                font-weight: 800;
            }}

            [data-testid="stTextInput"] input,
            [data-testid="stTextInput"] div[data-baseweb="input"] > div {{
                background-color: {input_bg} !important;
                color: {shell_text} !important;
                -webkit-text-fill-color: {shell_text} !important;
                border-color: {shell_border} !important;
            }}

            [data-testid="stTextInput"] input::placeholder {{
                color: {shell_muted} !important;
                -webkit-text-fill-color: {shell_muted} !important;
                opacity: 1 !important;
            }}

            .stButton > button {{
                background-color: {p["panel_bg"]} !important;
                color: {shell_text} !important;
                -webkit-text-fill-color: {shell_text} !important;
                border: 1px solid {shell_border} !important;
                border-radius: 10px !important;
                font-weight: 600;
            }}

            .stButton > button:hover {{
                border-color: {p["accent"]} !important;
            }}

            .cs-module-card {{
                background-color: #FFFFFF !important;
                color: #172440 !important;
                border: 1.5px solid #DCE3EF;
                border-radius: 14px;
                padding: 18px 20px;
                box-shadow: 0 4px 14px rgba(27, 51, 80, 0.08);
            }}

            .cs-module-card h1,
            .cs-module-card h2,
            .cs-module-card h3,
            .cs-module-card h4,
            .cs-module-card p,
            .cs-module-card span,
            .cs-module-card label,
            .cs-module-card small {{
                color: #172440 !important;
                -webkit-text-fill-color: #172440 !important;
            }}

            .cs-module-header-bar {{
                background-color: #C5ACF9 !important;
                color: #1E1B4B !important;
                -webkit-text-fill-color: #1E1B4B !important;
                border-bottom: 1.5px solid #241D39;
                margin: -18px -20px 14px -20px;
                padding: 12px 20px;
                border-top-left-radius: 12px;
                border-top-right-radius: 12px;
                font-weight: 700;
            }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def apply_paste_to_record_contrast_fix(mode: str | None = None) -> None:
    """Override frontend.py styles so outer & inner text is visible in Dark and Light mode."""
    current = mode or st.session_state.get("theme_mode", "Dark")
    is_dark = current == "Dark"

    outer_bg = (
        "#090C14"
        if is_dark
        else "linear-gradient(90deg,#7e5af00b 1px,transparent 1px),linear-gradient(#7e5af00b 1px,transparent 1px),radial-gradient(ellipse at 85% 2%,#ffe0ef,transparent 47%),radial-gradient(ellipse at 10% 100%,#d6f9f5,transparent 50%),#f2edff"
    )
    outer_text = "#F8FAFC" if is_dark else "#241D39"
    outer_muted = "#CBD5E1" if is_dark else "#514762"

    st.markdown(
        f"""
        <style id="cs-paste-contrast-fix">
            /* Outer app background & header/sub/flow text */
            .stApp,
            [data-testid="stAppViewContainer"] {{
                background: {outer_bg} !important;
                color: {outer_text} !important;
            }}

            .stApp .title,
            .stApp .sub,
            .stApp .flow,
            .stApp .flow span,
            .stApp .empty div,
            .stApp .hint,
            .stApp .info span {{
                color: {outer_text} !important;
                -webkit-text-fill-color: {outer_text} !important;
            }}

            .stApp .sub,
            .stApp .hint {{
                color: {outer_muted} !important;
                -webkit-text-fill-color: {outer_muted} !important;
            }}

            /* Keep light card surfaces crisp with dark ink in both modes */
            .stApp .st-key-source,
            .stApp .st-key-record {{
                background: #FFFFFF !important;
                color: #172440 !important;
                border: 1px solid #DCE3EF !important;
            }}

            .stApp .st-key-source [data-testid="stWidgetLabel"] p,
            .stApp .st-key-record [data-testid="stWidgetLabel"] p,
            .stApp .st-key-source label,
            .stApp .st-key-record label,
            .stApp .st-key-source .cardtitle,
            .stApp .st-key-record .cardtitle,
            .stApp .st-key-source .info div,
            .stApp .st-key-record .info div {{
                color: #172440 !important;
                -webkit-text-fill-color: #172440 !important;
            }}

            /* Force light background + dark text on all inputs, date, time & textareas */
            .stApp [data-baseweb="input"],
            .stApp [data-baseweb="input"] > div,
            .stApp [data-baseweb="select"] > div,
            .stApp [data-baseweb="textarea"],
            .stApp [data-baseweb="textarea"] > div,
            .stApp input,
            .stApp textarea,
            .stApp textarea:disabled,
            .stApp input:disabled {{
                background: #FFFFFF !important;
                background-color: #FFFFFF !important;
                color: #172440 !important;
                -webkit-text-fill-color: #172440 !important;
                opacity: 1 !important;
            }}

            .stApp input::placeholder,
            .stApp textarea::placeholder {{
                color: #64748B !important;
                -webkit-text-fill-color: #64748B !important;
                opacity: 1 !important;
            }}

            /* Secondary & segmented buttons inside Paste-to-Record */
            .stApp .st-key-source button[kind="secondary"],
            .stApp .st-key-record button[kind="secondary"] {{
                background: #FFF1B2 !important;
                color: #172440 !important;
                -webkit-text-fill-color: #172440 !important;
                border: 1.5px solid #392C52 !important;
            }}

            .stApp .st-key-source button[kind="secondary"] *,
            .stApp .st-key-record button[kind="secondary"] *,
            .stApp [data-testid="stButtonGroup"] button,
            .stApp [data-testid="stButtonGroup"] button * {{
                color: #172440 !important;
                -webkit-text-fill-color: #172440 !important;
            }}

            .stApp button[aria-pressed="true"],
            .stApp button[aria-pressed="true"] * {{
                background: #ADF2D9 !important;
                color: #211837 !important;
                -webkit-text-fill-color: #211837 !important;
                border-color: #25193C !important;
            }}

            /* Primary button stays high-contrast violet with white text */
            .stApp button[kind="primary"],
            .stApp button[kind="primary"] * {{
                background: #6434E7 !important;
                color: #FFFFFF !important;
                -webkit-text-fill-color: #FFFFFF !important;
            }}
        </style>
        """,
        unsafe_allow_html=True,
    )