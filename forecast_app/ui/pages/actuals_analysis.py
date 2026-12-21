"""Stage 1 UI: Enterprise Actuals Analysis workspace (Empty State + Loaded Analytics)."""

from __future__ import annotations

import hashlib
import io
from typing import Any, Dict, Optional, Tuple

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from forecast_app.data.aggregator import aggregate_by_granularity, aggregate_historical_data, filter_historical_data
from forecast_app.data.column_detector import (
    ALL_FIELDS,
    REQUIRED_FIELDS,
    DetectionResult,
    detect_columns_detailed,
    normalize_header,
)
from forecast_app.data.loader import (
    apply_column_mapping,
    detect_columns,
    detect_csv_schema_detailed,
    detect_csv_schema_from_sample,
    detect_planning_frequency,
    get_excel_sheet_names,
    load_uploaded_file,
)
from forecast_app.data.validator import ValidationResult, validate_mapped_data
from forecast_app.services.pivot_service import build_actuals_pivot, export_pivot_to_excel, prepare_pivot_source
from forecast_app.ui.charts import _apply_clean_layout
from forecast_app.ui.infinite_table import render_infinite_table
from forecast_app.utils.timing import timed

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
# Cached Data Helpers (session_state-backed for large DataFrames, cache_data for small aggregates)
# ---------------------------------------------------------------------------
def _get_or_build_aggregated_view(
    cleaned_df: pd.DataFrame,
    dataset_token: str,
    granularity: str,
) -> pd.DataFrame:
    """Return aggregated DataFrame from session_state cache keyed by (dataset_token, granularity)."""
    cache: Dict[Tuple[str, str], pd.DataFrame] = st.session_state.setdefault("_agg_view_cache", {})
    key = (dataset_token, granularity)
    if key not in cache:
        if len(cache) >= 3:
            cache.clear()
        cache[key] = aggregate_by_granularity(cleaned_df, granularity)
    return cache[key]


def _get_or_build_filtered_view(
    agg_df: pd.DataFrame,
    dataset_token: str,
    granularity: str,
    products_key: Optional[Tuple[str, ...]],
    locations_key: Optional[Tuple[str, ...]],
    start_iso: str,
    end_iso: str,
) -> pd.DataFrame:
    """Return filtered DataFrame from session_state cache keyed by (data_version, filter params)."""
    cache: Dict[Tuple[Any, ...], pd.DataFrame] = st.session_state.setdefault("_filtered_view_cache", {})
    key = (dataset_token, granularity, products_key, locations_key, start_iso, end_iso)
    if key not in cache:
        if len(cache) >= 4:
            cache.clear()
        cache[key] = filter_historical_data(
            agg_df,
            products=list(products_key) if products_key is not None else None,
            locations=list(locations_key) if locations_key is not None else None,
            start_date=pd.Timestamp(start_iso),
            end_date=pd.Timestamp(end_iso),
        )
    return cache[key]


@st.cache_data(show_spinner=False)
def _cached_kpis(
    _filtered_df: pd.DataFrame,
    filter_key: str,
) -> Dict[str, Any]:
    total_vol = float(_filtered_df["Actual Quantity"].sum())
    dt = (
        _filtered_df["Period"]
        if pd.api.types.is_datetime64_any_dtype(_filtered_df["Period"])
        else pd.to_datetime(_filtered_df["Period"])
    )
    monthly_totals = _filtered_df.groupby(dt.dt.to_period("M"), observed=True)["Actual Quantity"].sum()
    avg_monthly = float(monthly_totals.mean()) if not monthly_totals.empty else 0.0
    active_skus = int(_filtered_df["Product ID"].nunique())
    n_locs = int(_filtered_df["Location ID"].nunique())
    max_dt = dt.max()
    min_dt = dt.min()
    yoy_pct: Optional[float] = None
    if (max_dt - min_dt).days >= 365:
        recent_start = max_dt - pd.Timedelta(days=364)
        prior_start = recent_start - pd.Timedelta(days=365)
        recent_vol = float(_filtered_df.loc[dt >= recent_start, "Actual Quantity"].sum())
        prior_vol = float(_filtered_df.loc[(dt >= prior_start) & (dt < recent_start), "Actual Quantity"].sum())
        if prior_vol > 0:
            yoy_pct = ((recent_vol - prior_vol) / prior_vol) * 100.0
    return {
        "total_vol": total_vol,
        "avg_monthly": avg_monthly,
        "months_count": len(monthly_totals),
        "active_skus": active_skus,
        "n_locs": n_locs,
        "yoy_pct": yoy_pct,
    }


@st.cache_data(show_spinner=False)
def _cached_trend_resample(
    _df: pd.DataFrame,
    filter_key: str,
    date_col: str,
    freq_code: str,
) -> pd.DataFrame:
    """Resample actual sales quantity by Day ('D'), Month ('MS'), or Year ('YS'), capping large traces."""
    if _df is None or _df.empty:
        return pd.DataFrame(columns=[date_col, "Actual Quantity"])
    work = _df[[date_col, "Actual Quantity"]].copy()
    if not pd.api.types.is_datetime64_any_dtype(work[date_col]):
        work[date_col] = pd.to_datetime(work[date_col])
    resampled = (
        work.groupby(pd.Grouper(key=date_col, freq=freq_code))["Actual Quantity"]
        .sum()
        .reset_index()
        .sort_values(date_col)
    )
    if len(resampled) > 5_000:
        import numpy as np

        idx = np.linspace(0, len(resampled) - 1, num=5_000, dtype=int)
        resampled = resampled.iloc[np.unique(idx)]
    return resampled


@st.cache_data(show_spinner=False)
def _cached_breakdown_stats(
    _filtered_df: pd.DataFrame,
    filter_key: str,
    top_n: int,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Compute top-N product/location totals and month-x-year heatmap matrix once per filter state."""
    prod_totals = (
        _filtered_df.groupby("Product ID", observed=True, as_index=False)["Actual Quantity"]
        .sum()
        .sort_values("Actual Quantity", ascending=False)
        .head(top_n)
        .sort_values("Actual Quantity", ascending=True)
    )
    loc_totals = (
        _filtered_df.groupby("Location ID", observed=True, as_index=False)["Actual Quantity"]
        .sum()
        .sort_values("Actual Quantity", ascending=False)
        .head(top_n)
        .sort_values("Actual Quantity", ascending=True)
    )
    hm_dt = (
        _filtered_df["Period"]
        if pd.api.types.is_datetime64_any_dtype(_filtered_df["Period"])
        else pd.to_datetime(_filtered_df["Period"])
    )
    hm_work = pd.DataFrame(
        {
            "Year": hm_dt.dt.year.astype(str),
            "MonthNum": hm_dt.dt.month,
            "Actual Quantity": _filtered_df["Actual Quantity"].to_numpy(),
        }
    )
    piv_hm = hm_work.pivot_table(
        values="Actual Quantity",
        index="Year",
        columns="MonthNum",
        aggfunc="sum",
        fill_value=0.0,
    )
    return prod_totals, loc_totals, piv_hm


def _get_or_build_pivot_table(
    filtered_df: pd.DataFrame,
    filter_key: str,
    granularity: str,
    row_dims: Tuple[str, ...],
    col_dim: Optional[str],
    agg_funcs: Tuple[str, ...],
    value_col: str,
) -> pd.DataFrame:
    """Return pivot DataFrame from session_state cache keyed by (filter_key, pivot params)."""
    cache: Dict[Tuple[Any, ...], pd.DataFrame] = st.session_state.setdefault("_pivot_view_cache", {})
    key = (filter_key, granularity, row_dims, col_dim, agg_funcs, value_col)
    if key not in cache:
        if len(cache) >= 4:
            cache.clear()
        pivot_src = prepare_pivot_source(filtered_df, frequency=granularity)
        cache[key] = build_actuals_pivot(
            pivot_src,
            row_dims=list(row_dims),
            col_dim=col_dim,
            agg_funcs=list(agg_funcs),
            value_col=value_col,
        )
    return cache[key]


def _dataset_cache_token() -> str:
    data_version = st.session_state.get("data_version")
    if data_version:
        mapping = tuple(sorted((st.session_state.get("column_mapping") or {}).items()))
        return f"{data_version}:{hash(mapping)}"
    fname = st.session_state.get("uploaded_filename", "none")
    raw_df = st.session_state.get("raw_df")
    n_rows = len(raw_df) if raw_df is not None else 0
    mapping = tuple(sorted((st.session_state.get("column_mapping") or {}).items()))
    return f"{fname}:{n_rows}:{hash(mapping)}"


def _apply_mapping_and_prepare(
    raw_df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    frequency: str,
    date_format: Optional[str] = None,
    data_version: Optional[str] = None,
    progress_placeholder: Any = None,
) -> None:
    if progress_placeholder is not None:
        progress_placeholder.info("Step 3/5 · Applying column mapping...")
    mapped_df = apply_column_mapping(raw_df, mapping, date_format=date_format)
    val_freq = "Weekly" if frequency == "Daily" else frequency

    if progress_placeholder is not None:
        progress_placeholder.info("Step 4/5 · Validating & cleaning dataset...")
    val_res = validate_mapped_data(mapped_df, frequency=val_freq)

    if data_version:
        st.session_state["data_version"] = data_version
    elif not st.session_state.get("data_version"):
        st.session_state["data_version"] = f"mem-{len(raw_df)}"

    st.session_state["column_mapping"] = mapping
    st.session_state["planning_frequency"] = frequency

    if progress_placeholder is not None:
        progress_placeholder.info(f"Step 5/5 · Aggregating ({frequency})...")
    token = _dataset_cache_token()
    agg_df = _get_or_build_aggregated_view(val_res.cleaned_df, token, frequency)

    st.session_state["mapped_df"] = mapped_df
    st.session_state["working_mapped_df"] = mapped_df
    st.session_state["validation_result"] = val_res
    st.session_state["aggregated_df"] = agg_df
    st.session_state["filtered_historical_df"] = None
    st.session_state["run_output"] = None
    for cache_key in ("_filter_meta_cache", "_filtered_view_cache", "_pivot_view_cache", "_val_enriched_cache"):
        st.session_state.pop(cache_key, None)


def _clear_actuals_data() -> None:
    for key in [
        "raw_df",
        "uploaded_filename",
        "data_version",
        "column_mapping",
        "mapped_df",
        "working_mapped_df",
        "validation_result",
        "aggregated_df",
        "filtered_historical_df",
        "run_output",
        "trend_chart_level",
        "_agg_view_cache",
        "_filtered_view_cache",
        "_pivot_view_cache",
        "_filter_meta_cache",
        "_val_enriched_cache",
        "act_filter_cache_key",
        "_pending_detection",
        "_edit_mapping_open",
        "column_detection_debug",
        "column_detection_source",
        "column_detection_signature",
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
    _apply_clean_layout(fig, title, yaxis_title=yaxis_title)
    fig.update_layout(font=dict(family="Inter, sans-serif"))
    fig.update_xaxes(gridcolor="#f1f5f9", linecolor="#e2e8f0", zeroline=False)
    fig.update_yaxes(gridcolor="#f1f5f9", linecolor="#e2e8f0", zeroline=False)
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


_FIELD_LABELS: Dict[str, str] = {
    "date": "Date",
    "product_id": "Product ID",
    "quantity": "Quantity",
    "product_desc": "Product Description",
    "location_id": "Location ID",
}


def _to_standard_mapping(det_map: Dict[str, Optional[str]]) -> Dict[str, Optional[str]]:
    return {
        "Date": det_map.get("date"),
        "Product ID": det_map.get("product_id"),
        "Product Description": det_map.get("product_desc"),
        "Location ID": det_map.get("location_id"),
        "Actual Sales Quantity": det_map.get("quantity"),
    }


def _save_learned_mapping_to_db(raw_cols: list[str], det_map: Dict[str, Optional[str]], signature: str) -> None:
    db = st.session_state.get("db")
    if db is None or not hasattr(db, "learn_user_mapping"):
        return
    norm_hdrs = {str(col): normalize_header(col) for col in raw_cols}
    try:
        db.learn_user_mapping(signature=signature, mapping=det_map, normalized_headers=norm_hdrs)
    except Exception:
        pass


def _finalize_confirmed_upload(pending: Dict[str, Any], confirmed_det_map: Dict[str, Optional[str]], source_tag: str) -> None:
    raw_df: Optional[pd.DataFrame] = pending.get("raw_df")
    filename: str = pending["filename"]
    date_fmt: Optional[str] = pending.get("date_fmt")
    content_hash: str = pending["content_hash"]
    raw_cols: list[str] = pending["raw_cols"]
    det_res: DetectionResult = pending["det_res"]

    if raw_df is None:
        raw_bytes: bytes = pending["raw_bytes"]
        usecols = list(dict.fromkeys(c for c in confirmed_det_map.values() if c))
        dtype_map = {
            c: "string"
            for k in ("date", "product_id", "product_desc", "location_id")
            if (c := confirmed_det_map.get(k))
        }
        raw_df = load_uploaded_file(
            io.BytesIO(raw_bytes),
            filename=filename,
            usecols=usecols,
            dtype=dtype_map,
        )

    _save_learned_mapping_to_db(raw_cols, confirmed_det_map, det_res.signature)
    mapping = _to_standard_mapping(confirmed_det_map)
    freq = detect_planning_frequency(raw_df, str(confirmed_det_map["date"]))
    st.session_state["raw_df"] = raw_df
    st.session_state["uploaded_filename"] = filename
    st.session_state["column_detection_debug"] = det_res.debug
    st.session_state["column_detection_source"] = source_tag
    st.session_state["column_detection_signature"] = det_res.signature
    st.session_state["_raw_columns_list"] = raw_cols
    _apply_mapping_and_prepare(
        raw_df,
        mapping,
        freq,
        date_format=date_fmt,
        data_version=content_hash,
    )
    st.session_state.pop("_pending_detection", None)


def _render_confirm_mapping_card(pending: Dict[str, Any]) -> None:
    """Render compact inline card with ONLY unresolved/low-confidence required fields."""
    det_res: DetectionResult = pending["det_res"]
    raw_cols: list[str] = pending["raw_cols"]
    unresolved = list(det_res.unresolved_required)

    st.warning("Please confirm the ambiguous or unresolved required column(s) below to continue.")
    choices: Dict[str, Optional[str]] = {}
    used_already = {
        det_res.confident_mapping[f]
        for f in ALL_FIELDS
        if f not in unresolved and det_res.confident_mapping.get(f) is not None
    }
    avail_opts = [c for c in raw_cols if c not in used_already] or list(raw_cols)

    with st.container(border=True):
        st.markdown("**Confirm Required Columns**")
        for req in unresolved:
            sug_col, sug_conf = det_res.suggestions.get(req, (None, 0.0))
            label_base = _FIELD_LABELS[req]
            if sug_col and sug_col in avail_opts:
                pct = int(round(sug_conf * 100))
                lbl = f"{label_base} — suggested `{sug_col}`, {pct}%"
                idx = avail_opts.index(sug_col)
            else:
                lbl = f"{label_base} — unresolved, select column"
                idx = 0
            choices[req] = st.selectbox(lbl, options=avail_opts, index=idx, key=f"confirm_req_{req}")

        c_ok, c_cancel = st.columns([1.6, 1.2])
        with c_ok:
            if st.button("Confirm and continue", type="primary", width="stretch", key="btn_confirm_mapping"):
                merged = dict(det_res.confident_mapping)
                for req, col_val in choices.items():
                    merged[req] = col_val
                # Optional fields stay None if not confident, never blocking upload
                for opt in ("product_desc", "location_id"):
                    if merged.get(opt) is None and det_res.mapping.get(opt) not in set(choices.values()):
                        if det_res.confidences.get(opt, 0.0) >= 0.75:
                            merged[opt] = det_res.mapping.get(opt)
                if len({merged[r] for r in REQUIRED_FIELDS if merged.get(r)}) < len(REQUIRED_FIELDS):
                    st.error("Each required field (Date, Product ID, Quantity) must map to a distinct column.")
                else:
                    _finalize_confirmed_upload(pending, merged, source_tag="confirmed")
                    st.rerun()
        with c_cancel:
            if st.button("Cancel", width="stretch", key="btn_cancel_confirm_mapping"):
                st.session_state.pop("_pending_detection", None)
                st.rerun()


def render_empty_state() -> None:
    """Render State 1 (No Data Loaded): single centered Upload Historical Sales card."""
    pending = st.session_state.get("_pending_detection")
    if pending is not None:
        _render_confirm_mapping_card(pending)
        return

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
            accept_multiple_files=False,
            label_visibility="collapsed",
            key="empty_state_uploader",
        )
        if uploaded_file is not None:
            raw_bytes = uploaded_file.getvalue()
            content_hash = hashlib.sha256(raw_bytes).hexdigest()[:16]
            if (
                st.session_state.get("data_version") == content_hash
                and st.session_state.get("raw_df") is not None
            ):
                return

            db = st.session_state.get("db")
            progress_box = st.empty()
            sheet_name: Optional[str] = None
            is_csv = uploaded_file.name.lower().endswith(".csv")
            if uploaded_file.name.lower().endswith(".xlsx"):
                sheets = get_excel_sheet_names(io.BytesIO(raw_bytes))
                sheet_name = (
                    st.selectbox("Select Worksheet", options=sheets, index=0)
                    if len(sheets) > 1
                    else (sheets[0] if sheets else None)
                )

            try:
                date_fmt: Optional[str] = None
                if is_csv:
                    progress_box.info("Step 1/5 · Inspecting schema & profiling columns (2,000-row sample)...")
                    raw_cols, det_res, date_fmt = detect_csv_schema_detailed(
                        io.BytesIO(raw_bytes),
                        sample_rows=2000,
                        db=db,
                    )
                    if det_res.needs_confirmation:
                        progress_box.empty()
                        st.session_state["_pending_detection"] = {
                            "raw_bytes": raw_bytes,
                            "raw_df": None,
                            "filename": uploaded_file.name,
                            "raw_cols": raw_cols,
                            "det_res": det_res,
                            "date_fmt": date_fmt,
                            "content_hash": content_hash,
                        }
                        st.session_state["column_detection_debug"] = det_res.debug
                        st.rerun()

                    detected = det_res.mapping
                    usecols = list(dict.fromkeys(c for c in detected.values() if c))
                    dtype_map = {
                        c: "string"
                        for k in ("date", "product_id", "product_desc", "location_id")
                        if (c := detected.get(k))
                    }
                    progress_box.info(f"Step 2/5 · Reading {len(usecols)} mapped columns from CSV...")
                    raw_df = load_uploaded_file(
                        io.BytesIO(raw_bytes),
                        filename=uploaded_file.name,
                        usecols=usecols,
                        dtype=dtype_map,
                    )
                else:
                    progress_box.info("Step 1/5 · Reading Excel workbook...")
                    raw_df = load_uploaded_file(
                        io.BytesIO(raw_bytes),
                        filename=uploaded_file.name,
                        sheet_name=sheet_name,
                    )
                    raw_cols = [str(c).strip() for c in raw_df.columns]
                    progress_box.info("Step 2/5 · Detecting & profiling columns...")
                    det_res = detect_columns_detailed(raw_df, db=db)
                    if det_res.needs_confirmation:
                        progress_box.empty()
                        st.session_state["_pending_detection"] = {
                            "raw_bytes": None,
                            "raw_df": raw_df,
                            "filename": uploaded_file.name,
                            "raw_cols": raw_cols,
                            "det_res": det_res,
                            "date_fmt": None,
                            "content_hash": content_hash,
                        }
                        st.session_state["column_detection_debug"] = det_res.debug
                        st.rerun()
                    detected = det_res.mapping
            except Exception as exc:
                progress_box.empty()
                st.error(f"Could not load uploaded file: {exc}")
                return

            mapping = _to_standard_mapping(detected)
            freq = detect_planning_frequency(raw_df, str(detected["date"]))
            st.session_state["raw_df"] = raw_df
            st.session_state["uploaded_filename"] = uploaded_file.name
            st.session_state["column_detection_debug"] = det_res.debug
            st.session_state["column_detection_source"] = "auto"
            st.session_state["column_detection_signature"] = det_res.signature
            st.session_state["_raw_columns_list"] = raw_cols
            _apply_mapping_and_prepare(
                raw_df,
                mapping,
                freq,
                date_format=date_fmt,
                data_version=content_hash,
                progress_placeholder=progress_box,
            )
            progress_box.empty()
            st.rerun()


def render_data_summary() -> None:
    """Render single compact confirmation + mapping summary line with Edit & Replace file buttons."""
    raw_df: pd.DataFrame = st.session_state["raw_df"]
    agg_df: Optional[pd.DataFrame] = st.session_state.get("aggregated_df")
    filename = st.session_state.get("uploaded_filename", "Uploaded File")
    frequency = st.session_state.get("planning_frequency", "Weekly")
    curr_map = st.session_state.get("column_mapping") or {}
    det_src = st.session_state.get("column_detection_source", "auto")

    if agg_df is not None and not agg_df.empty:
        min_d = pd.to_datetime(agg_df["Period"]).min().strftime("%Y-%m-%d")
        max_d = pd.to_datetime(agg_df["Period"]).max().strftime("%Y-%m-%d")
        date_span = f"{min_d} to {max_d}"
    else:
        date_span = "No valid dates"

    map_parts = [
        f"Date = {curr_map.get('Date')}",
        f"Product = {curr_map.get('Product ID')}",
        f"Quantity = {curr_map.get('Actual Sales Quantity')}",
    ]
    if curr_map.get("Location ID"):
        map_parts.append(f"Location = {curr_map.get('Location ID')}")
    mapped_line = f"Mapped: {', '.join(map_parts)} ({det_src})"

    s_col, edit_col, btn_col = st.columns([4.6, 0.7, 1.0])
    with s_col:
        st.markdown(
            f"""
            <div class="act-summary-strip">
                <span class="act-summary-val">{filename} &middot; {len(raw_df):,} rows &middot; {frequency} &middot; {date_span}</span>
                <span class="act-summary-val" style="color: #047857; font-size: 12px;">{mapped_line}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with edit_col:
        if st.button("Edit", width="stretch", key="btn_edit_mapping"):
            st.session_state["_edit_mapping_open"] = not st.session_state.get("_edit_mapping_open", False)
            st.rerun()
    with btn_col:
        if st.button("Replace file", width="stretch", key="btn_replace_data"):
            _clear_actuals_data()
            st.rerun()

    if st.session_state.get("_edit_mapping_open"):
        raw_cols = list(st.session_state.get("_raw_columns_list") or raw_df.columns)
        opt_cols = ["(None)"] + raw_cols
        with st.container(border=True):
            st.markdown("**Edit Column Mapping**")
            e1, e2, e3, e4 = st.columns(4)
            with e1:
                d_col = st.selectbox("Date", options=raw_cols, index=raw_cols.index(curr_map["Date"]) if curr_map.get("Date") in raw_cols else 0, key="edit_map_date")
            with e2:
                p_col = st.selectbox("Product ID", options=raw_cols, index=raw_cols.index(curr_map["Product ID"]) if curr_map.get("Product ID") in raw_cols else 0, key="edit_map_prod")
            with e3:
                q_col = st.selectbox("Quantity", options=raw_cols, index=raw_cols.index(curr_map["Actual Sales Quantity"]) if curr_map.get("Actual Sales Quantity") in raw_cols else 0, key="edit_map_qty")
            with e4:
                loc_curr = curr_map.get("Location ID") or "(None)"
                l_col = st.selectbox("Location (Optional)", options=opt_cols, index=opt_cols.index(loc_curr) if loc_curr in opt_cols else 0, key="edit_map_loc")

            sv1, sv2 = st.columns([1.4, 1.0])
            with sv1:
                if st.button("Confirm and continue", type="primary", width="stretch", key="btn_save_edit_mapping"):
                    new_det_map = {
                        "date": d_col,
                        "product_id": p_col,
                        "quantity": q_col,
                        "location_id": None if l_col == "(None)" else l_col,
                        "product_desc": curr_map.get("Product Description"),
                    }
                    sig = st.session_state.get("column_detection_signature") or ""
                    if sig:
                        _save_learned_mapping_to_db(raw_cols, new_det_map, sig)
                    new_freq = detect_planning_frequency(raw_df, d_col)
                    st.session_state["column_detection_source"] = "edited"
                    st.session_state["_edit_mapping_open"] = False
                    _apply_mapping_and_prepare(raw_df, _to_standard_mapping(new_det_map), new_freq)
                    st.rerun()
            with sv2:
                if st.button("Cancel", width="stretch", key="btn_cancel_edit_mapping"):
                    st.session_state["_edit_mapping_open"] = False
                    st.rerun()


def render_kpis(filtered_df: pd.DataFrame, filter_key: str = "") -> None:
    """Render 5 KPI cards: Total Volume, Avg Monthly Volume, Active SKUs, Locations, YoY Growth %."""
    stats = _cached_kpis(filtered_df, filter_key or f"{len(filtered_df)}")
    total_vol = stats["total_vol"]
    avg_monthly = stats["avg_monthly"]
    months_count = stats["months_count"]
    active_skus = stats["active_skus"]
    n_locs = stats["n_locs"]
    yoy_pct = stats["yoy_pct"]

    yoy_str = "N/A"
    yoy_delta_html = '<div class="act-kpi-delta act-delta-neutral">Needs 12+ months</div>'
    if yoy_pct is not None:
        yoy_str = f"{yoy_pct:+.1f}%"
        arrow = "▲" if yoy_pct >= 0 else "▼"
        cls = "act-delta-up" if yoy_pct >= 0 else "act-delta-down"
        yoy_delta_html = f'<div class="act-kpi-delta {cls}">{arrow} vs prior year</div>'

    c1, c2, c3, c4, c5 = st.columns(5)
    cards = [
        (c1, "Total Volume", f"{total_vol:,.0f}", '<div class="act-kpi-delta act-delta-neutral">Filtered period</div>'),
        (c2, "Avg Monthly Volume", f"{avg_monthly:,.0f}", f'<div class="act-kpi-delta act-delta-neutral">Across {months_count} month(s)</div>'),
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


def _get_filter_metadata(cleaned_df: pd.DataFrame, token: str) -> Tuple[list[str], list[str], Any, Any]:
    meta_cache = st.session_state.get("_filter_meta_cache")
    if meta_cache and meta_cache.get("token") == token:
        return meta_cache["prods"], meta_cache["locs"], meta_cache["min_dt"], meta_cache["max_dt"]
    all_prods = sorted(cleaned_df["Product ID"].astype(str).unique().tolist())
    all_locs = sorted(cleaned_df["Location ID"].astype(str).unique().tolist())
    dt_series = (
        cleaned_df["Date"]
        if pd.api.types.is_datetime64_any_dtype(cleaned_df["Date"])
        else pd.to_datetime(cleaned_df["Date"])
    )
    min_dt = dt_series.min().date()
    max_dt = dt_series.max().date()
    st.session_state["_filter_meta_cache"] = {
        "token": token,
        "prods": all_prods,
        "locs": all_locs,
        "min_dt": min_dt,
        "max_dt": max_dt,
    }
    return all_prods, all_locs, min_dt, max_dt


def render_filters(cleaned_df: pd.DataFrame) -> Tuple[pd.DataFrame, str]:
    """Render sticky filter bar and return (filtered_aggregated_df, granularity)."""
    curr_plan_freq = st.session_state.get("planning_frequency", "Weekly")
    gran_opts = ["Daily", "Weekly", "Monthly"]
    default_gran = curr_plan_freq if curr_plan_freq in gran_opts else "Weekly"

    token = _dataset_cache_token()
    all_prods, all_locs, min_dt, max_dt = _get_filter_metadata(cleaned_df, token)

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
    agg_view_df = _get_or_build_aggregated_view(cleaned_df, token, granularity)
    if granularity in ("Weekly", "Monthly") and granularity != curr_plan_freq:
        st.session_state["planning_frequency"] = granularity
        st.session_state["aggregated_df"] = agg_view_df
        st.session_state["run_output"] = None

    start_dt, end_dt = (
        (date_range[0], date_range[1]) if isinstance(date_range, tuple) and len(date_range) == 2 else (min_dt, max_dt)
    )
    all_prods_selected = len(sel_prods) == len(all_prods)
    all_locs_selected = len(sel_locs) == len(all_locs)
    prods_key = None if all_prods_selected else (tuple(sorted(sel_prods)) if sel_prods else ("__NONE__",))
    locs_key = None if all_locs_selected else (tuple(sorted(sel_locs)) if sel_locs else ("__NONE__",))
    filtered_df = _get_or_build_filtered_view(
        agg_view_df,
        token,
        granularity,
        prods_key,
        locs_key,
        str(start_dt),
        str(end_dt),
    )
    st.session_state["act_filter_cache_key"] = (
        f"{token}:{granularity}:{hash(prods_key)}:{hash(locs_key)}:{start_dt}:{end_dt}"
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

    agg = _cached_trend_resample(
        filtered_df,
        st.session_state.get("act_filter_cache_key", ""),
        "Period",
        spec["freq"],
    )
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
    fig.update_layout(title=None, dragmode="zoom")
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
        filter_key = st.session_state.get("act_filter_cache_key", f"{len(filtered_df)}")
        prod_totals, loc_totals, piv_hm = _cached_breakdown_stats(filtered_df, filter_key, int(top_n))
        b1, b2 = st.columns(2)

        with b1:
            fig_p = go.Figure(
                go.Bar(
                    x=prod_totals["Actual Quantity"],
                    y=prod_totals["Product ID"].astype(str),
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
            fig_l = go.Figure(
                go.Bar(
                    x=loc_totals["Actual Quantity"],
                    y=loc_totals["Location ID"].astype(str),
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

        pivot_df = _get_or_build_pivot_table(
            filtered_df,
            st.session_state.get("act_filter_cache_key", ""),
            granularity,
            tuple(row_dims or ["Product ID"]),
            col_dim,
            tuple(agg_funcs or ["Sum"]),
            val_choice,
        )
        if not pivot_df.empty:
            render_infinite_table(
                pivot_df,
                key="act_pivot",
                export_df_fn=lambda: pivot_df.to_csv(index=False).encode("utf-8"),
            )
            st.download_button(
                label="Export to Excel",
                data=lambda: export_pivot_to_excel(pivot_df, sheet_title=f"{granularity} Actuals Pivot"),
                file_name=f"forecastr_pivot_{granularity.lower()}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
                key="btn_export_pivot",
            )
        else:
            st.info("Select at least one row dimension to render the pivot table.")


@st.fragment
def _render_actuals_analytics_fragment(cleaned_df: pd.DataFrame) -> None:
    """Isolated fragment for filter controls, KPI cards, and tabs so filter tweaks do not rerun the full page."""
    filtered_df, granularity = render_filters(cleaned_df)
    if filtered_df.empty:
        st.warning("No records match your current Product, Location, or Date filters. Adjust filters above to inspect trends.")
    else:
        render_kpis(filtered_df, st.session_state.get("act_filter_cache_key", ""))
        render_tabs(filtered_df, granularity)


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
        _render_actuals_analytics_fragment(val_res.cleaned_df)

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
