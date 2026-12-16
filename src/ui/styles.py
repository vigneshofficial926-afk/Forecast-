"""Enterprise styling (clean white background, navy blue accents) for Streamlit."""

import streamlit as st

NAVY_PRIMARY = "#0F2942"
NAVY_SECONDARY = "#1B365D"
ACCENT_BLUE = "#2563EB"
TEAL_FORECAST = "#0284C7"
SLATE_TEXT = "#1E293B"
MUTED_TEXT = "#64748B"
BORDER_COLOR = "#E2E8F0"


def apply_enterprise_theme() -> None:
    """Inject clean white + navy enterprise CSS into Streamlit."""
    st.markdown(
        f"""
        <style>
        /* Main application background */
        .stApp {{
            background-color: #FFFFFF;
            color: {SLATE_TEXT};
        }}

        /* Sidebar styling */
        section[data-testid="stSidebar"] {{
            background-color: {NAVY_PRIMARY};
            border-right: 1px solid {NAVY_SECONDARY};
        }}
        section[data-testid="stSidebar"] * {{
            color: #F8FAFC !important;
        }}
        section[data-testid="stSidebar"] .stRadio label {{
            padding: 0.35rem 0.5rem;
            border-radius: 6px;
        }}
        section[data-testid="stSidebar"] .stRadio label:hover {{
            background-color: {NAVY_SECONDARY};
        }}

        /* Top section headers */
        .enterprise-header {{
            border-bottom: 2px solid {NAVY_PRIMARY};
            padding-bottom: 0.5rem;
            margin-bottom: 1.25rem;
        }}
        .enterprise-header h1 {{
            color: {NAVY_PRIMARY};
            font-size: 1.75rem;
            font-weight: 700;
            margin: 0;
        }}
        .enterprise-header p {{
            color: {MUTED_TEXT};
            font-size: 0.92rem;
            margin: 0.2rem 0 0 0;
        }}

        /* KPI cards */
        .kpi-card {{
            background-color: #FFFFFF;
            border: 1px solid {BORDER_COLOR};
            border-top: 3px solid {NAVY_PRIMARY};
            border-radius: 8px;
            padding: 0.9rem 1rem;
            box-shadow: 0 1px 2px rgba(15, 41, 66, 0.04);
        }}
        .kpi-label {{
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: {MUTED_TEXT};
            margin-bottom: 0.3rem;
        }}
        .kpi-value {{
            font-size: 1.45rem;
            font-weight: 700;
            color: {NAVY_PRIMARY};
            line-height: 1.2;
        }}
        .kpi-sub {{
            font-size: 0.78rem;
            color: {MUTED_TEXT};
            margin-top: 0.25rem;
        }}

        /* Buttons */
        .stButton > button[kind="primary"] {{
            background-color: {NAVY_PRIMARY};
            border-color: {NAVY_PRIMARY};
            color: #FFFFFF;
        }}
        .stButton > button[kind="primary"]:hover {{
            background-color: {NAVY_SECONDARY};
            border-color: {NAVY_SECONDARY};
        }}

        /* Dataframe containers */
        div[data-testid="stDataFrame"] {{
            border: 1px solid {BORDER_COLOR};
            border-radius: 6px;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str) -> None:
    st.markdown(
        f"""
        <div class="enterprise-header">
            <h1>{title}</h1>
            <p>{subtitle}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, subtext: str = "") -> None:
    sub_html = f'<div class="kpi-sub">{subtext}</div>' if subtext else ""
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )
