"""Base classes, shared utilities, and eligibility exceptions for forecasting algorithms."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

import numpy as np
import pandas as pd

from forecast_app.config import ModelParameters


class ModelEligibilityError(Exception):
    """Raised when a model cannot generate a valid forecast for a series."""

    def __init__(self, status: str, message: str) -> None:
        self.status = status
        self.message = message
        super().__init__(f"{status}: {message}")


@dataclass
class ForecastResult:
    """Output container returned by every statistical forecasting algorithm."""

    model_name: str
    forecast: Optional[pd.Series] = None
    lower_bound: Optional[pd.Series] = None
    upper_bound: Optional[pd.Series] = None
    fitted_values: Optional[pd.Series] = None
    parameters_used: Dict[str, Any] = field(default_factory=dict)
    status: str = "Valid"
    message: str = "Forecast generated successfully."

    @property
    def is_valid(self) -> bool:
        return self.status == "Valid" and self.forecast is not None


def generate_future_index(
    last_date: pd.Timestamp,
    horizon: int,
    frequency: str,
) -> pd.DatetimeIndex:
    """Generate consecutive future period timestamps matching Weekly or Monthly frequency."""
    last_ts = pd.to_datetime(last_date)
    if frequency.lower().startswith("w"):
        return pd.date_range(start=last_ts + pd.Timedelta(days=7), periods=horizon, freq="W-SUN")
    return pd.date_range(start=last_ts + pd.DateOffset(months=1), periods=horizon, freq="MS")


def normal_z_score(confidence_level: float) -> float:
    """Compute two-sided normal critical z-value using SciPy."""
    from scipy.stats import norm

    alpha = 1.0 - float(confidence_level)
    return float(norm.ppf(1.0 - alpha / 2.0))


def student_t_score(confidence_level: float, df: int) -> float:
    """Compute two-sided Student's t critical value using SciPy."""
    from scipy.stats import t

    alpha = 1.0 - float(confidence_level)
    return float(t.ppf(1.0 - alpha / 2.0, df=max(1, int(df))))


def validate_series_input(series: pd.Series, horizon: int) -> pd.Series:
    """Validate and clean input time series before fitting."""
    if series is None or len(series) == 0:
        raise ModelEligibilityError("Insufficient History", "Time series has zero observations.")
    if horizon <= 0:
        raise ValueError("Forecast horizon must be a positive integer.")

    clean = pd.Series(
        np.asarray(series.values, dtype=float),
        index=pd.DatetimeIndex(series.index),
        name=series.name,
    ).sort_index()

    if np.isnan(clean.values).any() or np.isinf(clean.values).any():
        raise ModelEligibilityError(
            "Invalid Data",
            "Time series contains NaN or infinite values. Resolve missing periods before forecasting.",
        )
    return clean


def apply_non_negative_clip(
    forecast: np.ndarray,
    lower: Optional[np.ndarray],
    upper: Optional[np.ndarray],
    clip_forecast: bool,
) -> tuple[np.ndarray, Optional[np.ndarray], Optional[np.ndarray]]:
    """Optionally clip demand forecasts at 0 and always keep demand lower bounds non-negative."""
    fc_out = np.maximum(forecast, 0.0) if clip_forecast else forecast
    lb_out = np.maximum(lower, 0.0) if lower is not None else None
    ub_out = np.maximum(upper, 0.0) if (upper is not None and clip_forecast) else upper
    return fc_out, lb_out, ub_out


def residual_std(actual: np.ndarray, fitted: np.ndarray, ddof: int = 1) -> float:
    """Compute finite sample residual standard deviation safely."""
    mask = np.isfinite(actual) & np.isfinite(fitted)
    residuals = actual[mask] - fitted[mask]
    if len(residuals) <= ddof:
        return 0.0
    return float(np.std(residuals, ddof=ddof))


class BaseForecaster(ABC):
    """Abstract base class for all independent statistical forecasting algorithms."""

    name: str = "Base"

    @abstractmethod
    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        """Fit the model on historical series and return ForecastResult for horizon periods."""

    def safe_fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        frequency: str,
        params: ModelParameters,
    ) -> ForecastResult:
        """Execute fit_predict and convert eligibility/convergence errors into structured results."""
        try:
            return self.fit_predict(series=series, horizon=horizon, frequency=frequency, params=params)
        except ModelEligibilityError as exc:
            return ForecastResult(
                model_name=self.name,
                status=f"Skipped - {exc.status}",
                message=exc.message,
            )
        except Exception as exc:
            return ForecastResult(
                model_name=self.name,
                status="Failed - Model Error",
                message=str(exc),
            )
