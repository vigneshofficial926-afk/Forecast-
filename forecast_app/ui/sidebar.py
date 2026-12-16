"""Modern enterprise SaaS vertical-stepper sidebar component and CSS."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

import streamlit as st

from forecast_app import __version__
from forecast_app.config import APP_TITLE, NAV_PAGES
from forecast_app.storage.database import ForecastDatabase

# ---------------------------------------------------------------------------
# Sidebar Custom CSS (separate block for easy theme & palette customization)
# ---------------------------------------------------------------------------
SIDEBAR_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

:root {
    --sb-bg: #0B192E;
    --sb-bg-elevated: #112440;
    --sb-border: rgba(148, 163, 184, 0.16);
    --sb-accent: #14B8A6;        /* Primary Teal Accent (swap to #3B82F6 for electric blue) */
    --sb-accent-soft: rgba(20, 184, 166, 0.14);
    --sb-success: #10B981;       /* Green for Completed */
    --sb-success-soft: rgba(16, 185, 129, 0.16);
    --sb-text: #F8FAFC;
    --sb-text-muted: #94A3B8;
    --sb-text-locked: #64748B;
}

section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, var(--sb-bg) 0%, #091426 100%);
    color: var(--sb-text);
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    border-right: 1px solid var(--sb-border);
    counter-reset: step-counter;
}

section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {
    padding: 16px 16px 24px 16px;
}

/* Enforce consistent 8px spacing scale inside sidebar */
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
    gap: 8px;
}

/* Header card with logo icon, title, subtitle, and MVP badge */
.sb-header {
    display: flex;
    align-items: flex-start;
    gap: 12px;
    padding: 4px 2px 12px 2px;
}

.sb-logo {
    width: 38px;
    height: 38px;
    min-width: 38px;
    border-radius: 10px;
    background: linear-gradient(135deg, var(--sb-accent) 0%, #2563EB 100%);
    display: flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 4px 12px rgba(20, 184, 166, 0.25);
}

.sb-title-wrap {
    display: flex;
    flex-direction: column;
    gap: 4px;
}

.sb-title {
    font-size: 20px;
    font-weight: 600;
    line-height: 1.2;
    color: var(--sb-text);
    margin: 0;
    letter-spacing: -0.01em;
}

.sb-subtitle-row {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
}

.sb-subtitle {
    font-size: 12px;
    font-weight: 400;
    color: var(--sb-text-muted);
    line-height: 1.3;
}

.sb-badge {
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    padding: 2px 8px;
    border-radius: 999px;
    background-color: var(--sb-accent-soft);
    color: #5EEAD4;
    border: 1px solid rgba(20, 184, 166, 0.35);
}

.sb-divider {
    height: 1px;
    background: var(--sb-border);
    margin: 8px 0;
}

/* Single merged Workflow Progress summary */
.sb-progress-card {
    background-color: var(--sb-bg-elevated);
    border: 1px solid var(--sb-border);
    border-radius: 10px;
    padding: 10px 12px;
    margin: 4px 0 8px 0;
}

.sb-progress-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 8px;
}

.sb-progress-label {
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--sb-text-muted);
}

.sb-progress-stat {
    font-size: 12px;
    font-weight: 600;
    color: var(--sb-text);
}

.sb-progress-track {
    width: 100%;
    height: 6px;
    background-color: rgba(148, 163, 184, 0.18);
    border-radius: 999px;
    overflow: hidden;
}

.sb-progress-fill {
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, var(--sb-accent) 0%, var(--sb-success) 100%);
    transition: width 0.25s ease;
}

.sb-nav-heading {
    display: block;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--sb-text-muted);
    padding: 4px 4px 2px 4px;
    margin-bottom: 12px;
}

/* Vertical Stepper Navigation Containers */
[class*="st-key-nav_step_"] {
    position: relative;
    counter-increment: step-counter;
    margin: 0;
}

/* Thin vertical connector line centered on the 24px circle (3px border + 12px pad + 12px radius = 27px -> left: 26px) */
[class*="st-key-nav_step_"]::after {
    content: "";
    position: absolute;
    left: 26px;
    top: 35px;
    bottom: -19px;
    width: 2px;
    background: rgba(148, 163, 184, 0.25);
    z-index: 0;
    pointer-events: none;
}

[class*="st-key-nav_step_"][class*="_complete"]::after {
    background: rgba(16, 185, 129, 0.50);
}

[class*="st-key-nav_step_"][class*="_last"]::after {
    display: none;
}

/* Base Step Button — fixed 44px single-line row, override default/hover/focus/active/disabled backgrounds */
[class*="st-key-nav_step_"] button,
[class*="st-key-nav_step_"] button[kind="secondary"],
[class*="st-key-nav_step_"] button[kind="primary"],
[class*="st-key-nav_step_"] button:focus,
[class*="st-key-nav_step_"] button:focus-visible,
[class*="st-key-nav_step_"] button:active,
[class*="st-key-nav_step_"] button:disabled {
    position: relative;
    z-index: 1;
    width: 100%;
    height: 44px !important;
    min-height: 44px !important;
    max-height: 44px !important;
    display: flex;
    align-items: center;
    justify-content: flex-start;
    gap: 10px;
    padding: 0.55rem 0.75rem !important;
    border-radius: 10px !important;
    border: 1px solid transparent !important;
    border-left: 3px solid transparent !important;
    background: transparent !important;
    background-color: transparent !important;
    box-shadow: none !important;
    outline: none !important;
    text-align: left !important;
    transition: background-color 0.18s ease, border-color 0.18s ease, transform 0.12s ease !important;
}

/* Allow flex children to shrink so text-overflow: ellipsis works cleanly */
[class*="st-key-nav_step_"] button > div,
[class*="st-key-nav_step_"] button div[data-testid="stMarkdownContainer"] {
    min-width: 0 !important;
    flex: 1 1 auto !important;
    overflow: hidden !important;
}

/* Force single-line labels in sidebar stage buttons */
section[data-testid="stSidebar"] .stButton > button p,
[class*="st-key-nav_step_"] button p,
[class*="st-key-nav_step_"] button div[data-testid="stMarkdownContainer"] p {
    white-space: nowrap !important;
    overflow: hidden !important;
    text-overflow: ellipsis !important;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
    font-size: 13px !important;
    font-weight: 500 !important;
    line-height: 1.2 !important;
    color: #cbd5e1 !important;
    margin: 0 !important;
}

/* Hover state for unlocked steps */
[class*="st-key-nav_step_"]:not([class*="_locked"]) button:hover {
    background: rgba(255, 255, 255, 0.08) !important;
    background-color: rgba(255, 255, 255, 0.08) !important;
    border-color: rgba(148, 163, 184, 0.18) !important;
}

[class*="st-key-nav_step_"]:not([class*="_locked"]) button:hover p {
    color: #ffffff !important;
}

/* Compact 24px step indicator circle */
[class*="st-key-nav_step_"] button::before {
    content: counter(step-counter);
    width: 24px;
    height: 24px;
    min-width: 24px;
    flex-shrink: 0;
    border-radius: 999px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 11px;
    font-weight: 600;
    background-color: rgba(148, 163, 184, 0.16);
    color: #cbd5e1;
    border: 1px solid rgba(148, 163, 184, 0.28);
    transition: all 0.18s ease;
}

/* ACTIVE step (type="primary") — compact "Now" pill only */
[class*="st-key-nav_step_"][class*="_active"] button,
[class*="st-key-nav_step_"][class*="_active"] button[kind="primary"],
[class*="st-key-nav_step_"][class*="_active"] button:hover,
[class*="st-key-nav_step_"][class*="_active"] button:focus,
[class*="st-key-nav_step_"][class*="_active"] button:active {
    background: var(--sb-accent-soft) !important;
    background-color: var(--sb-accent-soft) !important;
    border: 1px solid rgba(20, 184, 166, 0.30) !important;
    border-left: 3px solid var(--sb-accent) !important;
}

[class*="st-key-nav_step_"][class*="_active"] button p {
    font-weight: 600 !important;
    color: #ffffff !important;
}

[class*="st-key-nav_step_"][class*="_active"] button::before {
    background-color: var(--sb-accent);
    color: #062825;
    border-color: var(--sb-accent);
}

[class*="st-key-nav_step_"][class*="_active"] button::after {
    content: "Now";
    margin-left: auto;
    flex-shrink: 0;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.03em;
    padding: 2px 7px;
    border-radius: 999px;
    background-color: rgba(20, 184, 166, 0.22);
    color: #5eead4;
    white-space: nowrap;
}

/* COMPLETE step (status shown via green check circle only) */
[class*="st-key-nav_step_"][class*="_complete"] button p {
    color: #cbd5e1 !important;
}

[class*="st-key-nav_step_"][class*="_complete"] button::before {
    content: "✓";
    background-color: var(--sb-success);
    color: #ffffff;
    border-color: var(--sb-success);
}

/* LOCKED step (status shown via muted lock circle only) */
[class*="st-key-nav_step_"][class*="_locked"] button,
[class*="st-key-nav_step_"][class*="_locked"] button:disabled {
    background: transparent !important;
    background-color: transparent !important;
    opacity: 0.72;
    cursor: not-allowed !important;
}

[class*="st-key-nav_step_"][class*="_locked"] button p {
    color: var(--sb-text-locked) !important;
}

[class*="st-key-nav_step_"][class*="_locked"] button::before {
    content: "🔒";
    font-size: 11px;
    background-color: rgba(100, 116, 139, 0.14);
    border-color: rgba(100, 116, 139, 0.24);
    color: var(--sb-text-locked);
}

/* Sidebar Footer */
.sb-footer-meta {
    background-color: var(--sb-bg-elevated);
    border: 1px solid var(--sb-border);
    border-radius: 10px;
    padding: 10px 12px;
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin-bottom: 8px;
}

.sb-meta-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 12px;
    line-height: 1.3;
}

.sb-meta-key {
    color: var(--sb-text-muted);
}

.sb-meta-val {
    color: var(--sb-text);
    font-weight: 500;
}

.st-key-sidebar_reset_btn button {
    width: 100%;
    border-radius: 8px !important;
    border: 1px solid rgba(248, 113, 113, 0.30) !important;
    background-color: rgba(239, 68, 68, 0.10) !important;
    color: #FCA5A5 !important;
    font-size: 13px !important;
    font-weight: 500 !important;
    padding: 8px 12px !important;
    transition: all 0.18s ease !important;
}

.st-key-sidebar_reset_btn button:hover {
    background-color: rgba(239, 68, 68, 0.22) !important;
    border-color: rgba(248, 113, 113, 0.55) !important;
    color: #FFFFFF !important;
}
</style>
"""


# ---------------------------------------------------------------------------
# Stage Definitions Builder (single list of dicts: name, icon, status)
# ---------------------------------------------------------------------------
def build_stage_definitions(
    current_stage: str,
    completed_map: Dict[str, bool],
    unlocked_map: Dict[str, bool],
) -> List[Dict[str, str]]:
    """Return ordered list of stage dicts with name, icon, and computed status."""
    stage_meta = [
        {"name": "Actuals Analysis", "icon": "📊"},
        {"name": "Data Validation", "icon": "🛡️"},
        {"name": "Forecast Configuration", "icon": "⚙️"},
        {"name": "Forecast Results", "icon": "📈"},
    ]
    stages: List[Dict[str, str]] = []
    for item in stage_meta:
        name = item["name"]
        if name == current_stage:
            status = "Active"
        elif completed_map.get(name, False):
            status = "Complete"
        elif unlocked_map.get(name, False):
            status = "Ready"
        else:
            status = "Locked"
        stages.append({"name": name, "icon": item["icon"], "status": status})
    return stages


def _sync_stage_state() -> str:
    """Keep st.session_state['current_stage'] and existing 'active_page' synchronized."""
    if "current_stage" not in st.session_state or st.session_state["current_stage"] not in NAV_PAGES:
        st.session_state["current_stage"] = NAV_PAGES[0]

    # Honor downstream page buttons that update st.session_state['active_page']
    active_page = st.session_state.get("active_page")
    last_synced = st.session_state.get("_last_synced_stage")
    if active_page in NAV_PAGES and active_page != last_synced:
        st.session_state["current_stage"] = active_page

    current_stage = st.session_state["current_stage"]
    st.session_state["active_page"] = current_stage
    st.session_state["_last_synced_stage"] = current_stage
    return current_stage


def _track_last_refresh() -> str:
    """Update last data refresh timestamp whenever session data or forecast run changes."""
    agg_df = st.session_state.get("aggregated_df")
    val_res = st.session_state.get("validation_result")
    run_out = st.session_state.get("run_output")
    sig = (
        len(agg_df) if agg_df is not None else 0,
        val_res.valid_rows if val_res is not None else 0,
        run_out.run_id if run_out is not None else "",
    )
    if sig != st.session_state.get("_sidebar_refresh_sig"):
        st.session_state["_sidebar_refresh_sig"] = sig
        if sig != (0, 0, ""):
            st.session_state["last_data_refresh"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    return st.session_state.get("last_data_refresh", "Not loaded")


def _reset_workflow_state() -> None:
    """Clear uploaded data, validation, and forecast results while preserving DB history."""
    keys_to_clear = [
        "raw_df",
        "uploaded_filename",
        "uploaded_file_sig",
        "column_mapping",
        "mapped_df",
        "working_mapped_df",
        "validation_result",
        "aggregated_df",
        "filtered_historical_df",
        "run_output",
        "loaded_config",
        "last_data_refresh",
        "_sidebar_refresh_sig",
        "pivot_drill_level",
        "pivot_drill_filter_col",
        "pivot_drill_filter_val",
    ]
    for key in keys_to_clear:
        st.session_state.pop(key, None)
    st.session_state["current_stage"] = NAV_PAGES[0]
    st.session_state["active_page"] = NAV_PAGES[0]
    st.session_state["_last_synced_stage"] = NAV_PAGES[0]


def render_enterprise_sidebar(
    db: ForecastDatabase,
    completed_map: Dict[str, bool],
    unlocked_map: Dict[str, bool],
) -> str:
    """
    Render the modern enterprise SaaS vertical-stepper sidebar and return the active stage name.
    """
    st.markdown(SIDEBAR_CSS, unsafe_allow_html=True)

    current_stage = _sync_stage_state()
    stages = build_stage_definitions(current_stage, completed_map, unlocked_map)
    last_refresh = _track_last_refresh()

    ready_count = sum(1 for v in completed_map.values() if v)
    total_count = len(stages)
    pct = int(round((ready_count / total_count) * 100)) if total_count else 0

    with st.sidebar:
        # 1. Brand Header with logo icon, title, subtitle & MVP badge
        st.markdown(
            f"""
            <div class="sb-header">
                <div class="sb-logo" aria-hidden="true">
                    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M3 3v18h18"/>
                        <path d="M7 14l4-4 4 3 5-6"/>
                    </svg>
                </div>
                <div class="sb-title-wrap">
                    <div class="sb-title">{APP_TITLE}</div>
                    <div class="sb-subtitle-row">
                        <span class="sb-subtitle">Enterprise Demand Planning</span>
                        <span class="sb-badge">MVP</span>
                    </div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # 2. Single Unified Workflow Progress Bar
        st.markdown(
            f"""
            <div class="sb-progress-card">
                <div class="sb-progress-top">
                    <span class="sb-progress-label">Workflow Progress</span>
                    <span class="sb-progress-stat">{ready_count} of {total_count} stages · {pct}%</span>
                </div>
                <div class="sb-progress-track">
                    <div class="sb-progress-fill" style="width: {pct}%;"></div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.markdown('<div class="sb-nav-heading">Planning Stages</div>', unsafe_allow_html=True)

        # 3. Custom Vertical Stepper Navigation
        for idx, stage in enumerate(stages, start=1):
            is_last = idx == len(stages)
            status = stage["status"]
            status_slug = status.lower()
            suffix = "_last" if is_last else ""
            container_key = f"nav_step_{idx}_{status_slug}{suffix}"
            is_locked = status == "Locked"
            is_active = status == "Active"
            btn_type = "primary" if is_active else "secondary"
            tooltip = f"{stage['name']} — Complete previous stage to unlock" if is_locked else stage["name"]

            with st.container(key=container_key):
                if st.button(
                    stage["name"],
                    key=f"sidebar_stage_btn_{idx}",
                    type=btn_type,
                    disabled=is_locked,
                    width="stretch",
                    help=tooltip,
                ):
                    st.session_state["current_stage"] = stage["name"]
                    st.session_state["active_page"] = stage["name"]
                    st.session_state["_last_synced_stage"] = stage["name"]
                    st.rerun()

        st.markdown('<div class="sb-divider"></div>', unsafe_allow_html=True)

        # 4. Footer Area: version, last data refresh time, and Reset workflow button
        agg_df = st.session_state.get("aggregated_df")
        series_info = f"{agg_df['Series Key'].nunique()} series" if (agg_df is not None and not agg_df.empty) else "None"
        st.markdown(
            f"""
            <div class="sb-footer-meta">
                <div class="sb-meta-row">
                    <span class="sb-meta-key">Version</span>
                    <span class="sb-meta-val">v{__version__}</span>
                </div>
                <div class="sb-meta-row">
                    <span class="sb-meta-key">Last Refresh</span>
                    <span class="sb-meta-val">{last_refresh}</span>
                </div>
                <div class="sb-meta-row">
                    <span class="sb-meta-key">Active Scope</span>
                    <span class="sb-meta-val">{series_info}</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if st.button(
            "Reset workflow",
            key="sidebar_reset_btn",
            width="stretch",
            help="Clear current uploaded data and reset to Stage 1 (saved SQLite snapshots remain intact).",
        ):
            _reset_workflow_state()
            st.rerun()

    return st.session_state["current_stage"]
