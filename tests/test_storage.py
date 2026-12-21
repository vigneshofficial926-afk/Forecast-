"""Unit tests for SQLite persistence layer."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from forecast_app.storage.database import ForecastDatabase


class TestForecastDatabase(unittest.TestCase):
    def test_save_and_load_config_and_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = ForecastDatabase(Path(tmp) / "test.db")
            db.save_config("weekly_default", {"frequency": "Weekly", "horizon": 12})
            loaded = db.load_config("weekly_default")
            self.assertEqual(loaded["horizon"], 12)
            self.assertEqual(len(db.list_configs()), 1)

            comp_df = pd.DataFrame(
                [
                    {
                        "Series Key": "P001 | S001",
                        "Product ID": "P001",
                        "Location ID": "S001",
                        "Model Name": "Naive Forecast",
                        "MAE": 5.0,
                        "RMSE": 6.0,
                        "WAPE": 4.5,
                        "MAPE": 4.8,
                        "Forecast Bias": 1.2,
                        "Forecast Accuracy %": 95.5,
                        "Model Status": "Valid",
                        "Rank": 1,
                        "Is Best": True,
                        "Is Selected": True,
                    }
                ]
            )
            fc_df = pd.DataFrame(
                [
                    {
                        "Series Key": "P001 | S001",
                        "Product ID": "P001",
                        "Location ID": "S001",
                        "Period": "2025-02-02",
                        "Record Type": "Forecast",
                        "Actual": None,
                        "Forecast": 135.0,
                        "Lower Bound": 120.0,
                        "Upper Bound": 150.0,
                        "Model Name": "Naive Forecast",
                    }
                ]
            )
            db.save_forecast_run(
                run_id="run-001",
                frequency="Weekly",
                horizon=4,
                primary_metric="WAPE",
                config={"frequency": "Weekly"},
                summary={"series_count": 1, "top_model": "Naive Forecast", "avg_wape": 4.5},
                comparison_df=comp_df,
                forecast_df=fc_df,
            )
            runs = db.list_forecast_runs()
            self.assertEqual(len(runs), 1)
            self.assertEqual(runs.iloc[0]["Run ID"], "run-001")

            db.record_manual_override(
                run_id="run-001",
                series_key="P001 | S001",
                product_id="P001",
                location_id="S001",
                best_fit_model="Naive Forecast",
                previous_model="Naive Forecast",
                new_model="Simple Moving Average",
                override_reason="Prefer smoother weekly baseline",
            )
            audit = db.list_override_audit(run_id="run-001")
            self.assertEqual(len(audit), 1)
            self.assertEqual(audit.iloc[0]["Override Model"], "Simple Moving Average")
            self.assertEqual(audit.iloc[0]["Override Reason"], "Prefer smoother weekly baseline")
            db.close()


if __name__ == "__main__":
    unittest.main()
