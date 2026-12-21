"""Seasonal Naive Forecast algorithm."""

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


class SeasonalNaiveForecaster(BaseForecaster):
    """Repeats observed demand from the same period in the previous seasonal cycle."""

    name = "Seasonal Naive Forecast"

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        y = validate_series_input(series, horizon)
        m = int(params.seasonal_period)
        if m < 2:
            raise ModelEligibilityError(
                "Missing Seasonality",
                f"Seasonal Naive requires seasonal_period >= 2, got {m}.",
            )
        if len(y) < 2 * m:
            raise ModelEligibilityError(
                "Insufficient History",
                f"Seasonal Naive requires at least 2 seasonal cycles ({2 * m} periods) for m={m}, got {len(y)} period(s).",
            )

        vals = y.to_numpy(dtype=float)
        fc_vals = np.array([vals[-m + (h % m)] for h in range(horizon)], dtype=float)

        fitted_vals = np.full_like(vals, np.nan)
        if len(vals) > m:
            fitted_vals[m:] = vals[:-m]

        sigma = residual_std(vals, fitted_vals, ddof=1)
        if sigma > 0 and len(vals) > m:
            z = normal_z_score(params.confidence_level)
            k = np.floor(np.arange(horizon, dtype=float) / m)
            margin = z * sigma * np.sqrt(k + 1.0)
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
            parameters_used={"seasonal_period": m},
            status="Valid",
            message=f"Forecast generated with seasonal period m={m}.",
        )
