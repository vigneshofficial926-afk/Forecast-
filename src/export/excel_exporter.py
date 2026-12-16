"""OpenPyXL multi-sheet Excel report generator."""

from __future__ import annotations

import io
import json
from typing import Optional

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from src.pipeline import ForecastRunOutput


NAVY_HEADER_FILL = PatternFill(start_color="0F2942", end_color="0F2942", fill_type="solid")
SUBHEADER_FILL = PatternFill(start_color="E8EEF5", end_color="E8EEF5", fill_type="solid")
ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
WHITE_FILL = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")

HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Calibri", size=14, bold=True, color="0F2942")
META_KEY_FONT = Font(name="Calibri", size=10, bold=True, color="1B365D")
BODY_FONT = Font(name="Calibri", size=10, color="1E293B")

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def _write_styled_table(ws, df: pd.DataFrame, start_row: int = 1) -> int:
    """Write a DataFrame to an openpyxl worksheet with navy headers and auto-widths."""
    if df.empty:
        ws.cell(row=start_row, column=1, value="No records available.").font = BODY_FONT
        return start_row + 1

    # Header row
    for col_idx, col_name in enumerate(df.columns, start=1):
        cell = ws.cell(row=start_row, column=col_idx, value=str(col_name))
        cell.font = HEADER_FONT
        cell.fill = NAVY_HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER

    # Data rows
    for r_offset, (_, row) in enumerate(df.iterrows(), start=1):
        excel_row = start_row + r_offset
        fill = ZEBRA_FILL if r_offset % 2 == 0 else WHITE_FILL
        for col_idx, col_name in enumerate(df.columns, start=1):
            val = row[col_name]
            if pd.isna(val):
                val = None
            elif hasattr(val, "strftime"):
                val = val.strftime("%Y-%m-%d")
            cell = ws.cell(row=excel_row, column=col_idx, value=val)
            cell.font = BODY_FONT
            cell.fill = fill
            cell.border = THIN_BORDER
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cell.number_format = "#,##0.00" if isinstance(val, float) else "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    # Auto-fit column widths
    for col_idx, col_name in enumerate(df.columns, start=1):
        max_len = len(str(col_name))
        for val in df[col_name].head(200):
            if val is not None and not (isinstance(val, float) and pd.isna(val)):
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 4, 12), 42)

    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    return start_row + len(df) + 1


def build_excel_report(
    uploaded_actuals_df: pd.DataFrame,
    historical_data_df: pd.DataFrame,
    run_output: ForecastRunOutput,
) -> bytes:
    """Create a 5-sheet Excel workbook containing actuals, forecasts, and accuracy metrics."""
    wb = Workbook()

    # Sheet 1: Uploaded Actuals
    ws1 = wb.active
    ws1.title = "Uploaded Actuals"
    ws1.cell(row=1, column=1, value="Uploaded Actuals (Raw Mapped Input)").font = TITLE_FONT
    raw_export = uploaded_actuals_df.copy()
    if "Date Raw" in raw_export.columns:
        raw_export = raw_export.drop(columns=["Raw Row"], errors="ignore")
    _write_styled_table(ws1, raw_export, start_row=3)

    # Sheet 2: Historical Data
    ws2 = wb.create_sheet("Historical Data")
    ws2.cell(row=1, column=1, value=f"Aggregated Historical Data ({run_output.frequency})").font = TITLE_FONT
    _write_styled_table(ws2, historical_data_df, start_row=3)

    # Sheet 3: Forecast Results (with metadata + parameters header)
    ws3 = wb.create_sheet("Forecast Results")
    ws3.cell(row=1, column=1, value="Statistical Demand Forecast Results").font = TITLE_FONT

    meta_rows = [
        ("Generated At", run_output.run_timestamp),
        ("Planning Frequency", run_output.frequency),
        ("Forecast Horizon", f"{run_output.horizon} periods"),
        ("Primary Selection Metric", run_output.primary_metric),
        ("Backtest Window Mode", run_output.window_mode.title()),
        ("Seasonal Period", run_output.seasonal_period),
        ("Auto-Select Best Model", "Yes" if run_output.auto_select_best else "No (Manual Default)"),
        ("Model Parameters", json.dumps(run_output.model_params)),
    ]
    for idx, (k, v) in enumerate(meta_rows, start=3):
        c_key = ws3.cell(row=idx, column=1, value=k)
        c_key.font = META_KEY_FONT
        c_key.fill = SUBHEADER_FILL
        c_key.border = THIN_BORDER
        c_val = ws3.cell(row=idx, column=2, value=str(v))
        c_val.font = BODY_FONT
        c_val.border = THIN_BORDER

    forecast_df = run_output.build_future_forecasts_df()
    _write_styled_table(ws3, forecast_df, start_row=len(meta_rows) + 4)

    # Sheet 4: Model Comparison
    ws4 = wb.create_sheet("Model Comparison")
    ws4.cell(row=1, column=1, value="Forecast Workbench & Multi-Model Comparison").font = TITLE_FONT
    workbench_df = run_output.build_workbench_df()
    _write_styled_table(ws4, workbench_df, start_row=3)

    # Sheet 5: Forecast Accuracy
    ws5 = wb.create_sheet("Forecast Accuracy")
    ws5.cell(row=1, column=1, value="Out-of-Sample Backtest Accuracy Metrics").font = TITLE_FONT
    accuracy_df = run_output.build_all_model_comparison_df()
    _write_styled_table(ws5, accuracy_df, start_row=3)

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return output.getvalue()
