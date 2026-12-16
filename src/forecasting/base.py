"""Base classes, result containers, and series diagnostics for forecasting models."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd


@dataclass
class SeriesDiagnostics:
    """Diagnostic properties of a univariate demand time series."""

    length: int
    nonzero_count: int
    zero_count: int
    zero_ratio: float
    is_intermittent: bool
    all_zeros: bool
    has_non_positive: bool
    is_constant: bool
    mean: float
    std: float


def diagnose_series(series: pd.Series) -> SeriesDiagnostics:
    """Compute diagnostic statistics to validate model applicability."""
    arr = np.asarray(series, dtype=float)
    arr = arr[~np.isnan(arr)]
    n = len(arr)
    if n == 0:
        return SeriesDiagnostics(
            length=0,
            nonzero_count=0,
            zero_count=0,
            zero_ratio=1.0,
            is_intermittent=False,
            all_zeros=True,
            has_non_positive=True,
            is_constant=True,
            mean=0.0,
            std=0.0,
        )

    zero_count = int(np.sum(np.isclose(arr, 0.0)))
    nonzero_count = n - zero_count
    zero_ratio = zero_count / n
    all_zeros = bool(np.allclose(arr, 0.0))
    has_non_positive = bool(np.any(arr <= 0.0))
    std_val = float(np.std(arr))
    mean_val = float(np.mean(arr))
    is_constant = std_val < 1e-9
    is_intermittent = (zero_ratio >= 0.30) and (nonzero_count >= 1) and (not all_zeros)

    return SeriesDiagnostics(
        length=n,
        nonzero_count=nonzero_count,
        zero_count=zero_count,
        zero_ratio=zero_ratio,
        is_intermittent=is_intermittent,
        all_zeros=all_zeros,
        has_non_positive=has_non_positive,
        is_constant=is_constant,
        mean=mean_val,
        std=std_val,
    )


def compute_analytical_intervals(
    forecast: np.ndarray,
    residuals: np.ndarray,
    z_score: float = 1.959963984540054,
    clip_non_negative: bool = True,
    horizon_scaling: Optional[np.ndarray] = None,
) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """Compute deterministic analytical 95% prediction intervals from in-sample residuals."""
    valid_res = residuals[~np.isnan(residuals)]
    if len(valid_res) < 2:
        return None, None
    sigma = float(np.std(valid_res, ddof=1))
    if np.isnan(sigma) or sigma < 0:
        return None, None
    h = len(forecast)
    if horizon_scaling is None:
        scale = np.sqrt(np.arange(1, h + 1, dtype=float))
    else:
        scale = np.asarray(horizon_scaling, dtype=float)
    margin = z_score * sigma * scale
    lower = forecast - margin
    upper = forecast + margin
    if clip_non_negative:
        lower = np.maximum(lower, 0.0)
        upper = np.maximum(upper, 0.0)
    return lower, upper


@dataclass
class ForecastResult:
    """Standardized output of any forecasting algorithm."""

    model_name: str
    forecast: np.ndarray
    lower_bound: Optional[np.ndarray] = None
    upper_bound: Optional[np.ndarray] = None
    fitted_values: Optional[np.ndarray] = None
    status: str = "Valid"  # "Valid", "Inapplicable", or "Failed"
    reason: str = ""
    params_used: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return self.status == "Valid" and len(self.forecast) > 0 and not np.any(np.isnan(self.forecast))


class BaseForecaster(ABC):
    """Abstract base class for independent statistical forecasting modules."""

    name: str = ""
    description: str = ""
    supports_intervals: bool = True

    def validate_eligibility(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        """Check whether this model is statistically eligible for the given series."""
        if horizon <= 0:
            return False, "Forecast horizon must be a positive integer."
        if series is None or len(series) == 0:
            return False, "Time series has no historical observations."
        if pd.Series(series).isna().any():
            return False, "Time series contains missing (NaN) values."
        return True, ""

    @abstractmethod
    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> ForecastResult:
        """Fit on historical series and produce horizon-step future forecast."""
        raise NotImplementedError
