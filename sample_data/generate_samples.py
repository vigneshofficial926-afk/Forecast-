"""Deterministic sample dataset generator for manual exploration and testing."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd


def build_sample_dataset() -> pd.DataFrame:
    """Create a realistic deterministic multi-product, multi-location weekly sales dataset."""
    dates = pd.date_range(start="2024-01-07", periods=60, freq="W-SUN")
    rows = []

    for i, dt in enumerate(dates):
        # P001 @ S001: Seasonal + mild upward trend
        qty_p1_s1 = round(120 + 0.8 * i + 28 * math.sin(2 * math.pi * i / 12))
        rows.append(
            {
                "Date": dt.strftime("%Y-%m-%d"),
                "Product ID": "P001",
                "Product Description": "Wireless Barcode Scanner",
                "Location ID": "S001",
                "Actual Quantity": max(0, qty_p1_s1),
            }
        )

        # P001 @ S002: Lower volume seasonal demand
        qty_p1_s2 = round(75 + 0.4 * i + 18 * math.cos(2 * math.pi * i / 12))
        rows.append(
            {
                "Date": dt.strftime("%Y-%m-%d"),
                "Product ID": "P001",
                "Product Description": "Wireless Barcode Scanner",
                "Location ID": "S002",
                "Actual Quantity": max(0, qty_p1_s2),
            }
        )

        # P002 @ S001: Strong linear growth trend
        qty_p2_s1 = round(55 + 2.1 * i + 6 * math.sin(2 * math.pi * i / 6))
        rows.append(
            {
                "Date": dt.strftime("%Y-%m-%d"),
                "Product ID": "P002",
                "Product Description": "Thermal Label Printer",
                "Location ID": "S001",
                "Actual Quantity": max(0, qty_p2_s1),
            }
        )

        # P003 @ S001: Intermittent spare-part demand (many zeros)
        qty_p3_s1 = 18 + (i % 5) * 3 if (i % 4 == 0 or i % 7 == 0) else 0
        rows.append(
            {
                "Date": dt.strftime("%Y-%m-%d"),
                "Product ID": "P003",
                "Product Description": "Replacement Printhead Kit",
                "Location ID": "S001",
                "Actual Quantity": qty_p3_s1,
            }
        )

    return pd.DataFrame(rows)


if __name__ == "__main__":
    out_path = Path(__file__).resolve().parent / "sample_sales_weekly.csv"
    df = build_sample_dataset()
    df.to_csv(out_path, index=False)
    print(f"Wrote {len(df)} rows to {out_path}")
