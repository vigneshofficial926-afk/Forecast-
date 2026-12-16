"""Naive forecasting algorithm (random walk / last observed value)."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd

from src.forecasting.base import BaseForecaster, ForecastResult, compute_analytical_intervals


class NaiveForecaster(BaseForecaster):
    name = "Naive Forecast"
    description = "Projects the most recent historical observation across all future periods."
    supports_intervals = True

    def validate_eligibility(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        ok, msg = super().validate_eligibility(series, horizon, params)
        if not ok:
            return False, msg
        if len(series) < 1:
            return False, "Insufficient history: Naive Forecast requires at least 1 observation."
        return True, ""

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> ForecastResult:
        ok, msg = self.validate_eligibility(series, horizon, params)
        if not ok:
            return ForecastResult(model_name=self.name, forecast=np.array([]), status="Inapplicable", reason=msg)

        y = np.asarray(series, dtype=float)
        forecast = np.full(horizon, y[-1], dtype=float)

        fitted = np.empty_like(y)
        fitted[0] = np.nan
        if len(y) > 1:
            fitted[1:] = y[:-1]

        residuals = y - fitted
        lower, upper = compute_analytical_intervals(forecast, residuals, clip_non_negative=True)

        return ForecastResult(
            model_name=self.name,
            forecast=forecast,
            lower_bound=lower,
            upper_bound=upper,
            fitted_values=fitted,
            status="Valid",
            params_used={},
        )
