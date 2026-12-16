"""Unit tests for accuracy metrics, chronological backtesting, and orchestration service."""

from __future__ import annotations

import math
import unittest

import numpy as np
import pandas as pd

from forecast_app.config import ModelParameters
from forecast_app.evaluation.backtester import BacktestConfig, build_chronological_folds, run_series_backtest
from forecast_app.evaluation.metrics import calculate_accuracy_metrics
from forecast_app.forecasting import get_all_forecasters
from forecast_app.services.forecast_service import INELIGIBLE_LABEL, run_forecast_pipeline, update_selected_models


class TestMetricsAndBacktest(unittest.TestCase):
    def test_accuracy_metrics_standard_and_zero_safe(self) -> None:
        actual = np.array([100.0, 0.0, 200.0, 100.0])
        forecast = np.array([110.0, 10.0, 180.0, 100.0])

        m = calculate_accuracy_metrics(actual, forecast)
        # Abs errors: 10, 10, 20, 0 -> MAE = 10.0
        self.assertAlmostEqual(m.mae, 10.0)
        # Squared errors: 100, 100, 400, 0 -> mean=150 -> RMSE=sqrt(150)
        self.assertAlmostEqual(m.rmse, math.sqrt(150.0))
        # WAPE = 40 / 400 * 100 = 10.0%
        self.assertAlmostEqual(m.wape, 10.0)
        self.assertAlmostEqual(m.forecast_accuracy_pct, 90.0)
        # Bias = (10 + 10 - 20 + 0) / 400 = 0.0%
        self.assertAlmostEqual(m.forecast_bias, 0.0)
        self.assertTrue(m.contains_zeros)
        # MAPE computed only on non-zero actuals: (10/100 + 20/200 + 0/100)/3 * 100 = 6.6667%
        self.assertAlmostEqual(m.mape, 20.0 / 3.0, places=4)

        # All-zero actuals
        m_zero = calculate_accuracy_metrics(np.array([0.0, 0.0]), np.array([5.0, 5.0]))
        self.assertIsNone(m_zero.wape)
        self.assertIsNone(m_zero.mape)
        self.assertIsNone(m_zero.forecast_bias)
        self.assertAlmostEqual(m_zero.mae, 5.0)

    def test_chronological_folds_no_future_leakage(self) -> None:
        folds = build_chronological_folds(
            series_length=24,
            target_horizon=4,
            config=BacktestConfig(strategy="expanding", n_splits=3, fold_horizon=3, min_train_periods=6),
        )
        self.assertEqual(len(folds), 3)
        for train_start, train_end, test_end in folds:
            self.assertEqual(train_start, 0)
            self.assertLess(train_end, test_end)
            self.assertEqual(test_end - train_end, 3)
        # Expanding: train_end grows strictly across folds
        self.assertLess(folds[0][1], folds[1][1])
        self.assertLess(folds[1][1], folds[2][1])

    def test_mape_fallback_to_wape_when_zeros_exist(self) -> None:
        idx = pd.date_range("2025-01-05", periods=20, freq="W-SUN")
        vals = [10, 0, 15, 20] * 5
        series = pd.Series(vals, index=idx, dtype=float)
        forecasters = get_all_forecasters(["Naive Forecast", "Simple Moving Average", "Croston's Method"])

        summary = run_series_backtest(
            series=series,
            forecasters=forecasters,
            horizon=4,
            frequency="Weekly",
            params=ModelParameters(ma_window=3, seasonal_period=4),
            config=BacktestConfig(strategy="expanding", n_splits=2, fold_horizon=2, primary_metric="MAPE"),
            series_key="P1 | S1",
            product_id="P1",
            location_id="S1",
        )
        self.assertEqual(summary.effective_metric, "WAPE")
        self.assertIsNotNone(summary.metric_fallback_note)
        self.assertIsNotNone(summary.best_model_name)

    def test_full_pipeline_and_manual_override(self) -> None:
        dates = pd.date_range("2025-01-05", periods=20, freq="W-SUN")
        agg_df = pd.DataFrame(
            {
                "Series Key": ["P001 | S001"] * 20,
                "Product ID": ["P001"] * 20,
                "Product Description": ["Scanner"] * 20,
                "Location ID": ["S001"] * 20,
                "Period": dates,
                "Actual Quantity": [100 + 3 * i + (10 if i % 4 == 0 else 0) for i in range(20)],
                "Transaction Count": [1] * 20,
                "Is Imputed Zero": [False] * 20,
            }
        )
        run_out = run_forecast_pipeline(
            aggregated_df=agg_df,
            frequency="Weekly",
            horizon=4,
            selected_models=[],
            auto_compare=True,
            params=ModelParameters(seasonal_period=4),
            backtest_config=BacktestConfig(strategy="expanding", n_splits=3, primary_metric="WAPE"),
        )
        self.assertIn("P001 | S001", run_out.series_best_models)
        self.assertEqual(len(run_out.workbench_df), 1)
        fc_only = run_out.selected_forecasts_df[run_out.selected_forecasts_df["Record Type"] == "Forecast"]
        self.assertEqual(len(fc_only), 4)

        updated = update_selected_models(run_out, agg_df, {"P001 | S001": "Naive Forecast"})
        self.assertEqual(updated.series_selected_models["P001 | S001"], "Naive Forecast")
        fc_updated = updated.selected_forecasts_df[updated.selected_forecasts_df["Record Type"] == "Forecast"]
        self.assertTrue((fc_updated["Best Fit Forecast"].notna()).all())
        if updated.series_best_models["P001 | S001"] != "Naive Forecast":
            self.assertTrue((fc_updated["Manually Adjusted Forecast"].notna()).all())
            self.assertTrue((fc_updated["Forecast Source"] == "Manually Adjusted Forecast").all())

    def test_insufficient_history_marked_ineligible_not_best_fit(self) -> None:
        dates = pd.date_range("2025-01-05", periods=2, freq="W-SUN")
        short_df = pd.DataFrame(
            {
                "Series Key": ["P_SHORT | S1"] * 2,
                "Product ID": ["P_SHORT"] * 2,
                "Product Description": ["Short"] * 2,
                "Location ID": ["S1"] * 2,
                "Period": dates,
                "Actual Quantity": [10.0, 20.0],
                "Transaction Count": [1, 1],
                "Is Imputed Zero": [False, False],
            }
        )
        run_out = run_forecast_pipeline(
            aggregated_df=short_df,
            frequency="Weekly",
            horizon=4,
            selected_models=[],
            auto_compare=True,
            params=ModelParameters(seasonal_period=4),
            backtest_config=BacktestConfig(strategy="expanding", n_splits=2, primary_metric="WAPE"),
        )
        self.assertEqual(run_out.series_best_models["P_SHORT | S1"], INELIGIBLE_LABEL)
        self.assertIn("Ineligible", run_out.series_eligibility_status["P_SHORT | S1"])
        self.assertFalse(run_out.comparison_df["Is Best"].any())


if __name__ == "__main__":
    unittest.main()
