"""Registry and factory for all nine independent forecasting algorithms."""

from __future__ import annotations

from typing import Dict, List

from forecast_app.forecasting.base import BaseForecaster
from forecast_app.forecasting.croston import CrostonForecaster
from forecast_app.forecasting.holt import HoltLinearTrendForecaster
from forecast_app.forecasting.holt_winters import HoltWintersForecaster
from forecast_app.forecasting.linear_regression import LinearRegressionForecaster
from forecast_app.forecasting.naive import NaiveForecaster
from forecast_app.forecasting.seasonal_naive import SeasonalNaiveForecaster
from forecast_app.forecasting.ses import SimpleExponentialSmoothingForecaster
from forecast_app.forecasting.sma import SimpleMovingAverageForecaster
from forecast_app.forecasting.wma import WeightedMovingAverageForecaster

FORECASTER_REGISTRY: Dict[str, type[BaseForecaster]] = {
    NaiveForecaster.name: NaiveForecaster,
    SeasonalNaiveForecaster.name: SeasonalNaiveForecaster,
    SimpleMovingAverageForecaster.name: SimpleMovingAverageForecaster,
    WeightedMovingAverageForecaster.name: WeightedMovingAverageForecaster,
    SimpleExponentialSmoothingForecaster.name: SimpleExponentialSmoothingForecaster,
    HoltLinearTrendForecaster.name: HoltLinearTrendForecaster,
    HoltWintersForecaster.name: HoltWintersForecaster,
    LinearRegressionForecaster.name: LinearRegressionForecaster,
    CrostonForecaster.name: CrostonForecaster,
}


def get_forecaster(model_name: str) -> BaseForecaster:
    """Instantiate a forecaster by display name."""
    cls = FORECASTER_REGISTRY.get(model_name)
    if cls is None:
        raise KeyError(f"Unknown forecasting model '{model_name}'.")
    return cls()


def get_all_forecasters(selected_names: List[str] | None = None) -> List[BaseForecaster]:
    """Instantiate selected forecasters (or all 9 if selected_names is None)."""
    names = selected_names if selected_names is not None else list(FORECASTER_REGISTRY.keys())
    return [get_forecaster(name) for name in names]
