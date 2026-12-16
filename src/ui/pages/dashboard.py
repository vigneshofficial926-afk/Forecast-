"""Dashboard page: portfolio KPIs, demand & forecast charts, and run history."""

from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from src.storage import ForecastStore
from src.ui.charts import (
    plot_accuracy_comparison,
    plot_algorithm_totals_bar,
    plot_historical_demand,
    plot_portfolio_actual_vs_forecast,
)
from src.ui.styles import render_kpi_card, render_page_header


def render_dashboard_page(store: ForecastStore) -> None:
    render_page_header(
        "Demand Forecasting Dashboard",
        "Executive overview of historical actuals, forecast accuracy, and model performance.",
    )

    agg_df: pd.DataFrame = st.session_state.get("aggregated_df", pd.DataFrame())
    run_out = st.session_state.get("forecast_run")

    if agg_df.empty and run_out is None:
        st.info(
            "No actuals data uploaded yet. Navigate to **Upload Actuals** in the sidebar to upload an Excel (.xlsx) or CSV sales history file."
        )
        runs = store.list_forecast_runs(limit=10)
        if runs:
            st.subheader("Saved Forecast Run History (SQLite)")
            hist_df = pd.DataFrame(
                [
                    {
                        "Run ID": r["id"],
                        "Timestamp": r["run_timestamp"],
                        "Frequency": r["frequency"],
                        "Horizon": r["horizon"],
                        "Metric": r["primary_metric"],
                        "Series Count": r["series_count"],
                        "Historical Qty": round(r["total_actual_qty"], 2),
                        "Forecast Qty": round(r["total_forecast_qty"], 2),
                        "Best Model": r["best_overall_model"] or "-",
                        "Avg WAPE (%)": round(r["avg_wape"], 2) if r["avg_wape"] is not None else None,
                    }
                    for r in runs
                ]
            )
            st.dataframe(hist_df, use_container_width=True, hide_index=True)
        return

    if run_out is None:
        # Pre-forecast view from aggregated actuals
        total_actual = float(agg_df["Actual Sales Quantity"].sum())
        n_products = int(agg_df["Product ID"].nunique())
        n_periods = int(agg_df["Period"].nunique())

        c1, c2, c3, c4, c5, c6 = st.columns(6)
        with c1:
            render_kpi_card("Historical Actual Qty", f"{total_actual:,.0f}")
        with c2:
            render_kpi_card("Total Forecast Qty", "Pending", "Run forecast to populate")
        with c3:
            render_kpi_card("Products Uploaded", f"{n_products}")
        with c4:
            render_kpi_card("Time Periods", f"{n_periods}")
        with c5:
            render_kpi_card("Best Model", "Pending")
        with c6:
            render_kpi_card("Average WAPE", "Pending")

        st.plotly_chart(
            plot_historical_demand(agg_df, title="Historical Demand Trend"),
            use_container_width=True,
        )
        st.info("Configure parameters and run forecasting on the **Forecast Configuration** page.")
        return

    # Full forecast-populated dashboard
    kpis = run_out.summary_kpis()
    n_products = len({b.product_id for b in run_out.series_bundles.values()})

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    with c1:
        render_kpi_card("Historical Actual Qty", f"{kpis['total_actual']:,.0f}")
    with c2:
        render_kpi_card("Total Forecast Qty", f"{kpis['total_forecast']:,.0f}", f"{run_out.horizon} {run_out.frequency} periods")
    with c3:
        render_kpi_card("Products Forecasted", f"{n_products}", f"{kpis['series_count']} Product-Location series")
    with c4:
        render_kpi_card("Time Periods", f"{kpis['period_count']}")
    with c5:
        render_kpi_card("Best Performing Model", kpis["best_overall_model"] or "N/A")
    with c6:
        avg_wape_str = f"{kpis['avg_wape']:.2f}%" if kpis["avg_wape"] is not None else "N/A"
        render_kpi_card("Average WAPE", avg_wape_str)

    st.markdown("<div style='height:0.75rem'></div>", unsafe_allow_html=True)

    # Build portfolio actual vs forecast time series
    actual_frames = []
    forecast_frames = []
    algo_totals: dict[str, float] = {}

    for b in run_out.series_bundles.values():
        actual_frames.append(b.history.rename("qty").reset_index().rename(columns={"index": "Period"}))
        sel = b.active_result
        if sel and sel.is_valid:
            forecast_frames.append(
                pd.DataFrame({"Period": b.future_dates, "qty": sel.forecast})
            )
        for m_name, res in b.model_forecasts.items():
            if res.is_valid:
                algo_totals[m_name] = algo_totals.get(m_name, 0.0) + float(np.sum(res.forecast))

    agg_actuals = (
        pd.concat(actual_frames, ignore_index=True).groupby("Period")["qty"].sum().sort_index()
        if actual_frames
        else pd.Series(dtype=float)
    )
    agg_forecast = (
        pd.concat(forecast_frames, ignore_index=True).groupby("Period")["qty"].sum().sort_index()
        if forecast_frames
        else pd.Series(dtype=float)
    )

    col_left, col_right = st.columns(2)
    with col_left:
        st.plotly_chart(
            plot_portfolio_actual_vs_forecast(agg_actuals, agg_forecast),
            use_container_width=True,
        )
    with col_right:
        st.plotly_chart(
            plot_algorithm_totals_bar(algo_totals),
            use_container_width=True,
        )

    # Bottom row: Historical demand trend + Forecast accuracy comparison across models
    all_comp = run_out.build_all_model_comparison_df()
    avg_acc_df = pd.DataFrame()
    if not all_comp.empty and "WAPE (%)" in all_comp.columns:
        avg_acc_df = (
            all_comp.dropna(subset=["WAPE (%)"])
            .groupby("Model Name", as_index=False)["WAPE (%)"]
            .mean()
            .sort_values("WAPE (%)")
        )

    col_b1, col_b2 = st.columns(2)
    with col_b1:
        st.plotly_chart(
            plot_historical_demand(agg_df, title="Historical Demand Trend"),
            use_container_width=True,
        )
    with col_b2:
        st.plotly_chart(
            plot_accuracy_comparison(
                avg_acc_df,
                metric_col="WAPE (%)",
                title="Average Forecast Error by Algorithm (WAPE %)",
            ),
            use_container_width=True,
        )

    runs = store.list_forecast_runs(limit=10)
    if runs:
        with st.expander("Recent Forecast Runs (Saved in SQLite)", expanded=False):
            hist_df = pd.DataFrame(
                [
                    {
                        "Run ID": r["id"],
                        "Timestamp": r["run_timestamp"],
                        "Frequency": r["frequency"],
                        "Horizon": r["horizon"],
                        "Metric": r["primary_metric"],
                        "Series": r["series_count"],
                        "Historical Qty": round(r["total_actual_qty"], 2),
                        "Forecast Qty": round(r["total_forecast_qty"], 2),
                        "Best Model": r["best_overall_model"] or "-",
                        "Avg WAPE (%)": round(r["avg_wape"], 2) if r["avg_wape"] is not None else None,
                    }
                    for r in runs
                ]
            )
            st.dataframe(hist_df, use_container_width=True, hide_index=True)
