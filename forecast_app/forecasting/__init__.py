"""Independent statistical forecasting algorithm modules."""

from forecast_app.forecasting.base import BaseForecaster, ForecastResult, ModelEligibilityError
from forecast_app.forecasting.croston import CrostonForecaster
from forecast_app.forecasting.holt import HoltLinearTrendForecaster
from forecast_app.forecasting.holt_winters import HoltWintersForecaster
from forecast_app.forecasting.linear_regression import LinearRegressionForecaster
from forecast_app.forecasting.naive import NaiveForecaster
from forecast_app.forecasting.registry import FORECASTER_REGISTRY, get_all_forecasters, get_forecaster
from forecast_app.forecasting.seasonal_naive import SeasonalNaiveForecaster
from forecast_app.forecasting.ses import SimpleExponentialSmoothingForecaster
from forecast_app.forecasting.sma import SimpleMovingAverageForecaster
from forecast_app.forecasting.wma import WeightedMovingAverageForecaster

__all__ = [
    "BaseForecaster",
    "CrostonForecaster",
    "FORECASTER_REGISTRY",
    "ForecastResult",
    "HoltLinearTrendForecaster",
    "HoltWintersForecaster",
    "LinearRegressionForecaster",
    "ModelEligibilityError",
    "NaiveForecaster",
    "SeasonalNaiveForecaster",
    "SimpleExponentialSmoothingForecaster",
    "SimpleMovingAverageForecaster",
    "WeightedMovingAverageForecaster",
    "get_all_forecasters",
    "get_forecaster",
]
