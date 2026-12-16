"""Forecast accuracy and error metric calculations with zero-safe handling."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np


@dataclass
class AccuracyMetrics:
    """Standard time-series forecast evaluation metrics."""

    mae: float
    rmse: float
    wape: Optional[float]
    mape: Optional[float]
    forecast_bias: Optional[float]
    forecast_accuracy_pct: Optional[float]
    has_zeros: bool
    n_points: int


def compute_metrics(actual: np.ndarray, predicted: np.ndarray) -> AccuracyMetrics:
    """Compute MAE, RMSE, WAPE, MAPE (zero-safe), Forecast Bias, and Forecast Accuracy %.

    MAPE is returned as None whenever any actual value is zero to avoid division by zero
    and distorted error inflation.
    """
    y = np.asarray(actual, dtype=float)
    yhat = np.asarray(predicted, dtype=float)

    mask = (~np.isnan(y)) & (~np.isnan(yhat))
    y = y[mask]
    yhat = yhat[mask]

    if len(y) == 0:
        return AccuracyMetrics(
            mae=float("nan"),
            rmse=float("nan"),
            wape=None,
            mape=None,
            forecast_bias=None,
            forecast_accuracy_pct=None,
            has_zeros=False,
            n_points=0,
        )

    errors = yhat - y
    abs_errors = np.abs(errors)

    mae = float(np.mean(abs_errors))
    rmse = float(np.sqrt(np.mean(errors ** 2)))

    abs_sum = float(np.sum(np.abs(y)))
    actual_sum = float(np.sum(y))

    if abs_sum > 1e-12:
        wape: Optional[float] = float(np.sum(abs_errors) / abs_sum)
        forecast_accuracy_pct: Optional[float] = float(max(0.0, (1.0 - wape) * 100.0))
    else:
        wape = None
        forecast_accuracy_pct = None

    if abs(actual_sum) > 1e-12:
        # Normalized forecast bias: positive => over-forecast, negative => under-forecast
        forecast_bias: Optional[float] = float(np.sum(errors) / actual_sum)
    else:
        forecast_bias = None

    has_zeros = bool(np.any(np.isclose(y, 0.0)))
    if has_zeros:
        mape: Optional[float] = None
    else:
        mape = float(np.mean(abs_errors / np.abs(y)))

    return AccuracyMetrics(
        mae=mae,
        rmse=rmse,
        wape=wape,
        mape=mape,
        forecast_bias=forecast_bias,
        forecast_accuracy_pct=forecast_accuracy_pct,
        has_zeros=has_zeros,
        n_points=int(len(y)),
    )


def select_ranking_metric(
    requested_metric: str,
    has_zeros: bool,
) -> str:
    """Resolve the effective ranking metric, avoiding MAPE when actuals contain zeros."""
    metric = requested_metric.upper()
    if metric == "MAPE" and has_zeros:
        return "WAPE"
    return metric
