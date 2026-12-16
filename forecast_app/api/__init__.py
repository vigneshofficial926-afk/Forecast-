"""FastAPI REST layer exposing Forecastr's existing data, forecasting, and export logic."""

from forecast_app.api.server import app

__all__ = ["app"]
