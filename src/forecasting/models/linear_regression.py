"""Linear Regression time-series forecasting algorithm using Scikit-learn."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LinearRegression

from src.forecasting.base import BaseForecaster, ForecastResult, diagnose_series


def _build_design_matrix(
    indices: np.ndarray,
    include_seasonality: bool,
    seasonal_period: int,
) -> np.ndarray:
    t_col = indices.reshape(-1, 1).astype(float)
    if not include_seasonality or seasonal_period < 2:
        return t_col
    # One-hot seasonal dummies dropping category 0 as reference
    seasons = (indices % seasonal_period).astype(int)
    dummies = np.zeros((len(indices), seasonal_period - 1), dtype=float)
    for row_idx, s in enumerate(seasons):
        if s > 0:
            dummies[row_idx, s - 1] = 1.0
    return np.hstack([t_col, dummies])


class LinearRegressionForecaster(BaseForecaster):
    name = "Linear Regression"
    description = "Ordinary least squares regression on time index with optional seasonal indicators."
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
        include_seasonality = bool(cfg.get("include_seasonality", False))
        m = int(cfg.get("seasonal_period", 12))

        if len(series) < 3:
            return (
                False,
                f"Insufficient history: Linear Regression requires at least 3 periods, got {len(series)}.",
            )
        if include_seasonality and len(series) < max(m + 2, 2 * m):
            return (
                False,
                f"Insufficient history for seasonal Linear Regression (needs at least {2 * m} periods for seasonal_period={m}, got {len(series)}).",
            )
        diag = diagnose_series(series)
        if diag.is_intermittent and diag.zero_ratio > 0.70:
            return (
                False,
                f"Highly intermittent demand ({diag.zero_ratio:.0%} zeros): Linear Regression is unsuitable; use Croston's Method.",
            )
        return True, ""

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> ForecastResult:
        cfg = params or {}
        include_seasonality = bool(cfg.get("include_seasonality", False))
        m = int(cfg.get("seasonal_period", 12))
        clip_non_negative = bool(cfg.get("clip_non_negative", True))

        ok, msg = self.validate_eligibility(series, horizon, cfg)
        if not ok:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Inapplicable",
                reason=msg,
                params_used={"include_seasonality": include_seasonality, "seasonal_period": m},
            )

        y = np.asarray(series, dtype=float)
        n = len(y)
        train_idx = np.arange(n, dtype=int)
        future_idx = np.arange(n, n + horizon, dtype=int)

        try:
            X_train = _build_design_matrix(train_idx, include_seasonality, m)
            X_future = _build_design_matrix(future_idx, include_seasonality, m)

            reg = LinearRegression()
            reg.fit(X_train, y)

            fitted = reg.predict(X_train)
            raw_forecast = reg.predict(X_future)
            forecast = np.maximum(raw_forecast, 0.0) if clip_non_negative else raw_forecast

            # Analytical OLS prediction intervals
            p_params = X_train.shape[1] + 1
            df = max(n - p_params, 1)
            residuals = y - fitted
            s_err = float(np.sqrt(np.sum(residuals ** 2) / df))

            X_design = np.column_stack([np.ones(n), X_train])
            X_fut_design = np.column_stack([np.ones(horizon), X_future])
            xtx_inv = np.linalg.pinv(X_design.T @ X_design)
            leverages = np.einsum("ij,jk,ik->i", X_fut_design, xtx_inv, X_fut_design)
            t_crit = float(stats.t.ppf(0.975, df=df))
            margin = t_crit * s_err * np.sqrt(1.0 + np.maximum(leverages, 0.0))

            lower = forecast - margin
            upper = forecast + margin
            if clip_non_negative:
                lower = np.maximum(lower, 0.0)
                upper = np.maximum(upper, 0.0)

            return ForecastResult(
                model_name=self.name,
                forecast=forecast,
                lower_bound=lower,
                upper_bound=upper,
                fitted_values=fitted,
                status="Valid",
                params_used={
                    "include_seasonality": include_seasonality,
                    "seasonal_period": m,
                    "slope": round(float(reg.coef_[0]), 4),
                    "intercept": round(float(reg.intercept_), 4),
                },
            )
        except Exception as exc:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Failed",
                reason=f"Linear Regression estimation failed: {exc}",
            )
