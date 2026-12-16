"""Forecast Results & Interactive Forecast Workbench page."""

from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from src.pipeline import ForecastRunOutput
from src.ui.charts import plot_actual_vs_forecast, plot_algorithm_comparison_series
from src.ui.styles import render_kpi_card, render_page_header


def render_forecast_results_page() -> None:
    render_page_header(
        "Forecast Results & Workbench",
        "Inspect future demand forecasts, uncertainty intervals, and compare algorithms per Product + Location.",
    )

    run_out: ForecastRunOutput | None = st.session_state.get("forecast_run")
    if run_out is None or not run_out.series_bundles:
        st.info("No forecast results yet. Run a forecast from **Forecast Configuration**.")
        return

    tab_workbench, tab_series, tab_all = st.tabs(
        ["Forecast Workbench", "Individual Series Forecast & Chart", "All Future Forecasts Table"]
    )

    with tab_workbench:
        st.subheader("Interactive Forecast Workbench")
        st.caption(
            "Total Historical Actual vs. Horizon Forecast totals across algorithms for each Product + Location."
        )
        wb_df = run_out.build_workbench_df()
        st.dataframe(wb_df, use_container_width=True, hide_index=True)

        st.markdown("---")
        st.subheader("Switch Active Algorithm for a Product + Location")
        keys = list(run_out.series_bundles.keys())
        labels = {f"{pid} | {lid}": (pid, lid) for pid, lid in keys}
        wc1, wc2, wc3 = st.columns([2, 2, 1])
        with wc1:
            wb_label = st.selectbox("Product | Location", options=list(labels.keys()), key="wb_series_sel")
            wb_pid, wb_lid = labels[wb_label]
            wb_bundle = run_out.get_bundle(wb_pid, wb_lid)
        valid_wb_models = (
            [m for m, r in wb_bundle.model_forecasts.items() if r.is_valid] if wb_bundle else []
        )
        with wc2:
            if valid_wb_models and wb_bundle:
                idx = valid_wb_models.index(wb_bundle.selected_model) if wb_bundle.selected_model in valid_wb_models else 0
                new_model = st.selectbox("Select Forecasting Algorithm", options=valid_wb_models, index=idx, key="wb_model_sel")
            else:
                new_model = None
                st.warning("No valid models for this series.")
        with wc3:
            st.markdown("<div style='height:1.7rem'></div>", unsafe_allow_html=True)
            if new_model and st.button("Update Selection", type="primary", key="wb_apply_btn"):
                run_out.override_model(wb_pid, wb_lid, new_model)
                st.success(f"Updated {wb_pid} | {wb_lid} to **{new_model}**.")
                st.rerun()

    with tab_series:
        keys = list(run_out.series_bundles.keys())
        labels = {f"{pid} | {lid}": (pid, lid) for pid, lid in keys}

        sc1, sc2 = st.columns(2)
        with sc1:
            sel_label = st.selectbox("Select Product | Location", options=list(labels.keys()), key="series_detail_sel")
            pid, loc_id = labels[sel_label]
            bundle = run_out.get_bundle(pid, loc_id)

        if bundle is None:
            return

        valid_models = [m for m, r in bundle.model_forecasts.items() if r.is_valid]
        with sc2:
            if valid_models:
                default_idx = valid_models.index(bundle.selected_model) if bundle.selected_model in valid_models else 0
                preview_model = st.selectbox(
                    "Preview Algorithm",
                    options=valid_models,
                    index=default_idx,
                    key="series_algo_preview",
                    help="Switch algorithms to compare curves and forecast tables side by side.",
                )
            else:
                st.error("No forecasting algorithm produced a valid forecast for this series.")
                return

        preview_res = bundle.model_forecasts[preview_model]
        hist_total = float(bundle.history.sum())
        fut_total = float(np.sum(preview_res.forecast))
        ev = bundle.backtest.evaluations.get(preview_model) if bundle.backtest else None
        wape_txt = f"{ev.metrics.wape * 100.0:.2f}%" if (ev and ev.metrics and ev.metrics.wape is not None) else "N/A"

        k1, k2, k3, k4, k5 = st.columns(5)
        with k1:
            render_kpi_card("Historical Actual Total", f"{hist_total:,.1f}")
        with k2:
            render_kpi_card("Future Forecast Total", f"{fut_total:,.1f}", f"{run_out.horizon} periods")
        with k3:
            render_kpi_card("Previewing Model", preview_model)
        with k4:
            render_kpi_card("Best Backtest Model", bundle.best_model or "N/A")
        with k5:
            render_kpi_card("Backtest WAPE", wape_txt)

        if preview_model != bundle.selected_model:
            if st.button(f"Set '{preview_model}' as Active Selected Model for {pid} | {loc_id}"):
                run_out.override_model(pid, loc_id, preview_model)
                st.rerun()

        st.plotly_chart(
            plot_actual_vs_forecast(
                bundle.history,
                bundle.future_dates,
                preview_res,
                title=f"{pid} | {loc_id} — Historical Actuals vs. {preview_model}",
            ),
            use_container_width=True,
        )

        # Historical + Future combined table (matching Section 6 format)
        st.subheader("Period-by-Period Actuals & Forecast Table")
        hist_rows = [
            {
                "Period": dt.strftime("%Y-%m-%d"),
                "Actual": round(float(val), 2),
                "Forecast": "-",
                "Lower Bound": "-",
                "Upper Bound": "-",
            }
            for dt, val in zip(bundle.history.index, bundle.history.values)
        ]
        fut_rows = []
        for idx, dt in enumerate(bundle.future_dates):
            lb = f"{preview_res.lower_bound[idx]:.2f}" if preview_res.lower_bound is not None else "-"
            ub = f"{preview_res.upper_bound[idx]:.2f}" if preview_res.upper_bound is not None else "-"
            fut_rows.append(
                {
                    "Period": dt.strftime("%Y-%m-%d"),
                    "Actual": "-",
                    "Forecast": round(float(preview_res.forecast[idx]), 2),
                    "Lower Bound": lb,
                    "Upper Bound": ub,
                }
            )
        combined_tbl = pd.DataFrame(hist_rows + fut_rows)
        st.dataframe(combined_tbl, use_container_width=True, hide_index=True, height=360)

        st.plotly_chart(
            plot_algorithm_comparison_series(
                bundle.history,
                bundle.future_dates,
                bundle.model_forecasts,
                title=f"{pid} | {loc_id} — All Eligible Algorithms Comparison",
            ),
            use_container_width=True,
        )

        # Show inapplicable / failed diagnostics if any
        skipped = [
            {"Model": name, "Status": res.status, "Explanation": res.reason}
            for name, res in bundle.model_forecasts.items()
            if not res.is_valid
        ]
        if skipped:
            with st.expander("Inapplicable or Skipped Models Diagnostics", expanded=False):
                st.dataframe(pd.DataFrame(skipped), use_container_width=True, hide_index=True)

    with tab_all:
        fut_df = run_out.build_future_forecasts_df()
        if fut_df.empty:
            st.warning("No future forecast rows available.")
            return
        fc1, fc2 = st.columns(2)
        with fc1:
            prod_filter = st.multiselect(
                "Filter by Product ID",
                options=sorted(fut_df["Product ID"].unique().tolist()),
                default=[],
            )
        with fc2:
            loc_filter = st.multiselect(
                "Filter by Location ID",
                options=sorted(fut_df["Location ID"].unique().tolist()),
                default=[],
            )
        view_df = fut_df.copy()
        if prod_filter:
            view_df = view_df[view_df["Product ID"].isin(prod_filter)]
        if loc_filter:
            view_df = view_df[view_df["Location ID"].isin(loc_filter)]
        st.dataframe(view_df, use_container_width=True, hide_index=True)
