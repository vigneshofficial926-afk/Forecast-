"""Enterprise white-and-navy styling helpers for the Streamlit application."""

from __future__ import annotations

import streamlit as st

from forecast_app.config import (
    ACCENT_BLUE,
    BORDER_COLOR,
    MUTED_TEXT,
    NAVY_PRIMARY,
    NAVY_SECONDARY,
    SLATE_TEXT,
    SURFACE_BG,
    WHITE_BG,
)


def apply_enterprise_theme() -> None:
    """Inject clean white-background, navy-accent enterprise CSS."""
    st.markdown(
        f"""
        <style>
        .stApp {{
            background-color: {SURFACE_BG};
            color: {SLATE_TEXT};
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        }}
        .app-header {{
            border-bottom: 1px solid {BORDER_COLOR};
            padding-bottom: 0.75rem;
            margin-bottom: 1.25rem;
        }}
        .app-header h1 {{
            color: {NAVY_PRIMARY};
            font-size: 28px;
            font-weight: 700;
            margin: 0;
        }}
        .app-header p {{
            color: {MUTED_TEXT};
            font-size: 0.92rem;
            margin: 0.25rem 0 0 0;
        }}
        .kpi-card {{
            background-color: {SURFACE_BG};
            border: 1px solid {BORDER_COLOR};
            border-top: 3px solid {NAVY_SECONDARY};
            border-radius: 8px;
            padding: 0.9rem 1rem;
            margin-bottom: 0.75rem;
        }}
        .kpi-label {{
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: {MUTED_TEXT};
            margin-bottom: 0.25rem;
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
            margin-top: 0.2rem;
        }}
        .section-title {{
            color: {NAVY_PRIMARY};
            font-size: 1.1rem;
            font-weight: 700;
            margin-top: 0.75rem;
            margin-bottom: 0.5rem;
            border-left: 4px solid {ACCENT_BLUE};
            padding-left: 0.6rem;
        }}
        .stepper-wrap {{
            display: flex;
            gap: 0.5rem;
            margin-bottom: 1rem;
            flex-wrap: wrap;
        }}
        .step-pill {{
            flex: 1;
            min-width: 150px;
            padding: 0.45rem 0.75rem;
            border-radius: 6px;
            border: 1px solid {BORDER_COLOR};
            background-color: {SURFACE_BG};
            font-size: 0.80rem;
            color: {MUTED_TEXT};
            display: flex;
            align-items: center;
            justify-content: space-between;
        }}
        .step-pill.active {{
            border-color: {NAVY_PRIMARY};
            background-color: #EFF6FF;
            color: {NAVY_PRIMARY};
            font-weight: 700;
        }}
        .step-pill.done {{
            border-color: #99F6E4;
            background-color: #F0FDFA;
            color: #0F766E;
            font-weight: 600;
        }}
        div[data-testid="stDataFrame"] {{
            border: 1px solid {BORDER_COLOR};
            border-radius: 6px;
        }}
        .stButton > button[kind="primary"] {{
            background-color: {NAVY_PRIMARY};
            border-color: {NAVY_PRIMARY};
            color: #FFFFFF;
        }}
        .stButton > button[kind="primary"]:hover {{
            background-color: {NAVY_SECONDARY};
            border-color: {NAVY_SECONDARY};
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str) -> None:
    """Render a consistent enterprise header banner."""
    st.markdown(
        f"""
        <div class="app-header">
            <h1>{title}</h1>
            <p>{subtitle}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(label: str, value: str, subtext: str = "") -> None:
    """Render a bordered KPI card with navy top accent."""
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


def render_section_title(title: str) -> None:
    """Render a navy section subheader."""
    st.markdown(f'<div class="section-title">{title}</div>', unsafe_allow_html=True)


def render_workflow_stepper(
    pages: list[str],
    active_page: str,
    completed_map: dict[str, bool],
) -> None:
    """Render a compact 5-stage enterprise workflow progress bar."""
    pills = []
    for idx, name in enumerate(pages, start=1):
        is_active = name == active_page
        is_done = completed_map.get(name, False)
        cls = "step-pill active" if is_active else ("step-pill done" if is_done else "step-pill")
        badge = "● Active" if is_active else ("✓ Ready" if is_done else "○ Pending")
        pills.append(f'<div class="{cls}"><span>{idx}. {name}</span><span>{badge}</span></div>')
    st.markdown(f'<div class="stepper-wrap">{"".join(pills)}</div>', unsafe_allow_html=True)
