"""Application constants, default forecasting parameters, and theme configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

APP_TITLE = "Forecastr"
APP_SUBTITLE = "Enterprise Demand Planning MVP"

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "forecast_history.db"

NAVY_PRIMARY = "#0F294A"
NAVY_SECONDARY = "#1B3B6F"
ACCENT_BLUE = "#2563EB"
TEAL_ACCENT = "#0D9488"
SLATE_TEXT = "#334155"
MUTED_TEXT = "#64748B"
BORDER_COLOR = "#E2E8F0"
SURFACE_BG = "#F8FAFC"
WHITE_BG = "#FFFFFF"

WEEKLY_HORIZONS: List[int] = [4, 8, 12, 26, 52]
MONTHLY_HORIZONS: List[int] = [3, 6, 12]

DEFAULT_LOCATION_LABEL = "ALL"

NAV_PAGES: List[str] = [
    "Actuals Analysis",
    "Data Validation",
    "Forecast Configuration",
    "Forecast Results",
]

STANDARD_FIELDS: Dict[str, bool] = {
    "Date": True,
    "Product ID": True,
    "Product Description": False,
    "Location ID": False,
    "Actual Sales Quantity": True,
}

ACCURACY_METRICS: List[str] = ["WAPE", "MAE", "RMSE", "MAPE"]

MODEL_NAMES: List[str] = [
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


@dataclass
class ModelParameters:
    """Configurable parameters for the statistical forecasting engine."""

    ma_window: int = 4
    wma_weights: List[float] = field(default_factory=lambda: [0.1, 0.2, 0.3, 0.4])
    seasonal_period: int = 12  # Auto-adjusted by frequency (52 weekly / 12 monthly) if desired
    auto_seasonal_period: bool = False  # When True, infer seasonal period per series via ACF
    ses_alpha: float | None = None  # None -> auto-optimize
    holt_alpha: float | None = None
    holt_beta: float | None = None
    holt_damped_trend: bool = False
    hw_trend: str | None = "add"  # 'add', 'mul', or None
    hw_seasonal: str | None = "add"  # 'add', 'mul', or None
    hw_damped_trend: bool = False
    hw_alpha: float | None = None
    hw_beta: float | None = None
    hw_gamma: float | None = None
    lr_include_seasonality: bool = True
    croston_alpha: float = 0.1
    croston_method: str = "classic"  # 'classic' or 'sba'
    croston_require_intermittent: bool = True
    clip_negative_forecasts: bool = True
    confidence_level: float = 0.95


def default_seasonal_period(frequency: str) -> int:
    """Return sensible default seasonal period for Weekly or Monthly frequency."""
    return 52 if frequency.lower().startswith("w") else 12
