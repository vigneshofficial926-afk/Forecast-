"""Enterprise white-and-navy styling helpers for the Streamlit application."""

from __future__ import annotations

import streamlit as st

from forecast_app.config import (
    ACCENT_BLUE,
    BORDER_COLOR,
    ENABLE_MOTION,
    MUTED_TEXT,
    NAVY_PRIMARY,
    NAVY_SECONDARY,
    SLATE_TEXT,
    SURFACE_BG,
    WHITE_BG,
)

# ---------------------------------------------------------------------------
# Reusable CSS Motion System (pure CSS, GPU transform/opacity only, ~180 lines)
# ---------------------------------------------------------------------------
MOTION_CSS = """
<style>
/* === Motion system === */
:root {
    --motion: 1;
    --ease: cubic-bezier(0.22, 1, 0.36, 1);
    --dur-fast: 150ms;
    --dur-med: 250ms;
    --dur-chart: 300ms;
}

@keyframes fcFadeUp {
    from { opacity: 0; transform: translateY(8px); }
    to { opacity: 1; transform: translateY(0); }
}
@keyframes fcFadeIn {
    from { opacity: 0; }
    to { opacity: 1; }
}
@keyframes fcScaleIn {
    from { opacity: 0; transform: scale(0.6); }
    to { opacity: 1; transform: scale(1); }
}
@keyframes fcBarScaleY {
    from { opacity: 0; transform: scaleY(0); }
    to { opacity: 1; transform: scaleY(1); }
}
@keyframes fcShake {
    0%, 100% { transform: translateX(0); }
    25% { transform: translateX(-3px); }
    75% { transform: translateX(3px); }
}
@keyframes fcSlideDownFade {
    from { opacity: 0; transform: translateY(-6px); }
    to { opacity: 1; transform: translateY(0); }
}
@keyframes fcToastIn {
    from { opacity: 0; transform: translateX(14px); }
    to { opacity: 1; transform: translateX(0); }
}
@keyframes fcShimmer {
    0% { background-position: -200% 0; }
    100% { background-position: 200% 0; }
}
@keyframes fcPulse {
    0%, 100% { opacity: 0.65; }
    50% { opacity: 1; }
}

@media (prefers-reduced-motion: no-preference) {
    /* 1. Page & stage transitions + capped stagger (steps 1..6 by 40ms) */
    [data-testid="stMainBlockContainer"] {
        animation: fcFadeUp var(--dur-med) var(--ease) both;
    }
    [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] > :is(.element-container, [data-testid="stElementContainer"]):nth-child(-n+6) {
        animation: fcFadeUp var(--dur-med) var(--ease) backwards;
    }
    [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] > :is(.element-container, [data-testid="stElementContainer"]):nth-child(1) { animation-delay: 0ms; }
    [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] > :is(.element-container, [data-testid="stElementContainer"]):nth-child(2) { animation-delay: 40ms; }
    [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] > :is(.element-container, [data-testid="stElementContainer"]):nth-child(3) { animation-delay: 80ms; }
    [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] > :is(.element-container, [data-testid="stElementContainer"]):nth-child(4) { animation-delay: 120ms; }
    [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] > :is(.element-container, [data-testid="stElementContainer"]):nth-child(5) { animation-delay: 160ms; }
    [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] > :is(.element-container, [data-testid="stElementContainer"]):nth-child(6) { animation-delay: 200ms; }

    /* 2. Sidebar navigation */
    section[data-testid="stSidebar"] [class*="st-key-nav_step_"]:not([class*="_locked"]) button {
        transition: background-color var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease), transform var(--dur-fast) var(--ease) !important;
    }
    section[data-testid="stSidebar"] [class*="st-key-nav_step_"]:not([class*="_locked"]) button:hover {
        transform: translateX(2px);
    }
    section[data-testid="stSidebar"] [class*="st-key-nav_step_"][class*="_active"] button {
        position: relative;
        transform-origin: center left;
        animation: fcFadeIn var(--dur-med) var(--ease) both;
    }
    section[data-testid="stSidebar"] [class*="st-key-nav_step_"][class*="_active"] button::after {
        content: "";
        position: absolute;
        left: -3px;
        top: 6px;
        bottom: 6px;
        width: 3px;
        border-radius: 2px;
        background: #14B8A6;
        transform-origin: center;
        animation: fcBarScaleY var(--dur-med) var(--ease) both;
    }
    section[data-testid="stSidebar"] [class*="st-key-nav_step_"][class*="_complete"] button::before {
        animation: fcScaleIn 200ms var(--ease) both;
    }
    section[data-testid="stSidebar"] [class*="st-key-nav_step_"][class*="_locked"] button:active {
        animation: fcShake 200ms var(--ease);
    }
    section[data-testid="stSidebar"] .sb-progress-fill {
        transition: width 600ms var(--ease) !important;
    }

    /* 3. Cards, KPI tiles & expanders */
    .kpi-card, .act-kpi {
        animation: fcFadeUp var(--dur-med) var(--ease) both;
        transition: transform 200ms var(--ease), box-shadow 200ms var(--ease);
    }
    .kpi-card:hover, .act-kpi:hover {
        transform: translateY(-2px);
        box-shadow: 0 8px 20px rgba(15, 42, 74, 0.08);
    }
    .kpi-value, .act-kpi-val {
        animation: fcFadeIn 220ms var(--ease) both;
    }
    [data-testid="stExpander"] summary svg {
        transition: transform 200ms var(--ease);
    }
    [data-testid="stExpander"] details[open] [data-testid="stExpanderDetails"] {
        animation: fcFadeIn var(--dur-fast) var(--ease) both;
    }

    /* 4. Buttons & inputs */
    .stButton > button {
        transition: transform 100ms var(--ease), filter var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease) !important;
    }
    .stButton > button:hover {
        filter: brightness(1.03);
    }
    .stButton > button:active {
        transform: scale(0.98) !important;
    }
    .stButton > button[kind="primary"]:hover {
        box-shadow: 0 4px 14px rgba(15, 42, 74, 0.25) !important;
    }
    [data-baseweb="select"] > div,
    [data-baseweb="input"] > div,
    [data-testid="stNumberInput"] > div > div {
        transition: box-shadow var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease);
    }

    /* 5. Tabs */
    [data-testid="stTabs"] [data-baseweb="tab-highlight"] {
        transition: transform var(--dur-fast) var(--ease), width var(--dur-fast) var(--ease) !important;
    }
    [data-testid="stTabs"] [role="tabpanel"] {
        animation: fcFadeIn var(--dur-fast) var(--ease) both;
    }

    /* 6. Charts & tables (outer container mount only — zero row overhead on large tables) */
    [data-testid="stPlotlyChart"] {
        animation: fcFadeIn var(--dur-chart) var(--ease) both;
    }
    [data-testid="stDataFrame"] {
        animation: fcFadeIn 220ms var(--ease) both;
    }
    .wb-table tbody tr {
        transition: background-color 120ms var(--ease);
    }

    /* 7. Upload, shimmer progress & skeleton states */
    [data-testid="stFileUploaderDropzone"] {
        transition: border-color 180ms var(--ease), background-color 180ms var(--ease), transform 180ms var(--ease);
    }
    [data-testid="stFileUploaderDropzone"] svg {
        transition: transform 180ms var(--ease);
    }
    [data-testid="stFileUploaderDropzone"]:hover svg {
        transform: translateY(-2px);
    }
    .fc-progress-shimmer,
    [data-testid="stProgress"] [role="progressbar"] > div {
        background-image: linear-gradient(90deg, rgba(20,184,166,0.9) 0%, rgba(94,234,212,1) 50%, rgba(20,184,166,0.9) 100%);
        background-size: 200% 100%;
        animation: fcShimmer 1.2s linear infinite;
    }
    .fc-skeleton {
        animation: fcPulse 1.4s ease-in-out infinite;
    }

    /* 8. Alerts & Toasts */
    [data-testid="stAlert"] {
        animation: fcSlideDownFade 200ms var(--ease) both;
    }
    [data-testid="stToast"] {
        animation: fcToastIn 200ms var(--ease) both;
    }
}

@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
        animation: none !important;
        transition: none !important;
    }
}
</style>
"""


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
    if ENABLE_MOTION:
        st.markdown(MOTION_CSS, unsafe_allow_html=True)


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
