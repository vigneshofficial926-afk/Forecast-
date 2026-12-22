"""FastAPI REST backend wrapping Forecastr's existing data, forecasting, validation, and export modules."""

from __future__ import annotations

import io
import json
import math
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import anyio
import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from forecast_app import __version__
from forecast_app.config import (
    ACCURACY_METRICS,
    APP_SUBTITLE,
    APP_TITLE,
    BASE_DIR,
    MODEL_NAMES,
    MONTHLY_HORIZONS,
    ModelParameters,
    WEEKLY_HORIZONS,
    default_seasonal_period,
)
from forecast_app.data.aggregator import (
    aggregate_by_granularity,
    aggregate_historical_data,
    filter_historical_data,
)
from forecast_app.data.column_detector import compute_header_signature, normalize_header
from forecast_app.data.loader import (
    apply_column_mapping,
    clean_transactional_data,
    detect_columns,
    detect_csv_schema_from_sample,
    detect_planning_frequency,
    get_excel_sheet_names,
    load_uploaded_file,
)
from forecast_app.data.validator import ValidationResult, validate_mapped_data
from forecast_app.evaluation.backtester import BacktestConfig
from forecast_app.export.excel_exporter import generate_excel_report
from forecast_app.forecasting.seasonality import detect_dataset_seasonal_period
from forecast_app.services.forecast_service import (
    INELIGIBLE_LABEL,
    ForecastRunOutput,
    run_forecast_pipeline,
    update_selected_models,
)
from forecast_app.services.pivot_service import build_actuals_pivot, export_pivot_to_excel, prepare_pivot_source
from forecast_app.storage.database import ForecastDatabase


@dataclass
class SessionWorkspace:
    """Per-session server state mirroring Forecastr's 4-stage workflow."""

    session_id: str
    raw_df: Optional[pd.DataFrame] = None
    uploaded_filename: str = ""
    sheet_name: Optional[str] = None
    column_mapping: Dict[str, Optional[str]] = field(default_factory=dict)
    planning_frequency: str = "Weekly"
    mapped_df: Optional[pd.DataFrame] = None
    working_mapped_df: Optional[pd.DataFrame] = None
    validation_result: Optional[ValidationResult] = None
    aggregated_df: Optional[pd.DataFrame] = None
    filtered_historical_df: Optional[pd.DataFrame] = None
    run_output: Optional[ForecastRunOutput] = None
    neg_policy: str = "exclude"
    dup_policy: str = "aggregate"
    fill_missing: bool = True
    last_refresh: str = ""


SESSIONS: Dict[str, SessionWorkspace] = {}
UPLOAD_PROGRESS: Dict[str, Dict[str, Any]] = {}
DB = ForecastDatabase()


def _compute_yoy_growth(
    filtered_df: pd.DataFrame,
    granularity: str,
) -> tuple[Optional[float], str]:
    """Compute YoY growth using matched period pairs (up to 12m) and return (pct, label)."""
    if filtered_df.empty:
        return None, "No data"

    dt = pd.to_datetime(filtered_df["Period"])
    period_totals = (
        filtered_df.assign(_p=dt).groupby("_p", sort=True)["Actual Quantity"].sum()
    )

    if granularity in ("Weekly", "Monthly"):
        offset = pd.DateOffset(weeks=52) if granularity == "Weekly" else pd.DateOffset(years=1)
        full_count = 52 if granularity == "Weekly" else 12
        min_count = 4 if granularity == "Weekly" else 2
        unit = "w" if granularity == "Weekly" else "m"

        max_p = period_totals.index.max()
        recent_floor = max_p - offset
        matched = [
            (p, p - offset)
            for p in period_totals.index
            if p > recent_floor and (p - offset) in period_totals.index
        ]
        if len(matched) < min_count:
            return None, "Requires >12m overlap"

        recent_vol = float(sum(period_totals[p] for p, _ in matched))
        prior_vol = float(sum(period_totals[pp] for _, pp in matched))
        if prior_vol <= 0:
            return None, "No prior-year baseline"

        yoy_pct = round(((recent_vol - prior_vol) / prior_vol) * 100.0, 1)
        if len(matched) >= full_count:
            return yoy_pct, "Last 12m vs prior 12m"

        first_p, last_p = matched[0][0], matched[-1][0]
        if granularity == "Monthly":
            span = (
                f"{first_p.strftime('%b')}–{last_p.strftime('%b')} '{last_p.strftime('%y')}"
                if first_p.year == last_p.year
                else f"{first_p.strftime('%b %y')}–{last_p.strftime('%b %y')}"
            )
        else:
            span = (
                f"{first_p.strftime('%b %d')}–{last_p.strftime('%b %d')} '{last_p.strftime('%y')}"
                if first_p.year == last_p.year
                else f"{first_p.strftime('%b %d %y')}–{last_p.strftime('%b %d %y')}"
            )
        return yoy_pct, f"Matched {len(matched)}{unit} ({span} vs prior yr)"

    max_dt, min_dt = dt.max(), dt.min()
    one_yr_ago = max_dt - pd.DateOffset(years=1)
    if one_yr_ago <= min_dt:
        return None, "Requires >12m overlap"

    overlap_start = max(one_yr_ago + pd.Timedelta(days=1), min_dt + pd.DateOffset(years=1))
    overlap_days = int((max_dt - overlap_start).days) + 1
    if overlap_days < 28:
        return None, "Requires >12m overlap"

    prior_start = overlap_start - pd.DateOffset(years=1)
    prior_end = max_dt - pd.DateOffset(years=1)
    recent_vol = float(
        filtered_df.loc[(dt >= overlap_start) & (dt <= max_dt), "Actual Quantity"].sum()
    )
    prior_vol = float(
        filtered_df.loc[(dt >= prior_start) & (dt <= prior_end), "Actual Quantity"].sum()
    )
    if prior_vol <= 0:
        return None, "No prior-year baseline"

    yoy_pct = round(((recent_vol - prior_vol) / prior_vol) * 100.0, 1)
    if overlap_days >= 364:
        return yoy_pct, "Last 12m vs prior 12m"
    return (
        yoy_pct,
        f"Matched {overlap_days}d ({overlap_start.strftime('%b %d')}–{max_dt.strftime('%b %d')} vs prior yr)",
    )


def _get_session(session_id: str) -> SessionWorkspace:
    sess = SESSIONS.get(session_id)
    if sess is None:
        raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found. Upload a dataset first.")
    return sess


def _clean_json_value(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (np.floating, float)):
        return None if (math.isnan(v) or math.isinf(v)) else float(v)
    if isinstance(v, (np.integer, int)):
        return int(v)
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d")
    try:
        if pd.isna(v):
            return None
    except TypeError:
        pass
    return v


def _df_to_records(df: Optional[pd.DataFrame]) -> List[Dict[str, Any]]:
    if df is None or df.empty:
        return []
    records = df.to_dict(orient="records")
    return [{str(k): _clean_json_value(v) for k, v in row.items()} for row in records]


def _serialize_session_summary(sess: SessionWorkspace) -> Dict[str, Any]:
    raw_rows = len(sess.raw_df) if sess.raw_df is not None else 0
    agg_df = sess.aggregated_df
    val_res = sess.validation_result

    if agg_df is not None and not agg_df.empty:
        min_d = pd.to_datetime(agg_df["Period"]).min().strftime("%Y-%m-%d")
        max_d = pd.to_datetime(agg_df["Period"]).max().strftime("%Y-%m-%d")
        products = sorted(agg_df["Product ID"].astype(str).unique().tolist())
        locations = sorted(agg_df["Location ID"].astype(str).unique().tolist())
        series_count = int(agg_df["Series Key"].nunique())
    else:
        min_d, max_d, products, locations, series_count = "", "", [], [], 0

    has_actuals = agg_df is not None and not agg_df.empty
    has_validation = val_res is not None and bool(val_res.is_valid) and val_res.valid_rows > 0
    has_forecast = sess.run_output is not None
    season_info = detect_dataset_seasonal_period(agg_df, sess.planning_frequency)

    return {
        "session_id": sess.session_id,
        "filename": sess.uploaded_filename,
        "sheet_name": sess.sheet_name,
        "raw_rows": raw_rows,
        "planning_frequency": sess.planning_frequency,
        "min_date": min_d,
        "max_date": max_d,
        "products": products,
        "locations": locations,
        "series_count": series_count,
        "last_refresh": sess.last_refresh,
        "detected_seasonal_period": season_info["suggested_period"],
        "detected_seasonal_acf": season_info["top_acf"],
        "stage_status": {
            "actuals_complete": has_actuals,
            "validation_complete": has_validation,
            "forecast_complete": has_forecast,
        },
        "column_mapping": sess.column_mapping,
    }


def _apply_and_prepare(
    sess: SessionWorkspace,
    raw_df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    frequency: Optional[str] = None,
    on_step: Optional[Callable[[str, int], None]] = None,
) -> None:
    if on_step:
        on_step("Cleaning data", 55)
    mapped_df, detected_freq = clean_transactional_data(
        raw_df,
        mapping,
        requested_frequency=frequency,
    )
    if on_step:
        on_step("Aggregating by period", 80)
    val_freq = "Weekly" if detected_freq == "Daily" else detected_freq
    val_res = validate_mapped_data(
        mapped_df,
        frequency=val_freq,
        negative_policy=sess.neg_policy,
        duplicate_policy=sess.dup_policy,
    )
    agg_df = aggregate_by_granularity(val_res.cleaned_df, detected_freq)

    if on_step:
        on_step("Finalizing", 95)
    sess.column_mapping = mapping
    sess.planning_frequency = detected_freq
    sess.mapped_df = mapped_df
    sess.working_mapped_df = mapped_df.copy()
    sess.validation_result = val_res
    sess.aggregated_df = agg_df
    sess.filtered_historical_df = None
    sess.run_output = None
    sess.last_refresh = datetime.now().strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------------------
# Pydantic Request Models
# ---------------------------------------------------------------------------
class ActualsAnalyticsRequest(BaseModel):
    session_id: str
    products: List[str] = Field(default_factory=list)
    locations: List[str] = Field(default_factory=list)
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    granularity: Optional[str] = None  # Daily / Weekly / Monthly
    trend_level: str = "Month"  # Day / Month / Year
    yoy_overlay: bool = False
    top_n: int = 10
    pivot_rows: List[str] = Field(default_factory=lambda: ["Product ID", "Location ID"])
    pivot_col: Optional[str] = None
    pivot_value: str = "Actual Quantity"
    pivot_aggs: List[str] = Field(default_factory=lambda: ["Sum", "Average", "Min", "Max"])


class ValidationRerunRequest(BaseModel):
    session_id: str
    frequency: str = "Weekly"
    negative_policy: str = "exclude"
    duplicate_policy: str = "aggregate"
    fill_missing: bool = True
    edits: List[Dict[str, Any]] = Field(default_factory=list)
    exclude_rows: List[int] = Field(default_factory=list)
    reset_to_original: bool = False


class ConfigSaveRequest(BaseModel):
    config_name: str
    config: Dict[str, Any]


class ForecastRunRequest(BaseModel):
    session_id: str
    frequency: str = "Weekly"
    horizon: int = 12
    primary_metric: str = "WAPE"
    products: List[str] = Field(default_factory=list)
    locations: List[str] = Field(default_factory=list)
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    auto_compare: bool = True
    selected_models: List[str] = Field(default_factory=lambda: list(MODEL_NAMES))
    manual_model_pin: Optional[str] = None
    backtest_strategy: str = "expanding"
    backtest_splits: int = 3
    params: Dict[str, Any] = Field(default_factory=dict)


class ForecastOverrideRequest(BaseModel):
    session_id: str
    series_key: str
    new_model: str
    override_reason: str = ""


# ---------------------------------------------------------------------------
# FastAPI App
# ---------------------------------------------------------------------------
app = FastAPI(title=f"{APP_TITLE} API", version=__version__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "app_title": APP_TITLE,
        "app_subtitle": APP_SUBTITLE,
        "models": MODEL_NAMES,
        "metrics": ACCURACY_METRICS,
        "weekly_horizons": WEEKLY_HORIZONS,
        "monthly_horizons": MONTHLY_HORIZONS,
    }


@app.post("/api/actuals/sheets")
async def inspect_excel_sheets(file: UploadFile = File(...)) -> Dict[str, Any]:
    raw_bytes = await file.read()
    buf = io.BytesIO(raw_bytes)
    sheets: List[str] = []
    if (file.filename or "").lower().endswith(".xlsx"):
        sheets = get_excel_sheet_names(buf)
    return {"sheets": sheets}


@app.get("/api/upload/progress/{upload_id}")
def get_upload_progress(upload_id: str) -> Dict[str, Any]:
    return UPLOAD_PROGRESS.get(
        upload_id,
        {"step": "Reading file", "progress": 0, "status": "processing"},
    )


def _process_upload_sync(
    raw_bytes: bytes,
    filename: str,
    clean_sheet: Optional[str],
    session_id: Optional[str],
    manual_overrides: Optional[str],
    upload_id: Optional[str],
) -> Dict[str, Any]:
    def _set_progress(step: str, pct: int, status: str = "processing") -> None:
        if upload_id:
            UPLOAD_PROGRESS[upload_id] = {"step": step, "progress": pct, "status": status}

    try:
        _set_progress("Reading file", 15)
        date_fmt: Optional[str] = None
        usecols: Optional[List[str]] = None
        detected: Optional[Dict[str, Optional[str]]] = None

        if filename.lower().endswith(".csv"):
            try:
                raw_cols, sample_det, date_fmt = detect_csv_schema_from_sample(io.BytesIO(raw_bytes), db=DB)
                if not manual_overrides and all(
                    sample_det.get(k) for k in ("date", "product_id", "quantity")
                ):
                    detected = sample_det
                    usecols = [
                        c
                        for c in (
                            sample_det.get("date"),
                            sample_det.get("product_id"),
                            sample_det.get("product_desc"),
                            sample_det.get("location_id"),
                            sample_det.get("quantity"),
                        )
                        if c
                    ]
                    usecols = list(dict.fromkeys(usecols))
            except Exception:
                detected = None
                usecols = None

        try:
            raw_df = load_uploaded_file(
                io.BytesIO(raw_bytes),
                filename=filename,
                sheet_name=clean_sheet,
                usecols=usecols,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not load uploaded file: {exc}") from exc

        _set_progress("Detecting columns", 35)
        if detected is None:
            detected = detect_columns(raw_df, db=DB)
        if manual_overrides:
            try:
                overrides = json.loads(manual_overrides)
                if isinstance(overrides, dict):
                    for key in ("date", "product_id", "quantity", "product_desc", "location_id"):
                        val = overrides.get(key)
                        if val and str(val) in raw_df.columns:
                            detected[key] = str(val)
                    if all(detected.get(k) for k in ("date", "product_id", "quantity")):
                        cols_list = [str(c) for c in raw_df.columns]
                        DB.learn_user_mapping(
                            signature=compute_header_signature(cols_list),
                            mapping=detected,
                            normalized_headers={c: normalize_header(c) for c in cols_list},
                        )
            except (json.JSONDecodeError, Exception):
                pass

        missing_items = [
            (key, label)
            for key, label in (
                ("date", "Date"),
                ("product_id", "Product ID"),
                ("quantity", "Actual Sales Quantity"),
            )
            if not detected.get(key)
        ]
        if missing_items:
            missing_labels = [lbl for _, lbl in missing_items]
            raise HTTPException(
                status_code=400,
                detail={
                    "message": (
                        f"Could not automatically detect required column(s): {', '.join(missing_labels)}. "
                        f"Columns found in file: {', '.join(map(str, raw_df.columns))}."
                    ),
                    "missing_fields": [{"key": k, "label": lbl} for k, lbl in missing_items],
                    "available_columns": [str(c) for c in raw_df.columns],
                    "sheet_name": clean_sheet,
                },
            )

        mapping: Dict[str, Optional[str]] = {
            "Date": detected["date"],
            "Product ID": detected["product_id"],
            "Product Description": detected["product_desc"],
            "Location ID": detected["location_id"],
            "Actual Sales Quantity": detected["quantity"],
        }

        sid = session_id or uuid.uuid4().hex[:12]
        sess = SessionWorkspace(
            session_id=sid,
            raw_df=raw_df,
            uploaded_filename=filename,
            sheet_name=clean_sheet,
        )
        try:
            _apply_and_prepare(
                sess,
                raw_df,
                mapping,
                on_step=lambda st_name, pct: _set_progress(st_name, pct),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Could not process uploaded file: {exc}") from exc

        SESSIONS[sid] = sess
        _set_progress("Finalizing", 100, status="done")
        return _serialize_session_summary(sess)
    except HTTPException:
        _set_progress("Error", 100, status="error")
        raise
    except Exception:
        _set_progress("Error", 100, status="error")
        raise


@app.post("/api/upload")
async def upload_actuals(
    file: UploadFile = File(...),
    sheet_name: Optional[str] = Form(None),
    session_id: Optional[str] = Form(None),
    manual_overrides: Optional[str] = Form(None),
    upload_id: Optional[str] = Form(None),
) -> Dict[str, Any]:
    raw_bytes = await file.read()
    filename = file.filename or "uploaded.csv"
    clean_sheet = sheet_name.strip() if sheet_name and sheet_name.strip() else None
    if upload_id:
        UPLOAD_PROGRESS[upload_id] = {"step": "Reading file", "progress": 10, "status": "processing"}
    return await anyio.to_thread.run_sync(
        _process_upload_sync,
        raw_bytes,
        filename,
        clean_sheet,
        session_id,
        manual_overrides,
        upload_id,
    )


@app.post("/api/actuals/analytics")
def actuals_analytics(req: ActualsAnalyticsRequest) -> Dict[str, Any]:
    sess = _get_session(req.session_id)
    if sess.validation_result is None or sess.validation_result.cleaned_df.empty:
        return {"empty": True, "summary": _serialize_session_summary(sess)}

    granularity = req.granularity or sess.planning_frequency or "Weekly"
    if granularity in ("Weekly", "Monthly") and granularity != sess.planning_frequency:
        sess.planning_frequency = granularity
        sess.aggregated_df = aggregate_by_granularity(sess.validation_result.cleaned_df, granularity)
        sess.run_output = None

    agg_view_df = aggregate_by_granularity(sess.validation_result.cleaned_df, granularity)
    filtered_df = filter_historical_data(
        agg_view_df,
        products=req.products if req.products else None,
        locations=req.locations if req.locations else None,
        start_date=pd.to_datetime(req.start_date) if req.start_date else None,
        end_date=pd.to_datetime(req.end_date) if req.end_date else None,
    )

    if filtered_df.empty:
        return {"empty": True, "summary": _serialize_session_summary(sess)}

    # KPIs
    total_vol = float(filtered_df["Actual Quantity"].sum())
    dt = pd.to_datetime(filtered_df["Period"])
    monthly_totals = filtered_df.assign(_ym=dt.dt.to_period("M")).groupby("_ym")["Actual Quantity"].sum()
    avg_monthly = float(monthly_totals.mean()) if not monthly_totals.empty else 0.0
    active_skus = int(filtered_df["Product ID"].nunique())
    n_locs = int(filtered_df["Location ID"].nunique())

    yoy_pct, yoy_label = _compute_yoy_growth(filtered_df, granularity)

    # Trend chart resampling
    freq_code_map = {"Day": "D", "Month": "MS", "Year": "YS"}
    trend_level = req.trend_level if req.trend_level in freq_code_map else "Month"
    base_freq = sess.planning_frequency
    if base_freq in ("Monthly", "Weekly") and trend_level == "Day":
        trend_level = "Month"
    freq_code = freq_code_map[trend_level]

    t_work = filtered_df[["Period", "Actual Quantity"]].copy()
    t_work["Period"] = pd.to_datetime(t_work["Period"])
    trend_agg = (
        t_work.groupby(pd.Grouper(key="Period", freq=freq_code))
        .sum(numeric_only=True)
        .reset_index()
        .sort_values("Period")
    )

    yoy_series: List[Dict[str, Any]] = []
    if req.yoy_overlay and not trend_agg.empty and trend_level != "Year":
        yoy_df = trend_agg.copy()
        yoy_df["Period"] = pd.to_datetime(yoy_df["Period"]) + pd.DateOffset(years=1)
        yoy_df = yoy_df[yoy_df["Period"] <= pd.to_datetime(trend_agg["Period"]).max()]
        yoy_series = _df_to_records(yoy_df)

    # Breakdown Top-N & Seasonality Heatmap
    top_n = max(1, min(25, req.top_n))
    prod_totals = (
        filtered_df.groupby("Product ID", as_index=False)["Actual Quantity"]
        .sum()
        .sort_values("Actual Quantity", ascending=False)
        .head(top_n)
        .sort_values("Actual Quantity", ascending=True)
    )
    loc_totals = (
        filtered_df.groupby("Location ID", as_index=False)["Actual Quantity"]
        .sum()
        .sort_values("Actual Quantity", ascending=False)
        .head(top_n)
        .sort_values("Actual Quantity", ascending=True)
    )

    hm_df = filtered_df.copy()
    hm_dt = pd.to_datetime(hm_df["Period"])
    hm_df["Year"] = hm_dt.dt.year.astype(str)
    hm_df["MonthNum"] = hm_dt.dt.month
    piv_hm = hm_df.pivot_table(
        values="Actual Quantity",
        index="Year",
        columns="MonthNum",
        aggfunc="sum",
        fill_value=0.0,
    )
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    cols_present = [m for m in range(1, 13) if m in piv_hm.columns]
    heatmap_payload = {
        "years": piv_hm.index.tolist(),
        "months": [month_names[m - 1] for m in cols_present],
        "z": [[float(val) for val in row] for row in piv_hm[cols_present].to_numpy()],
    }

    # Pivot Table
    pivot_src = prepare_pivot_source(filtered_df, frequency=granularity)
    pivot_df = build_actuals_pivot(
        pivot_src,
        row_dims=req.pivot_rows or ["Product ID"],
        col_dim=req.pivot_col,
        agg_funcs=req.pivot_aggs or ["Sum"],
        value_col=req.pivot_value,
    )

    return {
        "empty": False,
        "summary": _serialize_session_summary(sess),
        "granularity": granularity,
        "trend_level": trend_level,
        "kpis": {
            "total_volume": round(total_vol, 2),
            "avg_monthly_volume": round(avg_monthly, 2),
            "months_count": int(len(monthly_totals)),
            "active_skus": active_skus,
            "locations": n_locs,
            "yoy_growth_pct": yoy_pct,
            "yoy_label": yoy_label,
        },
        "trend_series": _df_to_records(trend_agg),
        "yoy_series": yoy_series,
        "top_products": _df_to_records(prod_totals),
        "top_locations": _df_to_records(loc_totals),
        "heatmap": heatmap_payload,
        "pivot": {
            "columns": [str(c) for c in pivot_df.columns],
            "rows": _df_to_records(pivot_df),
        },
    }


@app.get("/api/actuals/seasonality/{session_id}")
def detect_session_seasonality(session_id: str, frequency: Optional[str] = None) -> Dict[str, Any]:
    """Detect dominant seasonal period via detrended ACF for the session's aggregated series."""
    sess = _get_session(session_id)
    if sess.validation_result is None or sess.validation_result.cleaned_df.empty:
        raise HTTPException(status_code=400, detail="No cleaned data available for seasonality detection.")
    target_freq = frequency or sess.planning_frequency or "Weekly"
    agg_df = aggregate_by_granularity(sess.validation_result.cleaned_df, target_freq)
    info = detect_dataset_seasonal_period(agg_df, target_freq)
    return {"frequency": target_freq, **info}


@app.post("/api/actuals/pivot-export")
def export_pivot(req: ActualsAnalyticsRequest) -> Response:
    sess = _get_session(req.session_id)
    if sess.validation_result is None or sess.validation_result.cleaned_df.empty:
        raise HTTPException(status_code=400, detail="No cleaned data available for pivot export.")
    granularity = req.granularity or sess.planning_frequency or "Weekly"
    agg_view_df = aggregate_by_granularity(sess.validation_result.cleaned_df, granularity)
    filtered_df = filter_historical_data(
        agg_view_df,
        products=req.products if req.products else None,
        locations=req.locations if req.locations else None,
        start_date=pd.to_datetime(req.start_date) if req.start_date else None,
        end_date=pd.to_datetime(req.end_date) if req.end_date else None,
    )
    pivot_src = prepare_pivot_source(filtered_df, frequency=granularity)
    pivot_df = build_actuals_pivot(
        pivot_src,
        row_dims=req.pivot_rows or ["Product ID"],
        col_dim=req.pivot_col,
        agg_funcs=req.pivot_aggs or ["Sum"],
        value_col=req.pivot_value,
    )
    xlsx_bytes = export_pivot_to_excel(pivot_df, sheet_title=f"{granularity} Actuals Pivot")
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="forecastr_pivot_{granularity.lower()}.xlsx"'},
    )


def _serialize_validation(sess: SessionWorkspace) -> Dict[str, Any]:
    val_res = sess.validation_result
    working_df = sess.working_mapped_df
    if val_res is None:
        raise HTTPException(status_code=400, detail="Validation has not been executed yet.")

    issues_enriched = pd.DataFrame()
    flagged_rows_df = pd.DataFrame()
    if not val_res.issues_df.empty and working_df is not None and "_source_row" in working_df.columns:
        issues_enriched = val_res.issues_df.merge(
            working_df,
            left_on="Source Row",
            right_on="_source_row",
            how="left",
        ).drop(columns=["_source_row"], errors="ignore")

        flagged_nums = sorted(val_res.issues_df["Source Row"].unique().tolist())
        issue_map = (
            val_res.issues_df.groupby("Source Row")["Issue Type"]
            .apply(lambda s: ", ".join(sorted(set(s))))
            .to_dict()
        )
        flagged_rows_df = working_df[working_df["_source_row"].isin(flagged_nums)].copy()
        flagged_rows_df["Flagged Issues"] = flagged_rows_df["_source_row"].map(issue_map)

    return {
        "summary": _serialize_session_summary(sess),
        "total_rows": val_res.total_rows,
        "valid_rows": val_res.valid_rows,
        "invalid_rows": val_res.invalid_rows,
        "is_valid": val_res.is_valid,
        "counts": val_res.counts,
        "summary_messages": val_res.summary_messages,
        "policies": {
            "frequency": "Weekly" if sess.planning_frequency == "Daily" else sess.planning_frequency,
            "negative_policy": sess.neg_policy,
            "duplicate_policy": sess.dup_policy,
            "fill_missing": sess.fill_missing,
        },
        "issues": _df_to_records(issues_enriched if not issues_enriched.empty else val_res.issues_df),
        "flagged_rows": _df_to_records(flagged_rows_df),
        "missing_periods": _df_to_records(val_res.missing_periods_df),
    }


@app.get("/api/validation/{session_id}")
def get_validation(session_id: str) -> Dict[str, Any]:
    sess = _get_session(session_id)
    return _serialize_validation(sess)


@app.post("/api/validation/rerun")
def rerun_validation(req: ValidationRerunRequest) -> Dict[str, Any]:
    sess = _get_session(req.session_id)
    if sess.mapped_df is None:
        raise HTTPException(status_code=400, detail="No mapped dataset available.")

    if req.reset_to_original:
        sess.working_mapped_df = sess.mapped_df.copy()
    else:
        working = (sess.working_mapped_df if sess.working_mapped_df is not None else sess.mapped_df).copy()
        edit_cols = ["Date", "Product ID", "Product Description", "Location ID", "Actual Sales Quantity"]
        for edit in req.edits:
            src_row = edit.get("_source_row")
            if src_row is None:
                continue
            mask = working["_source_row"] == int(src_row)
            for col in edit_cols:
                if col in edit:
                    val = edit[col]
                    working.loc[mask, col] = pd.NA if (val == "" or val is None) else val
        if req.exclude_rows:
            excl_set = {int(x) for x in req.exclude_rows}
            working = working[~working["_source_row"].isin(excl_set)].copy()
        sess.working_mapped_df = working

    sess.neg_policy = req.negative_policy
    sess.dup_policy = req.duplicate_policy
    sess.fill_missing = req.fill_missing
    sess.planning_frequency = req.frequency

    val_res = validate_mapped_data(
        sess.working_mapped_df,
        frequency=req.frequency,
        negative_policy=req.negative_policy,
        duplicate_policy=req.duplicate_policy,
    )
    agg_df = aggregate_historical_data(
        val_res.cleaned_df,
        frequency=req.frequency,
        fill_missing_periods=req.fill_missing,
    )
    sess.validation_result = val_res
    sess.aggregated_df = agg_df
    sess.filtered_historical_df = None
    sess.run_output = None
    sess.last_refresh = datetime.now().strftime("%Y-%m-%d %H:%M")

    return _serialize_validation(sess)


@app.get("/api/configs")
def list_configs() -> Dict[str, Any]:
    return {"configs": DB.list_configs()}


@app.get("/api/configs/{config_name}")
def load_config(config_name: str) -> Dict[str, Any]:
    cfg = DB.load_config(config_name)
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Config '{config_name}' not found.")
    return {"config_name": config_name, "config": cfg}


@app.post("/api/configs")
def save_config(req: ConfigSaveRequest) -> Dict[str, Any]:
    DB.save_config(req.config_name.strip() or "default_config", req.config)
    return {"status": "saved", "config_name": req.config_name}


def _serialize_forecast_output(sess: SessionWorkspace, run_out: ForecastRunOutput) -> Dict[str, Any]:
    wb_df = run_out.workbench_df
    comp_df = run_out.comparison_df
    sel_fc_df = run_out.selected_forecasts_df
    hist_df = sess.filtered_historical_df if sess.filtered_historical_df is not None else sess.aggregated_df

    total_hist = float(hist_df["Actual Quantity"].sum()) if hist_df is not None and not hist_df.empty else 0.0
    fc_only = sel_fc_df[sel_fc_df["Record Type"] == "Forecast"] if not sel_fc_df.empty else pd.DataFrame()
    total_fc = float(fc_only["Forecast"].sum()) if not fc_only.empty else 0.0

    eligible_best = wb_df[wb_df["Best Model"] != INELIGIBLE_LABEL]["Best Model"] if not wb_df.empty else pd.Series(dtype=str)
    best_model_kpi = str(eligible_best.mode().iloc[0]) if not eligible_best.empty else INELIGIBLE_LABEL

    active_comp = comp_df[(comp_df["Model Status"] == "Valid") & (comp_df["Is Selected"] == True)] if not comp_df.empty else pd.DataFrame()  # noqa: E712
    if active_comp.empty and not comp_df.empty:
        active_comp = comp_df[(comp_df["Model Status"] == "Valid") & (comp_df["Is Best"] == True)]  # noqa: E712

    bt_wape = (
        round(float(active_comp["WAPE"].mean()), 2)
        if not active_comp.empty and active_comp["WAPE"].notna().any()
        else None
    )
    bt_bias = (
        round(float(active_comp["Forecast Bias"].mean()), 2)
        if not active_comp.empty and active_comp["Forecast Bias"].notna().any()
        else None
    )

    audit_df = DB.list_override_audit(run_id=run_out.run_id)
    return {
        "summary": _serialize_session_summary(sess),
        "run_id": run_out.run_id,
        "created_at": run_out.created_at,
        "frequency": run_out.frequency,
        "horizon": run_out.horizon,
        "primary_metric": run_out.primary_metric,
        "kpis": {
            "best_fit_model": best_model_kpi,
            "backtesting_wape": bt_wape,
            "forecast_bias": bt_bias,
            "total_forecast_qty": round(total_fc, 2),
            "total_historical_qty": round(total_hist, 2),
            "series_count": len(wb_df),
            "override_count": int(wb_df["Manually Adjusted Forecast"].notna().sum()) if "Manually Adjusted Forecast" in wb_df.columns else 0,
        },
        "series_best_models": run_out.series_best_models,
        "series_selected_models": run_out.series_selected_models,
        "series_eligibility_status": run_out.series_eligibility_status,
        "series_messages": run_out.series_messages,
        "workbench": _df_to_records(wb_df),
        "comparison": _df_to_records(comp_df),
        "selected_forecasts": _df_to_records(sel_fc_df),
        "all_forecasts": _df_to_records(run_out.all_forecasts_df),
        "audit_log": _df_to_records(audit_df),
    }


@app.post("/api/forecast/run")
def run_forecast(req: ForecastRunRequest) -> Dict[str, Any]:
    sess = _get_session(req.session_id)
    if sess.validation_result is None or not sess.validation_result.is_valid:
        raise HTTPException(status_code=400, detail="Validated historical data is not ready.")

    agg_df = aggregate_historical_data(
        sess.validation_result.cleaned_df,
        frequency=req.frequency,
        fill_missing_periods=sess.fill_missing,
    )
    sess.planning_frequency = req.frequency
    sess.aggregated_df = agg_df

    filtered_df = filter_historical_data(
        agg_df,
        products=req.products if req.products else None,
        locations=req.locations if req.locations else None,
        start_date=pd.to_datetime(req.start_date) if req.start_date else None,
        end_date=pd.to_datetime(req.end_date) if req.end_date else None,
    )
    if filtered_df.empty:
        raise HTTPException(status_code=400, detail="No historical records match the selected Product/Location/Date filters.")

    p = req.params
    wma_weights = p.get("wma_weights") or [0.1, 0.2, 0.3, 0.4]
    params = ModelParameters(
        ma_window=int(p.get("ma_window", 4)),
        wma_weights=[float(x) for x in wma_weights],
        seasonal_period=int(p.get("seasonal_period", default_seasonal_period(req.frequency))),
        auto_seasonal_period=bool(p.get("auto_seasonal_period", False)),
        ses_alpha=float(p["ses_alpha"]) if p.get("ses_alpha") is not None else None,
        holt_alpha=float(p["holt_alpha"]) if p.get("holt_alpha") is not None else None,
        holt_beta=float(p["holt_beta"]) if p.get("holt_beta") is not None else None,
        holt_damped_trend=bool(p.get("holt_damped_trend", False)),
        hw_trend=None if p.get("hw_trend") in (None, "none") else str(p.get("hw_trend", "add")),
        hw_seasonal=None if p.get("hw_seasonal") in (None, "none") else str(p.get("hw_seasonal", "add")),
        hw_damped_trend=bool(p.get("hw_damped_trend", False)),
        lr_include_seasonality=bool(p.get("lr_include_seasonality", True)),
        croston_alpha=float(p.get("croston_alpha", 0.1)),
        croston_method=str(p.get("croston_method", "classic")),
        croston_require_intermittent=bool(p.get("croston_require_intermittent", True)),
        confidence_level=float(p.get("confidence_level", 0.95)),
    )
    bt_config = BacktestConfig(
        strategy=req.backtest_strategy,
        n_splits=int(req.backtest_splits),
        primary_metric=req.primary_metric,
    )
    manual_overrides = (
        {s_key: req.manual_model_pin for s_key in filtered_df["Series Key"].unique()}
        if (req.manual_model_pin and req.manual_model_pin != "(Auto-Select Best Model)")
        else None
    )

    run_output = run_forecast_pipeline(
        aggregated_df=filtered_df,
        frequency=req.frequency,
        horizon=int(req.horizon),
        selected_models=list(MODEL_NAMES) if req.auto_compare else req.selected_models,
        auto_compare=req.auto_compare,
        params=params,
        backtest_config=bt_config,
        manual_model_overrides=manual_overrides,
    )
    sess.filtered_historical_df = filtered_df
    sess.run_output = run_output
    sess.last_refresh = datetime.now().strftime("%Y-%m-%d %H:%M")

    valid_comp = (
        run_output.comparison_df[run_output.comparison_df["Model Status"] == "Valid"]
        if not run_output.comparison_df.empty and "Model Status" in run_output.comparison_df.columns
        else pd.DataFrame()
    )
    avg_wape = float(valid_comp["WAPE"].mean()) if not valid_comp.empty and valid_comp["WAPE"].notna().any() else None
    top_model = run_output.workbench_df["Best Model"].mode().iloc[0] if not run_output.workbench_df.empty else "N/A"
    DB.save_forecast_run(
        run_id=run_output.run_id,
        frequency=req.frequency,
        horizon=int(req.horizon),
        primary_metric=req.primary_metric,
        config={"params": asdict(params), "backtest": asdict(bt_config)},
        summary={
            "series_count": len(run_output.series_selected_models),
            "top_model": top_model,
            "avg_wape": round(avg_wape, 2) if avg_wape is not None else None,
        },
        comparison_df=run_output.comparison_df,
        forecast_df=run_output.selected_forecasts_df,
        all_forecasts_df=run_output.all_forecasts_df,
    )

    for s_key, sel_m in run_output.series_selected_models.items():
        best_m = run_output.series_best_models.get(s_key, "")
        if sel_m != best_m and sel_m not in ("N/A", INELIGIBLE_LABEL):
            prod_id, loc_id = [part.strip() for part in s_key.split("|", 1)]
            DB.record_manual_override(
                run_id=run_output.run_id,
                series_key=s_key,
                product_id=prod_id,
                location_id=loc_id,
                best_fit_model=best_m,
                previous_model=best_m,
                new_model=sel_m,
                override_reason="Initial manual override configured in Forecast Configuration",
            )

    return _serialize_forecast_output(sess, run_output)


@app.post("/api/forecast/override")
def override_forecast_model(req: ForecastOverrideRequest) -> Dict[str, Any]:
    sess = _get_session(req.session_id)
    if sess.run_output is None:
        raise HTTPException(status_code=400, detail="No forecast run available to override.")

    hist_df = sess.filtered_historical_df if sess.filtered_historical_df is not None else sess.aggregated_df
    if hist_df is None:
        raise HTTPException(status_code=400, detail="Historical data missing.")

    prev_model = sess.run_output.series_selected_models.get(req.series_key, INELIGIBLE_LABEL)
    best_model = sess.run_output.series_best_models.get(req.series_key, INELIGIBLE_LABEL)
    updated = update_selected_models(sess.run_output, hist_df, {req.series_key: req.new_model})
    sess.run_output = updated

    if req.new_model != prev_model:
        prod_id, loc_id = [part.strip() for part in req.series_key.split("|", 1)]
        DB.record_manual_override(
            run_id=updated.run_id,
            series_key=req.series_key,
            product_id=prod_id,
            location_id=loc_id,
            best_fit_model=best_model,
            previous_model=prev_model,
            new_model=req.new_model,
            override_reason=req.override_reason or ("Reset to automatic Best Fit" if req.new_model == best_model else ""),
        )

    return _serialize_forecast_output(sess, updated)


@app.get("/api/forecast/export/{session_id}")
def export_forecast_workbook(session_id: str) -> Response:
    sess = _get_session(session_id)
    if sess.run_output is None or sess.raw_df is None:
        raise HTTPException(status_code=400, detail="Generate forecasts before exporting.")
    hist_df = sess.filtered_historical_df if sess.filtered_historical_df is not None else sess.aggregated_df
    xlsx_bytes = generate_excel_report(
        uploaded_actuals_df=sess.raw_df,
        historical_data_df=hist_df,
        run_output=sess.run_output,
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="forecastr_report_{sess.run_output.run_id}.xlsx"'},
    )


@app.post("/api/session/reset/{session_id}")
def reset_session(session_id: str) -> Dict[str, Any]:
    SESSIONS.pop(session_id, None)
    return {"status": "reset"}


# Serve built Meta Astryx React frontend if present
FRONTEND_DIST = BASE_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str) -> FileResponse:
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(
            str(FRONTEND_DIST / "index.html"),
            headers={"Cache-Control": "no-store"},
        )
