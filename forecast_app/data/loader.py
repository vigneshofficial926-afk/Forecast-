"""File loading and column-mapping utilities for Excel (.xlsx) and CSV files."""

from __future__ import annotations

import importlib.util
import io
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, BinaryIO, Callable, Dict, List, Optional, Sequence, Tuple, Union

import openpyxl
import pandas as pd

from forecast_app.data.validator import fast_parse_dates, infer_date_format
from forecast_app.utils.timing import timed

_HAS_PYARROW = importlib.util.find_spec("pyarrow") is not None
_LARGE_CSV_BYTES = 200 * 1024 * 1024  # ~200 MB chunked streaming threshold


def _normalize_col_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")


def get_excel_sheet_names(file_obj: Any) -> List[str]:
    """Return sheet names for an uploaded Excel workbook."""
    if isinstance(file_obj, (str, Path)):
        wb = openpyxl.load_workbook(file_obj, read_only=True, data_only=True)
        try:
            return list(wb.sheetnames)
        finally:
            wb.close()

    pos = file_obj.tell() if hasattr(file_obj, "tell") else None
    if hasattr(file_obj, "seek"):
        file_obj.seek(0)
    raw_bytes = file_obj.read()
    if pos is not None and hasattr(file_obj, "seek"):
        file_obj.seek(pos)
    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def _read_excel_sheet_readonly(
    source: Union[Path, bytes],
    sheet_name: Union[str, int, None] = None,
    usecols: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Stream an Excel worksheet using openpyxl read_only=True for low memory & fast I/O."""
    target = source if isinstance(source, Path) else io.BytesIO(source)
    wb = openpyxl.load_workbook(target, read_only=True, data_only=True)
    try:
        if isinstance(sheet_name, int):
            ws = wb.worksheets[sheet_name]
        elif isinstance(sheet_name, str) and sheet_name:
            ws = wb[sheet_name]
        else:
            ws = wb.worksheets[0]

        row_iter = ws.iter_rows(values_only=True)
        try:
            header_raw = next(row_iter)
        except StopIteration:
            return pd.DataFrame()

        headers = [
            str(h).strip() if h is not None else f"Unnamed_{idx}"
            for idx, h in enumerate(header_raw)
        ]

        if usecols is not None:
            wanted = {str(c).strip() for c in usecols}
            keep_indices = [i for i, h in enumerate(headers) if h in wanted]
            headers = [headers[i] for i in keep_indices]
            rows = [
                [row[i] if i < len(row) else None for i in keep_indices]
                for row in row_iter
                if any(v is not None for v in row)
            ]
        else:
            n_cols = len(headers)
            rows = [
                list(row[:n_cols]) if len(row) >= n_cols else list(row) + [None] * (n_cols - len(row))
                for row in row_iter
                if any(v is not None for v in row)
            ]
        return pd.DataFrame(rows, columns=headers)
    finally:
        wb.close()


def load_excel_sheets_concurrently(
    file_obj: Any,
    sheet_names: Optional[List[str]] = None,
    usecols: Optional[Sequence[str]] = None,
    max_workers: int = 4,
) -> pd.DataFrame:
    """Concurrently read multiple sheets from an Excel workbook and concatenate."""
    if isinstance(file_obj, (str, Path)):
        path_or_bytes: Union[Path, bytes] = Path(file_obj)
        names = sheet_names or get_excel_sheet_names(path_or_bytes)
    else:
        if hasattr(file_obj, "seek"):
            file_obj.seek(0)
        raw_bytes = file_obj.read()
        path_or_bytes = raw_bytes
        names = sheet_names or get_excel_sheet_names(io.BytesIO(raw_bytes))

    if not names:
        return pd.DataFrame()
    if len(names) == 1:
        return _read_excel_sheet_readonly(path_or_bytes, sheet_name=names[0], usecols=usecols)

    workers = max(1, min(max_workers, len(names)))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(_read_excel_sheet_readonly, path_or_bytes, s_name, usecols)
            for s_name in names
        ]
        frames = [f.result() for f in futures]
    non_empty = [df for df in frames if not df.empty]
    return pd.concat(non_empty, ignore_index=True) if non_empty else pd.DataFrame()


def _read_csv_fast(
    source: Any,
    size_bytes: int,
    usecols: Optional[Sequence[str]] = None,
    dtype: Optional[Dict[str, Any]] = None,
) -> pd.DataFrame:
    """Read CSV using usecols, explicit dtypes, pyarrow when available, or chunks for >200MB files."""
    if size_bytes >= _LARGE_CSV_BYTES:
        chunks = pd.read_csv(
            source,
            usecols=usecols,
            dtype=dtype,
            chunksize=250_000,
            low_memory=False,
        )
        return pd.concat(chunks, ignore_index=True)

    if _HAS_PYARROW:
        try:
            if hasattr(source, "seek"):
                source.seek(0)
            return pd.read_csv(source, usecols=usecols, dtype=dtype, engine="pyarrow")
        except Exception:
            if hasattr(source, "seek"):
                source.seek(0)

    return pd.read_csv(source, usecols=usecols, dtype=dtype, low_memory=False)


def detect_csv_schema_detailed(
    source: Any,
    sample_rows: int = 2000,
    db: Any = None,
    enable_ai: bool = True,
) -> Tuple[List[str], Any, Optional[str]]:
    """Cheap header-only + 2,000-row sample pass returning (raw_cols, DetectionResult, date_fmt)."""
    if hasattr(source, "seek"):
        source.seek(0)
    header_df = pd.read_csv(source, nrows=0)
    raw_cols = [str(c).strip() for c in header_df.columns]

    if hasattr(source, "seek"):
        source.seek(0)
    sample_df = pd.read_csv(source, nrows=sample_rows, low_memory=False)
    sample_df.columns = [str(c).strip() for c in sample_df.columns]
    with timed("detect_columns"):
        det_res = detect_columns_detailed(sample_df, db=db, enable_ai=enable_ai)
    date_col = det_res.mapping.get("date")
    date_fmt = infer_date_format(sample_df[date_col]) if date_col and date_col in sample_df.columns else None
    if hasattr(source, "seek"):
        source.seek(0)
    return raw_cols, det_res, date_fmt


def detect_csv_schema_from_sample(
    source: Any,
    sample_rows: int = 2000,
    db: Any = None,
    enable_ai: bool = True,
) -> Tuple[List[str], Dict[str, Optional[str]], Optional[str]]:
    """Cheap header-only + 2,000-row sample pass for detect_columns and date format inference."""
    raw_cols, det_res, date_fmt = detect_csv_schema_detailed(
        source,
        sample_rows=sample_rows,
        db=db,
        enable_ai=enable_ai,
    )
    return raw_cols, det_res.mapping, date_fmt


def load_uploaded_file(
    file_obj: Any,
    filename: Optional[str] = None,
    sheet_name: Optional[Union[str, List[str]]] = None,
    usecols: Optional[Sequence[str]] = None,
    load_all_sheets: bool = False,
    dtype: Optional[Dict[str, Any]] = None,
) -> pd.DataFrame:
    """Load an Excel (.xlsx) or CSV (.csv) file into a raw DataFrame."""
    with timed("file_read"):
        if isinstance(file_obj, (str, Path)):
            path = Path(file_obj)
            ext = path.suffix.lower()
            if ext == ".csv":
                size_bytes = path.stat().st_size if path.exists() else 0
                df = _read_csv_fast(path, size_bytes=size_bytes, usecols=usecols, dtype=dtype)
            elif ext in {".xlsx", ".xlsm", ".xltx", ".xltm"}:
                if load_all_sheets:
                    df = load_excel_sheets_concurrently(path, usecols=usecols)
                elif isinstance(sheet_name, list):
                    df = load_excel_sheets_concurrently(path, sheet_names=sheet_name, usecols=usecols)
                else:
                    df = _read_excel_sheet_readonly(path, sheet_name=sheet_name or 0, usecols=usecols)
            else:
                raise ValueError(f"Unsupported file format '{ext}'. Please upload a .csv or .xlsx file.")
        else:
            name = filename or getattr(file_obj, "name", "")
            ext = Path(name).suffix.lower()
            if hasattr(file_obj, "seek"):
                file_obj.seek(0)
            if ext == ".csv":
                pos = file_obj.tell() if hasattr(file_obj, "tell") else 0
                try:
                    file_obj.seek(0, os.SEEK_END)
                    size_bytes = file_obj.tell()
                    file_obj.seek(pos)
                except Exception:
                    size_bytes = 0
                    if hasattr(file_obj, "seek"):
                        file_obj.seek(0)
                df = _read_csv_fast(file_obj, size_bytes=size_bytes, usecols=usecols, dtype=dtype)
            elif ext in {".xlsx", ".xlsm", ".xltx", ".xltm"}:
                raw_bytes = file_obj.read()
                if load_all_sheets:
                    df = load_excel_sheets_concurrently(io.BytesIO(raw_bytes), usecols=usecols)
                elif isinstance(sheet_name, list):
                    df = load_excel_sheets_concurrently(
                        io.BytesIO(raw_bytes), sheet_names=sheet_name, usecols=usecols
                    )
                else:
                    df = _read_excel_sheet_readonly(raw_bytes, sheet_name=sheet_name or 0, usecols=usecols)
            else:
                raise ValueError(f"Unsupported file format '{ext}'. Please upload a .csv or .xlsx file.")

        df.columns = [str(c).strip() for c in df.columns]
        return df


def suggest_column_mapping(columns: List[str]) -> Dict[str, Optional[str]]:
    """Heuristically suggest mappings from uploaded column names to standard fields."""
    normalized = {_normalize_col_name(c): c for c in columns}

    candidates = {
        "Date": [
            "date",
            "sales_date",
            "order_date",
            "transaction_date",
            "period",
            "period_date",
            "week",
            "month",
        ],
        "Product ID": [
            "product_id",
            "product",
            "sku",
            "sku_id",
            "item_id",
            "item",
            "material",
            "part_number",
        ],
        "Product Description": [
            "product_description",
            "description",
            "product_name",
            "item_description",
            "item_name",
            "sku_description",
        ],
        "Location ID": [
            "location_id",
            "location",
            "store_id",
            "store",
            "site_id",
            "site",
            "warehouse_id",
            "warehouse",
            "region",
        ],
        "Actual Sales Quantity": [
            "actual_sales_quantity",
            "actual_quantity",
            "actual_qty",
            "sales_quantity",
            "sales_qty",
            "actual_sales",
            "quantity",
            "qty",
            "actual",
            "demand",
            "units",
            "volume",
        ],
    }

    mapping: Dict[str, Optional[str]] = {field: None for field in candidates}
    used_cols: set[str] = set()

    for field, patterns in candidates.items():
        # Exact normalized match first
        for pattern in patterns:
            if pattern in normalized and normalized[pattern] not in used_cols:
                mapping[field] = normalized[pattern]
                used_cols.add(normalized[pattern])
                break
        if mapping[field] is not None:
            continue
        # Substring fallback
        for norm_col, orig_col in normalized.items():
            if orig_col in used_cols:
                continue
            if any(p in norm_col for p in patterns):
                mapping[field] = orig_col
                used_cols.add(orig_col)
                break

    return mapping


def apply_column_mapping(
    raw_df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    date_format: Optional[str] = None,
) -> pd.DataFrame:
    """Create a standardized DataFrame from raw_df using the user-supplied column mapping."""
    with timed("apply_column_mapping"):
        required = ["Date", "Product ID", "Actual Sales Quantity"]
        missing_req = [f for f in required if not mapping.get(f)]
        if missing_req:
            raise ValueError(f"Required fields must be mapped: {', '.join(missing_req)}")

        data_dict: Dict[str, Any] = {
            "_source_row": pd.RangeIndex(1, len(raw_df) + 1),
        }
        for std_field in [
            "Date",
            "Product ID",
            "Product Description",
            "Location ID",
            "Actual Sales Quantity",
        ]:
            src_col = mapping.get(std_field)
            if src_col and src_col in raw_df.columns:
                col_vals = raw_df[src_col]
                if std_field == "Date" and date_format:
                    col_vals = fast_parse_dates(col_vals, date_format=date_format)
                data_dict[std_field] = col_vals
            else:
                data_dict[std_field] = pd.NA

        return pd.DataFrame(data_dict, index=raw_df.index)


from forecast_app.data.column_detector import (  # noqa: E402
    DetectionResult,
    detect_columns,
    detect_columns_detailed,
)


def detect_planning_frequency(df: pd.DataFrame, date_col: str) -> str:
    """Detect Weekly (~7d), Monthly (~28-31d), or Daily frequency from median date gap."""
    parsed = pd.to_datetime(df[date_col], errors="coerce").dropna().dt.normalize()
    unique_dates = parsed.drop_duplicates().sort_values()
    if len(unique_dates) < 2:
        return "Weekly"
    median_days = float(unique_dates.diff().dropna().dt.days.median())
    if 5.0 <= median_days <= 10.0:
        return "Weekly"
    if 25.0 <= median_days <= 35.0:
        return "Monthly"
    return "Daily"


def is_raw_transactional_data(
    df: pd.DataFrame, date_col: str, prod_col: str, loc_col: str = "Location ID"
) -> bool:
    """Return True when raw rows have sub-daily timestamps, same-day series duplicates, or irregular gaps."""
    parsed = pd.to_datetime(df[date_col], errors="coerce").dropna()
    if parsed.empty:
        return False
    has_time_of_day = bool((parsed != parsed.dt.normalize()).any())
    unique_days = parsed.dt.normalize().drop_duplicates().sort_values()
    if len(unique_days) >= 2:
        median_days = float(unique_days.diff().dropna().dt.days.median())
        if median_days < 5.0 or (10.0 < median_days < 25.0) or median_days > 35.0:
            return True
    if has_time_of_day:
        return True
    # Multiple rows for same normalized date + product + location indicates transaction log
    prod_trimmed = df.loc[parsed.index, prod_col].astype(str).str.strip()
    loc_trimmed = (
        df.loc[parsed.index, loc_col].astype(str).str.strip()
        if loc_col in df.columns
        else pd.Series("ALL", index=parsed.index)
    )
    dup_rate = (
        pd.DataFrame({"d": parsed.dt.normalize(), "p": prod_trimmed, "l": loc_trimmed})
        .duplicated()
        .mean()
    )
    return bool(dup_rate > 0.05)


def clean_transactional_data(
    raw_df: pd.DataFrame,
    mapping: Dict[str, Optional[str]],
    requested_frequency: Optional[str] = None,
    date_format: Optional[str] = None,
    progress_callback: Optional[Callable[[str, int], None]] = None,
) -> tuple[pd.DataFrame, str]:
    """
    Clean raw transactional records (null date/product, qty <= 0 returns, whitespace)
    and aggregate to one row per Product x Location x period.

    Returns:
        (cleaned_aggregated_mapped_df, detected_planning_frequency)
    """
    date_col = mapping["Date"]
    prod_col = mapping["Product ID"]
    qty_col = mapping["Actual Sales Quantity"]
    loc_col = mapping.get("Location ID")
    desc_col = mapping.get("Product Description")

    if not date_col or not prod_col or not qty_col:
        raise ValueError("Date, Product ID, and Actual Sales Quantity must all be mapped.")

    if progress_callback:
        progress_callback("Cleaning data", 50)

    work = pd.DataFrame(
        {
            "Date": fast_parse_dates(raw_df[date_col], date_format=date_format),
            "Product ID": raw_df[prod_col],
            "Location ID": raw_df[loc_col] if (loc_col and loc_col in raw_df.columns) else "ALL",
            "Product Description": (
                raw_df[desc_col] if (desc_col and desc_col in raw_df.columns) else pd.NA
            ),
            "Actual Sales Quantity": pd.to_numeric(raw_df[qty_col], errors="coerce"),
        }
    )

    # Drop null dates or null products
    work = work[work["Date"].notna() & work["Product ID"].notna()].copy()

    # Trim whitespace and convert Product ID / Location ID to strings
    work["Product ID"] = work["Product ID"].astype(str).str.strip()
    work = work[
        (work["Product ID"] != "") & (~work["Product ID"].str.lower().isin(["nan", "none", "nat"]))
    ].copy()

    work["Location ID"] = work["Location ID"].fillna("ALL").astype(str).str.strip()
    work.loc[
        (work["Location ID"] == "") | (work["Location ID"].str.lower().isin(["nan", "none"])),
        "Location ID",
    ] = "ALL"

    # Exclude cancellations and returns: drop quantity <= 0 or null
    work = work[work["Actual Sales Quantity"].notna() & (work["Actual Sales Quantity"] > 0)].copy()

    if work.empty:
        raise ValueError(
            "No valid positive sales rows remain after removing null dates/products and returns (quantity <= 0)."
        )

    # Decide aggregation period
    if requested_frequency in ("Daily", "Weekly", "Monthly"):
        target_freq = requested_frequency
    else:
        raw_freq = detect_planning_frequency(work, "Date")
        if is_raw_transactional_data(work, "Date", "Product ID", "Location ID") or raw_freq == "Daily":
            target_freq = "Monthly"
        else:
            target_freq = raw_freq

    if progress_callback:
        progress_callback("Aggregating by period", 75)

    grouper_freq = {"Daily": "D", "Weekly": "W-SUN", "Monthly": "MS"}[target_freq]

    # Preserve a clean description per Product ID without slow Python UDF
    if desc_col and desc_col in raw_df.columns:
        work["Product Description"] = work["Product Description"].fillna("").astype(str).str.strip()
        non_empty = work[work["Product Description"] != ""]
        desc_lookup = (
            non_empty.drop_duplicates("Product ID").set_index("Product ID")["Product Description"].to_dict()
            if not non_empty.empty
            else {}
        )
    else:
        desc_lookup = {}

    work["Product ID"] = work["Product ID"].astype("category")
    work["Location ID"] = work["Location ID"].astype("category")

    agg = (
        work.groupby(
            ["Product ID", "Location ID", pd.Grouper(key="Date", freq=grouper_freq)],
            observed=True,
            as_index=False,
        )["Actual Sales Quantity"]
        .sum()
        .sort_values(["Product ID", "Location ID", "Date"], kind="mergesort")
        .reset_index(drop=True)
    )
    agg["Product ID"] = agg["Product ID"].astype(str)
    agg["Location ID"] = agg["Location ID"].astype(str)
    agg["Product Description"] = agg["Product ID"].map(desc_lookup).fillna("")
    agg["_source_row"] = pd.RangeIndex(1, len(agg) + 1)
    agg = agg[
        [
            "_source_row",
            "Date",
            "Product ID",
            "Product Description",
            "Location ID",
            "Actual Sales Quantity",
        ]
    ]

    detected_after_agg = (
        target_freq if target_freq == "Monthly" else detect_planning_frequency(agg, "Date")
    )
    return agg, detected_after_agg
