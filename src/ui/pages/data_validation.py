"""Data Validation & Historical Aggregation inspection page."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.data import aggregate_sales, validate_sales_data
from src.ui.charts import plot_historical_demand
from src.ui.styles import render_kpi_card, render_page_header


def render_data_validation_page() -> None:
    render_page_header(
        "Data Validation & Historical Aggregation",
        "Inspect data quality checks, missing periods, and aggregated time-series demand.",
    )

    mapped_df: pd.DataFrame = st.session_state.get("mapped_df", pd.DataFrame())
    if mapped_df.empty:
        st.info("No mapped data available. Please upload and map a file on **Upload Actuals**.")
        return

    frequency = st.session_state.get("frequency", "Weekly")

    with st.expander("Validation & Aggregation Rules", expanded=False):
        c1, c2, c3 = st.columns(3)
        with c1:
            allow_neg = st.checkbox(
                "Allow negative quantities",
                value=st.session_state.get("allow_negative", False),
            )
        with c2:
            dedup_exact = st.checkbox(
                "Drop exact duplicate rows",
                value=st.session_state.get("deduplicate_exact", False),
            )
        with c3:
            fill_gaps = st.checkbox(
                "Fill missing periods with 0",
                value=st.session_state.get("fill_missing_periods", True),
                help="Ensures continuous, consistent time periods for time-series modeling.",
            )

        if st.button("Re-run Validation"):
            st.session_state["allow_negative"] = allow_neg
            st.session_state["deduplicate_exact"] = dedup_exact
            st.session_state["fill_missing_periods"] = fill_gaps
            report = validate_sales_data(
                mapped_df,
                frequency=frequency,
                allow_negative=allow_neg,
                deduplicate_exact=dedup_exact,
            )
            agg_df = aggregate_sales(
                report.cleaned_df,
                frequency=frequency,
                fill_missing_periods=fill_gaps,
            )
            st.session_state["validation_report"] = report
            st.session_state["aggregated_df"] = agg_df
            st.session_state["forecast_run"] = None
            st.rerun()

    report = st.session_state.get("validation_report")
    agg_df: pd.DataFrame = st.session_state.get("aggregated_df", pd.DataFrame())
    if report is None:
        return

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Uploaded Rows", f"{report.total_rows:,}")
    with k2:
        render_kpi_card("Valid Rows", f"{report.valid_rows:,}")
    with k3:
        render_kpi_card("Row-Level Issues", f"{report.total_issue_rows:,}")
    with k4:
        render_kpi_card("Missing Period Gaps", f"{report.missing_time_periods_count:,}", f"at {frequency} frequency")

    st.subheader("Validation Summary")
    st.dataframe(report.summary_table(), use_container_width=True, hide_index=True)

    tab1, tab2, tab3 = st.tabs(
        ["Row-Level Issues", "Missing Time Periods", f"Aggregated Historical Data ({frequency})"]
    )

    with tab1:
        if report.issues_df.empty:
            st.success("No row-level validation errors or warnings found.")
        else:
            st.warning(f"Found {len(report.issues_df):,} row(s) with validation flags.")
            st.dataframe(report.issues_df, use_container_width=True, hide_index=True)

    with tab2:
        if report.missing_periods_df.empty:
            st.success("No missing time-period gaps detected across any Product + Location series.")
        else:
            st.warning(
                f"Detected {len(report.missing_periods_df):,} missing {frequency.lower()} period gap(s). "
                "When 'Fill missing periods with 0' is enabled, continuous zero-filled periods are supplied to the forecasting engine."
            )
            st.dataframe(report.missing_periods_df, use_container_width=True, hide_index=True)

    with tab3:
        if agg_df.empty:
            st.warning("No valid aggregated historical data available.")
        else:
            st.plotly_chart(
                plot_historical_demand(agg_df, title=f"Aggregated {frequency} Historical Demand"),
                use_container_width=True,
            )
            st.dataframe(agg_df, use_container_width=True, hide_index=True)
