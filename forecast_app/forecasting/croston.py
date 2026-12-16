"""Croston's Method for intermittent demand forecasting."""

from __future__ import annotations

import numpy as np
import pandas as pd

from forecast_app.config import ModelParameters
from forecast_app.forecasting.base import (
    BaseForecaster,
    ForecastResult,
    ModelEligibilityError,
    apply_non_negative_clip,
    generate_future_index,
    validate_series_input,
)


class CrostonForecaster(BaseForecaster):
    """Croston's Method (Classic and Syntetos-Boylan Approximation) for intermittent demand."""

    name = "Croston's Method"

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        y = validate_series_input(series, horizon)
        vals = y.to_numpy(dtype=float)

        if len(vals) < 3:
            raise ModelEligibilityError(
                "Insufficient History",
                f"Croston's Method requires at least 3 periods, got {len(vals)}.",
            )

        alpha = float(params.croston_alpha)
        if not (0.0 < alpha <= 1.0):
            raise ValueError(f"Croston smoothing alpha must be in (0, 1], got {alpha}.")

        nonzero_idx = np.where(vals > 0)[0]
        if len(nonzero_idx) == 0:
            raise ModelEligibilityError(
                "Insufficient History",
                "Croston's Method requires at least one positive demand observation.",
            )

        zero_ratio = float(np.mean(vals == 0))
        # Average inter-demand interval (ADI)
        if len(nonzero_idx) >= 2:
            intervals = np.diff(nonzero_idx)
            adi = float(np.mean(intervals))
        else:
            adi = float(len(vals))

        if params.croston_require_intermittent and zero_ratio < 0.15 and adi < 1.20:
            raise ModelEligibilityError(
                "Not Intermittent Demand",
                (
                    f"Series has {zero_ratio * 100:.1f}% zero periods (ADI={adi:.2f}), indicating smooth/continuous demand. "
                    "Croston's Method is intended for intermittent demand."
                ),
            )

        method = params.croston_method.lower().strip()
        bias_factor = (1.0 - alpha / 2.0) if method == "sba" else 1.0

        first_nz = int(nonzero_idx[0])
        demand_est = float(vals[first_nz])
        interval_est = float(first_nz + 1)

        fitted = np.full(len(vals), np.nan, dtype=float)
        periods_since_demand = 1

        for t in range(first_nz + 1, len(vals)):
            fitted[t] = bias_factor * (demand_est / max(interval_est, 1e-9))
            if vals[t] > 0:
                demand_est = alpha * vals[t] + (1.0 - alpha) * demand_est
                interval_est = alpha * periods_since_demand + (1.0 - alpha) * interval_est
                periods_since_demand = 1
            else:
                periods_since_demand += 1

        rate_forecast = bias_factor * (demand_est / max(interval_est, 1e-9))
        fc_vals = np.full(horizon, rate_forecast, dtype=float)
        fc_vals, _, _ = apply_non_negative_clip(fc_vals, None, None, params.clip_negative_forecasts)

        future_idx = generate_future_index(y.index[-1], horizon, frequency)

        return ForecastResult(
            model_name=self.name,
            forecast=pd.Series(fc_vals, index=future_idx, name=self.name),
            lower_bound=None,
            upper_bound=None,
            fitted_values=pd.Series(fitted, index=y.index),
            parameters_used={
                "alpha": alpha,
                "variant": "SBA" if method == "sba" else "Classic",
                "zero_ratio": round(zero_ratio, 4),
                "adi": round(adi, 3),
                "final_demand_size": round(demand_est, 4),
                "final_interval": round(interval_est, 4),
            },
            status="Valid",
            message=f"Croston ({'SBA' if method == 'sba' else 'Classic'}) forecast generated (zero rate {zero_ratio*100:.1f}%, ADI={adi:.2f}).",
        )
