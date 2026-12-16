"""Forecast accuracy metrics with safe zero-actual handling."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np


@dataclass
class AccuracyMetrics:
    """Standard demand forecasting evaluation metrics."""

    mae: float
    rmse: float
    wape: Optional[float]
    mape: Optional[float]
    forecast_bias: Optional[float]
    forecast_accuracy_pct: Optional[float]
    contains_zeros: bool
    n_observations: int


def calculate_accuracy_metrics(actual: np.ndarray, forecast: np.ndarray) -> AccuracyMetrics:
    """
    Compute MAE, RMSE, WAPE, MAPE, Forecast Bias (%), and Forecast Accuracy (%).

    Zero actuals are handled safely:
    - WAPE uses total absolute actual demand as denominator (None if sum(|actual|) == 0).
    - MAPE excludes zero actuals and flags contains_zeros=True (None if all actuals are 0).
    - Forecast Bias (%) = sum(forecast - actual) / sum(actual) * 100 (None if sum(actual) == 0).
    - Forecast Accuracy (%) = max(0, 100 - WAPE) when WAPE is defined.
    """
    y = np.asarray(actual, dtype=float)
    yhat = np.asarray(forecast, dtype=float)

    if len(y) == 0 or len(y) != len(yhat):
        raise ValueError("Actual and forecast arrays must be non-empty and have the same length.")

    errors = yhat - y
    abs_errors = np.abs(errors)

    mae = float(np.mean(abs_errors))
    rmse = float(np.sqrt(np.mean(errors**2)))

    sum_abs_actual = float(np.sum(np.abs(y)))
    sum_actual = float(np.sum(y))

    if sum_abs_actual > 0:
        wape: Optional[float] = float((np.sum(abs_errors) / sum_abs_actual) * 100.0)
        accuracy_pct: Optional[float] = float(max(0.0, 100.0 - wape))
    else:
        wape = None
        accuracy_pct = None

    contains_zeros = bool(np.any(y == 0))
    nonzero_mask = y != 0
    if np.any(nonzero_mask):
        mape: Optional[float] = float(np.mean(np.abs(errors[nonzero_mask] / y[nonzero_mask])) * 100.0)
    else:
        mape = None

    if abs(sum_actual) > 0:
        forecast_bias: Optional[float] = float((np.sum(errors) / sum_actual) * 100.0)
    else:
        forecast_bias = None

    return AccuracyMetrics(
        mae=mae,
        rmse=rmse,
        wape=wape,
        mape=mape,
        forecast_bias=forecast_bias,
        forecast_accuracy_pct=accuracy_pct,
        contains_zeros=contains_zeros,
        n_observations=len(y),
    )
