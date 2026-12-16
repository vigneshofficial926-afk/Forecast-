"""Unit tests for outlier validation, pivot table generation, and pivot Excel export."""

from __future__ import annotations

import io
import unittest

import openpyxl
import pandas as pd

from forecast_app.data.validator import validate_mapped_data
from forecast_app.services.pivot_service import build_actuals_pivot, export_pivot_to_excel, prepare_pivot_source


class TestOutliersAndPivot(unittest.TestCase):
    def test_outliers_flagged_not_auto_removed(self) -> None:
        dates = pd.date_range("2025-01-05", periods=10, freq="W-SUN")
        qtys = [100, 102, 98, 101, 99, 103, 97, 100, 102, 950]  # 950 is clear spike
        mapped = pd.DataFrame(
            {
                "_source_row": range(1, 11),
                "Date": dates.strftime("%Y-%m-%d"),
                "Product ID": ["P001"] * 10,
                "Product Description": ["Item"] * 10,
                "Location ID": ["S001"] * 10,
                "Actual Sales Quantity": qtys,
            }
        )
        res = validate_mapped_data(mapped, frequency="Weekly")
        self.assertGreaterEqual(res.counts["potential_outliers"], 1)
        # All 10 rows must remain retained unless manually excluded
        self.assertEqual(res.valid_rows, 10)
        self.assertIn(950.0, res.cleaned_df["Actual Sales Quantity"].tolist())

    def test_pivot_table_and_excel_export(self) -> None:
        agg_df = pd.DataFrame(
            {
                "Series Key": ["P1 | S1", "P1 | S1", "P1 | S2"],
                "Product ID": ["P1", "P1", "P1"],
                "Product Description": ["Widget", "Widget", "Widget"],
                "Location ID": ["S1", "S1", "S2"],
                "Period": pd.to_datetime(["2025-01-05", "2025-01-12", "2025-01-05"]),
                "Actual Quantity": [100.0, 200.0, 50.0],
                "Transaction Count": [1, 1, 1],
                "Is Imputed Zero": [False, False, False],
            }
        )
        src = prepare_pivot_source(agg_df, "Weekly")
        piv = build_actuals_pivot(
            src,
            row_dims=["Product ID", "Location ID"],
            col_dim=None,
            agg_funcs=["Sum", "Average", "Min", "Max"],
        )
        self.assertEqual(len(piv), 2)
        s1_row = piv[piv["Location ID"] == "S1"].iloc[0]
        self.assertAlmostEqual(s1_row["Sum"], 300.0)
        self.assertAlmostEqual(s1_row["Average"], 150.0)
        self.assertAlmostEqual(s1_row["Min"], 100.0)
        self.assertAlmostEqual(s1_row["Max"], 200.0)

        piv_cross = build_actuals_pivot(src, row_dims=["Product ID"], col_dim="Location ID", agg_funcs=["Sum"])
        self.assertIn("S1", piv_cross.columns)
        self.assertIn("Total", piv_cross.columns)

        xlsx_bytes = export_pivot_to_excel(piv)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
        self.assertEqual(wb.active.max_row, 3)


if __name__ == "__main__":
    unittest.main()
