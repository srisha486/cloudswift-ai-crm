"""Unified theme styling for CloudSwift AI-CRM across Dark and Light modes."""

from __future__ import annotations

from typing import Dict
import streamlit as st


def get_palette(theme_mode: str) -> Dict[str, str]:
    mode = str(theme_mode).strip().lower()
    if mode == "light":
        return {
            "bg_app": "#f8f6ff",
            "bg_sidebar": "#efeaff",
            "bg_card": "#ffffff",
            "bg_card_alt": "#f3e8ff",
            "bg_input": "#ffffff",
            "bg_table_hdr": "#ede9fe",
            "text_primary": "#1a1625",
            "text_secondary": "#4c3b7a",
            "text_muted": "#6d5d9c",
            "border": "#c4b5fd",
            "border_strong": "#8b5cf6",
            "accent": "#7c3aed",
            "accent_hover": "#6d28d9",
            "highlight_bg": "#fde047",
            "highlight_fg": "#1a1625",
        }

    return {
        "bg_app": "#0f0d1a",
        "bg_sidebar": "#171426",
        "bg_card": "#1e1b2e",
        "bg_card_alt": "#26213b",
        "bg_input": "#171426",
        "bg_table_hdr": "#2b2544",
        "text_primary": "#f5f3ff",
        "text_secondary": "#c4b5fd",
        "text_muted": "#a78bfa",
        "border": "rgba(167, 139, 250, 0.35)",
        "border_strong": "#a78bfa",
        "accent": "#8b5cf6",
        "accent_hover": "#7c3aed",
        "highlight_bg": "#facc15",
        "highlight_fg": "#1a1625",
    }


def apply_unified_theme(theme_mode: str = "Dark") -> None:
    p = get_palette(theme_mode)
    is_light = str(theme_mode).strip().lower() == "light"

    st.markdown(
        f"""
<style>
/* App & Sidebar */
.stApp, [data-testid="stAppViewContainer"], [data-testid="stHeader"] {{
    background-color: {p["bg_app"]} !important;
    color: {p["text_primary"]} !important;
}}
[data-testid="stSidebar"] {{
    background-color: {p["bg_sidebar"]} !important;
    color: {p["text_primary"]} !important;
    min-width: 240px !important;
    max-width: 280px !important;
    border-right: 1px solid {p["border"]} !important;
}}
[data-testid="stSidebar"] * {{
    color: {p["text_primary"]} !important;
}}

/* Typography */
h1, h2, h3, h4, h5, h6, p, label, span, div, .stMarkdown {{
    color: {p["text_primary"]};
}}
.cs-hero-title {{
    font-size: 2.1rem;
    font-weight: 800;
    margin: 0 0 0.4rem 0;
    color: {p["text_primary"]} !important;
}}
.cs-marker-highlight {{
    background-color: {p["highlight_bg"]};
    color: {p["highlight_fg"]} !important;
    padding: 0.05rem 0.45rem;
    border-radius: 6px;
}}

/* Module Cards on Home */
.cs-module-card {{
    background: {p["bg_card"]};
    border: 1px solid {p["border"]};
    border-radius: 14px;
    padding: 1rem 1.15rem;
    box-shadow: {"0 2px 10px rgba(124, 58, 237, 0.07)" if is_light else "0 4px 16px rgba(0, 0, 0, 0.25)"};
}}
.cs-module-header-bar {{
    font-weight: 700;
    font-size: 1.05rem;
    color: {p["accent"]} !important;
    margin-bottom: 0.45rem;
}}

/* Metrics */
[data-testid="stMetric"] {{
    background: {p["bg_card"]} !important;
    border: 1px solid {p["border"]} !important;
    border-radius: 12px !important;
    padding: 0.75rem 1rem !important;
}}
[data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * {{
    color: {p["text_secondary"]} !important;
    font-weight: 600 !important;
}}
[data-testid="stMetricValue"], [data-testid="stMetricValue"] * {{
    color: {p["text_primary"]} !important;
    font-weight: 800 !important;
}}

/* Inputs, Selectboxes, Number Inputs, Expander & Form */
div[data-baseweb="select"] > div,
div[data-baseweb="input"] > div,
input[type="text"],
input[type="number"],
textarea {{
    background-color: {p["bg_input"]} !important;
    color: {p["text_primary"]} !important;
    border-color: {p["border"]} !important;
}}
div[data-baseweb="select"] span,
div[data-baseweb="select"] div,
input::placeholder,
textarea::placeholder {{
    color: {p["text_primary"]} !important;
    opacity: 1 !important;
}}
[data-testid="stExpander"],
[data-testid="stExpander"] details,
[data-testid="stExpander"] summary,
[data-testid="stForm"] {{
    background-color: {p["bg_card"]} !important;
    color: {p["text_primary"]} !important;
    border-color: {p["border"]} !important;
    border-radius: 12px !important;
}}

/* Buttons */
.stButton > button,
.stFormSubmitButton > button {{
    background-color: {p["bg_card"]} !important;
    color: {p["text_primary"]} !important;
    border: 1px solid {p["border_strong"]} !important;
    border-radius: 10px !important;
    font-weight: 600 !important;
}}
.stButton > button:hover,
.stFormSubmitButton > button:hover {{
    background-color: {p["bg_card_alt"]} !important;
    border-color: {p["accent"]} !important;
}}
button[kind="primary"],
.stFormSubmitButton > button[kind="primary"] {{
    background-color: {p["accent"]} !important;
    color: #ffffff !important;
    border-color: {p["accent"]} !important;
}}

/* Dataframe / Table */
[data-testid="stDataFrame"] {{
    border: 1px solid {p["border"]} !important;
    border-radius: 12px !important;
    overflow: hidden !important;
}}
[data-testid="stDataFrame"] [role="columnheader"] {{
    background-color: {p["bg_table_hdr"]} !important;
    color: {p["text_primary"]} !important;
    font-weight: 700 !important;
}}
[data-testid="stDataFrame"] [role="gridcell"] {{
    background-color: {p["bg_card"]} !important;
    color: {p["text_primary"]} !important;
}}
</style>
""",
        unsafe_allow_html=True,
    )


def apply_paste_to_record_contrast_fix(theme_mode: str = "Dark") -> None:
    """Keep Paste-to-Record text and cards readable in both themes."""
    apply_unified_theme(theme_mode)