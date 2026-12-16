"""Simple Moving Average (SMA) forecasting algorithm."""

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


class SimpleMovingAverageForecaster(BaseForecaster):
    """Equal-weighted moving average over the most recent w periods."""

    name = "Simple Moving Average"

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        y = validate_series_input(series, horizon)
        w = int(params.ma_window)
        if w < 1:
            raise ValueError("Moving average window must be >= 1.")
        if len(y) < w:
            raise ModelEligibilityError(
                "Insufficient History",
                f"Simple Moving Average (window={w}) requires at least {w} periods, but only {len(y)} exist.",
            )

        vals = y.to_numpy(dtype=float)
        mean_level = float(np.mean(vals[-w:]))
        fc_vals = np.full(horizon, mean_level, dtype=float)

        fitted_vals = np.full_like(vals, np.nan)
        for i in range(w, len(vals)):
            fitted_vals[i] = float(np.mean(vals[i - w : i]))

        sigma = residual_std(vals, fitted_vals, ddof=1)
        if sigma > 0 and len(vals) > w:
            z = normal_z_score(params.confidence_level)
            steps = np.arange(1, horizon + 1, dtype=float)
            margin = z * sigma * np.sqrt(1.0 + (steps - 1.0) / max(1, w))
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
            parameters_used={"ma_window": w},
            status="Valid",
            message=f"Forecast generated using {w}-period Simple Moving Average.",
        )
