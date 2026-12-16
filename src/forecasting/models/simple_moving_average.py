"""Simple Moving Average forecasting algorithm."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd

from src.forecasting.base import BaseForecaster, ForecastResult, compute_analytical_intervals


class SimpleMovingAverageForecaster(BaseForecaster):
    name = "Simple Moving Average"
    description = "Equal-weighted mean of the most recent N historical observations."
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
        window = int(cfg.get("window", 4))
        if window < 1:
            return False, f"Moving average window must be >= 1 (received {window})."
        if len(series) < window:
            return (
                False,
                f"Insufficient history: Simple Moving Average with window={window} requires at least {window} periods, got {len(series)}.",
            )
        return True, ""

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> ForecastResult:
        cfg = params or {}
        window = int(cfg.get("window", 4))
        ok, msg = self.validate_eligibility(series, horizon, cfg)
        if not ok:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Inapplicable",
                reason=msg,
                params_used={"window": window},
            )

        y = np.asarray(series, dtype=float)
        level = float(np.mean(y[-window:]))
        forecast = np.full(horizon, level, dtype=float)

        fitted = np.full_like(y, np.nan)
        for i in range(window, len(y)):
            fitted[i] = float(np.mean(y[i - window : i]))

        residuals = y - fitted
        scale = np.sqrt(1.0 + 1.0 / window) * np.ones(horizon)
        lower, upper = compute_analytical_intervals(
            forecast,
            residuals,
            clip_non_negative=True,
            horizon_scaling=scale,
        )

        return ForecastResult(
            model_name=self.name,
            forecast=forecast,
            lower_bound=lower,
            upper_bound=upper,
            fitted_values=fitted,
            status="Valid",
            params_used={"window": window},
        )
