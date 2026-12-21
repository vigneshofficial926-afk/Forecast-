"""Equivalence and fallback tests verifying serial vs. parallel forecast execution."""

from __future__ import annotations

import os
import unittest
from concurrent.futures.process import BrokenProcessPool
from unittest.mock import patch

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from forecast_app.config import ModelParameters
from forecast_app.evaluation.backtester import BacktestConfig
from forecast_app.services.forecast_service import run_forecast_pipeline


def _build_synthetic_dataset(n_series: int = 50, n_weeks: int = 24) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    dates = pd.date_range("2024-01-07", periods=n_weeks, freq="W-SUN")
    rows = []
    for idx in range(n_series):
        prod = f"P{idx:03d}"
        loc = f"S{idx % 5:02d}"
        s_key = f"{prod} | {loc}"
        if idx == 0:
            # Fewer than 3 periods -> smart skip & Ineligible
            sub_dates = dates[:2]
            vals = np.array([15.0, 22.0])
        elif idx == 1:
            # Constant-zero series -> zero fallback path
            sub_dates = dates
            vals = np.zeros(n_weeks, dtype=float)
        elif idx % 7 == 0:
            # Intermittent demand with zeros -> Croston eligible
            sub_dates = dates
            vals = np.where(rng.random(n_weeks) < 0.45, rng.integers(5, 40, size=n_weeks), 0).astype(float)
        else:
            # Trend + seasonality
            sub_dates = dates
            t = np.arange(n_weeks, dtype=float)
            vals = np.maximum(
                1.0,
                50.0 + 1.5 * t + 12.0 * np.sin(2.0 * np.pi * t / 4.0) + rng.normal(0.0, 3.0, size=n_weeks),
            )

        for dt, val in zip(sub_dates, vals):
            rows.append(
                {
                    "Series Key": s_key,
                    "Product ID": prod,
                    "Product Description": f"Item {prod}",
                    "Location ID": loc,
                    "Period": dt,
                    "Actual Quantity": float(round(val, 2)),
                    "Transaction Count": 1,
                    "Is Imputed Zero": False,
                }
            )
    return pd.DataFrame(rows)


class TestParallelEquivalence(unittest.TestCase):
    def test_parallel_50_series_matches_serial_exactly(self) -> None:
        agg_df = _build_synthetic_dataset(n_series=50, n_weeks=24)
        params = ModelParameters(seasonal_period=4, ma_window=4)
        bt_cfg = BacktestConfig(strategy="expanding", n_splits=2, primary_metric="WAPE")

        serial_progress = []
        serial_out = run_forecast_pipeline(
            aggregated_df=agg_df,
            frequency="Weekly",
            horizon=4,
            selected_models=[],
            auto_compare=True,
            params=params,
            backtest_config=bt_cfg,
            progress_callback=lambda d, t: serial_progress.append((d, t)),
            max_workers=1,
        )

        parallel_progress = []
        workers = max(2, min(4, os.cpu_count() or 2))
        parallel_out = run_forecast_pipeline(
            aggregated_df=agg_df,
            frequency="Weekly",
            horizon=4,
            selected_models=[],
            auto_compare=True,
            params=params,
            backtest_config=bt_cfg,
            progress_callback=lambda d, t: parallel_progress.append((d, t)),
            max_workers=workers,
        )

        self.assertEqual(serial_progress[-1], (50, 50))
        self.assertEqual(parallel_progress[-1], (50, 50))
        self.assertEqual(serial_out.series_best_models, parallel_out.series_best_models)
        self.assertEqual(serial_out.series_selected_models, parallel_out.series_selected_models)
        self.assertEqual(serial_out.series_eligibility_status, parallel_out.series_eligibility_status)

        assert_frame_equal(serial_out.comparison_df, parallel_out.comparison_df)
        assert_frame_equal(serial_out.all_forecasts_df, parallel_out.all_forecasts_df)
        assert_frame_equal(serial_out.workbench_df, parallel_out.workbench_df)
        assert_frame_equal(serial_out.selected_forecasts_df, parallel_out.selected_forecasts_df)

    def test_broken_process_pool_falls_back_to_serial(self) -> None:
        agg_df = _build_synthetic_dataset(n_series=12, n_weeks=16)
        params = ModelParameters(seasonal_period=4)
        bt_cfg = BacktestConfig(strategy="expanding", n_splits=2, primary_metric="WAPE")

        serial_out = run_forecast_pipeline(
            aggregated_df=agg_df,
            frequency="Weekly",
            horizon=4,
            selected_models=["Naive Forecast", "Simple Moving Average"],
            auto_compare=False,
            params=params,
            backtest_config=bt_cfg,
            max_workers=1,
        )

        with patch("forecast_app.services.parallel._get_or_create_pool", side_effect=BrokenProcessPool("simulated")):
            fallback_out = run_forecast_pipeline(
                aggregated_df=agg_df,
                frequency="Weekly",
                horizon=4,
                selected_models=["Naive Forecast", "Simple Moving Average"],
                auto_compare=False,
                params=params,
                backtest_config=bt_cfg,
                max_workers=2,
            )

        assert_frame_equal(serial_out.comparison_df, fallback_out.comparison_df)
        assert_frame_equal(serial_out.workbench_df, fallback_out.workbench_df)


if __name__ == "__main__":
    unittest.main()
