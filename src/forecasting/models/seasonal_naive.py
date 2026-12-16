"""Seasonal Naive forecasting algorithm."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd

from src.forecasting.base import (
    BaseForecaster,
    ForecastResult,
    compute_analytical_intervals,
    diagnose_series,
)


class SeasonalNaiveForecaster(BaseForecaster):
    name = "Seasonal Naive Forecast"
    description = "Repeats the observed value from the same seasonal period in the previous cycle."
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
        cfg = params or {}
        m = int(cfg.get("seasonal_period", 12))
        if m < 2:
            return False, f"Seasonal period must be at least 2 (received {m})."
        if len(series) < m:
            return (
                False,
                f"Insufficient history: Seasonal Naive requires at least {m} periods (1 full cycle), got {len(series)}.",
            )
        diag = diagnose_series(series)
        if diag.all_zeros:
            return False, "Missing seasonality: all historical demand values are zero."
        return True, ""

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> ForecastResult:
        cfg = params or {}
        m = int(cfg.get("seasonal_period", 12))
        ok, msg = self.validate_eligibility(series, horizon, cfg)
        if not ok:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Inapplicable",
                reason=msg,
                params_used={"seasonal_period": m},
            )

        y = np.asarray(series, dtype=float)
        last_cycle = y[-m:]
        forecast = np.array([last_cycle[h % m] for h in range(horizon)], dtype=float)

        fitted = np.full_like(y, np.nan)
        if len(y) > m:
            fitted[m:] = y[:-m]

        residuals = y - fitted
        horizon_scale = np.sqrt(np.floor(np.arange(horizon) / m) + 1.0)
        lower, upper = compute_analytical_intervals(
            forecast,
            residuals,
            clip_non_negative=True,
            horizon_scaling=horizon_scale,
        )

        return ForecastResult(
            model_name=self.name,
            forecast=forecast,
            lower_bound=lower,
            upper_bound=upper,
            fitted_values=fitted,
            status="Valid",
            params_used={"seasonal_period": m},
        )
