"""OpenPyXL 5-sheet enterprise Excel report generator."""

from __future__ import annotations

import io
from dataclasses import asdict
from typing import Any, Dict, List, Optional

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

from forecast_app.services.forecast_service import ForecastRunOutput

NAVY_FILL = PatternFill(start_color="0F294A", end_color="0F294A", fill_type="solid")
SUBHEADER_FILL = PatternFill(start_color="1B3B6F", end_color="1B3B6F", fill_type="solid")
ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
SECTION_FONT = Font(name="Calibri", size=12, bold=True, color="0F294A")
BODY_FONT = Font(name="Calibri", size=10, color="1E293B")
THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def _format_cell_value(val: Any) -> Any:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    if isinstance(val, pd.Timestamp):
        return val.strftime("%Y-%m-%d")
    if pd.isna(val) if not isinstance(val, (list, dict, str, int, float, bool)) else False:
        return ""
    return val


def _write_dataframe_table(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    df: pd.DataFrame,
    start_row: int = 1,
    freeze_header: bool = True,
) -> int:
    """Write a DataFrame to an OpenPyXL worksheet with navy enterprise styling."""
    if df is None or df.empty:
        ws.cell(row=start_row, column=1, value="No records available.").font = BODY_FONT
        return start_row + 1

    headers = list(df.columns)
    for col_idx, col_name in enumerate(headers, start=1):
        cell = ws.cell(row=start_row, column=col_idx, value=str(col_name))
        cell.fill = NAVY_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER

    ws.row_dimensions[start_row].height = 24

    for row_offset, (_, row) in enumerate(df.iterrows(), start=1):
        excel_row = start_row + row_offset
        use_zebra = row_offset % 2 == 0
        for col_idx, col_name in enumerate(headers, start=1):
            val = _format_cell_value(row[col_name])
            cell = ws.cell(row=excel_row, column=col_idx, value=val)
            cell.font = BODY_FONT
            cell.border = THIN_BORDER
            if use_zebra:
                cell.fill = ZEBRA_FILL
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cell.number_format = "#,##0.00" if isinstance(val, float) else "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    if freeze_header:
        ws.freeze_panes = ws.cell(row=start_row + 1, column=1)

    _autofit_columns(ws)
    return start_row + len(df) + 1


def _autofit_columns(ws: openpyxl.worksheet.worksheet.Worksheet) -> None:
    for col_cells in ws.columns:
        max_len = 10
        col_letter = get_column_letter(col_cells[0].column)
        for cell in col_cells[:500]:  # cap scan for speed on large sheets
            val_str = str(cell.value or "")
            if len(val_str) > max_len:
                max_len = len(val_str)
        ws.column_dimensions[col_letter].width = min(max_len + 4, 48)


def generate_excel_report(
    uploaded_actuals_df: pd.DataFrame,
    historical_data_df: pd.DataFrame,
    run_output: ForecastRunOutput,
) -> bytes:
    """
    Generate a 5-sheet Excel workbook:
    1. Uploaded Actuals
    2. Historical Data
    3. Forecast Results
    4. Model Comparison
    5. Forecast Accuracy (includes model parameters & generation details)
    """
    wb = openpyxl.Workbook()
    # Remove default sheet after creating named sheets
    default_ws = wb.active

    # Sheet 1: Uploaded Actuals
    ws1 = wb.create_sheet(title="Uploaded Actuals")
    _write_dataframe_table(ws1, uploaded_actuals_df, start_row=1)

    # Sheet 2: Historical Data
    ws2 = wb.create_sheet(title="Historical Data")
    hist_export = historical_data_df.copy()
    if not hist_export.empty and "Period" in hist_export.columns:
        hist_export["Period"] = pd.to_datetime(hist_export["Period"]).dt.strftime("%Y-%m-%d")
    _write_dataframe_table(ws2, hist_export, start_row=1)

    # Sheet 3: Forecast Results
    ws3 = wb.create_sheet(title="Forecast Results")
    ws3.cell(row=1, column=1, value="Forecast Generation Summary").font = SECTION_FONT
    meta_rows = [
        ("Run ID", run_output.run_id),
        ("Generated At (UTC)", run_output.created_at),
        ("Planning Frequency", run_output.frequency),
        ("Forecast Horizon", run_output.horizon),
        ("Primary Selection Metric", run_output.primary_metric),
        ("Backtest Strategy", run_output.backtest_config.strategy),
    ]
    for idx, (k, v) in enumerate(meta_rows, start=2):
        k_cell = ws3.cell(row=idx, column=1, value=k)
        v_cell = ws3.cell(row=idx, column=2, value=str(v))
        k_cell.font = Font(name="Calibri", size=10, bold=True, color="0F294A")
        v_cell.font = BODY_FONT
        k_cell.border = THIN_BORDER
        v_cell.border = THIN_BORDER

    fc_export = run_output.selected_forecasts_df.copy()
    _write_dataframe_table(ws3, fc_export, start_row=len(meta_rows) + 3, freeze_header=True)

    # Sheet 4: Model Comparison
    ws4 = wb.create_sheet(title="Model Comparison")
    comp_export = run_output.comparison_df.copy()
    _write_dataframe_table(ws4, comp_export, start_row=1)

    # Sheet 5: Forecast Accuracy
    ws5 = wb.create_sheet(title="Forecast Accuracy")
    ws5.cell(row=1, column=1, value="Model Parameters & Forecast Generation Details").font = SECTION_FONT

    param_dict = asdict(run_output.params)
    param_rows: List[Dict[str, Any]] = [
        {"Parameter": "Run ID", "Value": run_output.run_id},
        {"Parameter": "Generated At (UTC)", "Value": run_output.created_at},
        {"Parameter": "Planning Frequency", "Value": run_output.frequency},
        {"Parameter": "Forecast Horizon", "Value": run_output.horizon},
        {"Parameter": "Auto Model Comparison", "Value": str(run_output.auto_compare)},
        {"Parameter": "Primary Accuracy Metric", "Value": run_output.primary_metric},
        {"Parameter": "Backtest Strategy", "Value": run_output.backtest_config.strategy},
        {"Parameter": "Backtest Splits", "Value": run_output.backtest_config.n_splits},
    ]
    for k, v in param_dict.items():
        param_rows.append({"Parameter": k, "Value": str(v)})

    param_df = pd.DataFrame(param_rows)
    next_row = _write_dataframe_table(ws5, param_df, start_row=2, freeze_header=False)

    ws5.cell(row=next_row + 1, column=1, value="Aggregated Accuracy Summary by Model").font = SECTION_FONT
    acc_df = _build_accuracy_summary(run_output.comparison_df)
    _write_dataframe_table(ws5, acc_df, start_row=next_row + 2, freeze_header=False)

    wb.remove(default_ws)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()


def _build_accuracy_summary(comparison_df: pd.DataFrame) -> pd.DataFrame:
    if comparison_df is None or comparison_df.empty:
        return pd.DataFrame()
    valid = comparison_df[comparison_df["Model Status"] == "Valid"].copy()
    if valid.empty:
        return comparison_df[["Model Name", "Model Status"]].drop_duplicates()

    summary = (
        valid.groupby("Model Name", as_index=False)
        .agg(
            Series_Evaluated=("Series Key", "nunique"),
            Avg_MAE=("MAE", "mean"),
            Avg_RMSE=("RMSE", "mean"),
            Avg_WAPE=("WAPE", "mean"),
            Avg_MAPE=("MAPE", "mean"),
            Avg_Forecast_Bias=("Forecast Bias", "mean"),
            Avg_Forecast_Accuracy_Pct=("Forecast Accuracy %", "mean"),
            Times_Ranked_Best=("Is Best", "sum"),
        )
        .rename(
            columns={
                "Series_Evaluated": "Series Evaluated",
                "Avg_MAE": "Avg MAE",
                "Avg_RMSE": "Avg RMSE",
                "Avg_WAPE": "Avg WAPE (%)",
                "Avg_MAPE": "Avg MAPE (%)",
                "Avg_Forecast_Bias": "Avg Forecast Bias (%)",
                "Avg_Forecast_Accuracy_Pct": "Avg Forecast Accuracy %",
                "Times_Ranked_Best": "Times Best Model",
            }
        )
        .sort_values(["Avg WAPE (%)", "Avg MAE"], na_position="last")
        .reset_index(drop=True)
    )
    return summary
