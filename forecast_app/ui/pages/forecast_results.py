"""Stage 4 UI: Automatic Best Fit Forecast Results, Model Comparison Table, Overrides & Audit History."""

from __future__ import annotations

from typing import Optional

import pandas as pd
import streamlit as st

from forecast_app.export.excel_exporter import generate_excel_report
from forecast_app.services.forecast_service import INELIGIBLE_LABEL, ForecastRunOutput, update_selected_models
from forecast_app.storage.database import ForecastDatabase
from forecast_app.ui.charts import (
    plot_accuracy_comparison,
    plot_actual_vs_forecast,
    plot_algorithm_forecast_comparison,
    plot_best_fit_distribution,
    plot_future_forecast_trend,
    plot_historical_vs_best_fit,
)
from forecast_app.ui.infinite_table import render_infinite_table
from forecast_app.ui.styles import render_kpi_card, render_page_header, render_section_title


def _style_comparison_table(df: pd.DataFrame) -> object:
    """Visually highlight Best Fit and Manual Override rows in the Model Comparison table."""

    def _highlight_row(row: pd.Series) -> list[str]:
        status = str(row.get("Selection Status", ""))
        if status == "Best Fit (Auto-Selected)":
            return ["background-color: #ECFDF5; color: #065F46; font-weight: 600;"] * len(row)
        if status == "Manual Override (Selected)":
            return ["background-color: #EFF6FF; color: #1E3A8A; font-weight: 600;"] * len(row)
        if status.startswith("Ineligible"):
            return ["color: #94A3B8;"] * len(row)
        return [""] * len(row)

    return df.style.apply(_highlight_row, axis=1).format(
        {
            "WAPE": lambda v: f"{v:.2f}%" if pd.notna(v) else "-",
            "MAE": lambda v: f"{v:,.2f}" if pd.notna(v) else "-",
            "RMSE": lambda v: f"{v:,.2f}" if pd.notna(v) else "-",
            "MAPE": lambda v: f"{v:.2f}%" if pd.notna(v) else "-",
            "Forecast Bias": lambda v: f"{v:+.2f}%" if pd.notna(v) else "-",
            "Model Rank": lambda v: f"{int(v)}" if pd.notna(v) else "-",
        }
    )


def _build_series_view_df(
    hist_df: pd.DataFrame,
    run_output: ForecastRunOutput,
    series_key: str,
    inspected_model: str,
) -> pd.DataFrame:
    """Build combined Historical Actual + Statistical Forecast + Best Fit + Manual Override table."""
    hist_series = hist_df[hist_df["Series Key"] == series_key].sort_values("Period")
    best_model = run_output.series_best_models.get(series_key, INELIGIBLE_LABEL)
    selected_model = run_output.series_selected_models.get(series_key, INELIGIBLE_LABEL)
    is_overridden = selected_model not in ("N/A", INELIGIBLE_LABEL) and selected_model != best_model

    def _model_map(m_name: str) -> dict[str, dict[str, Optional[float]]]:
        if m_name in ("N/A", INELIGIBLE_LABEL) or run_output.all_forecasts_df.empty:
            return {}
        sub = run_output.all_forecasts_df[
            (run_output.all_forecasts_df["Series Key"] == series_key)
            & (run_output.all_forecasts_df["Model Name"] == m_name)
            & (run_output.all_forecasts_df["Record Type"] == "Forecast")
        ].sort_values("Period")
        return {
            str(r["Period"]): {
                "fc": round(float(r["Forecast"]), 2) if pd.notna(r["Forecast"]) else None,
                "lb": round(float(r["Lower Bound"]), 2) if pd.notna(r["Lower Bound"]) else None,
                "ub": round(float(r["Upper Bound"]), 2) if pd.notna(r["Upper Bound"]) else None,
            }
            for _, r in sub.iterrows()
        }

    inspected_map = _model_map(inspected_model)
    best_map = _model_map(best_model)
    selected_map = _model_map(selected_model)

    rows = []
    for _, r in hist_series.iterrows():
        rows.append(
            {
                "Period": pd.Timestamp(r["Period"]).strftime("%Y-%m-%d"),
                "Record Type": "Historical",
                "Actual": round(float(r["Actual Quantity"]), 2),
                "Forecast": None,
                "Statistical Forecast": None,
                "Best Fit Forecast": None,
                "Manually Adjusted Forecast": None,
                "Lower Bound": None,
                "Upper Bound": None,
                "Model Name": inspected_model,
            }
        )

    for p_str in sorted(inspected_map.keys() or best_map.keys() or selected_map.keys()):
        insp = inspected_map.get(p_str, {})
        best = best_map.get(p_str, {})
        sel = selected_map.get(p_str, {})
        rows.append(
            {
                "Period": p_str,
                "Record Type": "Forecast",
                "Actual": None,
                "Forecast": insp.get("fc"),
                "Statistical Forecast": insp.get("fc"),
                "Best Fit Forecast": best.get("fc"),
                "Manually Adjusted Forecast": sel.get("fc") if is_overridden else None,
                "Lower Bound": insp.get("lb"),
                "Upper Bound": insp.get("ub"),
                "Model Name": inspected_model,
            }
        )
    return pd.DataFrame(rows)


def _render_paginated_df(
    df: pd.DataFrame,
    key_prefix: str,
    page_size: int = 500,
    styled: bool = False,
) -> None:
    """Render DataFrame via infinite-scroll component (>1,000 rows) or standard dataframe."""
    if df is None or df.empty:
        st.info("No records available.")
        return
    render_infinite_table(
        df,
        key=key_prefix,
        page_size=max(page_size, 500) if len(df) > 1000 else page_size,
        export_df_fn=(lambda: df.to_csv(index=False).encode("utf-8")) if len(df) > 200 else None,
        small_styler_fn=_style_comparison_table if styled else None,
    )


def render_forecast_results(db: Optional[ForecastDatabase] = None) -> None:
    """Render Stage 4: Automatic Best Fit Forecast Results Dashboard, Charts, Comparison Grid & Override Audit."""
    render_page_header(
        "Stage 4 — Forecast Results",
        "Automatic Best Fit model selection from chronological backtesting, multi-model comparison, and override audit history.",
    )

    run_output: Optional[ForecastRunOutput] = st.session_state.get("run_output")
    hist_df: Optional[pd.DataFrame] = st.session_state.get("filtered_historical_df")
    if hist_df is None or hist_df.empty:
        hist_df = st.session_state.get("aggregated_df")
    raw_df: Optional[pd.DataFrame] = st.session_state.get("raw_df")

    if run_output is None or hist_df is None or hist_df.empty:
        st.warning("Upstream forecast results are not available. Execute a run in **3. Forecast Configuration** first.")
        if st.button("← Go to Forecast Configuration", type="primary"):
            st.session_state["active_page"] = "Forecast Configuration"
            st.rerun()
        return

    _render_results_fragment(hist_df=hist_df, raw_df=raw_df, db=db)

    st.divider()
    nav1, _ = st.columns([1.6, 4.2])
    with nav1:
        if st.button("← Back to Forecast Configuration", width="stretch"):
            st.session_state["active_page"] = "Forecast Configuration"
            st.rerun()


@st.fragment
def _render_results_fragment(
    hist_df: pd.DataFrame,
    raw_df: Optional[pd.DataFrame],
    db: Optional[ForecastDatabase],
) -> None:
    run_output: Optional[ForecastRunOutput] = st.session_state.get("run_output")
    if run_output is None:
        return

    # Product-wise & Location-wise filters + Excel Download button
    all_prods = sorted(hist_df["Product ID"].astype(str).unique().tolist())
    all_locs = sorted(hist_df["Location ID"].astype(str).unique().tolist())

    f1, f2, f3 = st.columns([2, 2, 1.5])
    with f1:
        sel_prods = st.multiselect("Product Filter", options=all_prods, default=all_prods)
    with f2:
        sel_locs = st.multiselect("Location Filter", options=all_locs, default=all_locs)
    with f3:
        st.write("")
        st.write("")
        if raw_df is not None:
            excel_cache = st.session_state.setdefault("_excel_cache", {})
            if run_output.run_id not in excel_cache:
                if st.button("Prepare Excel Report (.xlsx)", type="primary", width="stretch", key="btn_prep_excel"):
                    excel_cache[run_output.run_id] = generate_excel_report(
                        uploaded_actuals_df=raw_df,
                        historical_data_df=hist_df,
                        run_output=run_output,
                    )
            if run_output.run_id in excel_cache:
                st.download_button(
                    label="Download Excel Report (.xlsx)",
                    data=excel_cache[run_output.run_id],
                    file_name=f"demand_forecast_report_{run_output.run_id}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    type="primary",
                    width="stretch",
                )

    all_prods_selected = (not sel_prods) or len(sel_prods) == len(all_prods)
    all_locs_selected = (not sel_locs) or len(sel_locs) == len(all_locs)
    fc_filter_key = (
        run_output.run_id,
        run_output.workbench_df["Selected Model"].astype(str).str.cat(sep="|") if not run_output.workbench_df.empty else "",
        None if all_prods_selected else tuple(sorted(sel_prods)),
        None if all_locs_selected else tuple(sorted(sel_locs)),
    )
    fc_cache = st.session_state.setdefault("_fc_results_filter_cache", {})
    if fc_cache.get("key") == fc_filter_key:
        filtered_hist, filtered_sel_fc, filtered_all_fc, filtered_comp, filtered_wb = fc_cache["val"]
    elif all_prods_selected and all_locs_selected:
        filtered_hist = hist_df
        filtered_sel_fc = run_output.selected_forecasts_df
        filtered_all_fc = run_output.all_forecasts_df
        filtered_comp = run_output.comparison_df
        filtered_wb = run_output.workbench_df
        fc_cache.update({"key": fc_filter_key, "val": (filtered_hist, filtered_sel_fc, filtered_all_fc, filtered_comp, filtered_wb)})
    else:
        p_set = sel_prods or all_prods
        l_set = sel_locs or all_locs
        filtered_hist = hist_df[hist_df["Product ID"].isin(p_set) & hist_df["Location ID"].isin(l_set)]
        filtered_sel_fc = run_output.selected_forecasts_df[
            run_output.selected_forecasts_df["Product ID"].isin(p_set)
            & run_output.selected_forecasts_df["Location ID"].isin(l_set)
        ]
        filtered_all_fc = (
            run_output.all_forecasts_df[
                run_output.all_forecasts_df["Product ID"].isin(p_set)
                & run_output.all_forecasts_df["Location ID"].isin(l_set)
            ]
            if not run_output.all_forecasts_df.empty
            else run_output.all_forecasts_df
        )
        filtered_comp = run_output.comparison_df[
            run_output.comparison_df["Product ID"].isin(p_set)
            & run_output.comparison_df["Location ID"].isin(l_set)
        ]
        filtered_wb = run_output.workbench_df[
            run_output.workbench_df["Product ID"].isin(p_set)
            & run_output.workbench_df["Location ID"].isin(l_set)
        ]
        fc_cache.update({"key": fc_filter_key, "val": (filtered_hist, filtered_sel_fc, filtered_all_fc, filtered_comp, filtered_wb)})

    if filtered_wb.empty:
        st.warning("No forecast series match the selected Product / Location filters.")
        return

    # Flag any series with Insufficient History / No Eligible Best Fit
    ineligible_wb = filtered_wb[filtered_wb["Best Model"] == INELIGIBLE_LABEL]
    if not ineligible_wb.empty:
        series_list_str = ", ".join(ineligible_wb["Series Key"].tolist())
        st.warning(
            f"Insufficient history or failed evaluation for: **{series_list_str}**. "
            "No unreliable model was auto-selected as Best Fit."
        )

    # 4 Required KPI Cards (+ contextual subtext)
    total_hist = float(filtered_hist["Actual Quantity"].sum())
    fc_only = filtered_sel_fc[filtered_sel_fc["Record Type"] == "Forecast"]
    total_fc = float(fc_only["Forecast"].sum()) if not fc_only.empty else 0.0

    eligible_best = filtered_wb[filtered_wb["Best Model"] != INELIGIBLE_LABEL]["Best Model"]
    best_model_kpi = eligible_best.mode().iloc[0] if not eligible_best.empty else INELIGIBLE_LABEL

    active_comp_rows = filtered_comp[
        (filtered_comp["Model Status"] == "Valid") & (filtered_comp["Is Selected"] == True)  # noqa: E712
    ]
    if active_comp_rows.empty:
        active_comp_rows = filtered_comp[
            (filtered_comp["Model Status"] == "Valid") & (filtered_comp["Is Best"] == True)  # noqa: E712
        ]

    bt_wape = (
        f"{active_comp_rows['WAPE'].mean():.2f}%"
        if not active_comp_rows.empty and active_comp_rows["WAPE"].notna().any()
        else "N/A"
    )
    bt_bias = (
        f"{active_comp_rows['Forecast Bias'].mean():+.2f}%"
        if not active_comp_rows.empty and active_comp_rows["Forecast Bias"].notna().any()
        else "N/A"
    )
    override_count = int(filtered_wb["Manually Adjusted Forecast"].notna().sum()) if "Manually Adjusted Forecast" in filtered_wb.columns else 0

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            "Best Fit Forecast Model",
            str(best_model_kpi),
            f"{len(filtered_wb)} series | {override_count} manual override(s)",
        )
    with k2:
        render_kpi_card("Backtesting WAPE", bt_wape, f"Primary metric: {run_output.primary_metric}")
    with k3:
        render_kpi_card("Forecast Bias", bt_bias, "Positive = over-forecast")
    with k4:
        render_kpi_card(
            "Total Forecast Quantity",
            f"{total_fc:,.0f}",
            f"Next {run_output.horizon} periods | Hist: {total_hist:,.0f}",
        )

    view_mode = st.radio(
        "Results View",
        options=["Dashboard View", "Chart View", "Grid View"],
        horizontal=True,
    )

    series_keys = sorted(filtered_wb["Series Key"].unique().tolist())

    if view_mode == "Dashboard View":
        r1_c1, r1_c2 = st.columns(2)
        with r1_c1:
            st.plotly_chart(plot_historical_vs_best_fit(filtered_sel_fc), width="stretch")
        with r1_c2:
            st.plotly_chart(plot_future_forecast_trend(filtered_sel_fc), width="stretch")

        r2_c1, r2_c2 = st.columns(2)
        with r2_c1:
            st.plotly_chart(
                plot_accuracy_comparison(
                    filtered_comp,
                    metric=run_output.primary_metric,
                ),
                width="stretch",
            )
        with r2_c2:
            st.plotly_chart(plot_best_fit_distribution(filtered_wb), width="stretch")

    elif view_mode == "Chart View":
        render_section_title("Series Forecast Inspection & Algorithm Switcher")
        c1, c2 = st.columns([1.6, 2.4])
        with c1:
            selected_series = st.selectbox("Select Product | Location Series", options=series_keys)

        series_comp = filtered_comp[filtered_comp["Series Key"] == selected_series]
        valid_models = series_comp[series_comp["Full Forecast Status"] == "Valid"]["Model Name"].tolist()
        if not valid_models:
            valid_models = series_comp[series_comp["Model Status"] == "Valid"]["Model Name"].tolist()

        curr_model = run_output.series_selected_models.get(selected_series, INELIGIBLE_LABEL)
        best_series_model = run_output.series_best_models.get(selected_series, INELIGIBLE_LABEL)
        with c2:
            if valid_models:
                idx = valid_models.index(curr_model) if curr_model in valid_models else 0
                inspected_algo = st.selectbox("View Statistical Forecast From Model", options=valid_models, index=idx)
            else:
                inspected_algo = curr_model

        st.caption(
            f"Series `{selected_series}` — Auto Best Fit: **{best_series_model}** | "
            f"Active Selected Model: **{curr_model}**"
        )
        series_view_df = _build_series_view_df(filtered_hist, run_output, selected_series, inspected_algo)
        st.plotly_chart(
            plot_actual_vs_forecast(series_view_df, title=f"{selected_series} — Historical Actual vs {inspected_algo}"),
            width="stretch",
        )
        st.plotly_chart(
            plot_algorithm_forecast_comparison(
                historical_df=filtered_hist,
                all_forecasts_df=filtered_all_fc,
                series_key=selected_series,
                models=valid_models,
            ),
            width="stretch",
        )

        render_section_title("Period Forecast Breakdown (Historical, Best Fit, Statistical, Manual Override)")
        tbl = series_view_df[
            [
                "Period",
                "Actual",
                "Best Fit Forecast",
                "Statistical Forecast",
                "Manually Adjusted Forecast",
                "Lower Bound",
                "Upper Bound",
            ]
        ].copy()
        for num_col in [
            "Actual",
            "Best Fit Forecast",
            "Statistical Forecast",
            "Manually Adjusted Forecast",
            "Lower Bound",
            "Upper Bound",
        ]:
            tbl[num_col] = tbl[num_col].apply(lambda v: f"{v:,.2f}" if pd.notna(v) else "-")
        render_infinite_table(tbl, key="fr_series_tbl")

    else:
        render_section_title("Model Comparison Table (All Product + Location Series)")
        comp_cols = [
            "Product ID",
            "Location ID",
            "Model Name",
            "WAPE",
            "MAE",
            "RMSE",
            "MAPE",
            "Forecast Bias",
            "Model Rank",
            "Selection Status",
            "Parameters",
            "Status Detail",
        ]
        avail_comp = [c for c in comp_cols if c in filtered_comp.columns]
        comp_display = filtered_comp[avail_comp].copy()
        if "Model Rank" in comp_display.columns:
            comp_display = comp_display.sort_values(
                ["Product ID", "Location ID", "Model Rank"],
                na_position="last",
            ).reset_index(drop=True)
        _render_paginated_df(comp_display, key_prefix="fr_comp", page_size=200, styled=True)

        render_section_title("Forecast Workbench (Historical Actual, Best Fit & Manual Override)")
        wb_cols = [
            "Product ID",
            "Location ID",
            "Historical Actual",
            "Best Fit Forecast",
            "Manually Adjusted Forecast",
            "Naive Forecast",
            "Moving Average Forecast",
            "Exponential Smoothing Forecast",
            "Holt Forecast",
            "Holt-Winters Forecast",
            "Selected Forecast",
            "Selected Model",
            "Best Model",
            "Eligibility Status",
        ]
        avail_wb = [c for c in wb_cols if c in filtered_wb.columns]
        _render_paginated_df(filtered_wb[avail_wb], key_prefix="fr_wb", page_size=200, styled=False)

        render_section_title("Period-by-Period Forecast Grid")
        fc_grid = filtered_sel_fc[
            [
                "Product ID",
                "Location ID",
                "Period",
                "Forecast Source",
                "Actual",
                "Best Fit Forecast",
                "Manually Adjusted Forecast",
                "Forecast",
                "Lower Bound",
                "Upper Bound",
                "Model Name",
            ]
        ].copy()
        _render_paginated_df(fc_grid, key_prefix="fr_grid", page_size=200, styled=False)

    # Manual Model Override + Audit Trail (available in all views!)
    render_section_title("Manual Model Override & Audit History")
    with st.expander("Override Automatically Selected Best Fit Model", expanded=False):
        ov_c1, ov_c2, ov_c3 = st.columns([1.5, 1.5, 2.0])
        with ov_c1:
            ov_series = st.selectbox("Series to Override", options=series_keys, key="ov_series_sel")
        ov_comp = filtered_comp[filtered_comp["Series Key"] == ov_series]
        ov_valid_models = ov_comp[ov_comp["Full Forecast Status"] == "Valid"]["Model Name"].tolist()
        ov_curr = run_output.series_selected_models.get(ov_series, INELIGIBLE_LABEL)
        ov_best = run_output.series_best_models.get(ov_series, INELIGIBLE_LABEL)

        with ov_c2:
            if ov_valid_models:
                ov_choice = st.selectbox(
                    "Select Model",
                    options=ov_valid_models,
                    index=ov_valid_models.index(ov_curr) if ov_curr in ov_valid_models else 0,
                    key="ov_model_sel",
                )
            else:
                ov_choice = ov_curr
                st.warning("No eligible fallback models available for override.")
        with ov_c3:
            ov_reason = st.text_input(
                "Override Reason (recorded in audit log)",
                placeholder="e.g., Business promo knowledge / prefer smoother trend",
                key="ov_reason_input",
            )

        b1, b2 = st.columns([1.5, 1.5])
        with b1:
            if st.button("Apply Manual Override", type="primary", width="stretch", disabled=not ov_valid_models):
                if ov_choice != ov_curr:
                    updated = update_selected_models(run_output, hist_df, {ov_series: ov_choice})
                    st.session_state["run_output"] = updated
                    if db is not None:
                        prod_id, loc_id = [part.strip() for part in ov_series.split("|", 1)]
                        db.record_manual_override(
                            run_id=run_output.run_id,
                            series_key=ov_series,
                            product_id=prod_id,
                            location_id=loc_id,
                            best_fit_model=ov_best,
                            previous_model=ov_curr,
                            new_model=ov_choice,
                            override_reason=ov_reason,
                        )
                    st.success(f"Overrode `{ov_series}` from `{ov_curr}` to `{ov_choice}` (logged in audit history).")
                    st.rerun()
        with b2:
            if st.button("Reset to Auto Best Fit", width="stretch", disabled=(ov_best not in ov_valid_models or ov_curr == ov_best)):
                updated = update_selected_models(run_output, hist_df, {ov_series: ov_best})
                st.session_state["run_output"] = updated
                if db is not None:
                    prod_id, loc_id = [part.strip() for part in ov_series.split("|", 1)]
                    db.record_manual_override(
                        run_id=run_output.run_id,
                        series_key=ov_series,
                        product_id=prod_id,
                        location_id=loc_id,
                        best_fit_model=ov_best,
                        previous_model=ov_curr,
                        new_model=ov_best,
                        override_reason=ov_reason or "Reset to automatic Best Fit",
                    )
                st.success(f"Reset `{ov_series}` back to automatic Best Fit (`{ov_best}`).")
                st.rerun()

        if db is not None:
            audit_df = db.list_override_audit(run_id=run_output.run_id)
            if not audit_df.empty:
                st.markdown("**Manual Override Audit History (This Snapshot)**")
                render_infinite_table(audit_df, key="fr_audit")
