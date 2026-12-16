"""Model Comparison page: out-of-sample backtest metrics, ranking, and manual override."""

from __future__ import annotations

import streamlit as st

from src.pipeline import ForecastRunOutput
from src.ui.charts import plot_accuracy_comparison, plot_backtest_fit
from src.ui.styles import render_kpi_card, render_page_header


def render_model_comparison_page() -> None:
    render_page_header(
        "Model Evaluation & Comparison",
        "Leakage-free rolling-origin backtesting across all eligible statistical models.",
    )

    run_out: ForecastRunOutput | None = st.session_state.get("forecast_run")
    if run_out is None or not run_out.series_bundles:
        st.info("No forecast run available. Configure and execute a forecast on **Forecast Configuration**.")
        return

    keys = list(run_out.series_bundles.keys())
    labels = {f"{pid} | {lid}": (pid, lid) for pid, lid in keys}
    selected_label = st.selectbox("Select Product | Location Series", options=list(labels.keys()))
    prod_id, loc_id = labels[selected_label]
    bundle = run_out.get_bundle(prod_id, loc_id)
    if bundle is None or bundle.backtest is None:
        st.warning("No backtest report available for the selected series.")
        return

    bt = bundle.backtest
    if bt.note:
        st.warning(bt.note)

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Best Backtest Model", bt.best_model or "None")
    with k2:
        render_kpi_card("Active Selected Model", bundle.selected_model or "None", "Manual Override" if bundle.manual_override else "Auto-Selected")
    with k3:
        render_kpi_card("Validation Periods", f"{bt.validation_periods}", f"{run_out.window_mode.title()} window")
    with k4:
        render_kpi_card("Ranking Metric", bt.effective_metric)

    comp_df = bt.to_comparison_dataframe()
    display_cols = [
        "Model Name",
        "MAE",
        "RMSE",
        "WAPE (%)",
        "MAPE (%)",
        "Forecast Bias (%)",
        "Forecast Accuracy %",
        "Model Status",
        "Rank",
    ]
    display_df = comp_df[[c for c in display_cols if c in comp_df.columns]]

    st.subheader("Model Comparison Table")
    st.dataframe(display_df, use_container_width=True, hide_index=True)

    # Manual override selector
    valid_models = [
        name
        for name, res in bundle.model_forecasts.items()
        if res.is_valid
    ]
    if valid_models:
        st.subheader("Select Active Model for This Series")
        oc1, oc2 = st.columns([3, 1])
        with oc1:
            current_idx = valid_models.index(bundle.selected_model) if bundle.selected_model in valid_models else 0
            override_choice = st.selectbox(
                "Active Forecasting Model",
                options=valid_models,
                index=current_idx,
                help="Defaults to the best out-of-sample backtest model. Choose another model to manually override.",
            )
        with oc2:
            st.markdown("<div style='height:1.7rem'></div>", unsafe_allow_html=True)
            if st.button("Apply Model Selection", type="primary"):
                run_out.override_model(prod_id, loc_id, override_choice)
                st.success(f"Active model for {prod_id} | {loc_id} set to **{override_choice}**.")
                st.rerun()

    # Visualizations
    metric_col = "WAPE (%)"
    if bt.effective_metric == "MAE":
        metric_col = "MAE"
    elif bt.effective_metric == "RMSE":
        metric_col = "RMSE"
    elif bt.effective_metric == "MAPE" and "MAPE (%)" in display_df.columns and display_df["MAPE (%)"].notna().any():
        metric_col = "MAPE (%)"

    c_left, c_right = st.columns(2)
    with c_left:
        st.plotly_chart(
            plot_accuracy_comparison(display_df, metric_col=metric_col),
            use_container_width=True,
        )
    with c_right:
        inspect_models = [m for m, ev in bt.evaluations.items() if ev.status == "Valid"]
        if inspect_models:
            default_m = bundle.selected_model if bundle.selected_model in inspect_models else inspect_models[0]
            inspect_choice = st.selectbox(
                "Inspect Backtest Predictions for Model",
                options=inspect_models,
                index=inspect_models.index(default_m),
            )
            st.plotly_chart(
                plot_backtest_fit(bundle.history, bt, inspect_choice),
                use_container_width=True,
            )
        else:
            st.info("No models had sufficient valid backtest predictions to plot.")
