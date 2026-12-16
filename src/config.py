"""Central configuration, constants, and default parameters for the Demand Forecasting MVP."""

from pathlib import Path

APP_TITLE = "Statistical Demand Forecasting"
APP_SUBTITLE = "Enterprise Time-Series Demand Planning MVP"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "forecast_history.db"

FREQUENCIES = ("Weekly", "Monthly")

HORIZON_OPTIONS = {
    "Weekly": [4, 8, 12, 26, 52],
    "Monthly": [3, 6, 12],
}

DEFAULT_SEASONAL_PERIOD = {
    "Weekly": 52,
    "Monthly": 12,
}

DEFAULT_MA_WINDOW = {
    "Weekly": 4,
    "Monthly": 3,
}

ACCURACY_METRICS = ("WAPE", "MAE", "RMSE", "MAPE")
DEFAULT_PRIMARY_METRIC = "WAPE"

NAV_PAGES = [
    "Dashboard",
    "Upload Actuals",
    "Data Validation",
    "Forecast Configuration",
    "Model Comparison",
    "Forecast Results",
    "Export Reports",
]

REQUIRED_MAPPING_FIELDS = [
    "Date",
    "Product ID",
    "Actual Sales Quantity",
]

OPTIONAL_MAPPING_FIELDS = [
    "Product Description",
    "Location ID",
]

MODEL_NAMES = [
    "Naive Forecast",
    "Seasonal Naive Forecast",
    "Simple Moving Average",
    "Weighted Moving Average",
    "Simple Exponential Smoothing",
    "Holt's Linear Trend",
    "Holt-Winters Exponential Smoothing",
    "Linear Regression",
    "Croston's Method",
]

DEFAULT_MODEL_PARAMS = {
    "Simple Moving Average": {"window": 4},
    "Weighted Moving Average": {"window": 4},
    "Seasonal Naive Forecast": {"seasonal_period": 12},
    "Simple Exponential Smoothing": {
        "auto_optimize": True,
        "smoothing_level": 0.3,
    },
    "Holt's Linear Trend": {
        "auto_optimize": True,
        "smoothing_level": 0.3,
        "smoothing_trend": 0.1,
        "damped_trend": False,
    },
    "Holt-Winters Exponential Smoothing": {
        "auto_optimize": True,
        "seasonal_period": 12,
        "trend": "add",
        "seasonal": "add",
        "damped_trend": False,
        "smoothing_level": 0.3,
        "smoothing_trend": 0.1,
        "smoothing_seasonal": 0.1,
    },
    "Linear Regression": {
        "include_seasonality": False,
        "seasonal_period": 12,
    },
    "Croston's Method": {
        "alpha": 0.1,
        "variant": "standard",  # 'standard' or 'sba'
    },
}
