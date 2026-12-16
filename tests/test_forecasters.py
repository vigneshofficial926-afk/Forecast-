"""Unit tests for all 9 independent statistical forecasting algorithms."""

from __future__ import annotations

import math
import unittest

import numpy as np
import pandas as pd

from forecast_app.config import ModelParameters
from forecast_app.forecasting import (
    CrostonForecaster,
    HoltLinearTrendForecaster,
    HoltWintersForecaster,
    LinearRegressionForecaster,
    NaiveForecaster,
    SeasonalNaiveForecaster,
    SimpleExponentialSmoothingForecaster,
    SimpleMovingAverageForecaster,
    WeightedMovingAverageForecaster,
)


def _make_series(values: list[float], freq: str = "W-SUN") -> pd.Series:
    idx = pd.date_range("2025-01-05", periods=len(values), freq=freq)
    return pd.Series(values, index=idx, dtype=float)


class TestForecasters(unittest.TestCase):
    def test_naive_forecast_and_intervals(self) -> None:
        s = _make_series([100, 120, 110, 130])
        res = NaiveForecaster().safe_fit_predict(s, horizon=3, frequency="Weekly", params=ModelParameters())
        self.assertTrue(res.is_valid)
        self.assertListEqual(res.forecast.tolist(), [130.0, 130.0, 130.0])
        self.assertIsNotNone(res.lower_bound)
        self.assertIsNotNone(res.upper_bound)
        self.assertTrue((res.upper_bound > res.forecast).all())

    def test_seasonal_naive_forecast_and_insufficient_history(self) -> None:
        s_short = _make_series([10, 20, 30])
        params = ModelParameters(seasonal_period=4)
        res_short = SeasonalNaiveForecaster().safe_fit_predict(s_short, horizon=4, frequency="Weekly", params=params)
        self.assertFalse(res_short.is_valid)
        self.assertIn("Insufficient History", res_short.status)

        s_ok = _make_series([10, 20, 30, 40, 12, 22, 32, 42])
        res_ok = SeasonalNaiveForecaster().safe_fit_predict(s_ok, horizon=4, frequency="Weekly", params=params)
        self.assertTrue(res_ok.is_valid)
        self.assertListEqual(res_ok.forecast.tolist(), [12.0, 22.0, 32.0, 42.0])

    def test_simple_moving_average(self) -> None:
        s = _make_series([10, 20, 30, 40, 50, 60])
        params = ModelParameters(ma_window=3)
        res = SimpleMovingAverageForecaster().safe_fit_predict(s, horizon=2, frequency="Weekly", params=params)
        self.assertTrue(res.is_valid)
        self.assertListEqual(res.forecast.tolist(), [50.0, 50.0])

    def test_weighted_moving_average(self) -> None:
        s = _make_series([10, 20, 30, 40, 50])
        params = ModelParameters(wma_weights=[0.1, 0.2, 0.3, 0.4])
        res = WeightedMovingAverageForecaster().safe_fit_predict(s, horizon=2, frequency="Weekly", params=params)
        self.assertTrue(res.is_valid)
        expected_1 = 0.1 * 20 + 0.2 * 30 + 0.3 * 40 + 0.4 * 50  # 40.0
        self.assertAlmostEqual(res.forecast.iloc[0], expected_1, places=5)

    def test_ses_and_holt_and_holt_winters(self) -> None:
        # 24 periods with trend + seasonality (m=4)
        vals = [50 + 2 * i + 15 * math.sin(2 * math.pi * i / 4) for i in range(24)]
        s = _make_series(vals)
        params = ModelParameters(seasonal_period=4, hw_trend="add", hw_seasonal="add")

        ses_res = SimpleExponentialSmoothingForecaster().safe_fit_predict(s, horizon=4, frequency="Weekly", params=params)
        self.assertTrue(ses_res.is_valid, ses_res.message)

        holt_res = HoltLinearTrendForecaster().safe_fit_predict(s, horizon=4, frequency="Weekly", params=params)
        self.assertTrue(holt_res.is_valid, holt_res.message)
        self.assertGreater(holt_res.forecast.iloc[-1], holt_res.forecast.iloc[0])

        hw_res = HoltWintersForecaster().safe_fit_predict(s, horizon=4, frequency="Weekly", params=params)
        self.assertTrue(hw_res.is_valid, hw_res.message)
        self.assertEqual(len(hw_res.forecast), 4)

        # Insufficient cycles for Holt-Winters
        hw_short = HoltWintersForecaster().safe_fit_predict(
            _make_series(vals[:6]), horizon=4, frequency="Weekly", params=params
        )
        self.assertFalse(hw_short.is_valid)
        self.assertIn("Insufficient History", hw_short.status)

        # Multiplicative on series containing zero
        s_zero = _make_series([10, 0, 20, 30] * 3)
        hw_mul = HoltWintersForecaster().safe_fit_predict(
            s_zero,
            horizon=4,
            frequency="Weekly",
            params=ModelParameters(seasonal_period=4, hw_trend="add", hw_seasonal="mul"),
        )
        self.assertFalse(hw_mul.is_valid)
        self.assertIn("Non-Positive Data", hw_mul.status)

    def test_linear_regression(self) -> None:
        vals = [10 + 5 * i for i in range(10)]
        s = _make_series(vals)
        params = ModelParameters(lr_include_seasonality=False)
        res = LinearRegressionForecaster().safe_fit_predict(s, horizon=3, frequency="Weekly", params=params)
        self.assertTrue(res.is_valid, res.message)
        self.assertAlmostEqual(res.forecast.iloc[0], 60.0, places=4)
        self.assertAlmostEqual(res.forecast.iloc[1], 65.0, places=4)
        self.assertAlmostEqual(res.forecast.iloc[2], 70.0, places=4)

    def test_croston_intermittent_and_smooth_detection(self) -> None:
        smooth = _make_series([100, 105, 110, 115, 120, 125])
        res_smooth = CrostonForecaster().safe_fit_predict(
            smooth, horizon=3, frequency="Weekly", params=ModelParameters(croston_require_intermittent=True)
        )
        self.assertFalse(res_smooth.is_valid)
        self.assertIn("Not Intermittent", res_smooth.status)

        intermittent = _make_series([0, 20, 0, 0, 15, 0, 0, 0, 25, 0, 0, 18])
        res_int = CrostonForecaster().safe_fit_predict(
            intermittent, horizon=4, frequency="Weekly", params=ModelParameters(croston_alpha=0.2, croston_method="sba")
        )
        self.assertTrue(res_int.is_valid, res_int.message)
        self.assertTrue((res_int.forecast > 0).all())


if __name__ == "__main__":
    unittest.main()
