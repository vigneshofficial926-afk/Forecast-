"""Stage 1 UI: Enterprise Actuals Analysis workspace (Empty State + Loaded Analytics)."""

from __future__ import annotations

from typing import Dict, Optional, Tuple

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from forecast_app.data.aggregator import aggregate_by_granularity, aggregate_historical_data, filter_historical_data
from forecast_app.data.loader import (
    apply_column_mapping,
    detect_columns,
    detect_planning_frequency,
    get_excel_sheet_names,
    load_uploaded_file,
)
from forecast_app.data.validator import ValidationResult, validate_mapped_data
from forecast_app.services.pivot_service import build_actuals_pivot, export_pivot_to_excel, prepare_pivot_source

# ---------------------------------------------------------------------------
# Stage 1 Custom CSS (Visual System: #f8fafc canvas, #0f2a4a navy, #14b8a6 teal)
# ---------------------------------------------------------------------------
ACTUALS_PAGE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

:root {
    --act-bg: #f8fafc;
    --act-card: #ffffff;
    --act-border: #e2e8f0;
    --act-navy: #0f2a4a;
    --act-teal: #14b8a6;
    --act-text: #1e293b;
    --act-muted: #64748b;
    --act-green-bg: #ecfdf5;
    --act-green-fg: #047857;
    --act-amber-bg: #fffbeb;
    --act-amber-fg: #b45309;
    --act-red-bg: #fef2f2;
    --act-red-fg: #b91c1c;
}

.act-header {
    padding-bottom: 14px;
    margin-bottom: 24px;
    border-bottom: 1px solid var(--act-border);
    font-family: 'Inter', sans-serif;
}

.act-header-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    margin-bottom: 4px;
}

.act-title {
    font-size: 28px;
    font-weight: 700;
    color: var(--act-navy);
    line-height: 1.2;
    margin: 0;
    letter-spacing: -0.02em;
}

.act-subtitle {
    font-size: 14px;
    font-weight: 400;
    color: var(--act-muted);
    margin: 0;
}

.act-status-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 5px 12px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    white-space: nowrap;
}

.act-status-not-started {
    background: #f1f5f9;
    color: #475569;
    border: 1px solid #cbd5e1;
}

.act-status-loaded {
    background: var(--act-amber-bg);
    color: var(--act-amber-fg);
    border: 1px solid #fde68a;
}

.act-status-mapped {
    background: var(--act-green-bg);
    color: var(--act-green-fg);
    border: 1px solid #a7f3d0;
}

.act-card {
    background: var(--act-card);
    border: 1px solid var(--act-border);
    border-radius: 12px;
    padding: 20px 24px;
    box-shadow: 0 1px 3px rgba(15, 42, 74, 0.06);
    margin-bottom: 16px;
}

.act-section-title {
    font-size: 18px;
    font-weight: 600;
    color: var(--act-navy);
    margin: 0 0 10px 0;
}

.act-caption {
    font-size: 12px;
    color: var(--act-muted);
    margin: 0;
}

/* Centered single-focus Upload Historical Sales card */
[class*="st-key-upload_focal_card"] {
    max-width: 860px;
    margin: 0 auto;
    background: var(--act-card);
    border: 1px solid var(--act-border);
    border-radius: 12px;
    padding: 24px;
    box-shadow: 0 1px 3px rgba(15, 42, 74, 0.06);
}

[class*="st-key-upload_focal_card"] [data-testid="stFileUploaderDropzone"] {
    min-height: 200px;
    background: #f8fafc;
    border: 1.5px dashed #94a3b8;
    border-radius: 10px;
    padding: 24px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    gap: 10px;
    transition: border-color 0.18s ease, background-color 0.18s ease;
}

[class*="st-key-upload_focal_card"] [data-testid="stFileUploaderDropzone"]:hover {
    border-color: var(--act-teal);
    background: rgba(20, 184, 166, 0.05);
}

[class*="st-key-upload_focal_card"] [data-testid="stFileUploaderDropzoneInstructions"] {
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
}

[class*="st-key-upload_focal_card"] [data-testid="stFileUploaderDropzoneInstructions"] small {
    display: none;
}

[class*="st-key-upload_focal_card"] [data-testid="stFileUploaderDropzoneInstructions"]::after {
    content: "CSV, XLSX · up to 200MB";
    font-size: 12px;
    font-weight: 500;
    color: var(--act-muted);
    display: block;
    margin-top: 4px;
}

/* Compact Data Summary Strip */
.act-summary-strip {
    background: var(--act-card);
    border: 1px solid var(--act-border);
    border-left: 4px solid var(--act-teal);
    border-radius: 12px;
    padding: 14px 20px;
    box-shadow: 0 1px 3px rgba(15, 42, 74, 0.05);
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 24px;
    margin-bottom: 12px;
}

.act-summary-item {
    display: flex;
    flex-direction: column;
    gap: 2px;
}

.act-summary-lbl {
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--act-muted);
}

.act-summary-val {
    font-size: 14px;
    font-weight: 600;
    color: var(--act-navy);
}

/* Sticky Filter Bar */
.st-key-sticky_filter_bar {
    position: sticky;
    top: 0;
    z-index: 20;
    background: var(--act-card);
    border: 1px solid var(--act-border);
    border-radius: 12px;
    padding: 14px 18px 8px 18px;
    box-shadow: 0 2px 6px rgba(15, 42, 74, 0.06);
    margin-bottom: 16px;
}

/* KPI Card */
.act-kpi {
    background: var(--act-card);
    border: 1px solid var(--act-border);
    border-radius: 12px;
    padding: 16px 18px;
    box-shadow: 0 1px 3px rgba(15, 42, 74, 0.05);
    margin-bottom: 14px;
}

.act-kpi-lbl {
    font-size: 12px;
    font-weight: 600;
    color: var(--act-muted);
    margin-bottom: 6px;
}

.act-kpi-val {
    font-size: 22px;
    font-weight: 700;
    color: var(--act-navy);
    line-height: 1.2;
}

.act-kpi-delta {
    font-size: 12px;
    font-weight: 600;
    margin-top: 4px;
}

.act-delta-up { color: var(--act-green-fg); }
.act-delta-down { color: var(--act-red-fg); }
.act-delta-neutral { color: var(--act-muted); }

/* Clean Tabs Styling */
div[data-testid="stTabs"] button[role="tab"] {
    font-family: 'Inter', sans-serif;
    font-size: 14px;
    font-weight: 600;
    color: var(--act-muted);
}

div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
    color: var(--act-navy);
    border-bottom-color: var(--act-teal);
}

/* Segmented Granularity Toggle above Actual Sales Trend chart */
[class*="st-key-trend_gran_pills"] {
    background: #f1f5f9;
    border: 1px solid var(--act-border);
    border-radius: 10px;
    padding: 3px;
    width: fit-content;
    margin-left: auto;
}

[class*="st-key-trend_gran_pills"] button {
    border-radius: 8px !important;
    padding: 4px 10px !important;
    min-height: 32px !important;
    font-family: 'Inter', sans-serif !important;
    font-size: 12px !important;
    font-weight: 600 !important;
    border: 1px solid transparent !important;
    box-shadow: none !important;
    transition: all 0.15s ease !important;
}

[class*="st-key-trend_gran_pills"] button[kind="primary"] {
    background: #ffffff !important;
    color: var(--act-navy) !important;
    border-color: var(--act-border) !important;
    box-shadow: 0 1px 2px rgba(15, 42, 74, 0.08) !important;
}

[class*="st-key-trend_gran_pills"] button[kind="primary"] p {
    color: var(--act-navy) !important;
    font-weight: 600 !important;
}

[class*="st-key-trend_gran_pills"] button[kind="secondary"] {
    background: transparent !important;
    color: var(--act-muted) !important;
}

[class*="st-key-trend_gran_pills"] button[kind="secondary"] p {
    color: var(--act-muted) !important;
    font-weight: 500 !important;
}

[class*="st-key-trend_gran_pills"] button[kind="secondary"]:not(:disabled):hover p {
    color: var(--act-navy) !important;
}

[class*="st-key-trend_gran_pills"] button:disabled {
    opacity: 0.48 !important;
    cursor: not-allowed !important;
}
</style>
"""

PLOTLY_PALETTE = ["#0f2a4a", "#14b8a6", "#2563eb", "#0284c7", "#0d9488", "#475569", "#334155", "#0ea5e9"]


# ---------------------------------------------------------------------------
# Cached Data Helpers
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def _cached_aggregate_granularity(cleaned_df: pd.DataFrame, granularity: str) -> pd.DataFrame:
    """Aggregate cleaned transactions to Daily, Weekly, or Monthly granularity."""
    return aggregate_by_granularity(cleaned_df, granularity)


@st.cache_data(show_spinner=False)
def _cached_trend_resample(df: pd.DataFrame, date_col: str, freq_code: str) -> pd.DataFrame:
    """Resample actual sales quantity by Day ('D'), Month ('MS'), or Year ('YS')."""
    if df is None or df.empty:
        return pd.DataFrame(columns=[date_col, "Actual Quantity"])
    work = df[[date_col, "Actual Quantity"]].copy()
    work[date_col] = pd.to_datetime(work[date_col])
    resampled = (
        work.groupby(pd.Grouper(key=date_col, freq=freq_code))
        .sum(numeric_only=True)
        .reset_index()
        .sort_values(date_col)
    )
    return resampled


def _apply_mapping_and_prepare(raw_df: pd.DataFrame, mapping: Dict[str, Optional[str]], frequency: str) -> None:
    mapped_df = apply_column_mapping(raw_df, mapping)
    val_freq = "Weekly" if frequency == "Daily" else frequency
    val_res = validate_mapped_data(mapped_df, frequency=val_freq)
    agg_df = _cached_aggregate_granularity(val_res.cleaned_df, frequency)

    st.session_state["column_mapping"] = mapping
    st.session_state["planning_frequency"] = frequency
    st.session_state["mapped_df"] = mapped_df
    st.session_state["working_mapped_df"] = mapped_df.copy()
    st.session_state["validation_result"] = val_res
    st.session_state["aggregated_df"] = agg_df
    st.session_state["filtered_historical_df"] = None
    st.session_state["run_output"] = None


def _clear_actuals_data() -> None:
    for key in [
        "raw_df",
        "uploaded_filename",
        "column_mapping",
        "mapped_df",
        "working_mapped_df",
        "validation_result",
        "aggregated_df",
        "filtered_historical_df",
        "run_output",
        "trend_chart_level",
    ]:
        st.session_state.pop(key, None)


def _is_mapping_complete() -> bool:
    mapping = st.session_state.get("column_mapping") or {}
    agg_df = st.session_state.get("aggregated_df")
    req_ok = all(bool(mapping.get(k)) for k in ("Date", "Product ID", "Actual Sales Quantity"))
    return req_ok and agg_df is not None and not agg_df.empty


def _compute_status_label() -> Tuple[str, str]:
    raw_df = st.session_state.get("raw_df")
    if raw_df is None or raw_df.empty:
        return "Not started", "act-status-not-started"
    if _is_mapping_complete():
        return "Mapped", "act-status-mapped"
    return "Data loaded", "act-status-loaded"


def _plotly_layout(fig: go.Figure, title: str, yaxis_title: str = "Quantity") -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(family="Inter, sans-serif", size=16, color="#0f2a4a")),
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        font=dict(family="Inter, sans-serif", size=12, color="#334155"),
        xaxis=dict(gridcolor="#f1f5f9", linecolor="#e2e8f0", showgrid=True, zeroline=False),
        yaxis=dict(title=yaxis_title, gridcolor="#f1f5f9", linecolor="#e2e8f0", showgrid=True, zeroline=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1.0),
        margin=dict(l=44, r=20, t=54, b=40),
        hovermode="x unified",
    )
    return fig


# ---------------------------------------------------------------------------
# Modular Section Renderers
# ---------------------------------------------------------------------------
def render_header() -> None:
    """Render Stage 1 header with title + right-aligned status pill on one row, and subtitle below."""
    status_text, status_cls = _compute_status_label()
    dot = "●" if status_text == "Mapped" else ("◐" if status_text == "Data loaded" else "○")
    st.markdown(
        f"""
        <div class="act-header">
            <div class="act-header-top">
                <h1 class="act-title">Stage 1 · Actuals Analysis</h1>
                <span class="act-status-pill {status_cls}">{dot} {status_text}</span>
            </div>
            <p class="act-subtitle">Upload historical sales actuals, verify column mappings, and inspect demand trends before validation.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state() -> None:
    """Render State 1 (No Data Loaded): single centered Upload Historical Sales card."""
    with st.container(key="upload_focal_card"):
        st.markdown('<div class="act-section-title">Upload Historical Sales</div>', unsafe_allow_html=True)
        st.markdown(
            '<p class="act-caption" style="margin-bottom: 14px;">'
            "Drop your historical sales file below to inspect demand trends and proceed to validation.</p>",
            unsafe_allow_html=True,
        )
        uploaded_file = st.file_uploader(
            "Upload Historical Sales",
            type=["csv", "xlsx"],
            label_visibility="collapsed",
            key="empty_state_uploader",
        )
        if uploaded_file is not None:
            sheet_name: Optional[str] = None
            if uploaded_file.name.lower().endswith(".xlsx"):
                sheets = get_excel_sheet_names(uploaded_file)
                sheet_name = (
                    st.selectbox("Select Worksheet", options=sheets, index=0)
                    if len(sheets) > 1
                    else (sheets[0] if sheets else None)
                )
            try:
                raw_df = load_uploaded_file(uploaded_file, filename=uploaded_file.name, sheet_name=sheet_name)
            except Exception as exc:
                st.error(f"Could not load uploaded file: {exc}")
                return

            detected = detect_columns(raw_df)
            missing_labels = [
                label
                for key, label in (
                    ("date", "Date"),
                    ("product_id", "Product ID"),
                    ("quantity", "Quantity"),
                )
                if not detected.get(key)
            ]
            if missing_labels:
                st.error(
                    f"Could not automatically detect required column(s): {', '.join(missing_labels)}. "
                    f"Columns found in file: {', '.join(map(str, raw_df.columns))}."
                )
                return

            mapping: Dict[str, Optional[str]] = {
                "Date": detected["date"],
                "Product ID": detected["product_id"],
                "Product Description": detected["product_desc"],
                "Location ID": detected["location_id"],
                "Actual Sales Quantity": detected["quantity"],
            }
            freq = detect_planning_frequency(raw_df, detected["date"])
            st.session_state["raw_df"] = raw_df
            st.session_state["uploaded_filename"] = uploaded_file.name
            _apply_mapping_and_prepare(raw_df, mapping, freq)
            st.rerun()


def render_data_summary() -> None:
    """Render single compact confirmation line with Replace file button."""
    raw_df: pd.DataFrame = st.session_state["raw_df"]
    agg_df: Optional[pd.DataFrame] = st.session_state.get("aggregated_df")
    filename = st.session_state.get("uploaded_filename", "Uploaded File")
    frequency = st.session_state.get("planning_frequency", "Weekly")

    if agg_df is not None and not agg_df.empty:
        min_d = pd.to_datetime(agg_df["Period"]).min().strftime("%Y-%m-%d")
        max_d = pd.to_datetime(agg_df["Period"]).max().strftime("%Y-%m-%d")
        date_span = f"{min_d} to {max_d}"
    else:
        date_span = "No valid dates"

    s_col, btn_col = st.columns([5.2, 1.0])
    with s_col:
        st.markdown(
            f"""
            <div class="act-summary-strip">
                <span class="act-summary-val">{filename} &middot; {len(raw_df):,} rows &middot; {frequency} &middot; {date_span}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with btn_col:
        if st.button("Replace file", width="stretch", key="btn_replace_data"):
            _clear_actuals_data()
            st.rerun()


def render_kpis(filtered_df: pd.DataFrame) -> None:
    """Render 5 KPI cards: Total Volume, Avg Monthly Volume, Active SKUs, Locations, YoY Growth %."""
    total_vol = float(filtered_df["Actual Quantity"].sum())

    dt = pd.to_datetime(filtered_df["Period"])
    monthly_totals = filtered_df.assign(_ym=dt.dt.to_period("M")).groupby("_ym")["Actual Quantity"].sum()
    avg_monthly = float(monthly_totals.mean()) if not monthly_totals.empty else 0.0

    active_skus = int(filtered_df["Product ID"].nunique())
    n_locs = int(filtered_df["Location ID"].nunique())

    # YoY Growth %: compare trailing 12-month window vs prior 12-month window when span >= 365 days
    max_dt = dt.max()
    min_dt = dt.min()
    yoy_str = "N/A"
    yoy_delta_html = '<div class="act-kpi-delta act-delta-neutral">Needs 12+ months</div>'
    if (max_dt - min_dt).days >= 365:
        recent_start = max_dt - pd.Timedelta(days=364)
        prior_start = recent_start - pd.Timedelta(days=365)
        recent_vol = float(filtered_df.loc[dt >= recent_start, "Actual Quantity"].sum())
        prior_vol = float(filtered_df.loc[(dt >= prior_start) & (dt < recent_start), "Actual Quantity"].sum())
        if prior_vol > 0:
            yoy_pct = ((recent_vol - prior_vol) / prior_vol) * 100.0
            yoy_str = f"{yoy_pct:+.1f}%"
            arrow = "▲" if yoy_pct >= 0 else "▼"
            cls = "act-delta-up" if yoy_pct >= 0 else "act-delta-down"
            yoy_delta_html = f'<div class="act-kpi-delta {cls}">{arrow} vs prior year</div>'

    c1, c2, c3, c4, c5 = st.columns(5)
    cards = [
        (c1, "Total Volume", f"{total_vol:,.0f}", '<div class="act-kpi-delta act-delta-neutral">Filtered period</div>'),
        (c2, "Avg Monthly Volume", f"{avg_monthly:,.0f}", f'<div class="act-kpi-delta act-delta-neutral">Across {len(monthly_totals)} month(s)</div>'),
        (c3, "# Active SKUs", f"{active_skus:,}", '<div class="act-kpi-delta act-delta-neutral">Distinct products</div>'),
        (c4, "# Locations", f"{n_locs:,}", '<div class="act-kpi-delta act-delta-neutral">Active sites</div>'),
        (c5, "YoY Growth %", yoy_str, yoy_delta_html),
    ]
    for col, lbl, val, delta in cards:
        with col:
            st.markdown(
                f'<div class="act-kpi"><div class="act-kpi-lbl">{lbl}</div>'
                f'<div class="act-kpi-val">{val}</div>{delta}</div>',
                unsafe_allow_html=True,
            )


def render_filters(cleaned_df: pd.DataFrame) -> Tuple[pd.DataFrame, str]:
    """Render sticky filter bar and return (filtered_aggregated_df, granularity)."""
    curr_plan_freq = st.session_state.get("planning_frequency", "Weekly")
    gran_opts = ["Daily", "Weekly", "Monthly"]
    default_gran = curr_plan_freq if curr_plan_freq in gran_opts else "Weekly"

    all_prods = sorted(cleaned_df["Product ID"].astype(str).unique().tolist())
    all_locs = sorted(cleaned_df["Location ID"].astype(str).unique().tolist())
    dt_series = pd.to_datetime(cleaned_df["Date"])
    min_dt = dt_series.min().date()
    max_dt = dt_series.max().date()

    with st.container(key="sticky_filter_bar"):
        f1, f2, f3, f4 = st.columns([2.0, 1.8, 1.8, 1.2])
        with f1:
            sel_prods = st.multiselect("Product", options=all_prods, default=all_prods, key="act_filter_prod")
        with f2:
            sel_locs = st.multiselect("Location", options=all_locs, default=all_locs, key="act_filter_loc")
        with f3:
            date_range = st.date_input("Date range", value=(min_dt, max_dt), min_value=min_dt, max_value=max_dt, key="act_filter_dates")
        with f4:
            granularity = st.selectbox("Granularity", options=gran_opts, index=gran_opts.index(default_gran), key="act_filter_gran")

    # Keep planning_frequency synced when user selects Weekly or Monthly
    if granularity in ("Weekly", "Monthly") and granularity != curr_plan_freq:
        st.session_state["planning_frequency"] = granularity
        st.session_state["aggregated_df"] = _cached_aggregate_granularity(cleaned_df, granularity)
        st.session_state["run_output"] = None

    agg_view_df = _cached_aggregate_granularity(cleaned_df, granularity)
    start_dt, end_dt = (
        (date_range[0], date_range[1]) if isinstance(date_range, tuple) and len(date_range) == 2 else (min_dt, max_dt)
    )
    filtered_df = filter_historical_data(
        agg_view_df,
        products=sel_prods if sel_prods else ["__NONE__"],
        locations=sel_locs if sel_locs else ["__NONE__"],
        start_date=pd.Timestamp(start_dt),
        end_date=pd.Timestamp(end_dt),
    )
    return filtered_df, granularity


def render_trend_chart(filtered_df: pd.DataFrame) -> None:
    """Render Actual Sales Trend chart with Day/Month/Year pill toggle and no modebar/rangeslider."""
    base_freq = st.session_state.get("planning_frequency", "Weekly")
    default_level = "Day" if base_freq == "Daily" else "Month"
    if "trend_chart_level" not in st.session_state:
        st.session_state["trend_chart_level"] = default_level
    if base_freq == "Monthly" and st.session_state["trend_chart_level"] == "Day":
        st.session_state["trend_chart_level"] = "Month"

    level_specs = {
        "Day": {"label": "📅 Day", "freq": "D", "title": "Daily Actual Sales Trend", "tickformat": "%d %b %Y", "dtick": None},
        "Month": {"label": "🗓️ Month", "freq": "MS", "title": "Monthly Actual Sales Trend", "tickformat": "%b %Y", "dtick": None},
        "Year": {"label": "📆 Year", "freq": "YS", "title": "Yearly Actual Sales Trend", "tickformat": "%Y", "dtick": "M12"},
    }

    active_level = st.session_state["trend_chart_level"]
    spec = level_specs[active_level]

    head_col, toggle_col = st.columns([5, 2])
    with head_col:
        st.markdown(f'<div class="act-section-title" style="margin-top: 4px;">{spec["title"]}</div>', unsafe_allow_html=True)
    with toggle_col:
        with st.container(horizontal=True, horizontal_alignment="right", gap="small", key="trend_gran_pills"):
            for opt_key in ("Day", "Month", "Year"):
                opt_disabled = opt_key == "Day" and base_freq in ("Monthly", "Weekly")
                opt_help = f"Data is {base_freq.lower()}" if opt_disabled else f"View by {opt_key.lower()}"
                if st.button(
                    level_specs[opt_key]["label"],
                    key=f"trend_pill_{opt_key.lower()}",
                    type="primary" if active_level == opt_key else "secondary",
                    disabled=opt_disabled,
                    help=opt_help,
                ):
                    st.session_state["trend_chart_level"] = opt_key
                    st.rerun()

    overlay_yoy = st.checkbox("Overlay Year-over-Year (YoY)", value=False, key="act_yoy_overlay")

    agg = _cached_trend_resample(filtered_df, "Period", spec["freq"])
    fig = go.Figure()

    if active_level == "Year" and len(agg) < 4:
        fig.add_trace(
            go.Bar(
                x=agg["Period"],
                y=agg["Actual Quantity"],
                name="Actual Volume (Year)",
                marker_color="#0f2a4a",
                marker_line=dict(color="#14b8a6", width=1.5),
                hovertemplate="%{x|%Y}<br>Quantity: %{y:,.0f}<extra></extra>",
            )
        )
    else:
        fig.add_trace(
            go.Scatter(
                x=agg["Period"],
                y=agg["Actual Quantity"],
                mode="lines+markers",
                name=f"Actual Volume ({active_level})",
                line=dict(color="#0f2a4a", width=2.6),
                marker=dict(size=6, color="#14b8a6"),
                hovertemplate=f"%{{x|{spec['tickformat']}}}<br>Quantity: %{{y:,.0f}}<extra></extra>",
            )
        )

    if overlay_yoy and not agg.empty and active_level != "Year":
        yoy_df = agg.copy()
        yoy_df["Period_shifted"] = pd.to_datetime(yoy_df["Period"]) + pd.DateOffset(years=1)
        yoy_df = yoy_df[yoy_df["Period_shifted"] <= pd.to_datetime(agg["Period"]).max()]
        if not yoy_df.empty:
            fig.add_trace(
                go.Scatter(
                    x=yoy_df["Period_shifted"],
                    y=yoy_df["Actual Quantity"],
                    mode="lines",
                    name="Prior Year (Shifted +1Y)",
                    line=dict(color="#94a3b8", width=2, dash="dash"),
                    hovertemplate=f"%{{x|{spec['tickformat']}}}<br>Prior Year: %{{y:,.0f}}<extra></extra>",
                )
            )
        else:
            st.caption("YoY overlay requires more than 12 months of history within the filtered window.")

    _plotly_layout(fig, "", yaxis_title="Quantity")
    fig.update_layout(title=None, dragmode="zoom", margin=dict(l=44, r=20, t=20, b=40))
    xaxis_kwargs = {"rangeslider_visible": False, "tickformat": spec["tickformat"]}
    if spec["dtick"]:
        xaxis_kwargs["dtick"] = spec["dtick"]
    fig.update_xaxes(**xaxis_kwargs)
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def render_tabs(
    filtered_df: pd.DataFrame,
    granularity: str,
) -> None:
    """Render the 3 analysis tabs: Trend, Breakdown, Pivot Table."""
    tab_trend, tab_break, tab_pivot = st.tabs(
        ["Trend", "Breakdown", "Pivot Table"]
    )

    with tab_trend:
        render_trend_chart(filtered_df)

    with tab_break:
        top_n = st.slider("Top N Entities", min_value=3, max_value=20, value=10, key="act_top_n")
        b1, b2 = st.columns(2)

        with b1:
            prod_totals = (
                filtered_df.groupby("Product ID", as_index=False)["Actual Quantity"]
                .sum()
                .sort_values("Actual Quantity", ascending=False)
                .head(top_n)
                .sort_values("Actual Quantity", ascending=True)
            )
            fig_p = go.Figure(
                go.Bar(
                    x=prod_totals["Actual Quantity"],
                    y=prod_totals["Product ID"],
                    orientation="h",
                    marker_color="#0f2a4a",
                    text=[f"{v:,.0f}" for v in prod_totals["Actual Quantity"]],
                    textposition="outside",
                )
            )
            _plotly_layout(fig_p, f"Top {len(prod_totals)} Products", yaxis_title="Product ID")
            fig_p.update_layout(xaxis_title="Total Volume", showlegend=False)
            st.plotly_chart(fig_p, width="stretch")

        with b2:
            loc_totals = (
                filtered_df.groupby("Location ID", as_index=False)["Actual Quantity"]
                .sum()
                .sort_values("Actual Quantity", ascending=False)
                .head(top_n)
                .sort_values("Actual Quantity", ascending=True)
            )
            fig_l = go.Figure(
                go.Bar(
                    x=loc_totals["Actual Quantity"],
                    y=loc_totals["Location ID"],
                    orientation="h",
                    marker_color="#14b8a6",
                    text=[f"{v:,.0f}" for v in loc_totals["Actual Quantity"]],
                    textposition="outside",
                )
            )
            _plotly_layout(fig_l, f"Top {len(loc_totals)} Locations", yaxis_title="Location ID")
            fig_l.update_layout(xaxis_title="Total Volume", showlegend=False)
            st.plotly_chart(fig_l, width="stretch")

        # Seasonality Heatmap (Month x Year)
        hm_df = filtered_df.copy()
        hm_dt = pd.to_datetime(hm_df["Period"])
        hm_df["Year"] = hm_dt.dt.year.astype(str)
        hm_df["MonthNum"] = hm_dt.dt.month
        hm_df["Month"] = hm_dt.dt.strftime("%b")
        piv_hm = hm_df.pivot_table(
            values="Actual Quantity",
            index="Year",
            columns="MonthNum",
            aggfunc="sum",
            fill_value=0.0,
        )
        month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        cols_present = [m for m in range(1, 13) if m in piv_hm.columns]
        fig_hm = go.Figure(
            go.Heatmap(
                z=piv_hm[cols_present].to_numpy(),
                x=[month_names[m - 1] for m in cols_present],
                y=piv_hm.index.tolist(),
                colorscale=[[0.0, "#f8fafc"], [0.5, "#14b8a6"], [1.0, "#0f2a4a"]],
                hovertemplate="Year %{y} · %{x}<br>Volume: %{z:,.0f}<extra></extra>",
            )
        )
        _plotly_layout(fig_hm, "Seasonality Heatmap (Month × Year)", yaxis_title="Year")
        fig_hm.update_layout(xaxis_title="Month")
        st.plotly_chart(fig_hm, width="stretch")

    with tab_pivot:
        pivot_src = prepare_pivot_source(filtered_df, frequency=granularity)
        dim_opts = ["Product ID", "Product Display", "Location ID", "Year-Month", "Period Label"]

        pc1, pc2, pc3, pc4 = st.columns([2.0, 1.4, 1.4, 1.6])
        with pc1:
            row_dims = st.multiselect("Rows", options=dim_opts, default=["Product ID", "Location ID"], key="piv_rows")
        with pc2:
            col_choice = st.selectbox("Columns", options=["None", "Year-Month", "Period Label", "Location ID", "Product ID"], index=0, key="piv_cols")
            col_dim = None if col_choice == "None" else col_choice
        with pc3:
            val_choice = st.selectbox("Values", options=["Actual Quantity", "Transaction Count"], index=0, key="piv_vals")
        with pc4:
            agg_funcs = st.multiselect(
                "Aggregation",
                options=["Sum", "Average", "Min", "Max"],
                default=["Sum", "Average", "Min", "Max"] if col_dim is None else ["Sum"],
                key="piv_aggs",
            )

        pivot_df = build_actuals_pivot(
            pivot_src,
            row_dims=row_dims or ["Product ID"],
            col_dim=col_dim,
            agg_funcs=agg_funcs or ["Sum"],
            value_col=val_choice,
        )
        if not pivot_df.empty:
            st.dataframe(pivot_df, width="stretch", hide_index=True)
            st.download_button(
                label="Export to Excel",
                data=export_pivot_to_excel(pivot_df, sheet_title=f"{granularity} Actuals Pivot"),
                file_name=f"forecastr_pivot_{granularity.lower()}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                key="btn_export_pivot",
            )
        else:
            st.info("Select at least one row dimension to render the pivot table.")


def render_actuals_analysis() -> None:
    """Render Stage 1: Actuals Analysis (State 1 Empty State or State 2 Loaded Workspace)."""
    st.markdown(ACTUALS_PAGE_CSS, unsafe_allow_html=True)
    render_header()

    raw_df: Optional[pd.DataFrame] = st.session_state.get("raw_df")
    if raw_df is None or raw_df.empty:
        render_empty_state()
        return

    render_data_summary()

    val_res: Optional[ValidationResult] = st.session_state.get("validation_result")
    mapping_ok = _is_mapping_complete()
    if val_res is None or val_res.cleaned_df.empty:
        st.warning("No valid rows are available after mapping. Review your column mapping above.")
    else:
        filtered_df, granularity = render_filters(val_res.cleaned_df)
        if filtered_df.empty:
            st.warning("No records match your current Product, Location, or Date filters. Adjust filters above to inspect trends.")
        else:
            render_kpis(filtered_df)
            render_tabs(filtered_df, granularity)

    # Bottom Action Bar
    st.markdown('<div style="border-top: 1px solid #e2e8f0; margin: 20px 0 12px 0;"></div>', unsafe_allow_html=True)
    b_left, _, b_right = st.columns([1.3, 2.7, 1.8])
    with b_left:
        if st.button("Reset data", width="stretch", key="btn_reset_data"):
            _clear_actuals_data()
            st.rerun()
    with b_right:
        if st.button(
            "Continue to Data Validation →",
            type="primary",
            width="stretch",
            disabled=not mapping_ok,
            key="btn_continue_validation",
        ):
            st.session_state["current_stage"] = "Data Validation"
            st.session_state["active_page"] = "Data Validation"
            st.rerun()
