"""Upload Actuals page: Excel/CSV ingestion, dynamic column mapping, and preview."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.config import FREQUENCIES
from src.data import (
    aggregate_sales,
    apply_column_mapping,
    get_excel_sheet_names,
    load_uploaded_file,
    suggest_column_mapping,
    validate_sales_data,
)
from src.ui.styles import render_page_header


def render_upload_actuals_page() -> None:
    render_page_header(
        "Upload Actuals",
        "Upload historical sales data (.xlsx or .csv) and map columns to the forecasting schema.",
    )

    uploaded_file = st.file_uploader(
        "Select Excel (.xlsx) or CSV (.csv) Historical Sales File",
        type=["xlsx", "csv"],
        help="Required columns: Date, Product ID, Actual Sales Quantity. Optional: Product Description, Location ID.",
    )

    if uploaded_file is not None:
        file_bytes = uploaded_file.getvalue()
        filename = uploaded_file.name
        sheet_name = None

        if filename.lower().endswith(".xlsx"):
            sheets = get_excel_sheet_names(file_bytes)
            if len(sheets) > 1:
                sheet_name = st.selectbox("Select Excel Worksheet", options=sheets)
            elif sheets:
                sheet_name = sheets[0]

        try:
            raw_df = load_uploaded_file(file_bytes, filename, sheet_name=sheet_name)
        except Exception as exc:
            st.error(f"Could not read file: {exc}")
            return

        if raw_df.empty:
            st.warning("The uploaded file contains zero rows.")
            return

        st.session_state["raw_df"] = raw_df
        st.session_state["uploaded_filename"] = filename

    raw_df: pd.DataFrame = st.session_state.get("raw_df", pd.DataFrame())
    if raw_df.empty:
        st.info("Upload a `.csv` or `.xlsx` file above to begin.")
        return

    st.success(
        f"Loaded **{st.session_state.get('uploaded_filename', 'file')}** — {len(raw_df):,} rows, {len(raw_df.columns)} columns."
    )

    st.subheader("1. Column Mapping")
    st.caption("Column positions are never hardcoded. Map your uploaded columns below.")

    cols = list(raw_df.columns)
    suggested = suggest_column_mapping(cols)
    saved_mapping = st.session_state.get("column_mapping")

    def _default_index(options: list, target: str | None) -> int:
        if target and target in options:
            return options.index(target)
        return 0

    none_options = ["(None)"] + cols

    col1, col2, col3 = st.columns(3)
    with col1:
        date_col = st.selectbox(
            "Date *",
            options=cols,
            index=_default_index(cols, (saved_mapping or suggested).get("Date")),
        )
        prod_desc_sel = st.selectbox(
            "Product Description (Optional)",
            options=none_options,
            index=_default_index(none_options, (saved_mapping or suggested).get("Product Description")),
        )
    with col2:
        prod_id_col = st.selectbox(
            "Product ID *",
            options=cols,
            index=_default_index(cols, (saved_mapping or suggested).get("Product ID")),
        )
        loc_id_sel = st.selectbox(
            "Location ID (Optional)",
            options=none_options,
            index=_default_index(none_options, (saved_mapping or suggested).get("Location ID")),
        )
    with col3:
        qty_col = st.selectbox(
            "Actual Sales Quantity *",
            options=cols,
            index=_default_index(cols, (saved_mapping or suggested).get("Actual Sales Quantity")),
        )
        planning_freq = st.selectbox(
            "Planning Frequency",
            options=list(FREQUENCIES),
            index=list(FREQUENCIES).index(st.session_state.get("frequency", "Weekly")),
        )

    mapping = {
        "Date": date_col,
        "Product ID": prod_id_col,
        "Product Description": None if prod_desc_sel == "(None)" else prod_desc_sel,
        "Location ID": None if loc_id_sel == "(None)" else loc_id_sel,
        "Actual Sales Quantity": qty_col,
    }

    st.subheader("2. Uploaded Data Preview")
    st.dataframe(raw_df.head(100), use_container_width=True, height=300)

    if st.button("Apply Mapping & Run Validation", type="primary"):
        if len({date_col, prod_id_col, qty_col}) < 3:
            st.error("Date, Product ID, and Actual Sales Quantity must map to distinct columns.")
            return

        mapped_df = apply_column_mapping(raw_df, mapping)
        report = validate_sales_data(mapped_df, frequency=planning_freq)
        agg_df = aggregate_sales(report.cleaned_df, frequency=planning_freq, fill_missing_periods=True)

        st.session_state["column_mapping"] = mapping
        st.session_state["mapped_df"] = mapped_df
        st.session_state["frequency"] = planning_freq
        st.session_state["validation_report"] = report
        st.session_state["aggregated_df"] = agg_df
        st.session_state["forecast_run"] = None  # Reset stale forecast on new upload

        st.success(
            f"Mapping applied! {report.valid_rows:,} valid records aggregated into {len(agg_df):,} {planning_freq.lower()} periods. "
            "Proceed to **Data Validation** or **Forecast Configuration**."
        )
