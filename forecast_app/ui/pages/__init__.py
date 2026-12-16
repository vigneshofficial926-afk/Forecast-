"""Streamlit four-stage workflow page views."""

from forecast_app.ui.pages.actuals_analysis import render_actuals_analysis
from forecast_app.ui.pages.configuration import render_forecast_configuration
from forecast_app.ui.pages.data_validation import render_data_validation
from forecast_app.ui.pages.forecast_results import render_forecast_results

__all__ = [
    "render_actuals_analysis",
    "render_data_validation",
    "render_forecast_configuration",
    "render_forecast_results",
]
