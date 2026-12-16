"""Holt-Winters triple exponential smoothing algorithm."""

from __future__ import annotations

import warnings
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing

from src.forecasting.base import (
    BaseForecaster,
    ForecastResult,
    compute_analytical_intervals,
    diagnose_series,
)


class HoltWintersForecaster(BaseForecaster):
    name = "Holt-Winters Exponential Smoothing"
    description = "Triple exponential smoothing modeling level, trend, and recurring seasonality."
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
        trend = cfg.get("trend", "add")
        seasonal = cfg.get("seasonal", "add")

        if m < 2:
            return False, f"Seasonal period must be >= 2 for Holt-Winters (received {m})."

        min_len = 2 * m
        if len(series) < min_len:
            return (
                False,
                f"Insufficient history: Holt-Winters requires at least 2 full seasonal cycles ({min_len} periods for seasonal_period={m}), got {len(series)}.",
            )

        diag = diagnose_series(series)
        if diag.all_zeros or diag.is_constant:
            return False, "Missing seasonality: historical demand is constant with no seasonal variation."

        if diag.is_intermittent and diag.zero_ratio > 0.65:
            return (
                False,
                f"Intermittent demand ({diag.zero_ratio:.0%} zeros): seasonal smoothing is unstable; use Croston's Method.",
            )

        if (seasonal == "mul" or trend == "mul") and diag.has_non_positive:
            return (
                False,
                "Multiplicative Holt-Winters requires strictly positive demand values (> 0), but the series contains zero or negative values. Switch to 'add' mode.",
            )

        return True, ""

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> ForecastResult:
        cfg = params or {}
        m = int(cfg.get("seasonal_period", 12))
        trend = cfg.get("trend", "add")
        seasonal = cfg.get("seasonal", "add")
        damped = bool(cfg.get("damped_trend", False)) if trend is not None else False
        auto_opt = bool(cfg.get("auto_optimize", True))
        alpha = float(cfg.get("smoothing_level", 0.3))
        beta = float(cfg.get("smoothing_trend", 0.1))
        gamma = float(cfg.get("smoothing_seasonal", 0.1))
        clip_non_negative = bool(cfg.get("clip_non_negative", True))

        ok, msg = self.validate_eligibility(series, horizon, cfg)
        if not ok:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Inapplicable",
                reason=msg,
                params_used={"seasonal_period": m, "trend": trend, "seasonal": seasonal},
            )

        y = np.asarray(series, dtype=float)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                model = ExponentialSmoothing(
                    y,
                    trend=trend,
                    seasonal=seasonal,
                    seasonal_periods=m,
                    damped_trend=damped,
                    initialization_method="estimated",
                )
                if auto_opt:
                    fit_res = model.fit(optimized=True)
                else:
                    fit_kwargs: Dict[str, Any] = {
                        "smoothing_level": alpha,
                        "smoothing_seasonal": gamma,
                        "optimized": False,
                    }
                    if trend is not None:
                        fit_kwargs["smoothing_trend"] = beta
                    fit_res = model.fit(**fit_kwargs)

            forecast = np.asarray(fit_res.forecast(horizon), dtype=float)
            if clip_non_negative:
                forecast = np.maximum(forecast, 0.0)
            fitted = np.asarray(fit_res.fittedvalues, dtype=float)
            if np.any(np.isnan(forecast)) or np.any(np.isinf(forecast)):
                return ForecastResult(
                    model_name=self.name,
                    forecast=np.array([]),
                    status="Failed",
                    reason="Holt-Winters model failed to converge to finite forecast values.",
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
                    "seasonal_period": m,
                    "trend": trend,
                    "seasonal": seasonal,
                    "damped_trend": damped,
                    "auto_optimize": auto_opt,
                    "smoothing_level": round(float(fit_res.params.get("smoothing_level", alpha)), 4),
                    "smoothing_seasonal": round(float(fit_res.params.get("smoothing_seasonal", gamma)), 4),
                },
            )
        except Exception as exc:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Failed",
                reason=f"Convergence or estimation error in Holt-Winters: {exc}",
            )
