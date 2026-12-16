"""Export Reports page: multi-sheet styled Excel workbook download."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from src.export import build_excel_report
from src.pipeline import ForecastRunOutput
from src.ui.styles import render_page_header


def render_export_reports_page() -> None:
    render_page_header(
        "Export Reports",
        "Download structured Excel (.xlsx) reports containing actuals, forecasts, model comparisons, and accuracy metrics.",
    )

    run_out: ForecastRunOutput | None = st.session_state.get("forecast_run")
    mapped_df: pd.DataFrame = st.session_state.get("mapped_df", pd.DataFrame())
    hist_df: pd.DataFrame = st.session_state.get(
        "scoped_aggregated_df", st.session_state.get("aggregated_df", pd.DataFrame())
    )

    if run_out is None or mapped_df.empty:
        st.info("Generate a forecast first on **Forecast Configuration** before exporting reports.")
        return

    st.subheader("Workbook Contents (5 Sheets)")
    sheets_overview = pd.DataFrame(
        [
            {"Sheet": "1. Uploaded Actuals", "Description": "Original mapped sales transactions uploaded by the user", "Rows": len(mapped_df)},
            {"Sheet": "2. Historical Data", "Description": f"Cleaned & aggregated {run_out.frequency.lower()} time-series history", "Rows": len(hist_df)},
            {"Sheet": "3. Forecast Results", "Description": "Future demand forecasts, bounds, parameters, and generation metadata", "Rows": len(run_out.build_future_forecasts_df())},
            {"Sheet": "4. Model Comparison", "Description": "Forecast Workbench totals across all evaluated statistical models", "Rows": len(run_out.build_workbench_df())},
            {"Sheet": "5. Forecast Accuracy", "Description": "Out-of-sample backtest metrics (MAE, RMSE, WAPE, MAPE, Bias, Accuracy %)", "Rows": len(run_out.build_all_model_comparison_df())},
        ]
    )
    st.dataframe(sheets_overview, use_container_width=True, hide_index=True)

    excel_bytes = build_excel_report(
        uploaded_actuals_df=mapped_df,
        historical_data_df=hist_df,
        run_output=run_out,
    )
    filename = f"demand_forecast_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"

    st.download_button(
        label="Download Excel Forecast Report (.xlsx)",
        data=excel_bytes,
        file_name=filename,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        use_container_width=True,
    )

    st.subheader("Preview Exported Forecast Results")
    st.dataframe(run_out.build_future_forecasts_df().head(100), use_container_width=True, hide_index=True)
