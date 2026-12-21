"""End-to-end Streamlit UI test across all 4 sequential Forecastr stages."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from forecast_app.data.aggregator import aggregate_historical_data
from forecast_app.data.loader import apply_column_mapping, load_uploaded_file, suggest_column_mapping
from forecast_app.data.validator import validate_mapped_data
from forecast_app.storage.database import ForecastDatabase

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_PATH = ROOT_DIR / "app.py"
SAMPLE_CSV = ROOT_DIR / "sample_data" / "sample_sales_weekly.csv"


class TestFourStageWorkflowUI(unittest.TestCase):
    def test_four_stage_workflow_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = ForecastDatabase(Path(tmp) / "four_stage_e2e.db")
            at = AppTest.from_file(str(APP_PATH), default_timeout=60)
            at.session_state["db"] = db
            at.run(timeout=60)
            self.assertFalse(at.exception, msg=f"Initial Stage 1 render error: {at.exception}")
            self.assertEqual(at.session_state["active_page"], "Actuals Analysis")

            # Verify empty state removed sample data button & template button
            btn_labels = [b.label for b in at.button]
            self.assertNotIn("Load Sample Dataset", btn_labels)

            # Simulate uploading sample CSV into session state (same pipeline as file_uploader)
            raw_df = load_uploaded_file(SAMPLE_CSV)
            mapping = suggest_column_mapping(list(raw_df.columns))
            mapped_df = apply_column_mapping(raw_df, mapping)
            val_res = validate_mapped_data(mapped_df, frequency="Weekly")
            agg_df = aggregate_historical_data(val_res.cleaned_df, frequency="Weekly", fill_missing_periods=True)

            at.session_state["raw_df"] = raw_df
            at.session_state["uploaded_filename"] = SAMPLE_CSV.name
            at.session_state["column_mapping"] = mapping
            at.session_state["planning_frequency"] = "Weekly"
            at.session_state["mapped_df"] = mapped_df
            at.session_state["working_mapped_df"] = mapped_df.copy()
            at.session_state["validation_result"] = val_res
            at.session_state["aggregated_df"] = agg_df
            at.run(timeout=60)
            self.assertFalse(at.exception, msg=f"Stage 1 loaded state error: {at.exception}")
            self.assertTrue(len(at.tabs) >= 3)

            # Switch Trend chart toggle to Year and verify no exception
            year_btn = next(b for b in at.button if "Year" in b.label)
            year_btn.click().run(timeout=60)
            self.assertFalse(at.exception, msg=f"Trend Year toggle error: {at.exception}")
            self.assertEqual(at.session_state["trend_chart_level"], "Year")

            # Stage 1 -> Stage 2
            next_btn = next(b for b in at.button if "Continue to Data Validation" in b.label)
            next_btn.click().run(timeout=60)
            self.assertFalse(at.exception, msg=f"Stage 2 transition error: {at.exception}")
            self.assertEqual(at.session_state["active_page"], "Data Validation")

            # Stage 2 -> Stage 3
            next_btn_2 = next(b for b in at.button if "Continue to Forecast Configuration" in b.label)
            next_btn_2.click().run(timeout=60)
            self.assertFalse(at.exception, msg=f"Stage 3 transition error: {at.exception}")
            self.assertEqual(at.session_state["active_page"], "Forecast Configuration")

            # Stage 3: Run All Models -> Stage 4
            run_all_btn = next(b for b in at.button if "Run All Models" in b.label)
            run_all_btn.click().run(timeout=60)
            self.assertFalse(at.exception, msg=f"Run All Models error: {at.exception}")
            self.assertIsNotNone(at.session_state["run_output"])

            next_btn_3 = next(b for b in at.button if "Continue to Forecast Results" in b.label)
            next_btn_3.click().run(timeout=60)
            self.assertFalse(at.exception, msg=f"Stage 4 transition error: {at.exception}")
            self.assertEqual(at.session_state["active_page"], "Forecast Results")

            # Stage 4: Switch between Chart View and Grid View
            res_radio = next(r for r in at.radio if "Chart View" in r.options)
            res_radio.set_value("Chart View").run(timeout=60)
            self.assertFalse(at.exception, msg=f"Chart View error: {at.exception}")

            res_radio = next(r for r in at.radio if "Grid View" in r.options)
            res_radio.set_value("Grid View").run(timeout=60)
            self.assertFalse(at.exception, msg=f"Grid View error: {at.exception}")

            # Revisit Stage 1 via sidebar stepper button & verify preserved state
            sb_actuals_btn = next(b for b in at.sidebar.button if "Actuals Analysis" in b.label)
            sb_actuals_btn.click().run(timeout=60)
            self.assertFalse(at.exception, msg=f"Revisit Stage 1 error: {at.exception}")
            self.assertEqual(at.session_state["current_stage"], "Actuals Analysis")
            self.assertIsNotNone(at.session_state["aggregated_df"])
            self.assertIsNotNone(at.session_state["run_output"])

            # Verify Reset workflow clears session data cleanly
            reset_btn = next(b for b in at.sidebar.button if b.label == "Reset workflow")
            reset_btn.click().run(timeout=60)
            self.assertFalse(at.exception, msg=f"Reset workflow error: {at.exception}")
            self.assertEqual(at.session_state["current_stage"], "Actuals Analysis")
            self.assertNotIn("aggregated_df", at.session_state)
            db.close()


if __name__ == "__main__":
    unittest.main()
