"""Unit and integration tests for ACF-based seasonal period detection."""

from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from forecast_app.config import MODEL_NAMES, ModelParameters
from forecast_app.data.aggregator import aggregate_historical_data
from forecast_app.data.loader import apply_column_mapping, detect_columns
from forecast_app.evaluation.backtester import BacktestConfig
from forecast_app.forecasting.seasonality import (
    detect_dataset_seasonal_period,
    detect_series_seasonal_period,
)
from forecast_app.services.forecast_service import run_forecast_pipeline

SAMPLE_CSV = Path(__file__).resolve().parent.parent / "sample_data" / "sample_sales_weekly.csv"


class TestSeasonalityDetection(unittest.TestCase):
    def test_detects_12_week_cycle_and_prefers_fundamental(self) -> None:
        t = np.arange(60, dtype=float)
        # Strong 12-week seasonal cycle with upward trend
        vals = 500.0 + 3.0 * t + 180.0 * np.sin(2.0 * np.pi * t / 12.0)
        period, acf = detect_series_seasonal_period(vals, default_m=52)
        self.assertEqual(period, 12)
        self.assertIsNotNone(acf)
        self.assertGreater(acf, 0.7)

    def test_constant_or_short_series_falls_back_safely(self) -> None:
        period_const, acf_const = detect_series_seasonal_period(np.full(40, 100.0), default_m=52)
        self.assertEqual(period_const, 52)
        self.assertIsNone(acf_const)

        period_short, acf_short = detect_series_seasonal_period(np.array([10.0, 20.0, 15.0]), default_m=12)
        self.assertEqual(period_short, 12)
        self.assertIsNone(acf_short)

    def test_sample_p001_s001_auto_seasonality_captures_12_week_cycle(self) -> None:
        raw = pd.read_csv(SAMPLE_CSV)
        det = detect_columns(raw)
        mapped = apply_column_mapping(
            raw,
            {
                "Date": det["date"],
                "Product ID": det["product_id"],
                "Location ID": det["location_id"],
                "Product Description": det["product_desc"],
                "Actual Sales Quantity": det["quantity"],
            },
        )
        agg = aggregate_historical_data(mapped, "Weekly")

        ds_info = detect_dataset_seasonal_period(agg, "Weekly")
        self.assertEqual(ds_info["suggested_period"], 12)

        p1 = agg[agg["Series Key"] == "P001 | S001"]
        out = run_forecast_pipeline(
            aggregated_df=p1,
            frequency="Weekly",
            horizon=12,
            selected_models=MODEL_NAMES,
            auto_compare=True,
            params=ModelParameters(seasonal_period=52, auto_seasonal_period=True),
            backtest_config=BacktestConfig(primary_metric="WAPE"),
            max_workers=1,
        )
        best_row = out.comparison_df.loc[out.comparison_df["Selection Status"] == "Best Fit (Auto-Selected)"].iloc[0]
        self.assertLess(float(best_row["WAPE"]), 1.0)


if __name__ == "__main__":
    unittest.main()
