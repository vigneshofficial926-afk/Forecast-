"""Dynamic pivot table builder and Excel exporter for Actuals Analysis."""

from __future__ import annotations

import io
from typing import List, Optional

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

AGG_MAP = {
    "Sum": "sum",
    "Average": "mean",
    "Min": "min",
    "Max": "max",
}


def prepare_pivot_source(aggregated_df: pd.DataFrame, frequency: str) -> pd.DataFrame:
    """Enrich aggregated historical data with friendly Period & hierarchy columns for pivoting."""
    if aggregated_df is None or aggregated_df.empty:
        return pd.DataFrame()
    df = aggregated_df.copy()
    dt = pd.to_datetime(df["Period"])
    df["Period Label"] = dt.dt.strftime("%Y-%m-%d")
    df["Year-Month"] = dt.dt.strftime("%Y-%m")
    if "Product Description" not in df.columns:
        df["Product Description"] = ""
    df["Product Display"] = df.apply(
        lambda r: f"{r['Product ID']} — {r['Product Description']}" if str(r.get("Product Description", "")).strip() else str(r["Product ID"]),
        axis=1,
    )
    return df


def build_actuals_pivot(
    source_df: pd.DataFrame,
    row_dims: List[str],
    col_dim: Optional[str],
    agg_funcs: List[str],
    value_col: str = "Actual Quantity",
    sort_by: Optional[str] = None,
    ascending: bool = False,
) -> pd.DataFrame:
    """
    Build a dynamic pivot table supporting multiple row hierarchies, optional column dimension,
    configurable value field, and Sum / Average / Min / Max aggregations.
    """
    if source_df is None or source_df.empty:
        return pd.DataFrame()

    valid_rows = [c for c in row_dims if c in source_df.columns]
    if not valid_rows:
        valid_rows = ["Product ID"]

    target_val = value_col if value_col in source_df.columns else "Actual Quantity"

    chosen_aggs = [AGG_MAP[a] for a in agg_funcs if a in AGG_MAP]
    if not chosen_aggs:
        chosen_aggs = ["sum"]

    columns_arg = col_dim if (col_dim and col_dim in source_df.columns and col_dim not in valid_rows) else None

    if columns_arg is None:
        grouped = source_df.groupby(valid_rows, as_index=False)[target_val].agg(chosen_aggs)
        rename_map = {v: k for k, v in AGG_MAP.items()}
        grouped = grouped.rename(columns=rename_map)
        for col in [c for c in rename_map.values() if c in grouped.columns]:
            grouped[col] = grouped[col].round(2)
        if sort_by and sort_by in grouped.columns:
            grouped = grouped.sort_values(sort_by, ascending=ascending, na_position="last")
        return grouped.reset_index(drop=True)

    # With column dimension: pivot table
    agg_fn = chosen_aggs[0] if len(chosen_aggs) == 1 else chosen_aggs
    piv = pd.pivot_table(
        source_df,
        values=target_val,
        index=valid_rows,
        columns=columns_arg,
        aggfunc=agg_fn,
        fill_value=0.0,
        margins=True,
        margins_name="Total",
    )
    if isinstance(piv.columns, pd.MultiIndex):
        piv.columns = [f"{a} | {b}" for a, b in piv.columns]
    else:
        piv.columns = [str(c) for c in piv.columns]

    out = piv.reset_index()
    for col in out.columns:
        if col not in valid_rows:
            out[col] = pd.to_numeric(out[col], errors="coerce").round(2)

    if sort_by and sort_by in out.columns:
        # Keep Total row at the bottom
        total_mask = out[valid_rows[0]] == "Total"
        body = out[~total_mask].sort_values(sort_by, ascending=ascending, na_position="last")
        out = pd.concat([body, out[total_mask]], ignore_index=True)

    return out


def export_pivot_to_excel(pivot_df: pd.DataFrame, sheet_title: str = "Actuals Pivot") -> bytes:
    """Export the generated pivot table to a formatted OpenPyXL workbook."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]

    navy_fill = PatternFill(start_color="0F294A", end_color="0F294A", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=10, color="1E293B")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    if pivot_df is None or pivot_df.empty:
        ws.cell(row=1, column=1, value="No pivot data available.")
    else:
        headers = list(pivot_df.columns)
        for c_idx, h in enumerate(headers, start=1):
            cell = ws.cell(row=1, column=c_idx, value=str(h))
            cell.fill = navy_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = thin_border
        ws.freeze_panes = "A2"

        for r_idx, (_, row) in enumerate(pivot_df.iterrows(), start=2):
            for c_idx, h in enumerate(headers, start=1):
                val = row[h]
                cell = ws.cell(row=r_idx, column=c_idx, value=None if pd.isna(val) else val)
                cell.font = body_font
                cell.border = thin_border
                if r_idx % 2 == 1:
                    cell.fill = zebra_fill
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    cell.number_format = "#,##0.00"
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")

        for col_cells in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col_cells[:300]), default=10)
            ws.column_dimensions[get_column_letter(col_cells[0].column)].width = min(max_len + 4, 42)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()
