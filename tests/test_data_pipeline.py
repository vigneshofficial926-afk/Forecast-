"""Unit tests for data loading, column mapping, validation, and aggregation."""

from __future__ import annotations

import io
import unittest

import pandas as pd

from forecast_app.data.aggregator import aggregate_historical_data, extract_series_list, filter_historical_data
from forecast_app.data.loader import (
    apply_column_mapping,
    clean_transactional_data,
    load_uploaded_file,
    suggest_column_mapping,
)
from forecast_app.data.validator import validate_mapped_data
from forecast_app.ui.pages.actuals_analysis import detect_columns, detect_planning_frequency


class TestDataPipeline(unittest.TestCase):
    def test_column_mapping_ignores_positions_and_suggests_names(self) -> None:
        raw = pd.DataFrame(
            {
                "Actual Quantity": [100, 120],
                "Store": ["S001", "S001"],
                "Item": ["P001", "P001"],
                "Order Date": ["2025-01-05", "2025-01-12"],
            }
        )
        suggested = suggest_column_mapping(list(raw.columns))
        self.assertEqual(suggested["Date"], "Order Date")
        self.assertEqual(suggested["Product ID"], "Item")
        self.assertEqual(suggested["Location ID"], "Store")
        self.assertEqual(suggested["Actual Sales Quantity"], "Actual Quantity")

        mapped = apply_column_mapping(raw, suggested)
        self.assertListEqual(
            list(mapped.columns),
            ["_source_row", "Date", "Product ID", "Product Description", "Location ID", "Actual Sales Quantity"],
        )

    def test_validation_catches_all_issue_types(self) -> None:
        mapped = pd.DataFrame(
            {
                "_source_row": [1, 2, 3, 4, 5, 6, 7, 8],
                "Date": [
                    "2025-01-05",
                    "2025-01-05",  # duplicate
                    None,          # missing date
                    "not-a-date",  # invalid date
                    "2025-01-12",  # missing product id
                    "2025-01-19",  # null qty
                    "2025-01-26",  # negative qty
                    "2025-02-09",  # leaves 2025-02-02 missing
                ],
                "Product ID": ["P001", "P001", "P001", "P001", None, "P001", "P001", "P001"],
                "Product Description": ["Widget"] * 8,
                "Location ID": ["S001"] * 8,
                "Actual Sales Quantity": [10, 15, 20, 30, 40, None, -5, 25],
            }
        )
        res = validate_mapped_data(mapped, frequency="Weekly", negative_policy="exclude", duplicate_policy="aggregate")
        self.assertEqual(res.counts["missing_dates"], 1)
        self.assertEqual(res.counts["invalid_dates"], 1)
        self.assertEqual(res.counts["duplicate_records"], 1)
        self.assertEqual(res.counts["missing_product_ids"], 1)
        self.assertEqual(res.counts["null_quantities"], 1)
        self.assertEqual(res.counts["negative_quantities"], 1)
        self.assertGreaterEqual(res.counts["missing_time_periods"], 1)
        self.assertEqual(res.valid_rows, 3)  # rows 1, 2, 8

    def test_weekly_and_monthly_aggregation(self) -> None:
        cleaned = pd.DataFrame(
            {
                "Date": pd.to_datetime(["2025-01-02", "2025-01-04", "2025-01-19", "2025-02-03"]),
                "Product ID": ["P001", "P001", "P001", "P001"],
                "Product Description": ["Widget", "Widget", "Widget", "Widget"],
                "Location ID": ["S001", "S001", "S001", "S001"],
                "Actual Sales Quantity": [50.0, 70.0, 110.0, 90.0],
            }
        )
        weekly = aggregate_historical_data(cleaned, frequency="Weekly", fill_missing_periods=True)
        # 2025-01-02 & 2025-01-04 both fall in week ending 2025-01-05 -> sum 120
        first_row = weekly.iloc[0]
        self.assertEqual(first_row["Period"].strftime("%Y-%m-%d"), "2025-01-05")
        self.assertAlmostEqual(first_row["Actual Quantity"], 120.0)
        # Missing week 2025-01-12 imputed as 0
        self.assertTrue(bool(weekly.iloc[1]["Is Imputed Zero"]))
        self.assertAlmostEqual(weekly.iloc[1]["Actual Quantity"], 0.0)

        monthly = aggregate_historical_data(cleaned, frequency="Monthly", fill_missing_periods=True)
        self.assertEqual(len(monthly), 2)
        self.assertAlmostEqual(monthly.iloc[0]["Actual Quantity"], 230.0)
        self.assertAlmostEqual(monthly.iloc[1]["Actual Quantity"], 90.0)

        series_list = extract_series_list(monthly)
        self.assertEqual(len(series_list), 1)
        self.assertEqual(series_list[0][0], "P001 | S001")

    def test_csv_load_from_buffer(self) -> None:
        csv_bytes = io.BytesIO(b"Date,Product ID,Location ID,Actual Quantity\n2025-01-05,P001,S001,120\n")
        df = load_uploaded_file(csv_bytes, filename="sample.csv")
        self.assertEqual(len(df), 1)
        self.assertIn("Product ID", df.columns)

    def test_filter_historical_data(self) -> None:
        df = pd.DataFrame(
            {
                "Series Key": ["P1 | S1", "P2 | S1"],
                "Product ID": ["P1", "P2"],
                "Product Description": ["A", "B"],
                "Location ID": ["S1", "S1"],
                "Period": pd.to_datetime(["2025-01-05", "2025-01-12"]),
                "Actual Quantity": [10.0, 20.0],
                "Transaction Count": [1, 1],
                "Is Imputed Zero": [False, False],
            }
        )
        filtered = filter_historical_data(df, products=["P2"])
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered.iloc[0]["Product ID"], "P2")

    def test_auto_detect_columns_and_frequency(self) -> None:
        df_weekly = pd.DataFrame(
            {
                "Order_Date": ["2025-01-05", "2025-01-12", "2025-01-19"],
                "SKU": ["A1", "A1", "A1"],
                "DC": ["W1", "W1", "W1"],
                "Units_Sold": [10, 20, 30],
            }
        )
        detected = detect_columns(df_weekly)
        self.assertEqual(detected["date"], "Order_Date")
        self.assertEqual(detected["product_id"], "SKU")
        self.assertEqual(detected["location_id"], "DC")
        self.assertEqual(detected["quantity"], "Units_Sold")
        self.assertEqual(detect_planning_frequency(df_weekly, detected["date"]), "Weekly")

        df_monthly = pd.DataFrame(
            {
                "trans_dt": pd.to_datetime(["2025-01-01", "2025-02-01", "2025-03-01"]),
                "item": ["P1", "P1", "P1"],
                "metric_col": [100, 120, 140],
            }
        )
        det_m = detect_columns(df_monthly)
        # dtype fallback checks
        self.assertEqual(det_m["date"], "trans_dt")
        self.assertEqual(det_m["quantity"], "metric_col")
        self.assertEqual(detect_planning_frequency(df_monthly, det_m["date"]), "Monthly")

        df_daily = pd.DataFrame(
            {
                "date": pd.date_range("2025-01-01", periods=5, freq="D"),
                "product": ["P1"] * 5,
                "qty": [1, 2, 3, 4, 5],
            }
        )
        self.assertEqual(detect_planning_frequency(df_daily, "date"), "Daily")

    def test_online_retail_ii_detection_and_transactional_cleaning(self) -> None:
        df_retail = pd.DataFrame(
            {
                "Invoice": ["489434", "489434", "C489435", "489436", "489437"],
                "StockCode": [" 85048 ", "85048", "85048", None, "79323P"],
                "Description": ["15CM CHRISTMAS GLASS BALL", "15CM CHRISTMAS GLASS BALL", "Return", "MissingCode", "PINK CHERRY LIGHTS"],
                "Quantity": [12, 8, -3, 10, 6],
                "InvoiceDate": [
                    "2009-12-01 07:45:00",
                    "2009-12-03 11:10:00",
                    "2009-12-04 09:00:00",
                    "2009-12-05 12:00:00",
                    "2010-01-08 14:20:00",
                ],
                "Price": [6.95, 6.95, 6.95, 2.50, 3.75],
                "Customer ID": [13085.0, 13085.0, 13085.0, 13085.0, 14111.0],
                "Country": ["United Kingdom", "United Kingdom", "United Kingdom", "France", "Germany"],
            }
        )
        detected = detect_columns(df_retail)
        self.assertEqual(detected["date"], "InvoiceDate")
        self.assertEqual(detected["product_id"], "StockCode")
        self.assertEqual(detected["product_desc"], "Description")
        self.assertEqual(detected["quantity"], "Quantity")
        self.assertEqual(detected["location_id"], "Country")

        mapping = {
            "Date": detected["date"],
            "Product ID": detected["product_id"],
            "Product Description": detected["product_desc"],
            "Location ID": detected["location_id"],
            "Actual Sales Quantity": detected["quantity"],
        }
        cleaned, freq = clean_transactional_data(df_retail, mapping)
        self.assertEqual(freq, "Monthly")
        # Return row (-3) and null StockCode row dropped; two 2009-12 UK 85048 rows summed to 20
        self.assertEqual(len(cleaned), 2)
        row_uk = cleaned[cleaned["Product ID"] == "85048"].iloc[0]
        self.assertAlmostEqual(float(row_uk["Actual Sales Quantity"]), 20.0)
        self.assertEqual(row_uk["Location ID"], "United Kingdom")

    def test_product_desc_fallback_and_forbidden_columns_excluded(self) -> None:
        df = pd.DataFrame(
            {
                "Sale Date": ["2025-01-01", "2025-02-01"],
                "Product Description": ["Widget A", "Widget A"],
                "Customer ID": [1001, 1002],
                "Price": [19.99, 21.50],
                "Amount": [200.0, 430.0],
                "Demand": [10, 20],
            }
        )
        detected = detect_columns(df)
        self.assertEqual(detected["date"], "Sale Date")
        self.assertEqual(detected["product_desc"], "Product Description")
        self.assertEqual(detected["product_id"], "Product Description")
        self.assertEqual(detected["quantity"], "Demand")
        self.assertIsNone(detected["location_id"])


if __name__ == "__main__":
    unittest.main()
