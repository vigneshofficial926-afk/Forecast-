"""Forecast Configuration page: horizon, scope, models, parameters, and execution."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict

import pandas as pd
import streamlit as st

from src.config import (
    ACCURACY_METRICS,
    DEFAULT_MA_WINDOW,
    DEFAULT_MODEL_PARAMS,
    DEFAULT_SEASONAL_PERIOD,
    FREQUENCIES,
    HORIZON_OPTIONS,
    MODEL_NAMES,
)
from src.data import aggregate_sales, get_series_keys, validate_sales_data
from src.pipeline import execute_forecast_pipeline
from src.storage import ForecastStore
from src.ui.styles import render_page_header


def render_forecast_config_page(store: ForecastStore) -> None:
    render_page_header(
        "Forecast Configuration",
        "Configure planning frequency, horizon, scope, statistical algorithms, and model parameters.",
    )

    mapped_df: pd.DataFrame = st.session_state.get("mapped_df", pd.DataFrame())
    if mapped_df.empty:
        st.info("Upload and validate historical sales data first on **Upload Actuals**.")
        return

    # Optional saved configuration profiles from SQLite
    saved_configs = store.list_configs(limit=10)
    if saved_configs:
        with st.expander("Load Saved Configuration Profile", expanded=False):
            opts = {f"#{c['id']} - {c['name']} ({c['frequency']}, H={c['horizon']})": c for c in saved_configs}
            chosen_label = st.selectbox("Saved Profiles", options=list(opts.keys()))
            if st.button("Load Selected Profile"):
                cfg = opts[chosen_label]
                st.session_state["frequency"] = cfg["frequency"]
                st.session_state["horizon"] = cfg["horizon"]
                st.session_state["primary_metric"] = cfg["primary_metric"]
                st.session_state["model_params"] = cfg["model_params"]
                st.session_state["selected_models"] = cfg["selected_models"]
                st.success(f"Loaded configuration '{cfg['name']}'.")
                st.rerun()

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        cur_freq = st.session_state.get("frequency", "Weekly")
        frequency = st.selectbox(
            "Forecast Frequency",
            options=list(FREQUENCIES),
            index=list(FREQUENCIES).index(cur_freq),
        )
    with col_f2:
        horizon_choices = HORIZON_OPTIONS[frequency]
        cur_h = st.session_state.get("horizon", horizon_choices[1] if len(horizon_choices) > 1 else horizon_choices[0])
        if cur_h not in horizon_choices:
            cur_h = horizon_choices[0]
        horizon = st.selectbox(
            f"Forecast Horizon ({'Weeks' if frequency == 'Weekly' else 'Months'})",
            options=horizon_choices,
            index=horizon_choices.index(cur_h),
        )
    with col_f3:
        primary_metric = st.selectbox(
            "Primary Accuracy Metric",
            options=list(ACCURACY_METRICS),
            index=list(ACCURACY_METRICS).index(st.session_state.get("primary_metric", "WAPE")),
            help="WAPE is recommended and automatically used instead of MAPE when actuals contain zeros.",
        )

    # Re-aggregate cleanly if frequency changed
    fill_gaps = st.session_state.get("fill_missing_periods", True)
    allow_neg = st.session_state.get("allow_negative", False)
    dedup_exact = st.session_state.get("deduplicate_exact", False)

    if frequency != st.session_state.get("frequency") or st.session_state.get("aggregated_df") is None:
        report = validate_sales_data(
            mapped_df,
            frequency=frequency,
            allow_negative=allow_neg,
            deduplicate_exact=dedup_exact,
        )
        base_agg_df = aggregate_sales(report.cleaned_df, frequency=frequency, fill_missing_periods=fill_gaps)
        st.session_state["frequency"] = frequency
        st.session_state["validation_report"] = report
        st.session_state["aggregated_df"] = base_agg_df
    else:
        report = st.session_state["validation_report"]
        base_agg_df = st.session_state["aggregated_df"]

    if base_agg_df.empty:
        st.error("No valid aggregated records available for forecasting.")
        return

    # Product, Location & Historical Date Range selection
    st.subheader("1. Forecast Scope & Historical Range")
    all_products = sorted(base_agg_df["Product ID"].unique().tolist())
    all_locations = sorted(base_agg_df["Location ID"].unique().tolist())
    has_real_locations = not (len(all_locations) == 1 and all_locations[0] == "DEFAULT")

    min_dt = pd.to_datetime(base_agg_df["Period"]).min().date()
    max_dt = pd.to_datetime(base_agg_df["Period"]).max().date()

    sc1, sc2 = st.columns(2)
    with sc1:
        select_all_prods = st.checkbox("Select All Products", value=True)
        if select_all_prods:
            selected_products = all_products
            st.caption(f"All {len(all_products)} product(s) selected.")
        else:
            selected_products = st.multiselect(
                "Select Product(s)",
                options=all_products,
                default=all_products[: min(5, len(all_products))],
            )

    with sc2:
        if has_real_locations:
            select_all_locs = st.checkbox("Select All Locations", value=True)
            if select_all_locs:
                selected_locations = all_locations
                st.caption(f"All {len(all_locations)} location(s) selected.")
            else:
                selected_locations = st.multiselect(
                    "Select Location(s)",
                    options=all_locations,
                    default=all_locations,
                )
        else:
            selected_locations = all_locations
            st.caption("Location ID was not mapped — treating each Product as a single series.")

    dr1, dr2 = st.columns(2)
    with dr1:
        start_date = st.date_input("Historical Start Date", value=min_dt, min_value=min_dt, max_value=max_dt)
    with dr2:
        end_date = st.date_input("Historical End Date", value=max_dt, min_value=min_dt, max_value=max_dt)

    # Model selection & backtesting options
    st.subheader("2. Model Selection & Backtesting")
    m1, m2 = st.columns([2, 1])
    with m1:
        selected_models = st.multiselect(
            "Forecasting Algorithms to Evaluate",
            options=MODEL_NAMES,
            default=st.session_state.get("selected_models", MODEL_NAMES),
        )
    with m2:
        auto_compare = st.checkbox(
            "Automatic Model Comparison & Best Selection",
            value=True,
            help="Ranks all eligible models via out-of-sample backtesting and selects the top performer.",
        )
        manual_default = None
        if not auto_compare and selected_models:
            manual_default = st.selectbox("Default Model", options=selected_models)

    bt1, bt2 = st.columns(2)
    with bt1:
        window_mode = st.selectbox(
            "Backtest Validation Method",
            options=["expanding", "rolling"],
            format_func=lambda x: "Expanding Window (Rolling Origin)" if x == "expanding" else "Sliding / Rolling Window",
        )
    with bt2:
        val_steps_opt = st.number_input(
            "Backtest Validation Periods (0 = Auto)",
            min_value=0,
            max_value=52,
            value=0,
            step=1,
            help="0 automatically selects 25% of history (min 3, max 12 periods).",
        )

    rolling_train_win = None
    if window_mode == "rolling":
        rolling_train_win = int(
            st.number_input("Rolling Training Window Size (Periods)", min_value=4, max_value=260, value=24)
        )

    # Algorithm Hyperparameters
    st.subheader("3. Algorithm Parameters")
    default_sp = DEFAULT_SEASONAL_PERIOD[frequency]
    default_ma = DEFAULT_MA_WINDOW[frequency]
    user_params: Dict[str, Dict[str, Any]] = deepcopy(DEFAULT_MODEL_PARAMS)

    with st.expander("Configure Statistical Parameters", expanded=False):
        p1, p2, p3 = st.columns(3)
        with p1:
            ma_window = int(st.number_input("Moving Average Window (SMA & WMA)", min_value=2, max_value=52, value=default_ma))
            seasonal_period = int(
                st.number_input(
                    "Seasonal Period (m)",
                    min_value=2,
                    max_value=53,
                    value=default_sp,
                    help="Typical values: 52 for Weekly annual cycle, 12 for Monthly annual cycle, 4 for Quarterly.",
                )
            )
            croston_alpha = float(st.slider("Croston Smoothing Alpha", 0.05, 0.50, 0.10, 0.05))
            croston_variant = st.selectbox("Croston Variant", options=["standard", "sba"])

        with p2:
            ses_auto = st.checkbox("SES: Auto-optimize alpha", value=True)
            ses_alpha = float(st.slider("SES Alpha (manual)", 0.05, 0.95, 0.30, 0.05, disabled=ses_auto))
            holt_auto = st.checkbox("Holt: Auto-optimize alpha & beta", value=True)
            holt_damped = st.checkbox("Holt: Damped Trend", value=False)
            holt_alpha = float(st.slider("Holt Alpha (manual)", 0.05, 0.95, 0.30, 0.05, disabled=holt_auto))
            holt_beta = float(st.slider("Holt Beta (manual)", 0.05, 0.95, 0.10, 0.05, disabled=holt_auto))

        with p3:
            hw_auto = st.checkbox("Holt-Winters: Auto-optimize parameters", value=True)
            hw_trend = st.selectbox("Holt-Winters Trend Mode", options=["add", "mul", None], index=0)
            hw_seasonal = st.selectbox("Holt-Winters Seasonal Mode", options=["add", "mul"], index=0)
            hw_damped = st.checkbox("Holt-Winters: Damped Trend", value=False, disabled=(hw_trend is None))
            lr_seasonal = st.checkbox("Linear Regression: Include Seasonal Dummies", value=False)

        user_params["Simple Moving Average"] = {"window": ma_window}
        user_params["Weighted Moving Average"] = {"window": ma_window}
        user_params["Seasonal Naive Forecast"] = {"seasonal_period": seasonal_period}
        user_params["Simple Exponential Smoothing"] = {"auto_optimize": ses_auto, "smoothing_level": ses_alpha}
        user_params["Holt's Linear Trend"] = {
            "auto_optimize": holt_auto,
            "smoothing_level": holt_alpha,
            "smoothing_trend": holt_beta,
            "damped_trend": holt_damped,
        }
        user_params["Holt-Winters Exponential Smoothing"] = {
            "auto_optimize": hw_auto,
            "seasonal_period": seasonal_period,
            "trend": hw_trend,
            "seasonal": hw_seasonal,
            "damped_trend": hw_damped,
        }
        user_params["Linear Regression"] = {
            "include_seasonality": lr_seasonal,
            "seasonal_period": seasonal_period,
        }
        user_params["Croston's Method"] = {
            "alpha": croston_alpha,
            "variant": croston_variant,
        }

    if "Seasonal Naive Forecast" not in user_params:
        seasonal_period = default_sp

    # Save configuration profile option
    cfg_col1, cfg_col2 = st.columns([3, 1])
    with cfg_col1:
        profile_name = st.text_input("Optional Configuration Name (to save in SQLite)", placeholder="e.g. Weekly 12W Standard")
    with cfg_col2:
        st.markdown("<div style='height:1.7rem'></div>", unsafe_allow_html=True)
        if st.button("Save Config Profile"):
            if profile_name.strip():
                store.save_config(
                    name=profile_name.strip(),
                    frequency=frequency,
                    horizon=horizon,
                    primary_metric=primary_metric,
                    model_params=user_params,
                    selected_models=selected_models,
                )
                st.success(f"Saved profile '{profile_name.strip()}'.")
            else:
                st.warning("Enter a configuration name first.")

    st.divider()

    if st.button("Run Statistical Forecast", type="primary", use_container_width=True):
        if not selected_products or not selected_locations:
            st.error("Select at least one Product and one Location.")
            return
        if not selected_models:
            st.error("Select at least one forecasting algorithm.")
            return
        if start_date >= end_date:
            st.error("Historical Start Date must be earlier than End Date.")
            return

        filtered_cleaned = report.cleaned_df[
            (report.cleaned_df["Product ID"].isin(selected_products))
            & (report.cleaned_df["Location ID"].isin(selected_locations))
        ]
        scoped_agg_df = aggregate_sales(
            filtered_cleaned,
            frequency=frequency,
            start_date=pd.Timestamp(start_date),
            end_date=pd.Timestamp(end_date),
            fill_missing_periods=fill_gaps,
        )
        series_keys = get_series_keys(scoped_agg_df)
        if not series_keys:
            st.error("No data remains after applying Product, Location, and Date filters.")
            return

        with st.spinner(f"Running backtesting & forecasting across {len(series_keys)} Product-Location series..."):
            run_out = execute_forecast_pipeline(
                aggregated_df=scoped_agg_df,
                series_keys=series_keys,
                frequency=frequency,
                horizon=horizon,
                selected_models=selected_models,
                model_params=user_params,
                seasonal_period=seasonal_period,
                primary_metric=primary_metric,
                auto_select_best=auto_compare,
                manual_default_model=manual_default,
                window_mode=window_mode,
                rolling_train_window=rolling_train_win,
                validation_steps=None if val_steps_opt == 0 else int(val_steps_opt),
            )

        st.session_state["horizon"] = horizon
        st.session_state["primary_metric"] = primary_metric
        st.session_state["model_params"] = user_params
        st.session_state["selected_models"] = selected_models
        st.session_state["scoped_aggregated_df"] = scoped_agg_df
        st.session_state["forecast_run"] = run_out

        # Persist summary run to SQLite
        kpis = run_out.summary_kpis()
        series_summaries = []
        for (pid, lid), b in run_out.series_bundles.items():
            sel_res = b.active_result
            ev = b.backtest.evaluations.get(b.selected_model) if (b.backtest and b.selected_model) else None
            series_summaries.append(
                {
                    "product_id": pid,
                    "location_id": lid,
                    "selected_model": b.selected_model or "None",
                    "best_model": b.best_model,
                    "wape": round(ev.metrics.wape * 100.0, 2) if (ev and ev.metrics and ev.metrics.wape is not None) else None,
                    "mae": round(ev.metrics.mae, 2) if (ev and ev.metrics) else None,
                    "rmse": round(ev.metrics.rmse, 2) if (ev and ev.metrics) else None,
                    "forecast_total": float(sel_res.forecast.sum()) if (sel_res and sel_res.is_valid) else 0.0,
                }
            )
        store.save_forecast_run(
            frequency=frequency,
            horizon=horizon,
            primary_metric=primary_metric,
            series_count=kpis["series_count"],
            total_actual_qty=kpis["total_actual"],
            total_forecast_qty=kpis["total_forecast"],
            best_overall_model=kpis["best_overall_model"],
            avg_wape=kpis["avg_wape"],
            config_snapshot={
                "seasonal_period": seasonal_period,
                "window_mode": window_mode,
                "selected_models": selected_models,
            },
            series_summaries=series_summaries,
        )

        st.success(
            f"Forecast completed for **{len(run_out.series_bundles)}** series across **{horizon} {frequency.lower()}** periods! "
            "Explore **Model Comparison**, **Forecast Results**, **Dashboard**, or **Export Reports**."
        )
