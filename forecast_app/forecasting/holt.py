"""Holt's Linear Trend forecasting algorithm."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from statsmodels.tools.sm_exceptions import ConvergenceWarning
from statsmodels.tsa.holtwinters import Holt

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


class HoltLinearTrendForecaster(BaseForecaster):
    """Double exponential smoothing capturing level and linear (optionally damped) trend."""

    name = "Holt's Linear Trend"

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        y = validate_series_input(series, horizon)
        if len(y) < 6:
            raise ModelEligibilityError(
                "Insufficient History",
                f"Holt's Linear Trend requires at least 6 periods, got {len(y)}.",
            )

        vals = y.to_numpy(dtype=float)
        if np.all(vals == 0):
            future_idx = generate_future_index(y.index[-1], horizon, frequency)
            return ForecastResult(
                model_name=self.name,
                forecast=pd.Series(np.zeros(horizon, dtype=float), index=future_idx, name=self.name),
                lower_bound=None,
                upper_bound=None,
                fitted_values=pd.Series(np.zeros(len(vals), dtype=float), index=y.index),
                parameters_used={
                    "alpha": round(float(params.holt_alpha or 0.2), 4),
                    "beta": round(float(params.holt_beta or 0.05), 4),
                    "damped_trend": bool(params.holt_damped_trend),
                    "constant_zero_fallback": True,
                },
                status="Valid",
                message="Constant-zero series: fast zero forecast fallback applied.",
            )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ConvergenceWarning)
            model = Holt(
                vals,
                damped_trend=bool(params.holt_damped_trend),
                initialization_method="estimated",
            )
            if params.holt_alpha is not None or params.holt_beta is not None:
                fit = model.fit(
                    smoothing_level=params.holt_alpha,
                    smoothing_trend=params.holt_beta,
                    optimized=(params.holt_alpha is None or params.holt_beta is None),
                )
            else:
                fit = model.fit(optimized=True)
            conv_warnings = [w for w in caught if issubclass(w.category, ConvergenceWarning)]

        fc_vals = np.asarray(fit.forecast(horizon), dtype=float)
        fitted_vals = np.asarray(fit.fittedvalues, dtype=float)
        if np.isnan(fc_vals).any() or np.isinf(fc_vals).any():
            raise ModelEligibilityError(
                "Convergence Error",
                "Holt's Linear Trend produced non-finite forecast values.",
            )

        alpha_used = float(fit.params.get("smoothing_level", 0.2))
        beta_used = float(fit.params.get("smoothing_trend", 0.05))
        phi_used = float(fit.params.get("damping_trend", 1.0) or 1.0)
        sigma = residual_std(vals, fitted_vals, ddof=2)

        if sigma > 0:
            z = normal_z_score(params.confidence_level)
            var_mult = np.ones(horizon, dtype=float)
            cum_phi = 0.0
            for j in range(1, horizon):
                cum_phi += phi_used**j if params.holt_damped_trend else 1.0
                c_j = alpha_used + alpha_used * beta_used * cum_phi
                var_mult[j] = var_mult[j - 1] + c_j**2
            margin = z * sigma * np.sqrt(var_mult)
            lb = fc_vals - margin
            ub = fc_vals + margin
        else:
            lb, ub = None, None

        fc_vals, lb, ub = apply_non_negative_clip(fc_vals, lb, ub, params.clip_negative_forecasts)
        future_idx = generate_future_index(y.index[-1], horizon, frequency)

        msg = f"Holt's Linear Trend fit succeeded (alpha={alpha_used:.3f}, beta={beta_used:.3f})."
        if conv_warnings:
            msg += " Note: optimizer raised a convergence warning."

        return ForecastResult(
            model_name=self.name,
            forecast=pd.Series(fc_vals, index=future_idx, name=self.name),
            lower_bound=pd.Series(lb, index=future_idx) if lb is not None else None,
            upper_bound=pd.Series(ub, index=future_idx) if ub is not None else None,
            fitted_values=pd.Series(fitted_vals, index=y.index),
            parameters_used={
                "alpha": round(alpha_used, 4),
                "beta": round(beta_used, 4),
                "damped_trend": bool(params.holt_damped_trend),
            },
            status="Valid",
            message=msg,
        )
