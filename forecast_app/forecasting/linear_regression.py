"""Linear Regression time-series forecasting algorithm using scikit-learn."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

from forecast_app.config import ModelParameters
from forecast_app.forecasting.base import (
    BaseForecaster,
    ForecastResult,
    ModelEligibilityError,
    apply_non_negative_clip,
    generate_future_index,
    student_t_score,
    validate_series_input,
)


def _build_design_matrix(
    t: np.ndarray,
    seasonal_period: int,
    use_seasonality: bool,
) -> np.ndarray:
    cols = [t.astype(float)]
    if use_seasonality and seasonal_period >= 2:
        angle = 2.0 * np.pi * t / float(seasonal_period)
        cols.append(np.sin(angle))
        cols.append(np.cos(angle))
    return np.column_stack(cols)


class LinearRegressionForecaster(BaseForecaster):
    """OLS Linear Regression over time trend with optional Fourier seasonal terms."""

    name = "Linear Regression"

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        y = validate_series_input(series, horizon)
        n = len(y)
        if n < 4:
            raise ModelEligibilityError(
                "Insufficient History",
                f"Linear Regression requires at least 4 periods, got {n}.",
            )

        vals = y.to_numpy(dtype=float)
        if np.all(vals == 0):
            future_idx = generate_future_index(y.index[-1], horizon, frequency)
            return ForecastResult(
                model_name=self.name,
                forecast=pd.Series(np.zeros(horizon, dtype=float), index=future_idx, name=self.name),
                lower_bound=None,
                upper_bound=None,
                fitted_values=pd.Series(np.zeros(n, dtype=float), index=y.index),
                parameters_used={
                    "slope": 0.0,
                    "intercept": 0.0,
                    "include_seasonality": False,
                    "constant_zero_fallback": True,
                },
                status="Valid",
                message="Constant-zero series: fast zero forecast fallback applied.",
            )

        m = int(params.seasonal_period)
        use_seasonality = bool(params.lr_include_seasonality) and m >= 2 and n >= max(8, 2 * m)

        t_train = np.arange(n, dtype=float)
        t_future = np.arange(n, n + horizon, dtype=float)

        x_train = _build_design_matrix(t_train, m, use_seasonality)
        x_future = _build_design_matrix(t_future, m, use_seasonality)

        reg = LinearRegression()
        reg.fit(x_train, vals)

        fitted_vals = reg.predict(x_train)
        fc_vals = reg.predict(x_future)

        # Exact OLS prediction interval using Student's t distribution
        x_train_aug = np.column_stack([np.ones(n), x_train])
        x_future_aug = np.column_stack([np.ones(horizon), x_future])
        df_resid = n - x_train_aug.shape[1]
        residuals = vals - fitted_vals

        if df_resid >= 1:
            sse = float(np.sum(residuals**2))
            s_err = np.sqrt(sse / df_resid)
            if s_err > 0:
                xtx_pinv = np.linalg.pinv(x_train_aug.T @ x_train_aug)
                leverages = np.einsum("ij,jk,ik->i", x_future_aug, xtx_pinv, x_future_aug)
                leverages = np.maximum(leverages, 0.0)
                t_crit = student_t_score(params.confidence_level, df=df_resid)
                margin = t_crit * s_err * np.sqrt(1.0 + leverages)
                lb = fc_vals - margin
                ub = fc_vals + margin
            else:
                lb, ub = None, None
        else:
            lb, ub = None, None

        fc_vals, lb, ub = apply_non_negative_clip(fc_vals, lb, ub, params.clip_negative_forecasts)
        future_idx = generate_future_index(y.index[-1], horizon, frequency)

        return ForecastResult(
            model_name=self.name,
            forecast=pd.Series(fc_vals, index=future_idx, name=self.name),
            lower_bound=pd.Series(lb, index=future_idx) if lb is not None else None,
            upper_bound=pd.Series(ub, index=future_idx) if ub is not None else None,
            fitted_values=pd.Series(fitted_vals, index=y.index),
            parameters_used={
                "slope": round(float(reg.coef_[0]), 4),
                "intercept": round(float(reg.intercept_), 4),
                "seasonality_features_used": use_seasonality,
                "seasonal_period": m if use_seasonality else None,
            },
            status="Valid",
            message=(
                "Linear Regression with Fourier seasonality fit succeeded."
                if use_seasonality
                else "Linear Regression (time-trend) fit succeeded."
            ),
        )
