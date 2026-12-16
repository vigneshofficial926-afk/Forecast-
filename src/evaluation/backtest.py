"""Leakage-free rolling-origin and expanding-window time-series backtesting."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from src.evaluation.metrics import AccuracyMetrics, compute_metrics, select_ranking_metric
from src.forecasting.registry import get_all_forecasters, merge_model_params


@dataclass
class ModelEvaluation:
    """Backtesting evaluation result for a single model on one series."""

    model_name: str
    status: str  # "Valid", "Inapplicable", "Failed"
    reason: str
    metrics: Optional[AccuracyMetrics]
    rank: Optional[int] = None
    validation_actuals: np.ndarray = field(default_factory=lambda: np.array([]))
    validation_predictions: np.ndarray = field(default_factory=lambda: np.array([]))
    validation_dates: List[pd.Timestamp] = field(default_factory=list)


@dataclass
class BacktestReport:
    """Complete backtest comparison across all evaluated models for a series."""

    evaluations: Dict[str, ModelEvaluation]
    best_model: Optional[str]
    effective_metric: str
    requested_metric: str
    validation_periods: int
    validation_dates: List[pd.Timestamp]
    actuals_contain_zeros: bool
    note: str = ""

    def to_comparison_dataframe(self) -> pd.DataFrame:
        rows = []
        for name, ev in self.evaluations.items():
            m = ev.metrics
            rows.append(
                {
                    "Model Name": name,
                    "MAE": round(m.mae, 2) if m and not np.isnan(m.mae) else None,
                    "RMSE": round(m.rmse, 2) if m and not np.isnan(m.rmse) else None,
                    "WAPE (%)": round(m.wape * 100.0, 2) if m and m.wape is not None else None,
                    "MAPE (%)": round(m.mape * 100.0, 2) if m and m.mape is not None else None,
                    "Forecast Bias (%)": (
                        round(m.forecast_bias * 100.0, 2)
                        if m and m.forecast_bias is not None
                        else None
                    ),
                    "Forecast Accuracy %": (
                        round(m.forecast_accuracy_pct, 2)
                        if m and m.forecast_accuracy_pct is not None
                        else None
                    ),
                    "Model Status": ev.status if ev.status == "Valid" else f"{ev.status}: {ev.reason}",
                    "Rank": ev.rank,
                    "_raw_wape": m.wape if m else None,
                    "_raw_mae": m.mae if m else None,
                    "_raw_rmse": m.rmse if m else None,
                    "_raw_mape": m.mape if m else None,
                    "_status_code": ev.status,
                }
            )
        df = pd.DataFrame(rows)
        if not df.empty:
            df = df.sort_values(
                by=["Rank", "Model Name"],
                na_position="last",
            ).reset_index(drop=True)
        return df


def _metric_sort_value(ev: ModelEvaluation, metric_key: str) -> float:
    if ev.status != "Valid" or ev.metrics is None:
        return float("inf")
    m = ev.metrics
    mapping = {
        "WAPE": m.wape,
        "MAE": m.mae,
        "RMSE": m.rmse,
        "MAPE": m.mape,
    }
    val = mapping.get(metric_key)
    if val is None or np.isnan(val):
        # Fallback to MAE if primary metric is undefined (e.g., all validation actuals == 0)
        return float(m.mae) if not np.isnan(m.mae) else float("inf")
    return float(val)


def run_backtest(
    series: pd.Series,
    model_names: Optional[List[str]] = None,
    user_params: Optional[Dict[str, Dict[str, Any]]] = None,
    seasonal_period: Optional[int] = None,
    primary_metric: str = "WAPE",
    window_mode: str = "expanding",  # "expanding" or "rolling"
    rolling_train_window: Optional[int] = None,
    validation_steps: Optional[int] = None,
) -> BacktestReport:
    """Evaluate all selected models using leakage-free rolling-origin validation.

    All valid models are scored on the exact same historical validation dates.
    At each origin t, models are fitted strictly on observations prior to t
    and predict step t (1-step-ahead out-of-sample forecast).
    """
    n = len(series)
    registry = get_all_forecasters()
    target_names = model_names if model_names is not None else list(registry.keys())

    if n < 4:
        evals = {
            name: ModelEvaluation(
                model_name=name,
                status="Inapplicable",
                reason=f"Insufficient history for time-series backtesting (requires >= 4 periods, got {n}).",
                metrics=None,
            )
            for name in target_names
            if name in registry
        }
        return BacktestReport(
            evaluations=evals,
            best_model=None,
            effective_metric=primary_metric.upper(),
            requested_metric=primary_metric.upper(),
            validation_periods=0,
            validation_dates=[],
            actuals_contain_zeros=bool(np.any(np.isclose(series.values, 0.0))) if n > 0 else False,
            note="Series has fewer than 4 observations; out-of-sample backtesting could not be executed.",
        )

    if validation_steps is None:
        val_k = min(max(3, n // 4), 12)
        val_k = min(val_k, n - 3)
    else:
        val_k = max(1, min(int(validation_steps), n - 3))

    start_origin = n - val_k
    val_actuals = np.asarray(series.iloc[start_origin:], dtype=float)
    val_dates = list(pd.DatetimeIndex(series.index[start_origin:]))
    has_zeros = bool(np.any(np.isclose(val_actuals, 0.0)))

    effective_metric = select_ranking_metric(primary_metric, has_zeros=has_zeros)
    note = ""
    if primary_metric.upper() == "MAPE" and has_zeros:
        note = "Validation actuals contain zero values; MAPE is omitted and WAPE is used for ranking."
    elif np.allclose(val_actuals, 0.0) and effective_metric == "WAPE":
        effective_metric = "MAE"
        note = "All validation actuals are zero; MAE is used for ranking because WAPE denominator is zero."

    evaluations: Dict[str, ModelEvaluation] = {}

    for name in target_names:
        if name not in registry:
            continue
        forecaster = registry[name]
        cfg = merge_model_params(name, user_params=user_params, seasonal_period=seasonal_period)

        preds = np.full(val_k, np.nan, dtype=float)
        failed_reason = ""
        failed_status = "Valid"

        for step_idx, origin in enumerate(range(start_origin, n)):
            if window_mode == "rolling" and rolling_train_window and rolling_train_window > 0:
                train_start = max(0, origin - int(rolling_train_window))
                train_slice = series.iloc[train_start:origin]
            else:
                train_slice = series.iloc[:origin]

            res = forecaster.fit_predict(train_slice, horizon=1, params=cfg)
            if not res.is_valid:
                failed_status = res.status
                failed_reason = res.reason or "Model did not produce a valid backtest prediction."
                break
            preds[step_idx] = float(res.forecast[0])

        if failed_status != "Valid":
            evaluations[name] = ModelEvaluation(
                model_name=name,
                status=failed_status,
                reason=failed_reason,
                metrics=None,
                validation_actuals=val_actuals,
                validation_predictions=np.array([]),
                validation_dates=val_dates,
            )
            continue

        metrics = compute_metrics(val_actuals, preds)
        evaluations[name] = ModelEvaluation(
            model_name=name,
            status="Valid",
            reason="",
            metrics=metrics,
            validation_actuals=val_actuals,
            validation_predictions=preds,
            validation_dates=val_dates,
        )

    # Rank valid models using strictly out-of-sample validation metrics
    valid_names = [k for k, v in evaluations.items() if v.status == "Valid"]
    valid_names.sort(key=lambda k: (_metric_sort_value(evaluations[k], effective_metric), k))

    for rank_idx, name in enumerate(valid_names, start=1):
        evaluations[name].rank = rank_idx

    best_model = valid_names[0] if valid_names else None

    return BacktestReport(
        evaluations=evaluations,
        best_model=best_model,
        effective_metric=effective_metric,
        requested_metric=primary_metric.upper(),
        validation_periods=val_k,
        validation_dates=val_dates,
        actuals_contain_zeros=has_zeros,
        note=note,
    )
