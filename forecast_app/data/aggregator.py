"""Time-series aggregation and filtering for Weekly and Monthly planning frequencies."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from forecast_app.config import DEFAULT_LOCATION_LABEL
from forecast_app.utils.timing import timed


def align_period_dates(dates: pd.Series, frequency: str) -> pd.Series:
    """Align timestamps to canonical Weekly (week-ending Sunday) or Monthly (month-start) dates."""
    dt = dates if pd.api.types.is_datetime64_any_dtype(dates) else pd.to_datetime(dates)
    if frequency.lower().startswith("w"):
        return dt.dt.to_period("W-SUN").dt.end_time.dt.normalize()
    return dt.dt.to_period("M").dt.to_timestamp(how="start")


def aggregate_historical_data(
    cleaned_df: pd.DataFrame,
    frequency: str = "Weekly",
    fill_missing_periods: bool = True,
) -> pd.DataFrame:
    """
    Aggregate transactional actuals to the selected planning frequency (Weekly or Monthly).

    Each Product ID + Location ID combination forms an independent regular time series.
    Multiple transactions in the same period are summed.
    """
    if cleaned_df.empty:
        return pd.DataFrame(
            columns=[
                "Series Key",
                "Product ID",
                "Product Description",
                "Location ID",
                "Period",
                "Actual Quantity",
                "Transaction Count",
                "Is Imputed Zero",
            ]
        )

    with timed("aggregate_historical_data"):
        work = cleaned_df.copy()
        if not pd.api.types.is_datetime64_any_dtype(work["Date"]):
            work["Date"] = pd.to_datetime(work["Date"])
        work["Period"] = align_period_dates(work["Date"], frequency)
        work["Product ID"] = work["Product ID"].astype(str).str.strip()
        if "Location ID" not in work.columns:
            work["Location ID"] = DEFAULT_LOCATION_LABEL
        work["Location ID"] = work["Location ID"].fillna(DEFAULT_LOCATION_LABEL).astype(str).str.strip()
        work.loc[work["Location ID"] == "", "Location ID"] = DEFAULT_LOCATION_LABEL

        if "Product Description" not in work.columns:
            work["Product Description"] = ""
        work["Product Description"] = work["Product Description"].fillna("").astype(str).str.strip()

        # Fast lookup for first non-empty description per (Product ID, Location ID)
        non_empty_desc = work[work["Product Description"] != ""]
        desc_lookup: Dict[Tuple[str, str], str] = {}
        if not non_empty_desc.empty:
            first_descs = non_empty_desc.drop_duplicates(subset=["Product ID", "Location ID"], keep="first")
            desc_lookup = {
                (str(p), str(l)): str(d)
                for p, l, d in zip(
                    first_descs["Product ID"],
                    first_descs["Location ID"],
                    first_descs["Product Description"],
                )
            }

        # Categorize IDs & downcast numerics before groupby
        work["Product ID"] = work["Product ID"].astype("category")
        work["Location ID"] = work["Location ID"].astype("category")
        work["Actual Sales Quantity"] = pd.to_numeric(work["Actual Sales Quantity"], errors="coerce")

        grouped = (
            work.groupby(["Product ID", "Location ID", "Period"], sort=True, observed=True, as_index=False)
            .agg(
                Actual_Quantity=("Actual Sales Quantity", "sum"),
                Transaction_Count=("Actual Sales Quantity", "count"),
            )
            .rename(
                columns={
                    "Actual_Quantity": "Actual Quantity",
                    "Transaction_Count": "Transaction Count",
                }
            )
        )
        grouped["Product ID"] = grouped["Product ID"].astype(str)
        grouped["Location ID"] = grouped["Location ID"].astype(str)
        grouped["Actual Quantity"] = grouped["Actual Quantity"].astype(float)
        grouped["Transaction Count"] = pd.to_numeric(grouped["Transaction Count"], downcast="integer")

        freq_alias = "W-SUN" if frequency.lower().startswith("w") else "MS"
        if fill_missing_periods and not grouped.empty:
            stats = (
                grouped.groupby(["Product ID", "Location ID"], sort=True, observed=True)["Period"]
                .agg(min_p="min", max_p="max", cnt="count")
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
            incomplete_stats = stats[(stats["cnt"] > 1) & (stats["cnt"] < expected_cnt)]

            if incomplete_stats.empty:
                result = grouped.copy()
                result["Product Description"] = [
                    desc_lookup.get((str(p), str(l)), "")
                    for p, l in zip(result["Product ID"], result["Location ID"])
                ]
                result["Is Imputed Zero"] = False
                result["Series Key"] = result["Product ID"] + " | " + result["Location ID"]
            else:
                incomplete_pairs = list(
                    zip(incomplete_stats["Product ID"].astype(str), incomplete_stats["Location ID"].astype(str))
                )
                incomplete_key_set = {f"{p} | {l}" for p, l in incomplete_pairs}
                grouped["Series Key"] = grouped["Product ID"] + " | " + grouped["Location ID"]
                is_inc_mask = grouped["Series Key"].isin(incomplete_key_set)

                dense_part = grouped.loc[~is_inc_mask].copy()
                if not dense_part.empty:
                    dense_part["Product Description"] = [
                        desc_lookup.get((str(p), str(l)), "")
                        for p, l in zip(dense_part["Product ID"], dense_part["Location ID"])
                    ]
                    dense_part["Is Imputed Zero"] = False

                sparse_part = grouped.loc[is_inc_mask].copy()
                global_grid = pd.date_range(
                    start=incomplete_stats["min_p"].min(),
                    end=incomplete_stats["max_p"].max(),
                    freq=freq_alias,
                )

                # Vectorized MultiIndex.from_product reindex (no per-series Python loop)
                if len(incomplete_key_set) * len(global_grid) <= 3_000_000:
                    inc_keys_sorted = sorted(incomplete_key_set)
                    multi_idx = pd.MultiIndex.from_product(
                        [inc_keys_sorted, global_grid],
                        names=["Series Key", "Period"],
                    )
                    reindexed = sparse_part.set_index(["Series Key", "Period"]).reindex(multi_idx).reset_index()

                    min_map = {f"{p} | {l}": mn for (p, l), mn in zip(incomplete_pairs, incomplete_stats["min_p"])}
                    max_map = {f"{p} | {l}": mx for (p, l), mx in zip(incomplete_pairs, incomplete_stats["max_p"])}
                    min_col = reindexed["Series Key"].map(min_map)
                    max_col = reindexed["Series Key"].map(max_map)
                    in_span = (reindexed["Period"] >= min_col) & (reindexed["Period"] <= max_col)
                    reindexed = reindexed.loc[in_span].copy()

                    prod_map = {f"{p} | {l}": p for p, l in incomplete_pairs}
                    loc_map = {f"{p} | {l}": l for p, l in incomplete_pairs}
                    reindexed["Is Imputed Zero"] = reindexed["Actual Quantity"].isna()
                    reindexed["Product ID"] = reindexed["Series Key"].map(prod_map)
                    reindexed["Location ID"] = reindexed["Series Key"].map(loc_map)
                    reindexed["Product Description"] = [
                        desc_lookup.get((str(p), str(l)), "")
                        for p, l in zip(reindexed["Product ID"], reindexed["Location ID"])
                    ]
                    reindexed["Actual Quantity"] = reindexed["Actual Quantity"].fillna(0.0).astype(float)
                    reindexed["Transaction Count"] = reindexed["Transaction Count"].fillna(0).astype(int)
                    frames_to_combine = [f for f in (dense_part, reindexed) if not f.empty]
                    result = pd.concat(frames_to_combine, ignore_index=True) if frames_to_combine else pd.DataFrame()
                else:
                    sparse_frames: List[pd.DataFrame] = []
                    for (prod_id, loc_id), grp in sparse_part.groupby(
                        ["Product ID", "Location ID"], sort=True, observed=True
                    ):
                        grp_sorted = grp.sort_values("Period")
                        desc = desc_lookup.get((str(prod_id), str(loc_id)), "")
                        full_idx = pd.date_range(
                            start=grp_sorted["Period"].min(),
                            end=grp_sorted["Period"].max(),
                            freq=freq_alias,
                        )
                        rx = grp_sorted.set_index("Period").reindex(full_idx)
                        rx.index.name = "Period"
                        rx = rx.reset_index()
                        rx["Is Imputed Zero"] = rx["Actual Quantity"].isna()
                        rx["Product ID"] = str(prod_id)
                        rx["Location ID"] = str(loc_id)
                        rx["Product Description"] = desc
                        rx["Actual Quantity"] = rx["Actual Quantity"].fillna(0.0).astype(float)
                        rx["Transaction Count"] = rx["Transaction Count"].fillna(0).astype(int)
                        rx["Series Key"] = f"{prod_id} | {loc_id}"
                        sparse_frames.append(rx)
                    frames_to_combine = [f for f in ([dense_part] + sparse_frames) if not f.empty]
                    result = pd.concat(frames_to_combine, ignore_index=True) if frames_to_combine else pd.DataFrame()
        else:
            result = grouped.copy()
            result["Product Description"] = [
                desc_lookup.get((str(p), str(l)), "")
                for p, l in zip(result["Product ID"], result["Location ID"])
            ]
            result["Is Imputed Zero"] = False
            result["Series Key"] = result["Product ID"] + " | " + result["Location ID"]

        cols = [
            "Series Key",
            "Product ID",
            "Product Description",
            "Location ID",
            "Period",
            "Actual Quantity",
            "Transaction Count",
            "Is Imputed Zero",
        ]
        if result.empty:
            return pd.DataFrame(columns=cols)
        out = result[cols].sort_values(["Product ID", "Location ID", "Period"], kind="mergesort").reset_index(drop=True)
        out["Series Key"] = out["Series Key"].astype("category")
        out["Product ID"] = out["Product ID"].astype("category")
        out["Location ID"] = out["Location ID"].astype("category")
        out["Actual Quantity"] = pd.to_numeric(out["Actual Quantity"], downcast="float")
        out["Transaction Count"] = pd.to_numeric(out["Transaction Count"], downcast="integer")
        return out


def aggregate_by_granularity(cleaned_df: pd.DataFrame, granularity: str) -> pd.DataFrame:
    """Aggregate cleaned transactions to Daily, Weekly, or Monthly granularity for analysis."""
    if cleaned_df is None or cleaned_df.empty:
        return pd.DataFrame()
    with timed("aggregate_by_granularity"):
        if granularity in ("Weekly", "Monthly"):
            return aggregate_historical_data(cleaned_df, frequency=granularity, fill_missing_periods=True)

        work = cleaned_df.copy()
        work["Period"] = (
            work["Date"] if pd.api.types.is_datetime64_any_dtype(work["Date"]) else pd.to_datetime(work["Date"])
        ).dt.normalize()
        work["Product ID"] = work["Product ID"].astype(str).str.strip()
        if "Location ID" not in work.columns:
            work["Location ID"] = DEFAULT_LOCATION_LABEL
        work["Location ID"] = work["Location ID"].fillna(DEFAULT_LOCATION_LABEL).astype(str).str.strip()
        work.loc[work["Location ID"] == "", "Location ID"] = DEFAULT_LOCATION_LABEL
        if "Product Description" not in work.columns:
            work["Product Description"] = ""
        work["Product Description"] = work["Product Description"].fillna("").astype(str).str.strip()

        non_empty_desc = work[work["Product Description"] != ""]
        desc_lookup: Dict[Tuple[str, str], str] = {}
        if not non_empty_desc.empty:
            first_descs = non_empty_desc.drop_duplicates(subset=["Product ID", "Location ID"])
            desc_lookup = {
                (str(p), str(l)): str(d)
                for p, l, d in zip(
                    first_descs["Product ID"],
                    first_descs["Location ID"],
                    first_descs["Product Description"],
                )
            }

        work["Product ID"] = work["Product ID"].astype("category")
        work["Location ID"] = work["Location ID"].astype("category")
        work["Actual Sales Quantity"] = pd.to_numeric(work["Actual Sales Quantity"], errors="coerce")

        grouped = (
            work.groupby(["Product ID", "Location ID", "Period"], sort=True, observed=True, as_index=False)
            .agg(
                Actual_Quantity=("Actual Sales Quantity", "sum"),
                Transaction_Count=("Actual Sales Quantity", "count"),
            )
            .rename(
                columns={
                    "Actual_Quantity": "Actual Quantity",
                    "Transaction_Count": "Transaction Count",
                }
            )
        )
        grouped["Product Description"] = [
            desc_lookup.get((str(p), str(l)), "")
            for p, l in zip(grouped["Product ID"], grouped["Location ID"])
        ]
        grouped["Is Imputed Zero"] = False
        grouped["Series Key"] = (grouped["Product ID"].astype(str) + " | " + grouped["Location ID"].astype(str)).astype("category")
        out = grouped.sort_values(["Product ID", "Location ID", "Period"], kind="mergesort").reset_index(drop=True)
        out["Actual Quantity"] = pd.to_numeric(out["Actual Quantity"], downcast="float")
        out["Transaction Count"] = pd.to_numeric(out["Transaction Count"], downcast="integer")
        return out


def filter_historical_data(
    aggregated_df: pd.DataFrame,
    products: Optional[List[str]] = None,
    locations: Optional[List[str]] = None,
    start_date: Optional[pd.Timestamp] = None,
    end_date: Optional[pd.Timestamp] = None,
) -> pd.DataFrame:
    """Filter aggregated historical data by selected products, locations, and date window."""
    if aggregated_df.empty:
        return aggregated_df.copy()

    df = aggregated_df.copy()
    if products:
        df = df[df["Product ID"].isin(products)]
    if locations:
        df = df[df["Location ID"].isin(locations)]
    if start_date is not None:
        df = df[df["Period"] >= pd.to_datetime(start_date)]
    if end_date is not None:
        df = df[df["Period"] <= pd.to_datetime(end_date)]
    return df.reset_index(drop=True)


def extract_series_list(
    aggregated_df: pd.DataFrame,
) -> List[Tuple[str, str, str, pd.Series]]:
    """Return list of (series_key, product_id, location_id, pd.Series indexed by Period) via single sorted groupby."""
    if aggregated_df.empty:
        return []

    ordered = aggregated_df.sort_values(["Product ID", "Location ID", "Period"], kind="mergesort")
    series_list: List[Tuple[str, str, str, pd.Series]] = []
    for (prod_id, loc_id), grp in ordered.groupby(["Product ID", "Location ID"], sort=True, observed=True):
        s_key = f"{prod_id} | {loc_id}"
        ts = pd.Series(
            grp["Actual Quantity"].to_numpy(dtype=float),
            index=pd.DatetimeIndex(grp["Period"]),
            name=s_key,
        )
        series_list.append((s_key, str(prod_id), str(loc_id), ts))
    return series_list
