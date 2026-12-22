"""Data ingestion, validation, and time-series aggregation modules."""

from forecast_app.data.aggregator import (
    aggregate_historical_data,
    extract_series_list,
    filter_historical_data,
)
from forecast_app.data.loader import (
    apply_column_mapping,
    get_excel_sheet_names,
    load_uploaded_file,
    suggest_column_mapping,
)
from forecast_app.data.validator import ValidationResult, validate_mapped_data

__all__ = [
    "ValidationResult",
    "aggregate_historical_data",
    "apply_column_mapping",
    "extract_series_list",
    "filter_historical_data",
    "get_excel_sheet_names",
    "load_uploaded_file",
    "suggest_column_mapping",
    "validate_mapped_data",
]
