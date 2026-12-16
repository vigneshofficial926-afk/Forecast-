"""Simple Exponential Smoothing (SES) forecasting algorithm."""

from __future__ import annotations

import warnings
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import SimpleExpSmoothing

from src.forecasting.base import (
    BaseForecaster,
    ForecastResult,
    compute_analytical_intervals,
    diagnose_series,
)


class SimpleExponentialSmoothingForecaster(BaseForecaster):
    name = "Simple Exponential Smoothing"
    description = "Level-only exponential smoothing suitable for series without trend or seasonality."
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
        if len(series) < 3:
            return (
                False,
                f"Insufficient history: Simple Exponential Smoothing requires at least 3 periods, got {len(series)}.",
            )
        diag = diagnose_series(series)
        if diag.is_intermittent and diag.zero_ratio > 0.70:
            return (
                False,
                f"Highly intermittent demand ({diag.zero_ratio:.0%} zeros): Croston's Method is recommended instead of SES.",
            )
        return True, ""

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> ForecastResult:
        cfg = params or {}
        auto_opt = bool(cfg.get("auto_optimize", True))
        alpha = float(cfg.get("smoothing_level", 0.3))

        ok, msg = self.validate_eligibility(series, horizon, cfg)
        if not ok:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Inapplicable",
                reason=msg,
                params_used={"auto_optimize": auto_opt, "smoothing_level": alpha},
            )

        y = np.asarray(series, dtype=float)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                model = SimpleExpSmoothing(y, initialization_method="estimated")
                if auto_opt:
                    fit_res = model.fit(optimized=True)
                else:
                    fit_res = model.fit(smoothing_level=alpha, optimized=False)

            forecast = np.asarray(fit_res.forecast(horizon), dtype=float)
            forecast = np.maximum(forecast, 0.0)
            fitted = np.asarray(fit_res.fittedvalues, dtype=float)
            if np.any(np.isnan(forecast)) or np.any(np.isinf(forecast)):
                return ForecastResult(
                    model_name=self.name,
                    forecast=np.array([]),
                    status="Failed",
                    reason="Model produced non-finite (NaN/Inf) forecast values.",
                )

            residuals = y - fitted
            lower, upper = compute_analytical_intervals(forecast, residuals, clip_non_negative=True)
            used_alpha = float(fit_res.params.get("smoothing_level", alpha))

            return ForecastResult(
                model_name=self.name,
                forecast=forecast,
                lower_bound=lower,
                upper_bound=upper,
                fitted_values=fitted,
                status="Valid",
                params_used={"auto_optimize": auto_opt, "smoothing_level": round(used_alpha, 4)},
            )
        except Exception as exc:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Failed",
                reason=f"Convergence or estimation error in Simple Exponential Smoothing: {exc}",
            )
