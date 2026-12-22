"""Integration tests for the FastAPI backend wrapping Forecastr logic."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import openpyxl
from fastapi.testclient import TestClient

from forecast_app.api import server as api_server
from forecast_app.api.server import app
from forecast_app.storage.database import ForecastDatabase

SAMPLE_CSV = Path(__file__).resolve().parent.parent / "sample_data" / "sample_sales_weekly.csv"


class TestForecastrAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._test_db = ForecastDatabase(Path(self._tmpdir.name) / "api_test.db")
        self._db_patch = mock.patch.object(api_server, "DB", self._test_db)
        self._db_patch.start()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self._db_patch.stop()
        self._test_db.close()
        self._tmpdir.cleanup()

    def test_health_endpoint(self) -> None:
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["app_title"], "Forecastr")
        self.assertEqual(len(data["models"]), 9)

    def test_full_upload_validation_forecast_override_export_flow(self) -> None:
        with SAMPLE_CSV.open("rb") as fh:
            up_resp = self.client.post(
                "/api/upload",
                files={"file": ("sample_sales_weekly.csv", fh, "text/csv")},
            )
        self.assertEqual(up_resp.status_code, 200, up_resp.text)
        up_data = up_resp.json()
        sid = up_data["session_id"]
        self.assertEqual(up_data["planning_frequency"], "Weekly")
        self.assertGreater(up_data["raw_rows"], 0)

        # Stage 1 analytics (Trend + Breakdown + Pivot)
        an_resp = self.client.post(
            "/api/actuals/analytics",
            json={
                "session_id": sid,
                "trend_level": "Month",
                "yoy_overlay": True,
                "top_n": 5,
            },
        )
        self.assertEqual(an_resp.status_code, 200, an_resp.text)
        an_data = an_resp.json()
        self.assertFalse(an_data["empty"])
        self.assertGreater(an_data["kpis"]["total_volume"], 0)
        self.assertGreater(len(an_data["pivot"]["rows"]), 0)
        self.assertEqual(an_data["kpis"]["yoy_growth_pct"], 51.2)
        self.assertIn("Matched 8w", an_data["kpis"]["yoy_label"])

        # Pivot Excel export
        piv_resp = self.client.post(
            "/api/actuals/pivot-export",
            json={"session_id": sid},
        )
        self.assertEqual(piv_resp.status_code, 200)
        wb_piv = openpyxl.load_workbook(io.BytesIO(piv_resp.content))
        self.assertGreater(wb_piv.active.max_row, 1)

        # Stage 2 validation
        val_resp = self.client.get(f"/api/validation/{sid}")
        self.assertEqual(val_resp.status_code, 200)
        val_data = val_resp.json()
        self.assertTrue(val_data["is_valid"])

        # Stage 3 forecast run (All 9 models)
        fc_resp = self.client.post(
            "/api/forecast/run",
            json={
                "session_id": sid,
                "frequency": "Weekly",
                "horizon": 4,
                "primary_metric": "WAPE",
                "auto_compare": True,
            },
        )
        self.assertEqual(fc_resp.status_code, 200, fc_resp.text)
        fc_data = fc_resp.json()
        self.assertGreater(len(fc_data["workbench"]), 0)
        self.assertGreater(len(fc_data["comparison"]), 0)

        # Stage 4 manual override + audit log
        first_series = fc_data["workbench"][0]["Series Key"]
        ov_resp = self.client.post(
            "/api/forecast/override",
            json={
                "session_id": sid,
                "series_key": first_series,
                "new_model": "Naive Forecast",
                "override_reason": "API test override",
            },
        )
        self.assertEqual(ov_resp.status_code, 200, ov_resp.text)
        ov_data = ov_resp.json()
        self.assertEqual(ov_data["series_selected_models"][first_series], "Naive Forecast")

        # 5-sheet Excel export
        exp_resp = self.client.get(f"/api/forecast/export/{sid}")
        self.assertEqual(exp_resp.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(exp_resp.content))
        self.assertEqual(len(wb.sheetnames), 5)

        # Reset
        rst_resp = self.client.post(f"/api/session/reset/{sid}")
        self.assertEqual(rst_resp.status_code, 200)

    def test_multisheet_online_retail_and_missing_column_safety_net(self) -> None:
        wb = openpyxl.Workbook()
        ws1 = wb.active
        ws1.title = "Year 2009-2010"
        ws1.append(["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"])
        ws1.append(["489434", "85048", "GLASS BALL", 10, "2009-12-01 07:45:00", 6.95, 13085, "United Kingdom"])
        ws1.append(["489435", "85048", "GLASS BALL", -2, "2009-12-02 08:00:00", 6.95, 13085, "United Kingdom"])
        ws1.append(["489436", "85048", "GLASS BALL", 15, "2010-01-05 09:00:00", 6.95, 13085, "United Kingdom"])

        ws2 = wb.create_sheet("Ambiguous")
        ws2.append(["col_a", "col_b", "price_tag"])
        ws2.append(["2025-01-01", "X1", 42])

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)

        # Inspect sheets
        sh_resp = self.client.post(
            "/api/actuals/sheets",
            files={"file": ("retail.xlsx", buf, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(sh_resp.status_code, 200)
        self.assertEqual(sh_resp.json()["sheets"], ["Year 2009-2010", "Ambiguous"])

        # Upload Year 2009-2010 -> auto-detect succeeds and preserves sheet_name
        buf.seek(0)
        up_resp = self.client.post(
            "/api/upload",
            files={"file": ("retail.xlsx", buf, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"sheet_name": "Year 2009-2010"},
        )
        self.assertEqual(up_resp.status_code, 200, up_resp.text)
        up_json = up_resp.json()
        self.assertEqual(up_json["sheet_name"], "Year 2009-2010")
        self.assertEqual(up_json["planning_frequency"], "Monthly")
        self.assertEqual(up_json["products"], ["85048"])

        # Upload Ambiguous -> returns structured missing_fields safety net
        buf.seek(0)
        fail_resp = self.client.post(
            "/api/upload",
            files={"file": ("retail.xlsx", buf, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"sheet_name": "Ambiguous"},
        )
        self.assertEqual(fail_resp.status_code, 400)
        detail = fail_resp.json()["detail"]
        missing_keys = {f["key"] for f in detail["missing_fields"]}
        self.assertEqual(missing_keys, {"product_id", "quantity"})
        self.assertEqual(detail["available_columns"], ["col_a", "col_b", "price_tag"])

        # Re-upload Ambiguous with manual_overrides -> succeeds cleanly
        buf.seek(0)
        retry_resp = self.client.post(
            "/api/upload",
            files={"file": ("retail.xlsx", buf, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={
                "sheet_name": "Ambiguous",
                "manual_overrides": '{"product_id": "col_b", "quantity": "price_tag"}',
            },
        )
        self.assertEqual(retry_resp.status_code, 200, retry_resp.text)
        self.assertEqual(retry_resp.json()["products"], ["X1"])

    def test_yoy_growth_matched_windows_and_labels(self) -> None:
        import pandas as pd

        # 1. Under 13 months -> not enough overlap
        short_df = pd.DataFrame(
            {
                "Period": pd.date_range("2024-01-01", periods=11, freq="MS"),
                "Actual Quantity": [100.0] * 11,
            }
        )
        pct_short, lbl_short = api_server._compute_yoy_growth(short_df, "Monthly")
        self.assertIsNone(pct_short)
        self.assertEqual(lbl_short, "Requires >12m overlap")

        # 2. 14 months (2 matched months: Jan-Feb 2025 vs Jan-Feb 2024) -> symmetric +25%
        partial_df = pd.DataFrame(
            {
                "Period": pd.date_range("2024-01-01", periods=14, freq="MS"),
                "Actual Quantity": [100.0] * 12 + [125.0, 125.0],
            }
        )
        pct_part, lbl_part = api_server._compute_yoy_growth(partial_df, "Monthly")
        self.assertEqual(pct_part, 25.0)
        self.assertEqual(lbl_part, "Matched 2m (Jan–Feb '25 vs prior yr)")

        # 3. Full 24 months -> Last 12m vs prior 12m
        full_df = pd.DataFrame(
            {
                "Period": pd.date_range("2024-01-01", periods=24, freq="MS"),
                "Actual Quantity": [100.0] * 12 + [120.0] * 12,
            }
        )
        pct_full, lbl_full = api_server._compute_yoy_growth(full_df, "Monthly")
        self.assertEqual(pct_full, 20.0)
        self.assertEqual(lbl_full, "Last 12m vs prior 12m")


if __name__ == "__main__":
    unittest.main()
