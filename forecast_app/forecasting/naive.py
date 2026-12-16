"""Naive Forecast algorithm."""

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


class NaiveForecaster(BaseForecaster):
    """Last-observation-carried-forward statistical baseline."""

    name = "Naive Forecast"

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        y = validate_series_input(series, horizon)
        if len(y) < 1:
            raise ModelEligibilityError("Insufficient History", "Naive Forecast requires at least 1 observation.")

        vals = y.to_numpy(dtype=float)
        last_val = float(vals[-1])
        fc_vals = np.full(horizon, last_val, dtype=float)

        fitted_vals = np.empty_like(vals)
        fitted_vals[0] = np.nan
        if len(vals) > 1:
            fitted_vals[1:] = vals[:-1]

        sigma = residual_std(vals, fitted_vals, ddof=1)
        if sigma > 0 and len(vals) >= 2:
            z = normal_z_score(params.confidence_level)
            steps = np.arange(1, horizon + 1, dtype=float)
            margin = z * sigma * np.sqrt(steps)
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
            parameters_used={"last_value": last_val},
            status="Valid",
            message="Forecast generated using last observed demand.",
        )
