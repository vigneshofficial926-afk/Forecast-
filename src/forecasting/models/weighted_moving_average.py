"""Weighted Moving Average forecasting algorithm."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.forecasting.base import BaseForecaster, ForecastResult, compute_analytical_intervals


def _resolve_weights(window: int, custom_weights: Optional[List[float]] = None) -> np.ndarray:
    if custom_weights and len(custom_weights) == window:
        w = np.asarray(custom_weights, dtype=float)
        if np.all(w >= 0) and np.sum(w) > 0:
            return w / np.sum(w)
    linear = np.arange(1, window + 1, dtype=float)
    return linear / np.sum(linear)


class WeightedMovingAverageForecaster(BaseForecaster):
    name = "Weighted Moving Average"
    description = "Weighted average of the last N observations, emphasizing recent periods."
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
        if window < 2:
            return False, f"Weighted Moving Average window must be >= 2 (received {window})."
        if len(series) < window:
            return (
                False,
                f"Insufficient history: Weighted Moving Average with window={window} requires at least {window} periods, got {len(series)}.",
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
        custom_weights = cfg.get("weights")
        ok, msg = self.validate_eligibility(series, horizon, cfg)
        if not ok:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Inapplicable",
                reason=msg,
                params_used={"window": window},
            )

        weights = _resolve_weights(window, custom_weights)
        y = np.asarray(series, dtype=float)
        level = float(np.dot(y[-window:], weights))
        forecast = np.full(horizon, level, dtype=float)

        fitted = np.full_like(y, np.nan)
        for i in range(window, len(y)):
            fitted[i] = float(np.dot(y[i - window : i], weights))

        residuals = y - fitted
        scale = np.sqrt(1.0 + float(np.sum(weights ** 2))) * np.ones(horizon)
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
            params_used={"window": window, "weights": np.round(weights, 4).tolist()},
        )
