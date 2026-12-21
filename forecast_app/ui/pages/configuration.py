"""Stage 3 UI: Forecast Configuration & Model Execution."""

from __future__ import annotations

from dataclasses import asdict
from typing import Dict, List, Optional

import pandas as pd
import streamlit as st

from forecast_app.config import (
    ACCURACY_METRICS,
    MODEL_NAMES,
    MONTHLY_HORIZONS,
    ModelParameters,
    WEEKLY_HORIZONS,
    default_seasonal_period,
)
from forecast_app.data.aggregator import aggregate_historical_data, filter_historical_data
from forecast_app.data.validator import ValidationResult
from forecast_app.evaluation.backtester import BacktestConfig
from forecast_app.services.forecast_service import run_forecast_pipeline
from forecast_app.storage.database import ForecastDatabase
from forecast_app.ui.styles import render_page_header, render_section_title


def _execute_and_persist(
    db: ForecastDatabase,
    filtered_df: pd.DataFrame,
    frequency: str,
    horizon: int,
    selected_models: List[str],
    auto_compare: bool,
    params: ModelParameters,
    bt_config: BacktestConfig,
    manual_model_pin: Optional[str],
) -> None:
    manual_overrides: Optional[Dict[str, str]] = None
    if manual_model_pin and manual_model_pin != "(Auto-Select Best Model)":
        manual_overrides = {s_key: manual_model_pin for s_key in filtered_df["Series Key"].unique()}

    total_series = int(filtered_df["Series Key"].nunique()) if "Series Key" in filtered_df.columns else 0
    with st.status(
        f"Running chronological backtesting across {total_series:,} series...",
        expanded=True,
    ) as status_box:
        progress_bar = st.progress(
            0.0,
            text=f"Backtesting 0 of {total_series:,} series",
        )

        def _on_progress(done: int, total: int) -> None:
            frac = min(1.0, float(done) / max(1, int(total)))
            progress_bar.progress(
                frac,
                text=f"Backtesting {done:,} of {total:,} series",
            )

        run_output = run_forecast_pipeline(
            aggregated_df=filtered_df,
            frequency=frequency,
            horizon=int(horizon),
            selected_models=selected_models,
            auto_compare=auto_compare,
            params=params,
            backtest_config=bt_config,
            manual_model_overrides=manual_overrides,
            progress_callback=_on_progress,
        )
        progress_bar.progress(
            1.0,
            text=f"Completed {total_series:,} of {total_series:,} series. Saving snapshot...",
        )

        st.session_state["filtered_historical_df"] = filtered_df
        st.session_state["run_output"] = run_output

        valid_comp = (
            run_output.comparison_df[run_output.comparison_df["Model Status"] == "Valid"]
            if not run_output.comparison_df.empty and "Model Status" in run_output.comparison_df.columns
            else pd.DataFrame()
        )
        avg_wape = (
            float(valid_comp["WAPE"].mean())
            if not valid_comp.empty and valid_comp["WAPE"].notna().any()
            else None
        )
        top_model = (
            run_output.workbench_df["Best Model"].mode().iloc[0]
            if not run_output.workbench_df.empty
            else "N/A"
        )
        db.save_forecast_run(
            run_id=run_output.run_id,
            frequency=frequency,
            horizon=int(horizon),
            primary_metric=bt_config.primary_metric,
            config={"params": asdict(params), "backtest": asdict(bt_config)},
            summary={
                "series_count": len(run_output.series_selected_models),
                "top_model": top_model,
                "avg_wape": round(avg_wape, 2) if avg_wape is not None else None,
                "hist_start": str(pd.to_datetime(filtered_df["Period"]).min().date()),
                "hist_end": str(pd.to_datetime(filtered_df["Period"]).max().date()),
            },
            comparison_df=run_output.comparison_df,
            forecast_df=run_output.selected_forecasts_df,
            all_forecasts_df=run_output.all_forecasts_df,
        )

        for s_key, sel_m in run_output.series_selected_models.items():
            best_m = run_output.series_best_models.get(s_key, "")
            if sel_m != best_m and sel_m not in ("N/A", "No Eligible Best Fit"):
                prod_id, loc_id = [part.strip() for part in s_key.split("|", 1)]
                db.record_manual_override(
                    run_id=run_output.run_id,
                    series_key=s_key,
                    product_id=prod_id,
                    location_id=loc_id,
                    best_fit_model=best_m,
                    previous_model=best_m,
                    new_model=sel_m,
                    override_reason="Initial manual override configured in Forecast Configuration",
                )

        status_box.update(
            label=f"Completed forecasting for {total_series:,} series ({run_output.run_id})",
            state="complete",
            expanded=False,
        )

    st.success(
        f"Snapshot `{run_output.run_id}` saved for {len(run_output.series_selected_models)} "
        "Product-Location series. Proceed to **Forecast Results**."
    )


def render_forecast_configuration(db: ForecastDatabase) -> None:
    """Render Stage 3: Forecast Configuration with Run All Models and Run Selected Models."""
    render_page_header(
        "Stage 3 — Forecast Configuration",
        "Configure planning scope, horizon, statistical parameters, backtesting rules, and run forecasting models.",
    )

    val_res: Optional[ValidationResult] = st.session_state.get("validation_result")
    agg_df: Optional[pd.DataFrame] = st.session_state.get("aggregated_df")
    if agg_df is None or agg_df.empty or val_res is None or not val_res.is_valid:
        st.warning("Upstream validated data is not ready. Complete **1. Actuals Analysis** and **2. Data Validation** first.")
        if st.button("← Go to Data Validation", type="primary"):
            st.session_state["active_page"] = "Data Validation"
            st.rerun()
        return

    saved_configs = db.list_configs()
    if saved_configs:
        with st.expander("Load Saved Configuration (SQLite)", expanded=False):
            cfg_names = [c["config_name"] for c in saved_configs]
            chosen_cfg = st.selectbox("Saved Configurations", options=cfg_names)
            if st.button("Load Selected Configuration"):
                loaded = db.load_config(chosen_cfg)
                if loaded:
                    st.session_state["loaded_config"] = loaded
                    st.success(f"Loaded configuration '{chosen_cfg}'.")

    loaded_cfg = st.session_state.get("loaded_config", {})
    curr_freq = st.session_state.get("planning_frequency", loaded_cfg.get("frequency", "Weekly"))

    render_section_title("1. Planning Frequency, Horizon & Historical Period")
    c1, c2, c3, c4 = st.columns([1.2, 1.2, 1.4, 2.0])
    with c1:
        frequency = st.selectbox(
            "Planning Frequency",
            options=["Weekly", "Monthly"],
            index=0 if curr_freq == "Weekly" else 1,
        )
        if frequency != curr_freq and val_res is not None:
            agg_df = aggregate_historical_data(val_res.cleaned_df, frequency=frequency, fill_missing_periods=True)
            st.session_state["planning_frequency"] = frequency
            st.session_state["aggregated_df"] = agg_df

    with c2:
        horizon_opts = WEEKLY_HORIZONS if frequency == "Weekly" else MONTHLY_HORIZONS
        default_h = loaded_cfg.get("horizon", horizon_opts[min(2, len(horizon_opts) - 1)])
        if default_h not in horizon_opts:
            default_h = horizon_opts[0]
        horizon = st.selectbox("Forecast Horizon", options=horizon_opts, index=horizon_opts.index(default_h))

    with c3:
        primary_metric = st.selectbox(
            "Model Evaluation Metric",
            options=ACCURACY_METRICS,
            index=ACCURACY_METRICS.index(loaded_cfg.get("primary_metric", "WAPE")),
            help="WAPE is recommended as default because it handles zero actuals safely.",
        )

    p_series = agg_df["Period"] if pd.api.types.is_datetime64_any_dtype(agg_df["Period"]) else pd.to_datetime(agg_df["Period"])
    min_dt = p_series.min().date()
    max_dt = p_series.max().date()
    with c4:
        date_range = st.date_input(
            "Historical Period Range",
            value=(min_dt, max_dt),
            min_value=min_dt,
            max_value=max_dt,
            help="Trim the historical period window if you want to forecast from an earlier cutoff.",
        )
    start_dt, end_dt = (
        (date_range[0], date_range[1]) if isinstance(date_range, tuple) and len(date_range) == 2 else (min_dt, max_dt)
    )

    render_section_title("2. Product & Location Scope")
    all_products = sorted(agg_df["Product ID"].astype(str).unique().tolist())
    all_locations = sorted(agg_df["Location ID"].astype(str).unique().tolist())
    default_prods = all_products if len(all_products) <= 50 else []
    default_locs = all_locations if len(all_locations) <= 50 else []
    s1, s2 = st.columns(2)
    with s1:
        selected_products = st.multiselect("Product Selection (empty = all)", options=all_products, default=default_prods)
    with s2:
        selected_locations = st.multiselect("Location Selection (empty = all)", options=all_locations, default=default_locs)

    p_dt = pd.to_datetime(agg_df["Period"]) if not pd.api.types.is_datetime64_any_dtype(agg_df["Period"]) else agg_df["Period"]
    scope_mask = (p_dt >= pd.Timestamp(start_dt)) & (p_dt <= pd.Timestamp(end_dt))
    if selected_products:
        scope_mask &= agg_df["Product ID"].astype(str).isin(selected_products)
    if selected_locations:
        scope_mask &= agg_df["Location ID"].astype(str).isin(selected_locations)
    scope_series_count = int(agg_df.loc[scope_mask, "Series Key"].nunique())
    st.caption(
        f"Scope: **{scope_series_count:,}** Product × Location time series across **{int(scope_mask.sum()):,}** periods."
    )

    render_section_title("3. Algorithms, Selection Mode & Backtesting")
    m1, m2, m3 = st.columns([2.2, 1.4, 1.0])
    with m1:
        selected_models = st.multiselect(
            "Forecasting Algorithms (for Run Selected Models)",
            options=MODEL_NAMES,
            default=loaded_cfg.get("selected_models", MODEL_NAMES[:6]),
        )
    with m2:
        bt_strategy = st.selectbox(
            "Backtesting Strategy",
            options=["expanding", "rolling"],
            format_func=lambda s: "Expanding Window" if s == "expanding" else "Fixed Rolling Window",
        )
    with m3:
        bt_splits = st.number_input("Validation Splits", min_value=1, max_value=10, value=3, step=1)

    sel_mode_col1, sel_mode_col2 = st.columns(2)
    with sel_mode_col1:
        selection_mode = st.radio(
            "Model Selection Mode",
            options=["Automatic Model Comparison (Rank Best by Evaluation Metric)", "Manual Model Override"],
            index=0,
            horizontal=False,
        )
    with sel_mode_col2:
        manual_pin: Optional[str] = None
        if selection_mode.startswith("Manual"):
            pin_pool = selected_models if selected_models else MODEL_NAMES
            manual_pin = st.selectbox("Manually Select Primary Model", options=pin_pool)
        else:
            st.caption("Best-performing eligible model per Product-Location series will be automatically selected via backtesting (you can still override per series in Forecast Results).")

    render_section_title("4. Model Parameters")
    with st.expander("Configure Statistical Model Parameters", expanded=False):
        p1, p2, p3 = st.columns(3)
        with p1:
            ma_window = st.number_input("Moving Average Window", min_value=1, max_value=52, value=4, step=1)
            wma_text = st.text_input("WMA Weights (oldest to newest)", value="0.1, 0.2, 0.3, 0.4")
            seasonal_period = st.number_input(
                "Seasonal Period (m)",
                min_value=2,
                max_value=104,
                value=default_seasonal_period(frequency),
                step=1,
            )
            confidence_level = st.slider("Prediction Interval Confidence", min_value=0.80, max_value=0.99, value=0.95, step=0.01)

        with p2:
            ses_auto = st.checkbox("Auto-optimize SES alpha", value=True)
            ses_alpha = None if ses_auto else st.slider("SES alpha", 0.01, 0.99, 0.25, 0.01)
            holt_damped = st.checkbox("Holt's Damped Trend", value=False)
            holt_auto = st.checkbox("Auto-optimize Holt alpha & beta", value=True)
            holt_alpha = None if holt_auto else st.slider("Holt alpha", 0.01, 0.99, 0.25, 0.01)
            holt_beta = None if holt_auto else st.slider("Holt beta", 0.01, 0.99, 0.10, 0.01)

        with p3:
            hw_trend = st.selectbox("Holt-Winters Trend", options=["add", "mul", "none"], index=0)
            hw_seasonal = st.selectbox("Holt-Winters Seasonal", options=["add", "mul", "none"], index=0)
            hw_damped = st.checkbox("Holt-Winters Damped Trend", value=False)
            lr_seasonal = st.checkbox("Linear Regression Fourier Seasonality", value=True)
            croston_alpha = st.slider("Croston Smoothing Alpha", 0.01, 0.99, 0.10, 0.01)
            croston_method = st.selectbox("Croston Variant", options=["classic", "sba"], index=0)
            croston_req_int = st.checkbox("Require intermittent demand for Croston", value=True)

    try:
        wma_weights: List[float] = [float(x.strip()) for x in wma_text.split(",") if x.strip()]
        if not wma_weights or any(w < 0 for w in wma_weights) or sum(wma_weights) <= 0:
            raise ValueError("Invalid WMA weights")
    except ValueError:
        st.error("WMA Weights must be comma-separated non-negative numbers with positive sum.")
        return

    params = ModelParameters(
        ma_window=int(ma_window),
        wma_weights=wma_weights,
        seasonal_period=int(seasonal_period),
        ses_alpha=ses_alpha,
        holt_alpha=holt_alpha,
        holt_beta=holt_beta,
        holt_damped_trend=holt_damped,
        hw_trend=None if hw_trend == "none" else hw_trend,
        hw_seasonal=None if hw_seasonal == "none" else hw_seasonal,
        hw_damped_trend=hw_damped,
        lr_include_seasonality=lr_seasonal,
        croston_alpha=float(croston_alpha),
        croston_method=croston_method,
        croston_require_intermittent=croston_req_int,
        confidence_level=float(confidence_level),
    )
    bt_config = BacktestConfig(strategy=bt_strategy, n_splits=int(bt_splits), primary_metric=primary_metric)

    # Save configuration + Run All / Run Selected actions
    render_section_title("5. Execute Forecasting")
    act1, act2, act3 = st.columns([1.8, 1.2, 1.2])
    with act1:
        cfg_name = st.text_input("Configuration Preset Name", value="default_config")
        if st.button("Save Configuration Preset"):
            db.save_config(
                cfg_name.strip() or "default_config",
                {
                    "frequency": frequency,
                    "horizon": int(horizon),
                    "primary_metric": primary_metric,
                    "selected_models": selected_models,
                    "params": asdict(params),
                    "backtest": asdict(bt_config),
                },
            )
            st.success(f"Saved configuration '{cfg_name}'.")

    with act2:
        st.write("")
        st.write("")
        run_all_clicked = st.button("Run All Models (9)", type="primary", width="stretch")
    with act3:
        st.write("")
        st.write("")
        run_sel_clicked = st.button(
            f"Run Selected Models ({len(selected_models)})",
            width="stretch",
            disabled=(len(selected_models) == 0),
        )

    if run_all_clicked or run_sel_clicked:
        filtered_df = filter_historical_data(
            agg_df,
            products=selected_products or None,
            locations=selected_locations or None,
            start_date=pd.Timestamp(start_dt),
            end_date=pd.Timestamp(end_dt),
        )
        if filtered_df.empty:
            st.error("No historical records match the selected Product, Location, and Date filters.")
            return

        if run_all_clicked:
            _execute_and_persist(
                db=db,
                filtered_df=filtered_df,
                frequency=frequency,
                horizon=int(horizon),
                selected_models=list(MODEL_NAMES),
                auto_compare=True,
                params=params,
                bt_config=bt_config,
                manual_model_pin=manual_pin,
            )
        else:
            _execute_and_persist(
                db=db,
                filtered_df=filtered_df,
                frequency=frequency,
                horizon=int(horizon),
                selected_models=selected_models,
                auto_compare=False,
                params=params,
                bt_config=bt_config,
                manual_model_pin=manual_pin,
            )

    st.divider()
    nav1, _, nav2 = st.columns([1.5, 2.5, 1.8])
    with nav1:
        if st.button("← Back to Data Validation", width="stretch"):
            st.session_state["active_page"] = "Data Validation"
            st.rerun()
    with nav2:
        has_run = st.session_state.get("run_output") is not None
        if st.button("Continue to Forecast Results →", type="primary", width="stretch", disabled=not has_run):
            st.session_state["active_page"] = "Forecast Results"
            st.rerun()
