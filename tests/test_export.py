"""Unit tests for the 5-sheet Excel report export."""

from __future__ import annotations

import io
import unittest

import openpyxl
import pandas as pd

from forecast_app.config import ModelParameters
from forecast_app.evaluation.backtester import BacktestConfig
from forecast_app.export.excel_exporter import generate_excel_report
from forecast_app.services.forecast_service import run_forecast_pipeline


class TestExcelExport(unittest.TestCase):
    def test_five_sheet_excel_export(self) -> None:
        dates = pd.date_range("2025-01-05", periods=16, freq="W-SUN")
        raw_df = pd.DataFrame(
            {
                "Date": dates.strftime("%Y-%m-%d"),
                "Product ID": ["P001"] * 16,
                "Location ID": ["S001"] * 16,
                "Actual Quantity": [100 + 2 * i for i in range(16)],
            }
        )
        agg_df = pd.DataFrame(
            {
                "Series Key": ["P001 | S001"] * 16,
                "Product ID": ["P001"] * 16,
                "Product Description": [""] * 16,
                "Location ID": ["S001"] * 16,
                "Period": dates,
                "Actual Quantity": [float(100 + 2 * i) for i in range(16)],
                "Transaction Count": [1] * 16,
                "Is Imputed Zero": [False] * 16,
            }
        )
        run_out = run_forecast_pipeline(
            aggregated_df=agg_df,
            frequency="Weekly",
            horizon=4,
            selected_models=["Naive Forecast", "Simple Moving Average", "Linear Regression"],
            auto_compare=False,
            params=ModelParameters(seasonal_period=4, lr_include_seasonality=False),
            backtest_config=BacktestConfig(strategy="expanding", n_splits=2, primary_metric="WAPE"),
        )

        xlsx_bytes = generate_excel_report(raw_df, agg_df, run_out)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
        self.assertListEqual(
            wb.sheetnames,
            [
                "Uploaded Actuals",
                "Historical Data",
                "Forecast Results",
                "Model Comparison",
                "Forecast Accuracy",
            ],
        )
        self.assertGreater(wb["Forecast Results"].max_row, 10)
        self.assertGreater(wb["Forecast Accuracy"].max_row, 10)


if __name__ == "__main__":
    unittest.main()
