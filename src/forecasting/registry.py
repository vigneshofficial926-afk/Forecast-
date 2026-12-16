"""Model registry and runner for all independent forecasting algorithms."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Optional

import pandas as pd

from src.config import DEFAULT_MODEL_PARAMS
from src.forecasting.base import BaseForecaster, ForecastResult
from src.forecasting.models import (
    CrostonForecaster,
    HoltLinearForecaster,
    HoltWintersForecaster,
    LinearRegressionForecaster,
    NaiveForecaster,
    SeasonalNaiveForecaster,
    SimpleExponentialSmoothingForecaster,
    SimpleMovingAverageForecaster,
    WeightedMovingAverageForecaster,
)


def get_all_forecasters() -> Dict[str, BaseForecaster]:
    """Instantiate and return all 9 independent forecasting models keyed by display name."""
    models: List[BaseForecaster] = [
        NaiveForecaster(),
        SeasonalNaiveForecaster(),
        SimpleMovingAverageForecaster(),
        WeightedMovingAverageForecaster(),
        SimpleExponentialSmoothingForecaster(),
        HoltLinearForecaster(),
        HoltWintersForecaster(),
        LinearRegressionForecaster(),
        CrostonForecaster(),
    ]
    return {m.name: m for m in models}


def get_forecaster(model_name: str) -> BaseForecaster:
    registry = get_all_forecasters()
    if model_name not in registry:
        raise ValueError(f"Unknown forecasting model: '{model_name}'.")
    return registry[model_name]


def merge_model_params(
    model_name: str,
    user_params: Optional[Dict[str, Dict[str, Any]]] = None,
    seasonal_period: Optional[int] = None,
) -> Dict[str, Any]:
    """Combine default parameters with user overrides and frequency-appropriate seasonal period."""
    params = deepcopy(DEFAULT_MODEL_PARAMS.get(model_name, {}))
    if user_params and model_name in user_params:
        params.update(user_params[model_name])
    if seasonal_period is not None and model_name in (
        "Seasonal Naive Forecast",
        "Holt-Winters Exponential Smoothing",
        "Linear Regression",
    ):
        params.setdefault("seasonal_period", seasonal_period)
    return params


def run_models_for_series(
    series: pd.Series,
    horizon: int,
    model_names: Optional[List[str]] = None,
    user_params: Optional[Dict[str, Dict[str, Any]]] = None,
    seasonal_period: Optional[int] = None,
) -> Dict[str, ForecastResult]:
    """Run selected forecasting algorithms independently on a single time series."""
    registry = get_all_forecasters()
    target_names = model_names if model_names is not None else list(registry.keys())
    results: Dict[str, ForecastResult] = {}

    for name in target_names:
        if name not in registry:
            continue
        forecaster = registry[name]
        cfg = merge_model_params(name, user_params=user_params, seasonal_period=seasonal_period)
        results[name] = forecaster.fit_predict(series, horizon=horizon, params=cfg)

    return results
