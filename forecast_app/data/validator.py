"""Comprehensive, fully vectorized validation checks for mapped historical sales data."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from forecast_app.config import DEFAULT_LOCATION_LABEL
from forecast_app.utils.timing import timed

_COMMON_DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%Y-%m-%d %H:%M:%S",
    "%m/%d/%Y",
    "%d/%m/%Y",
    "%d-%m-%Y",
)


def _to_period_timestamp(dates: pd.Series, frequency: str) -> pd.Series:
    """Align parsed timestamps to the canonical Weekly or Monthly period boundary."""
    if frequency.lower().startswith("w"):
        return dates.dt.to_period("W-SUN").dt.end_time.dt.normalize()
    return dates.dt.to_period("M").dt.to_timestamp(how="start")


def infer_date_format(series: pd.Series) -> Optional[str]:
    """Infer an explicit strftime format from a small non-null sample for fast C parsing."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return None
    sample = series.dropna().astype(str).str.strip()
    sample = sample[~sample.isin(["", "nan", "None", "NaT"])].head(200)
    if sample.empty:
        return None
    for fmt in _COMMON_DATE_FORMATS:
        parsed = pd.to_datetime(sample, format=fmt, errors="coerce")
        if parsed.notna().all():
            return fmt
    return None


def fast_parse_dates(series: pd.Series, date_format: Optional[str] = None) -> pd.Series:
    """Parse dates vectorized once using an explicit format when available."""
    if pd.api.types.is_datetime64_any_dtype(series):
        return series
    fmt = date_format or infer_date_format(series)
    if fmt:
        parsed = pd.to_datetime(series, format=fmt, errors="coerce")
        # Fallback for mixed-format edge cases (e.g. invalid rows mixed with valid rows)
        if parsed.isna().sum() > 0:
            rem_mask = parsed.isna() & series.notna()
            if rem_mask.any():
                parsed = parsed.copy()
                parsed.loc[rem_mask] = pd.to_datetime(series.loc[rem_mask], errors="coerce")
        return parsed
    return pd.to_datetime(series, errors="coerce")


@dataclass
class ValidationResult:
    """Structured output of data validation checks."""

    total_rows: int
    valid_rows: int
    invalid_rows: int
    is_valid: bool
    counts: Dict[str, int] = field(default_factory=dict)
    issues_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    missing_periods_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    cleaned_df: pd.DataFrame = field(default_factory=pd.DataFrame)
    summary_messages: List[str] = field(default_factory=list)


def _build_static_issues(
    source_rows: np.ndarray,
    issue_type: str,
    severity: str,
    details: str,
) -> pd.DataFrame:
    if len(source_rows) == 0:
        return pd.DataFrame()
    return pd.DataFrame(
        {
            "Source Row": source_rows.astype(int),
            "Issue Type": issue_type,
            "Severity": severity,
            "Details": details,
        }
    )


def validate_mapped_data(
    mapped_df: pd.DataFrame,
    frequency: str = "Weekly",
    negative_policy: str = "exclude",  # 'exclude', 'clip_zero', or 'allow'
    duplicate_policy: str = "aggregate",  # 'aggregate' or 'drop_duplicates'
) -> ValidationResult:
    """
    Validate mapped historical data using vectorized pandas/NumPy operations (no iterrows or row-wise apply).
    """
    with timed("validate_mapped_data"):
        df = mapped_df.copy()
        if "_source_row" not in df.columns:
            df["_source_row"] = np.arange(1, len(df) + 1, dtype=np.int64)

        total_rows = len(df)
        src_arr = df["_source_row"].to_numpy(dtype=np.int64)
        issue_frames: List[pd.DataFrame] = []
        blocking_mask = np.zeros(total_rows, dtype=bool)

        # 1. Missing and invalid dates (vectorized)
        raw_date = df["Date"]
        if pd.api.types.is_datetime64_any_dtype(raw_date):
            missing_date_mask = raw_date.isna().to_numpy()
            parsed_date = raw_date
            invalid_date_mask = np.zeros(total_rows, dtype=bool)
        else:
            date_str = raw_date.astype(str).str.strip()
            missing_date_mask = (raw_date.isna() | date_str.isin(["", "nan", "None", "NaT"])).to_numpy()
            parsed_date = fast_parse_dates(raw_date)
            invalid_date_mask = (~missing_date_mask) & parsed_date.isna().to_numpy()

        if missing_date_mask.any():
            issue_frames.append(
                _build_static_issues(
                    src_arr[missing_date_mask],
                    "Missing Date",
                    "Error",
                    "Date value is blank or missing.",
                )
            )
        if invalid_date_mask.any():
            bad_vals = raw_date.to_numpy()[invalid_date_mask]
            issue_frames.append(
                pd.DataFrame(
                    {
                        "Source Row": src_arr[invalid_date_mask],
                        "Issue Type": "Invalid Date",
                        "Severity": "Error",
                        "Details": [f"Could not parse date value '{v}'." for v in bad_vals],
                    }
                )
            )
        blocking_mask |= missing_date_mask | invalid_date_mask

        # 2. Missing Product IDs (vectorized, avoid redundant conversion on StringDtype)
        raw_prod = df["Product ID"]
        if isinstance(raw_prod.dtype, pd.StringDtype) or pd.api.types.is_object_dtype(raw_prod):
            prod_str_raw = raw_prod.astype("string").str.strip()
        else:
            prod_str_raw = raw_prod.astype(str).str.strip().astype("string")
        missing_prod_mask = (
            raw_prod.isna() | prod_str_raw.isna() | prod_str_raw.isin(["", "nan", "None", "<NA>"])
        ).to_numpy()
        if missing_prod_mask.any():
            issue_frames.append(
                _build_static_issues(
                    src_arr[missing_prod_mask],
                    "Missing Product ID",
                    "Error",
                    "Product ID is blank or missing.",
                )
            )
        blocking_mask |= missing_prod_mask

        # 3. Null, non-numeric, and negative Actual Sales Quantity (vectorized)
        raw_qty = df["Actual Sales Quantity"]
        if pd.api.types.is_numeric_dtype(raw_qty):
            null_qty_mask = raw_qty.isna().to_numpy()
            parsed_qty = raw_qty.astype(float)
            non_numeric_qty_mask = np.zeros(total_rows, dtype=bool)
        else:
            qty_str = raw_qty.astype(str).str.strip()
            null_qty_mask = (raw_qty.isna() | qty_str.isin(["", "nan", "None", "<NA>"])).to_numpy()
            parsed_qty = pd.to_numeric(raw_qty, errors="coerce")
            non_numeric_qty_mask = (~null_qty_mask) & parsed_qty.isna().to_numpy()

        parsed_qty_arr = parsed_qty.to_numpy(dtype=float)
        negative_qty_mask = (~null_qty_mask) & (~non_numeric_qty_mask) & (parsed_qty_arr < 0)

        if null_qty_mask.any():
            issue_frames.append(
                _build_static_issues(
                    src_arr[null_qty_mask],
                    "Null Quantity",
                    "Error",
                    "Actual Sales Quantity is null or blank.",
                )
            )
        if non_numeric_qty_mask.any():
            bad_q = raw_qty.to_numpy()[non_numeric_qty_mask]
            issue_frames.append(
                pd.DataFrame(
                    {
                        "Source Row": src_arr[non_numeric_qty_mask],
                        "Issue Type": "Invalid Quantity",
                        "Severity": "Error",
                        "Details": [f"Non-numeric quantity '{v}'." for v in bad_q],
                    }
                )
            )
        if negative_qty_mask.any():
            sev = "Warning" if negative_policy != "exclude" else "Error"
            neg_vals = parsed_qty_arr[negative_qty_mask]
            issue_frames.append(
                pd.DataFrame(
                    {
                        "Source Row": src_arr[negative_qty_mask],
                        "Issue Type": "Negative Quantity",
                        "Severity": sev,
                        "Details": [f"Negative quantity ({v}) detected." for v in neg_vals],
                    }
                )
            )

        blocking_mask |= null_qty_mask | non_numeric_qty_mask
        if negative_policy == "exclude":
            blocking_mask |= negative_qty_mask

        # Clean valid subset
        valid_mask = ~blocking_mask
        clean_work = df.loc[valid_mask].copy()
        clean_work["Date"] = parsed_date.loc[valid_mask]
        clean_work["Actual Sales Quantity"] = parsed_qty_arr[valid_mask]
        if negative_policy == "clip_zero":
            clean_work.loc[clean_work["Actual Sales Quantity"] < 0, "Actual Sales Quantity"] = 0.0

        clean_work["Product ID"] = prod_str_raw.loc[valid_mask].astype(str)
        if "Location ID" in clean_work.columns:
            loc_raw = clean_work["Location ID"]
            if loc_raw.isna().all():
                clean_work["Location ID"] = DEFAULT_LOCATION_LABEL
            else:
                loc_series = loc_raw.fillna(DEFAULT_LOCATION_LABEL).astype("string").str.strip()
                loc_series = loc_series.where(
                    ~loc_series.isin(["", "nan", "None", "<NA>"]), DEFAULT_LOCATION_LABEL
                )
                clean_work["Location ID"] = loc_series.astype(str)
        else:
            clean_work["Location ID"] = DEFAULT_LOCATION_LABEL

        if "Product Description" in clean_work.columns:
            desc_raw = clean_work["Product Description"]
            if desc_raw.isna().all():
                clean_work["Product Description"] = ""
            else:
                desc_series = desc_raw.fillna("").astype("string").str.strip()
                desc_series = desc_series.where(~desc_series.isin(["nan", "<NA>"]), "")
                clean_work["Product Description"] = desc_series.astype(str)
        else:
            clean_work["Product Description"] = ""

        # Categorize keys once for fast duplicated & groupbys below
        prod_cat = clean_work["Product ID"].astype("category")
        loc_cat = clean_work["Location ID"].astype("category")

        # 4. Duplicate records check (single pass via categorical integer codes)
        dup_key_df = pd.DataFrame(
            {"Date": clean_work["Date"], "Product ID": prod_cat, "Location ID": loc_cat},
            index=clean_work.index,
        )
        dup_first_mask = dup_key_df.duplicated(keep="first").to_numpy()
        duplicate_record_count = int(dup_first_mask.sum())
        if duplicate_record_count > 0:
            dup_mask = dup_first_mask | dup_key_df.duplicated(keep="last").to_numpy()
            dup_sub = clean_work.loc[dup_mask]
            dup_dates = dup_sub["Date"].dt.strftime("%Y-%m-%d").tolist()
            issue_frames.append(
                pd.DataFrame(
                    {
                        "Source Row": dup_sub["_source_row"].to_numpy(dtype=int),
                        "Issue Type": "Duplicate Record",
                        "Severity": "Warning",
                        "Details": [
                            f"Duplicate Date/Product/Location ({dt}, {p}, {l})."
                            for dt, p, l in zip(dup_dates, dup_sub["Product ID"], dup_sub["Location ID"])
                        ],
                    }
                )
            )
            if duplicate_policy == "drop_duplicates":
                keep_rows = ~dup_first_mask
                clean_work = clean_work.loc[keep_rows]
                prod_cat = clean_work["Product ID"].astype("category")
                loc_cat = clean_work["Location ID"].astype("category")

        # 5. Vectorized missing time periods check
        missing_period_records: List[Dict[str, Any]] = []
        if not clean_work.empty:
            periods = _to_period_timestamp(clean_work["Date"], frequency)
            freq_alias = "W-SUN" if frequency.lower().startswith("w") else "MS"

            sp_df = pd.DataFrame({"p": prod_cat, "l": loc_cat, "per": periods}).drop_duplicates()
            stats = (
                sp_df.groupby(["p", "l"], sort=True, observed=True)["per"]
                .agg(min_p="min", max_p="max", obs_cnt="count")
                .reset_index()
            )
            if frequency.lower().startswith("w"):
                expected_cnt = ((stats["max_p"] - stats["min_p"]).dt.days // 7) + 1
            else:
                expected_cnt = (
                    (stats["max_p"].dt.year - stats["min_p"].dt.year) * 12
                    + (stats["max_p"].dt.month - stats["min_p"].dt.month)
                    + 1
                )

            incomplete = stats[(stats["obs_cnt"] > 1) & (stats["obs_cnt"] < expected_cnt)]
            if not incomplete.empty:
                obs_by_pair: Dict[tuple[str, str], set[pd.Timestamp]] = {}
                inc_pairs = set(zip(incomplete["p"].astype(str), incomplete["l"].astype(str)))
                sp_p_str = sp_df["p"].astype(str)
                sp_l_str = sp_df["l"].astype(str)
                sp_mask = [pair in inc_pairs for pair in zip(sp_p_str, sp_l_str)]
                for p_val, l_val, per_val in zip(
                    sp_p_str.loc[sp_mask], sp_l_str.loc[sp_mask], sp_df.loc[sp_mask, "per"]
                ):
                    obs_by_pair.setdefault((p_val, l_val), set()).add(pd.Timestamp(per_val))

                for p_val, l_val, min_p, max_p in zip(
                    incomplete["p"].astype(str),
                    incomplete["l"].astype(str),
                    incomplete["min_p"],
                    incomplete["max_p"],
                ):
                    full_grid = pd.date_range(start=min_p, end=max_p, freq=freq_alias)
                    obs_set = obs_by_pair.get((p_val, l_val), set())
                    start_s = min_p.strftime("%Y-%m-%d")
                    end_s = max_p.strftime("%Y-%m-%d")
                    for mp in full_grid:
                        if mp not in obs_set:
                            missing_period_records.append(
                                {
                                    "Product ID": p_val,
                                    "Location ID": l_val,
                                    "Missing Period": mp.strftime("%Y-%m-%d"),
                                    "Series Start": start_s,
                                    "Series End": end_s,
                                }
                            )

        # 6. Vectorized potential outlier detection (IQR per Product + Location; zero Python groupby loop)
        outlier_count = 0
        if not clean_work.empty:
            qty_vals = clean_work["Actual Sales Quantity"]
            g = qty_vals.groupby([prod_cat, loc_cat], observed=True)
            cnt = g.transform("count").to_numpy()
            q1 = g.transform("quantile", 0.25).to_numpy()
            q3 = g.transform("quantile", 0.75).to_numpy()
            iqr = q3 - q1
            std = g.transform("std").to_numpy()
            mean = g.transform("mean").to_numpy()

            use_iqr = iqr > 0
            use_std = (~use_iqr) & (std > 0)
            lower_fence = np.where(use_iqr, q1 - 1.5 * iqr, mean - 3.0 * std)
            upper_fence = np.where(use_iqr, q3 + 1.5 * iqr, mean + 3.0 * std)

            q_arr = qty_vals.to_numpy(dtype=float)
            out_mask = (cnt >= 4) & (use_iqr | use_std) & ((q_arr < lower_fence) | (q_arr > upper_fence))
            outlier_count = int(out_mask.sum())

            if outlier_count > 0:
                out_df = clean_work.loc[out_mask]
                out_dates = out_df["Date"].dt.strftime("%Y-%m-%d").tolist()
                lf_sub = lower_fence[out_mask]
                uf_sub = upper_fence[out_mask]
                val_sub = q_arr[out_mask]
                issue_frames.append(
                    pd.DataFrame(
                        {
                            "Source Row": out_df["_source_row"].to_numpy(dtype=int),
                            "Issue Type": "Potential Outlier",
                            "Severity": "Warning",
                            "Details": [
                                f"Unusual quantity ({val:,.2f}) on {dt} for {p} | {l} "
                                f"(expected range {max(0.0, float(lf)):,.1f} to {float(uf):,.1f}). Retained unless manually excluded."
                                for val, dt, p, l, lf, uf in zip(
                                    val_sub,
                                    out_dates,
                                    out_df["Product ID"],
                                    out_df["Location ID"],
                                    lf_sub,
                                    uf_sub,
                                )
                            ],
                        }
                    )
                )

        missing_periods_df = pd.DataFrame(missing_period_records)
        issues_df = pd.concat(issue_frames, ignore_index=True) if issue_frames else pd.DataFrame()
        if not issues_df.empty:
            issues_df = issues_df.sort_values(["Source Row", "Issue Type"], kind="mergesort").reset_index(
                drop=True
            )

        missing_values_total = int(missing_date_mask.sum() + missing_prod_mask.sum() + null_qty_mask.sum())
        counts = {
            "missing_dates": int(missing_date_mask.sum()),
            "invalid_dates": int(invalid_date_mask.sum()),
            "duplicate_records": duplicate_record_count,
            "missing_product_ids": int(missing_prod_mask.sum()),
            "null_quantities": int(null_qty_mask.sum()),
            "non_numeric_quantities": int(non_numeric_qty_mask.sum()),
            "negative_quantities": int(negative_qty_mask.sum()),
            "missing_time_periods": len(missing_period_records),
            "potential_outliers": outlier_count,
            "missing_values": missing_values_total,
        }

        valid_rows = len(clean_work)
        invalid_rows = int(blocking_mask.sum())
        is_valid = valid_rows > 0

        summary_messages: List[str] = []
        if total_rows == 0:
            summary_messages.append("Uploaded file contains no rows.")
        elif invalid_rows == 0 and counts["duplicate_records"] == 0 and counts["missing_time_periods"] == 0:
            summary_messages.append("All validation checks passed with zero issues.")
        else:
            if invalid_rows > 0:
                summary_messages.append(
                    f"{invalid_rows} row(s) excluded due to missing/invalid dates, missing Product IDs, invalid quantities, or negative policy."
                )
            if counts["duplicate_records"] > 0:
                action = "aggregated by period" if duplicate_policy == "aggregate" else "deduplicated (kept first)"
                summary_messages.append(
                    f"{counts['duplicate_records']} duplicate Date/Product/Location row(s) found and will be {action}."
                )
            if counts["missing_time_periods"] > 0:
                summary_messages.append(
                    f"{counts['missing_time_periods']} missing time period(s) detected across product-location series."
                )

        if counts["potential_outliers"] > 0:
            summary_messages.append(
                f"{counts['potential_outliers']} potential outlier record(s) flagged for review (retained automatically unless excluded)."
            )

        return ValidationResult(
            total_rows=total_rows,
            valid_rows=valid_rows,
            invalid_rows=invalid_rows,
            is_valid=is_valid,
            counts=counts,
            issues_df=issues_df,
            missing_periods_df=missing_periods_df,
            cleaned_df=clean_work.reset_index(drop=True),
            summary_messages=summary_messages,
        )
