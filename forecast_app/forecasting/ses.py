"""Simple Exponential Smoothing (SES) forecasting algorithm."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from statsmodels.tools.sm_exceptions import ConvergenceWarning
from statsmodels.tsa.holtwinters import SimpleExpSmoothing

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


class SimpleExponentialSmoothingForecaster(BaseForecaster):
    """Exponential smoothing for level-only demand without trend or seasonality."""

    name = "Simple Exponential Smoothing"

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        y = validate_series_input(series, horizon)
        if len(y) < 4:
            raise ModelEligibilityError(
                "Insufficient History",
                f"Simple Exponential Smoothing requires at least 4 periods, got {len(y)}.",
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
                parameters_used={"alpha": round(float(params.ses_alpha or 0.2), 4), "constant_zero_fallback": True},
                status="Valid",
                message="Constant-zero series: fast zero forecast fallback applied.",
            )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", ConvergenceWarning)
            model = SimpleExpSmoothing(vals, initialization_method="estimated")
            if params.ses_alpha is not None:
                alpha = float(params.ses_alpha)
                if not (0.0 <= alpha <= 1.0):
                    raise ValueError(f"SES alpha must be between 0 and 1, got {alpha}.")
                fit = model.fit(smoothing_level=alpha, optimized=False)
            else:
                fit = model.fit(optimized=True)

            conv_warnings = [w for w in caught if issubclass(w.category, ConvergenceWarning)]

        fc_vals = np.asarray(fit.forecast(horizon), dtype=float)
        fitted_vals = np.asarray(fit.fittedvalues, dtype=float)
        if np.isnan(fc_vals).any() or np.isinf(fc_vals).any():
            raise ModelEligibilityError(
                "Convergence Error",
                "Simple Exponential Smoothing produced non-finite forecast values.",
            )

        alpha_used = float(fit.params.get("smoothing_level", 0.2))
        sigma = residual_std(vals, fitted_vals, ddof=1)
        if sigma > 0:
            z = normal_z_score(params.confidence_level)
            steps = np.arange(1, horizon + 1, dtype=float)
            var_mult = 1.0 + (steps - 1.0) * (alpha_used**2)
            margin = z * sigma * np.sqrt(var_mult)
            lb = fc_vals - margin
            ub = fc_vals + margin
        else:
            lb, ub = None, None

        fc_vals, lb, ub = apply_non_negative_clip(fc_vals, lb, ub, params.clip_negative_forecasts)
        future_idx = generate_future_index(y.index[-1], horizon, frequency)

        msg = f"SES fit succeeded (alpha={alpha_used:.3f})."
        if conv_warnings:
            msg += " Note: optimizer raised a convergence warning; inspect fit."

        return ForecastResult(
            model_name=self.name,
            forecast=pd.Series(fc_vals, index=future_idx, name=self.name),
            lower_bound=pd.Series(lb, index=future_idx) if lb is not None else None,
            upper_bound=pd.Series(ub, index=future_idx) if ub is not None else None,
            fitted_values=pd.Series(fitted_vals, index=y.index),
            parameters_used={
                "alpha": round(alpha_used, 4),
                "optimized": params.ses_alpha is None,
            },
            status="Valid",
            message=msg,
        )
