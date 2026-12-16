"""Chronological rolling-origin and expanding-window time-series backtesting."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from forecast_app.config import ModelParameters
from forecast_app.evaluation.metrics import AccuracyMetrics, calculate_accuracy_metrics
from forecast_app.forecasting.base import BaseForecaster


@dataclass
class BacktestConfig:
    """Configuration for chronological time-series cross-validation."""

    strategy: str = "expanding"  # 'expanding' or 'rolling'
    n_splits: int = 3
    fold_horizon: Optional[int] = None  # Defaults adaptively based on series length & forecast horizon
    min_train_periods: int = 4
    primary_metric: str = "WAPE"


@dataclass
class BacktestSummary:
    """Complete backtest comparison output for one Product + Location time series."""

    comparison_df: pd.DataFrame
    best_model_name: Optional[str]
    effective_metric: str
    metric_fallback_note: Optional[str]
    validation_periods_count: int
    folds_used: int
    backtest_predictions_df: pd.DataFrame = field(default_factory=pd.DataFrame)


def build_chronological_folds(
    series_length: int,
    target_horizon: int,
    config: BacktestConfig,
) -> List[Tuple[int, int, int]]:
    """
    Create strictly chronological (train_start, train_end, test_end) slice indices.

    Guarantees zero future leakage: training data always strictly precedes test data.
    """
    if series_length < 3:
        return []

    max_test_total = max(1, series_length - max(2, config.min_train_periods))
    if max_test_total <= 0:
        return []

    fold_h = config.fold_horizon if config.fold_horizon is not None else min(target_horizon, max(1, series_length // 5))
    fold_h = max(1, min(fold_h, max_test_total))

    # Adjust n_splits to fit available history
    possible_splits = max(1, max_test_total // fold_h)
    n_splits = max(1, min(config.n_splits, possible_splits))

    # Build folds from the tail backwards so the most recent history is always evaluated
    folds: List[Tuple[int, int, int]] = []
    rolling_window = series_length - n_splits * fold_h

    for k in range(n_splits):
        test_end = series_length - (n_splits - 1 - k) * fold_h
        train_end = test_end - fold_h
        if train_end < 2:
            continue
        train_start = 0 if config.strategy == "expanding" else max(0, train_end - rolling_window)
        folds.append((train_start, train_end, test_end))

    return folds


def _metric_sort_key(row: Dict[str, object], metric: str) -> tuple[int, float, float, float]:
    if row["Model Status"] != "Valid":
        return (1, float("inf"), float("inf"), float("inf"))
    val = row.get(metric)
    mae = row.get("MAE")
    rmse = row.get("RMSE")
    primary = float(val) if val is not None and pd.notna(val) else float("inf")
    mae_v = float(mae) if mae is not None and pd.notna(mae) else float("inf")
    rmse_v = float(rmse) if rmse is not None and pd.notna(rmse) else float("inf")
    return (0, primary, mae_v, rmse_v)


def run_series_backtest(
    series: pd.Series,
    forecasters: List[BaseForecaster],
    horizon: int,
    frequency: str,
    params: ModelParameters,
    config: BacktestConfig,
    series_key: str = "",
    product_id: str = "",
    location_id: str = "",
) -> BacktestSummary:
    """
    Evaluate all candidate forecasters on identical chronological validation folds.

    A model is only ranked if it succeeds across every validation fold, ensuring
    apples-to-apples comparison on the exact same historical validation periods.
    """
    clean_series = series.sort_index()
    folds = build_chronological_folds(len(clean_series), horizon, config)

    if not folds:
        rows = [
            {
                "Series Key": series_key,
                "Product ID": product_id,
                "Location ID": location_id,
                "Model Name": f.name,
                "MAE": None,
                "RMSE": None,
                "WAPE": None,
                "MAPE": None,
                "Forecast Bias": None,
                "Forecast Accuracy %": None,
                "Model Status": "Skipped - Insufficient History for Backtest",
                "Status Detail": f"Series has {len(clean_series)} periods; at least 3 periods are needed for chronological validation.",
                "Rank": None,
                "Is Best": False,
                "Is Selected": False,
            }
            for f in forecasters
        ]
        return BacktestSummary(
            comparison_df=pd.DataFrame(rows),
            best_model_name=None,
            effective_metric=config.primary_metric,
            metric_fallback_note="Insufficient observations to run chronological backtesting.",
            validation_periods_count=0,
            folds_used=0,
        )

    all_actuals_concat = np.concatenate(
        [clean_series.iloc[train_end:test_end].to_numpy(dtype=float) for _, train_end, test_end in folds]
    )
    contains_zeros = bool(np.any(all_actuals_concat == 0))
    all_zeros = bool(np.all(all_actuals_concat == 0))

    effective_metric = config.primary_metric
    fallback_note: Optional[str] = None
    if effective_metric == "MAPE" and contains_zeros:
        effective_metric = "WAPE"
        fallback_note = "Validation actuals contain zero values; primary ranking switched safely from MAPE to WAPE."
    if effective_metric == "WAPE" and all_zeros:
        effective_metric = "MAE"
        fallback_note = "Validation actuals are all zero; primary ranking switched safely to MAE."

    comparison_rows: List[Dict[str, object]] = []
    prediction_records: List[Dict[str, object]] = []

    for forecaster in forecasters:
        fold_actuals: List[np.ndarray] = []
        fold_preds: List[np.ndarray] = []
        fold_dates: List[pd.DatetimeIndex] = []
        failure_status: Optional[str] = None
        failure_detail: str = ""

        for fold_idx, (train_start, train_end, test_end) in enumerate(folds, start=1):
            train_slice = clean_series.iloc[train_start:train_end]
            test_slice = clean_series.iloc[train_end:test_end]
            res = forecaster.safe_fit_predict(
                series=train_slice,
                horizon=len(test_slice),
                frequency=frequency,
                params=params,
            )
            if not res.is_valid or res.forecast is None:
                failure_status = res.status
                failure_detail = f"Fold {fold_idx} (train={len(train_slice)}): {res.message}"
                break

            pred_vals = res.forecast.to_numpy(dtype=float)
            if np.isnan(pred_vals).any() or np.isinf(pred_vals).any():
                failure_status = "Failed - Non-Finite Backtest Forecast"
                failure_detail = f"Fold {fold_idx} produced NaN/Inf predictions."
                break

            fold_actuals.append(test_slice.to_numpy(dtype=float))
            fold_preds.append(pred_vals)
            fold_dates.append(pd.DatetimeIndex(test_slice.index))

        if failure_status is not None:
            comparison_rows.append(
                {
                    "Series Key": series_key,
                    "Product ID": product_id,
                    "Location ID": location_id,
                    "Model Name": forecaster.name,
                    "MAE": None,
                    "RMSE": None,
                    "WAPE": None,
                    "MAPE": None,
                    "Forecast Bias": None,
                    "Forecast Accuracy %": None,
                    "Model Status": failure_status,
                    "Status Detail": failure_detail,
                    "Rank": None,
                    "Is Best": False,
                    "Is Selected": False,
                }
            )
            continue

        y_true = np.concatenate(fold_actuals)
        y_pred = np.concatenate(fold_preds)
        dates_all = np.concatenate([d.to_numpy() for d in fold_dates])
        metrics: AccuracyMetrics = calculate_accuracy_metrics(y_true, y_pred)

        comparison_rows.append(
            {
                "Series Key": series_key,
                "Product ID": product_id,
                "Location ID": location_id,
                "Model Name": forecaster.name,
                "MAE": round(metrics.mae, 4),
                "RMSE": round(metrics.rmse, 4),
                "WAPE": round(metrics.wape, 2) if metrics.wape is not None else None,
                "MAPE": round(metrics.mape, 2) if metrics.mape is not None else None,
                "Forecast Bias": round(metrics.forecast_bias, 2) if metrics.forecast_bias is not None else None,
                "Forecast Accuracy %": (
                    round(metrics.forecast_accuracy_pct, 2) if metrics.forecast_accuracy_pct is not None else None
                ),
                "Model Status": "Valid",
                "Status Detail": f"Evaluated across {len(folds)} chronological fold(s) ({len(y_true)} period(s)).",
                "Rank": None,
                "Is Best": False,
                "Is Selected": False,
            }
        )

        for dt, act_v, pred_v in zip(dates_all, y_true, y_pred):
            prediction_records.append(
                {
                    "Series Key": series_key,
                    "Product ID": product_id,
                    "Location ID": location_id,
                    "Period": pd.Timestamp(dt),
                    "Model Name": forecaster.name,
                    "Actual": float(act_v),
                    "Backtest Forecast": float(pred_v),
                }
            )

    # Sort and assign Rank 1..K for Valid models
    comparison_rows.sort(key=lambda r: _metric_sort_key(r, effective_metric))
    rank = 1
    best_model_name: Optional[str] = None
    for row in comparison_rows:
        if row["Model Status"] == "Valid":
            row["Rank"] = rank
            if rank == 1:
                row["Is Best"] = True
                row["Is Selected"] = True
                best_model_name = str(row["Model Name"])
            rank += 1

    return BacktestSummary(
        comparison_df=pd.DataFrame(comparison_rows),
        best_model_name=best_model_name,
        effective_metric=effective_metric,
        metric_fallback_note=fallback_note,
        validation_periods_count=len(all_actuals_concat),
        folds_used=len(folds),
        backtest_predictions_df=pd.DataFrame(prediction_records),
    )
