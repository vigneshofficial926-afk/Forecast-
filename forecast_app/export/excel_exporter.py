"""High-throughput 5-sheet enterprise Excel report generator."""

from __future__ import annotations

import importlib.util
import io
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from typing import Any, Dict, List, Tuple

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

from forecast_app.services.forecast_service import ForecastRunOutput
from forecast_app.utils.timing import timed

_HAS_XLSXWRITER = importlib.util.find_spec("xlsxwriter") is not None
_STREAMING_ROW_THRESHOLD = 2_000

NAVY_FILL = PatternFill(start_color="0F294A", end_color="0F294A", fill_type="solid")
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
    if val is None:
        return ""
    if isinstance(val, float) and pd.isna(val):
        return ""
    if isinstance(val, pd.Timestamp):
        return val.strftime("%Y-%m-%d")
    if not isinstance(val, (list, dict, str, int, float, bool)):
        try:
            if pd.isna(val):
                return ""
        except TypeError:
            pass
    return val


def _prepare_sheet1_uploaded(uploaded_actuals_df: pd.DataFrame) -> pd.DataFrame:
    return uploaded_actuals_df if uploaded_actuals_df is not None else pd.DataFrame()


def _prepare_sheet2_historical(historical_data_df: pd.DataFrame) -> pd.DataFrame:
    if historical_data_df is None or historical_data_df.empty:
        return pd.DataFrame()
    hist_export = historical_data_df.copy()
    if "Period" in hist_export.columns:
        dt = (
            hist_export["Period"]
            if pd.api.types.is_datetime64_any_dtype(hist_export["Period"])
            else pd.to_datetime(hist_export["Period"])
        )
        hist_export["Period"] = dt.dt.strftime("%Y-%m-%d")
    return hist_export


def _prepare_sheet3_results(run_output: ForecastRunOutput) -> Tuple[List[Tuple[str, str]], pd.DataFrame]:
    meta_rows = [
        ("Run ID", str(run_output.run_id)),
        ("Generated At (UTC)", str(run_output.created_at)),
        ("Planning Frequency", str(run_output.frequency)),
        ("Forecast Horizon", str(run_output.horizon)),
        ("Primary Selection Metric", str(run_output.primary_metric)),
        ("Backtest Strategy", str(run_output.backtest_config.strategy)),
    ]
    fc_export = (
        run_output.selected_forecasts_df.copy()
        if run_output.selected_forecasts_df is not None
        else pd.DataFrame()
    )
    return meta_rows, fc_export


def _prepare_sheet4_comparison(run_output: ForecastRunOutput) -> pd.DataFrame:
    return run_output.comparison_df.copy() if run_output.comparison_df is not None else pd.DataFrame()


def _prepare_sheet5_accuracy(run_output: ForecastRunOutput) -> Tuple[pd.DataFrame, pd.DataFrame]:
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
    acc_df = _build_accuracy_summary(run_output.comparison_df)
    return param_df, acc_df


def _write_dataframe_table_openpyxl_styled(
    ws: openpyxl.worksheet.worksheet.Worksheet,
    df: pd.DataFrame,
    start_row: int = 1,
    freeze_header: bool = True,
) -> int:
    """Write a DataFrame to an OpenPyXL worksheet with enterprise styling using fast itertuples."""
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

    for row_offset, row_vals in enumerate(df.itertuples(index=False, name=None), start=1):
        excel_row = start_row + row_offset
        use_zebra = row_offset % 2 == 0
        for col_idx, raw_val in enumerate(row_vals, start=1):
            val = _format_cell_value(raw_val)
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


def _df_to_plain_rows(df: pd.DataFrame) -> List[List[Any]]:
    """Vectorized DataFrame conversion to plain Python lists for fast Excel writing."""
    if df is None or df.empty:
        return []
    work = df.copy()
    for col in work.columns:
        if pd.api.types.is_datetime64_any_dtype(work[col]):
            work[col] = work[col].dt.strftime("%Y-%m-%d")
    work = work.astype(object)
    work = work.where(pd.notna(work), "")
    return work.values.tolist()


def _write_df_write_only(ws: Any, df: pd.DataFrame) -> None:
    if df is None or df.empty:
        ws.append(["No records available."])
        return
    ws.append([str(c) for c in df.columns])
    for row in _df_to_plain_rows(df):
        ws.append(row)


def _autofit_columns(ws: openpyxl.worksheet.worksheet.Worksheet) -> None:
    for col_cells in ws.columns:
        max_len = 10
        col_letter = get_column_letter(col_cells[0].column)
        for cell in col_cells[:300]:
            val_str = str(cell.value or "")
            if len(val_str) > max_len:
                max_len = len(val_str)
        ws.column_dimensions[col_letter].width = min(max_len + 4, 48)


def _write_with_xlsxwriter(
    s1: pd.DataFrame,
    s2: pd.DataFrame,
    meta_rows: List[Tuple[str, str]],
    s3_fc: pd.DataFrame,
    s4_comp: pd.DataFrame,
    s5_params: pd.DataFrame,
    s5_acc: pd.DataFrame,
) -> bytes:
    import xlsxwriter

    buffer = io.BytesIO()
    wb = xlsxwriter.Workbook(buffer, {"in_memory": True, "constant_memory": True, "nan_inf_to_errors": True})
    try:
        hdr_fmt = wb.add_format({"bold": True, "bg_color": "#0F294A", "font_color": "#FFFFFF"})
        sec_fmt = wb.add_format({"bold": True, "font_color": "#0F294A", "font_size": 12})

        def _dump_df(ws: Any, df: pd.DataFrame, start_row: int = 0) -> int:
            if df is None or df.empty:
                ws.write(start_row, 0, "No records available.")
                return start_row + 1
            ws.write_row(start_row, 0, [str(c) for c in df.columns], hdr_fmt)
            r_idx = start_row + 1
            for row_vals in df.itertuples(index=False, name=None):
                ws.write_row(r_idx, 0, [_format_cell_value(v) for v in row_vals])
                r_idx += 1
            return r_idx

        ws1 = wb.add_worksheet("Uploaded Actuals")
        _dump_df(ws1, s1, 0)

        ws2 = wb.add_worksheet("Historical Data")
        _dump_df(ws2, s2, 0)

        ws3 = wb.add_worksheet("Forecast Results")
        ws3.write(0, 0, "Forecast Generation Summary", sec_fmt)
        for idx, (k, v) in enumerate(meta_rows, start=1):
            ws3.write(idx, 0, k)
            ws3.write(idx, 1, v)
        _dump_df(ws3, s3_fc, len(meta_rows) + 2)

        ws4 = wb.add_worksheet("Model Comparison")
        _dump_df(ws4, s4_comp, 0)

        ws5 = wb.add_worksheet("Forecast Accuracy")
        ws5.write(0, 0, "Model Parameters & Forecast Generation Details", sec_fmt)
        next_r = _dump_df(ws5, s5_params, 1)
        ws5.write(next_r + 1, 0, "Aggregated Accuracy Summary by Model", sec_fmt)
        _dump_df(ws5, s5_acc, next_r + 2)
    finally:
        wb.close()

    buffer.seek(0)
    return buffer.getvalue()


def generate_excel_report(
    uploaded_actuals_df: pd.DataFrame,
    historical_data_df: pd.DataFrame,
    run_output: ForecastRunOutput,
) -> bytes:
    """
    Generate a 5-sheet Excel workbook using concurrent sheet prep and streaming I/O:
    1. Uploaded Actuals
    2. Historical Data
    3. Forecast Results
    4. Model Comparison
    5. Forecast Accuracy (includes model parameters & generation details)
    """
    with timed("excel_export"):
        with ThreadPoolExecutor(max_workers=5) as pool:
            f1 = pool.submit(_prepare_sheet1_uploaded, uploaded_actuals_df)
            f2 = pool.submit(_prepare_sheet2_historical, historical_data_df)
            f3 = pool.submit(_prepare_sheet3_results, run_output)
            f4 = pool.submit(_prepare_sheet4_comparison, run_output)
            f5 = pool.submit(_prepare_sheet5_accuracy, run_output)

            s1 = f1.result()
            s2 = f2.result()
            meta_rows, s3_fc = f3.result()
            s4_comp = f4.result()
            s5_params, s5_acc = f5.result()

        total_rows = len(s1) + len(s2) + len(s3_fc) + len(s4_comp) + len(s5_params) + len(s5_acc)

        if _HAS_XLSXWRITER and total_rows >= _STREAMING_ROW_THRESHOLD:
            return _write_with_xlsxwriter(s1, s2, meta_rows, s3_fc, s4_comp, s5_params, s5_acc)

        if total_rows >= _STREAMING_ROW_THRESHOLD:
            wb_stream = openpyxl.Workbook(write_only=True)
            ws1 = wb_stream.create_sheet(title="Uploaded Actuals")
            _write_df_write_only(ws1, s1)

            ws2 = wb_stream.create_sheet(title="Historical Data")
            _write_df_write_only(ws2, s2)

            ws3 = wb_stream.create_sheet(title="Forecast Results")
            ws3.append(["Forecast Generation Summary"])
            for k, v in meta_rows:
                ws3.append([k, v])
            ws3.append([])
            _write_df_write_only(ws3, s3_fc)

            ws4 = wb_stream.create_sheet(title="Model Comparison")
            _write_df_write_only(ws4, s4_comp)

            ws5 = wb_stream.create_sheet(title="Forecast Accuracy")
            ws5.append(["Model Parameters & Forecast Generation Details"])
            _write_df_write_only(ws5, s5_params)
            ws5.append([])
            ws5.append(["Aggregated Accuracy Summary by Model"])
            _write_df_write_only(ws5, s5_acc)

            buffer = io.BytesIO()
            wb_stream.save(buffer)
            buffer.seek(0)
            return buffer.getvalue()

        wb = openpyxl.Workbook()
        default_ws = wb.active

        ws1 = wb.create_sheet(title="Uploaded Actuals")
        _write_dataframe_table_openpyxl_styled(ws1, s1, start_row=1)

        ws2 = wb.create_sheet(title="Historical Data")
        _write_dataframe_table_openpyxl_styled(ws2, s2, start_row=1)

        ws3 = wb.create_sheet(title="Forecast Results")
        ws3.cell(row=1, column=1, value="Forecast Generation Summary").font = SECTION_FONT
        for idx, (k, v) in enumerate(meta_rows, start=2):
            k_cell = ws3.cell(row=idx, column=1, value=k)
            v_cell = ws3.cell(row=idx, column=2, value=v)
            k_cell.font = Font(name="Calibri", size=10, bold=True, color="0F294A")
            v_cell.font = BODY_FONT
            k_cell.border = THIN_BORDER
            v_cell.border = THIN_BORDER
        _write_dataframe_table_openpyxl_styled(ws3, s3_fc, start_row=len(meta_rows) + 3, freeze_header=True)

        ws4 = wb.create_sheet(title="Model Comparison")
        _write_dataframe_table_openpyxl_styled(ws4, s4_comp, start_row=1)

        ws5 = wb.create_sheet(title="Forecast Accuracy")
        ws5.cell(row=1, column=1, value="Model Parameters & Forecast Generation Details").font = SECTION_FONT
        next_row = _write_dataframe_table_openpyxl_styled(ws5, s5_params, start_row=2, freeze_header=False)
        ws5.cell(row=next_row + 1, column=1, value="Aggregated Accuracy Summary by Model").font = SECTION_FONT
        _write_dataframe_table_openpyxl_styled(ws5, s5_acc, start_row=next_row + 2, freeze_header=False)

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
