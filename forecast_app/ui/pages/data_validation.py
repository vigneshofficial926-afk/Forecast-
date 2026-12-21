"""Stage 2 UI: Data Validation, Inline Correction, Confirmed Exclusion, and Re-validation."""

from __future__ import annotations

from typing import Optional

import pandas as pd
import streamlit as st

from forecast_app.data.aggregator import aggregate_historical_data
from forecast_app.data.validator import ValidationResult, validate_mapped_data
from forecast_app.ui.infinite_table import render_infinite_table
from forecast_app.ui.styles import render_kpi_card, render_page_header, render_section_title


def render_data_validation() -> None:
    """Render Stage 2: Data Validation summary cards, error grid, inline edits, and confirmed exclusion."""
    render_page_header(
        "Stage 2 — Data Validation",
        "Inspect data quality diagnostics, review potential outliers, edit or confirm-exclude records, and rerun validation.",
    )

    working_df: Optional[pd.DataFrame] = st.session_state.get("working_mapped_df")
    if working_df is None or working_df.empty:
        working_df = st.session_state.get("mapped_df")
    if working_df is None or working_df.empty:
        st.warning("Upstream data not ready. Please upload and map actuals in **1. Actuals Analysis** first.")
        if st.button("← Go to Actuals Analysis", type="primary"):
            st.session_state["active_page"] = "Actuals Analysis"
            st.rerun()
        return

    frequency: str = st.session_state.get("planning_frequency", "Weekly")
    neg_policy = st.session_state.get("val_neg_policy", "exclude")
    dup_policy = st.session_state.get("val_dup_policy", "aggregate")
    fill_missing = st.session_state.get("val_fill_missing", True)

    with st.expander("Validation & Aggregation Policies", expanded=False):
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            freq_choice = st.selectbox("Planning Frequency", options=["Weekly", "Monthly"], index=0 if frequency == "Weekly" else 1)
        with c2:
            neg_choice = st.selectbox(
                "Negative Quantities",
                options=["exclude", "clip_zero", "allow"],
                index=["exclude", "clip_zero", "allow"].index(neg_policy),
                format_func=lambda x: {"exclude": "Exclude rows", "clip_zero": "Clip to 0", "allow": "Keep as-is"}[x],
            )
        with c3:
            dup_choice = st.selectbox(
                "Duplicate Records",
                options=["aggregate", "drop_duplicates"],
                index=["aggregate", "drop_duplicates"].index(dup_policy),
                format_func=lambda x: {"aggregate": "Sum transactions", "drop_duplicates": "Drop duplicates (keep first)"}[x],
            )
        with c4:
            fill_choice = st.checkbox("Fill missing time periods with 0", value=bool(fill_missing))

        if st.button("Apply Policies & Rerun Validation", type="primary"):
            val_res = validate_mapped_data(
                working_df,
                frequency=freq_choice,
                negative_policy=neg_choice,
                duplicate_policy=dup_choice,
            )
            agg_df = aggregate_historical_data(val_res.cleaned_df, frequency=freq_choice, fill_missing_periods=fill_choice)
            st.session_state["planning_frequency"] = freq_choice
            st.session_state["val_neg_policy"] = neg_choice
            st.session_state["val_dup_policy"] = dup_choice
            st.session_state["val_fill_missing"] = fill_choice
            st.session_state["validation_result"] = val_res
            st.session_state["aggregated_df"] = agg_df
            st.session_state["run_output"] = None
            st.rerun()

    val_res: Optional[ValidationResult] = st.session_state.get("validation_result")
    if val_res is None:
        val_res = validate_mapped_data(working_df, frequency=frequency, negative_policy=neg_policy, duplicate_policy=dup_policy)
        agg_df = aggregate_historical_data(val_res.cleaned_df, frequency=frequency, fill_missing_periods=fill_missing)
        st.session_state["validation_result"] = val_res
        st.session_state["aggregated_df"] = agg_df

    for msg in val_res.summary_messages:
        if val_res.invalid_rows > 0:
            st.warning(msg)
        else:
            st.info(msg)

    # 8 Required Summary Cards (2 rows of 4)
    counts = val_res.counts
    r1_1, r1_2, r1_3, r1_4 = st.columns(4)
    with r1_1:
        render_kpi_card("Total Records", f"{val_res.total_rows:,}")
    with r1_2:
        render_kpi_card("Valid Records", f"{val_res.valid_rows:,}")
    with r1_3:
        render_kpi_card("Duplicate Records", f"{counts.get('duplicate_records', 0):,}")
    with r1_4:
        render_kpi_card("Missing Values", f"{counts.get('missing_values', 0):,}", "Dates, Product IDs, Null Qtys")

    r2_1, r2_2, r2_3, r2_4 = st.columns(4)
    with r2_1:
        render_kpi_card("Invalid Dates", f"{counts.get('invalid_dates', 0):,}")
    with r2_2:
        render_kpi_card("Negative Quantities", f"{counts.get('negative_quantities', 0):,}")
    with r2_3:
        render_kpi_card("Missing Time Periods", f"{counts.get('missing_time_periods', 0):,}")
    with r2_4:
        render_kpi_card("Potential Outliers", f"{counts.get('potential_outliers', 0):,}", "Retained unless excluded")

    st.caption("Note: Unusual sales values (potential outliers) are flagged for your review and are never removed automatically.")

    render_section_title("Validation Error & Review Grid")
    tab_grid, tab_edit, tab_missing = st.tabs(
        ["Validation Issues Grid", "Correct or Exclude Flagged Records", "Missing Time Periods"]
    )

    with tab_grid:
        if val_res.issues_df.empty:
            st.success("No validation errors, warnings, or potential outliers detected.")
        else:
            f1, f2 = st.columns(2)
            with f1:
                issue_types = sorted(val_res.issues_df["Issue Type"].unique().tolist())
                sel_types = st.multiselect("Filter by Issue Type", options=issue_types, default=issue_types)
            with f2:
                sev_types = sorted(val_res.issues_df["Severity"].unique().tolist())
                sel_sevs = st.multiselect("Filter by Severity", options=sev_types, default=sev_types)

            data_ver = st.session_state.get("data_version", len(working_df))
            val_cache = st.session_state.setdefault("_val_enriched_cache", {})
            v_key = (data_ver, len(val_res.issues_df), tuple(sel_types), tuple(sel_sevs))
            if v_key not in val_cache:
                if len(val_cache) > 6:
                    val_cache.clear()
                filtered_issues = val_res.issues_df[
                    val_res.issues_df["Issue Type"].isin(sel_types) & val_res.issues_df["Severity"].isin(sel_sevs)
                ]
                if not filtered_issues.empty and "_source_row" in working_df.columns:
                    # Only merge rows matching filtered_issues instead of indexing whole working_df
                    src_ids = filtered_issues["Source Row"].unique()
                    w_sub = working_df[working_df["_source_row"].isin(src_ids)]
                    val_cache[v_key] = filtered_issues.merge(
                        w_sub,
                        left_on="Source Row",
                        right_on="_source_row",
                        how="left",
                    ).drop(columns=["_source_row"], errors="ignore")
                else:
                    val_cache[v_key] = filtered_issues

            display_issues = val_cache[v_key]
            render_infinite_table(
                display_issues,
                key="val_issues",
                export_df_fn=(lambda: display_issues.to_csv(index=False).encode("utf-8")) if not display_issues.empty else None,
            )

    with tab_edit:
        if val_res.issues_df.empty:
            st.success("All records are clean; no flagged rows to edit or exclude.")
        else:
            flagged_rows_all = sorted(val_res.issues_df["Source Row"].unique().tolist())
            flagged_rows = flagged_rows_all[:200]
            if len(flagged_rows_all) > 200:
                st.info(f"Showing the first 200 of {len(flagged_rows_all):,} flagged rows in the inline editor for responsiveness.")
            sub_issues = val_res.issues_df[val_res.issues_df["Source Row"].isin(flagged_rows)]
            issue_map = (
                sub_issues.groupby("Source Row")["Issue Type"]
                .apply(lambda s: ", ".join(sorted(set(s))))
                .to_dict()
            )
            sub_df = working_df[working_df["_source_row"].isin(flagged_rows)].copy()
            sub_df.insert(1, "Flagged Issues", sub_df["_source_row"].map(issue_map))
            sub_df.insert(2, "Exclude Record", False)

            # Convert Date/Qty to string in editor so invalid dates/values can be freely corrected
            for col in ["Date", "Product ID", "Product Description", "Location ID", "Actual Sales Quantity"]:
                if col in sub_df.columns:
                    sub_df[col] = sub_df[col].astype(object).where(sub_df[col].notna(), "")

            st.caption("Edit cells inline to correct invalid values, or check **Exclude Record** for rows you want to remove.")
            edited_sub = st.data_editor(
                sub_df,
                width="stretch",
                hide_index=True,
                disabled=["_source_row", "Flagged Issues"],
                column_config={
                    "_source_row": st.column_config.NumberColumn("Row #", width="small"),
                    "Exclude Record": st.column_config.CheckboxColumn("Exclude?", default=False),
                },
                key="validation_editor",
            )

            confirm_exclude = st.checkbox(
                "I confirm applying corrections and permanently excluding any records marked for exclusion from downstream forecasting.",
                value=False,
            )

            b1, b2 = st.columns([1.5, 2.5])
            with b1:
                if st.button("Apply Changes & Rerun Validation", type="primary", width="stretch"):
                    to_exclude = edited_sub.loc[edited_sub["Exclude Record"] == True, "_source_row"].tolist()  # noqa: E712
                    if to_exclude and not confirm_exclude:
                        st.error("Please check the confirmation box above before excluding records.")
                    else:
                        updated_working = working_df.copy()
                        edit_cols = ["Date", "Product ID", "Product Description", "Location ID", "Actual Sales Quantity"]
                        for _, erow in edited_sub.iterrows():
                            src_r = erow["_source_row"]
                            if src_r in to_exclude:
                                continue
                            mask = updated_working["_source_row"] == src_r
                            for col in edit_cols:
                                val = erow[col]
                                updated_working.loc[mask, col] = pd.NA if (val == "" or pd.isna(val)) else val

                        if to_exclude:
                            updated_working = updated_working[~updated_working["_source_row"].isin(to_exclude)].copy()

                        val_new = validate_mapped_data(
                            updated_working,
                            frequency=frequency,
                            negative_policy=neg_policy,
                            duplicate_policy=dup_policy,
                        )
                        agg_new = aggregate_historical_data(
                            val_new.cleaned_df,
                            frequency=frequency,
                            fill_missing_periods=fill_missing,
                        )
                        st.session_state["working_mapped_df"] = updated_working
                        st.session_state["validation_result"] = val_new
                        st.session_state["aggregated_df"] = agg_new
                        st.session_state["run_output"] = None
                        st.session_state.pop("_val_enriched_cache", None)
                        st.success("Validation updated with your edits/exclusions.")
                        st.rerun()
            with b2:
                if st.button("Reset to Original Uploaded Data"):
                    orig = st.session_state.get("mapped_df")
                    if orig is not None:
                        st.session_state["working_mapped_df"] = orig.copy()
                        val_orig = validate_mapped_data(orig, frequency=frequency, negative_policy=neg_policy, duplicate_policy=dup_policy)
                        agg_orig = aggregate_historical_data(val_orig.cleaned_df, frequency=frequency, fill_missing_periods=fill_missing)
                        st.session_state["validation_result"] = val_orig
                        st.session_state["aggregated_df"] = agg_orig
                        st.session_state["run_output"] = None
                        st.session_state.pop("_val_enriched_cache", None)
                        st.rerun()

    with tab_missing:
        if val_res.missing_periods_df.empty:
            st.success(f"No missing {frequency.lower()} periods detected across series.")
        else:
            mp_df = val_res.missing_periods_df
            render_infinite_table(
                mp_df,
                key="val_missing",
                export_df_fn=lambda: mp_df.to_csv(index=False).encode("utf-8"),
            )

    st.divider()
    nav1, _, nav2 = st.columns([1.5, 2.5, 1.8])
    with nav1:
        if st.button("← Back to Actuals Analysis", width="stretch"):
            st.session_state["active_page"] = "Actuals Analysis"
            st.rerun()
    with nav2:
        can_proceed = val_res.is_valid and val_res.valid_rows > 0
        if st.button("Continue to Forecast Configuration →", type="primary", width="stretch", disabled=not can_proceed):
            st.session_state["active_page"] = "Forecast Configuration"
            st.rerun()
