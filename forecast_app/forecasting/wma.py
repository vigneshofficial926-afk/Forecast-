"""Weighted Moving Average (WMA) forecasting algorithm."""

from __future__ import annotations

import numpy as np
import pandas as pd

from forecast_app.config import ModelParameters
from forecast_app.forecasting.base import (
    BaseForecaster,
    ForecastResult,
    ModelEligibilityError,
    apply_non_negative_clip,
    generate_future_index,
    normal_z_score,
    residual_std,
    validate_series_input,
)


class WeightedMovingAverageForecaster(BaseForecaster):
    """Weighted moving average assigning configurable weights (oldest to newest)."""

    name = "Weighted Moving Average"

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        y = validate_series_input(series, horizon)
        raw_weights = np.asarray(params.wma_weights, dtype=float)
        if len(raw_weights) == 0 or np.any(raw_weights < 0) or np.sum(raw_weights) <= 0:
            raise ValueError("WMA weights must be non-empty, non-negative, and have a positive sum.")

        weights = raw_weights / np.sum(raw_weights)
        w = len(weights)
        if len(y) < w:
            raise ModelEligibilityError(
                "Insufficient History",
                f"Weighted Moving Average (window={w}) requires at least {w} periods, but only {len(y)} exist.",
            )

        vals = y.to_numpy(dtype=float)

        # Recursive multi-step forecast using latest weights
        history_buf = list(vals[-w:])
        fc_list = []
        for _ in range(horizon):
            next_val = float(np.dot(history_buf[-w:], weights))
            fc_list.append(next_val)
            history_buf.append(next_val)
        fc_vals = np.asarray(fc_list, dtype=float)

        fitted_vals = np.full_like(vals, np.nan)
        for i in range(w, len(vals)):
            fitted_vals[i] = float(np.dot(vals[i - w : i], weights))

        sigma = residual_std(vals, fitted_vals, ddof=1)
        if sigma > 0 and len(vals) > w:
            z = normal_z_score(params.confidence_level)
            steps = np.arange(1, horizon + 1, dtype=float)
            margin = z * sigma * np.sqrt(1.0 + (steps - 1.0) * float(np.sum(weights**2)))
            lb = fc_vals - margin
            ub = fc_vals + margin
        else:
            lb, ub = None, None

        fc_vals, lb, ub = apply_non_negative_clip(fc_vals, lb, ub, params.clip_negative_forecasts)
        future_idx = generate_future_index(y.index[-1], horizon, frequency)

        return ForecastResult(
            model_name=self.name,
            forecast=pd.Series(fc_vals, index=future_idx, name=self.name),
            lower_bound=pd.Series(lb, index=future_idx) if lb is not None else None,
            upper_bound=pd.Series(ub, index=future_idx) if ub is not None else None,
            fitted_values=pd.Series(fitted_vals, index=y.index),
            parameters_used={"weights": [round(float(x), 4) for x in weights]},
            status="Valid",
            message=f"Forecast generated using {w}-period Weighted Moving Average.",
        )
