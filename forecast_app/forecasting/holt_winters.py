"""Holt-Winters Exponential Smoothing forecasting algorithm."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from statsmodels.tools.sm_exceptions import ConvergenceWarning
from statsmodels.tsa.holtwinters import ExponentialSmoothing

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


class HoltWintersForecaster(BaseForecaster):
    """Triple exponential smoothing handling level, trend, and seasonal patterns."""

    name = "Holt-Winters Exponential Smoothing"

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        y = validate_series_input(series, horizon)
        vals = y.to_numpy(dtype=float)
        m = int(params.seasonal_period)
        seasonal_mode = params.hw_seasonal
        trend_mode = params.hw_trend

        if seasonal_mode is not None:
            if m < 2:
                raise ModelEligibilityError(
                    "Missing Seasonality",
                    f"Holt-Winters seasonal mode requires seasonal_period >= 2, got {m}.",
                )
            if len(vals) < 2 * m:
                raise ModelEligibilityError(
                    "Insufficient History",
                    f"Holt-Winters requires at least 2 full seasonal cycles ({2 * m} periods) for m={m}, got {len(vals)}.",
                )

        if np.std(vals) < 1e-9:
            raise ModelEligibilityError(
                "Missing Seasonality",
                "Series has zero variance (constant demand); seasonal Holt-Winters is not applicable.",
            )

        if (seasonal_mode == "mul" or trend_mode == "mul") and np.any(vals <= 0):
            raise ModelEligibilityError(
                "Non-Positive Data",
                "Multiplicative Holt-Winters requires strictly positive actual quantities (> 0).",
            )

        if seasonal_mode is not None and np.mean(vals == 0) >= 0.7:
            raise ModelEligibilityError(
                "Intermittent Demand",
                "Series has >= 70% zero periods; seasonal Holt-Winters is unsuitable for highly intermittent demand.",
            )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ConvergenceWarning)
            model = ExponentialSmoothing(
                vals,
                trend=trend_mode,
                damped_trend=bool(params.hw_damped_trend) if trend_mode else False,
                seasonal=seasonal_mode,
                seasonal_periods=m if seasonal_mode else None,
                initialization_method="estimated",
            )
            manual_any = any(x is not None for x in (params.hw_alpha, params.hw_beta, params.hw_gamma))
            if manual_any:
                fit = model.fit(
                    smoothing_level=params.hw_alpha,
                    smoothing_trend=params.hw_beta,
                    smoothing_seasonal=params.hw_gamma,
                    optimized=any(
                        x is None
                        for x in (
                            params.hw_alpha,
                            params.hw_beta if trend_mode else 0.0,
                            params.hw_gamma if seasonal_mode else 0.0,
                        )
                    ),
                )
            else:
                fit = model.fit(optimized=True)
            conv_warnings = [w for w in caught if issubclass(w.category, ConvergenceWarning)]

        fc_vals = np.asarray(fit.forecast(horizon), dtype=float)
        fitted_vals = np.asarray(fit.fittedvalues, dtype=float)
        if np.isnan(fc_vals).any() or np.isinf(fc_vals).any():
            raise ModelEligibilityError(
                "Convergence Error",
                "Holt-Winters produced non-finite forecast values.",
            )

        alpha_used = float(fit.params.get("smoothing_level", 0.2) or 0.0)
        beta_used = float(fit.params.get("smoothing_trend", 0.0) or 0.0)
        gamma_used = float(fit.params.get("smoothing_seasonal", 0.0) or 0.0)
        sigma = residual_std(vals, fitted_vals, ddof=3)

        if sigma > 0:
            z = normal_z_score(params.confidence_level)
            var_mult = np.ones(horizon, dtype=float)
            for j in range(1, horizon):
                seasonal_hit = 1.0 if (seasonal_mode and m >= 2 and (j % m == 0)) else 0.0
                c_j = alpha_used + j * alpha_used * beta_used + gamma_used * seasonal_hit
                var_mult[j] = var_mult[j - 1] + c_j**2
            margin = z * sigma * np.sqrt(var_mult)
            lb = fc_vals - margin
            ub = fc_vals + margin
        else:
            lb, ub = None, None

        fc_vals, lb, ub = apply_non_negative_clip(fc_vals, lb, ub, params.clip_negative_forecasts)
        future_idx = generate_future_index(y.index[-1], horizon, frequency)

        msg = (
            f"Holt-Winters ({trend_mode or 'none'}/{seasonal_mode or 'none'}, m={m}) "
            f"fit succeeded (alpha={alpha_used:.3f}, beta={beta_used:.3f}, gamma={gamma_used:.3f})."
        )
        if conv_warnings:
            msg += " Note: optimizer raised a convergence warning."

        return ForecastResult(
            model_name=self.name,
            forecast=pd.Series(fc_vals, index=future_idx, name=self.name),
            lower_bound=pd.Series(lb, index=future_idx) if lb is not None else None,
            upper_bound=pd.Series(ub, index=future_idx) if ub is not None else None,
            fitted_values=pd.Series(fitted_vals, index=y.index),
            parameters_used={
                "trend": trend_mode,
                "seasonal": seasonal_mode,
                "seasonal_period": m if seasonal_mode else None,
                "damped_trend": bool(params.hw_damped_trend),
                "alpha": round(alpha_used, 4),
                "beta": round(beta_used, 4),
                "gamma": round(gamma_used, 4),
            },
            status="Valid",
            message=msg,
        )
