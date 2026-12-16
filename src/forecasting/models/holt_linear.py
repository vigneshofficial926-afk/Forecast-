"""Holt's Linear Trend exponential smoothing algorithm."""

from __future__ import annotations

import warnings
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import Holt

from src.forecasting.base import (
    BaseForecaster,
    ForecastResult,
    compute_analytical_intervals,
    diagnose_series,
)


class HoltLinearForecaster(BaseForecaster):
    name = "Holt's Linear Trend"
    description = "Double exponential smoothing capturing both level and linear trend."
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
        if len(series) < 4:
            return (
                False,
                f"Insufficient history: Holt's Linear Trend requires at least 4 periods, got {len(series)}.",
            )
        diag = diagnose_series(series)
        if diag.is_intermittent and diag.zero_ratio > 0.70:
            return (
                False,
                f"Highly intermittent demand ({diag.zero_ratio:.0%} zeros): trend smoothing is unreliable; use Croston's Method.",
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
        beta = float(cfg.get("smoothing_trend", 0.1))
        damped = bool(cfg.get("damped_trend", False))
        clip_non_negative = bool(cfg.get("clip_non_negative", True))

        ok, msg = self.validate_eligibility(series, horizon, cfg)
        if not ok:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Inapplicable",
                reason=msg,
                params_used={"auto_optimize": auto_opt, "damped_trend": damped},
            )

        y = np.asarray(series, dtype=float)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                model = Holt(y, damped_trend=damped, initialization_method="estimated")
                if auto_opt:
                    fit_res = model.fit(optimized=True)
                else:
                    fit_res = model.fit(
                        smoothing_level=alpha,
                        smoothing_trend=beta,
                        optimized=False,
                    )

            forecast = np.asarray(fit_res.forecast(horizon), dtype=float)
            if clip_non_negative:
                forecast = np.maximum(forecast, 0.0)
            fitted = np.asarray(fit_res.fittedvalues, dtype=float)
            if np.any(np.isnan(forecast)) or np.any(np.isinf(forecast)):
                return ForecastResult(
                    model_name=self.name,
                    forecast=np.array([]),
                    status="Failed",
                    reason="Holt's Linear Trend produced non-finite (NaN/Inf) forecasts.",
                )

            residuals = y - fitted
            lower, upper = compute_analytical_intervals(
                forecast, residuals, clip_non_negative=clip_non_negative
            )

            return ForecastResult(
                model_name=self.name,
                forecast=forecast,
                lower_bound=lower,
                upper_bound=upper,
                fitted_values=fitted,
                status="Valid",
                params_used={
                    "auto_optimize": auto_opt,
                    "damped_trend": damped,
                    "smoothing_level": round(float(fit_res.params.get("smoothing_level", alpha)), 4),
                    "smoothing_trend": round(float(fit_res.params.get("smoothing_trend", beta)), 4),
                },
            )
        except Exception as exc:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Failed",
                reason=f"Convergence or estimation error in Holt's Linear Trend: {exc}",
            )
