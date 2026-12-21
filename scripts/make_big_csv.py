"""Generate a repeatable ~20MB (400,000 rows) synthetic transactional CSV for benchmarking."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def generate_big_csv(
    output_path: Path,
    n_rows: int = 400_000,
    n_products: int = 200,
    n_locations: int = 5,
    seed: int = 42,
) -> Path:
    rng = np.random.default_rng(seed)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Generate ~2 years of daily dates across 1,000 Product x Location combinations (~400 rows each)
    n_series = n_products * n_locations
    n_dates = 730
    date_pool = pd.date_range("2024-01-01", periods=n_dates, freq="D").strftime("%Y-%m-%d").to_numpy()

    series_idx = np.arange(n_rows) % n_series
    prod_idx = series_idx // n_locations
    loc_idx = series_idx % n_locations

    prod_labels = np.array([f"P{i:04d}" for i in range(n_products)])[prod_idx]
    loc_labels = np.array([f"LOC{j:02d}" for j in range(n_locations)])[loc_idx]
    desc_labels = np.array([f"Demand Item {i:04d}" for i in range(n_products)])[prod_idx]

    dt_choices = date_pool[rng.integers(0, n_dates, size=n_rows)]
    qty = np.round(rng.uniform(5.0, 250.0, size=n_rows), 2)
    # Inject ~0.5% outliers and ~0.5% returns/negatives for realistic validation load
    outlier_idx = rng.choice(n_rows, size=max(1, n_rows // 200), replace=False)
    qty[outlier_idx] *= 8.0
    neg_idx = rng.choice(n_rows, size=max(1, n_rows // 200), replace=False)
    qty[neg_idx] = -qty[neg_idx]

    df = pd.DataFrame(
        {
            "Date": dt_choices,
            "Product ID": prod_labels,
            "Product Description": desc_labels,
            "Location ID": loc_labels,
            "Actual Sales Quantity": qty,
        }
    )
    df.to_csv(output_path, index=False)
    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate ~20MB synthetic CSV for Forecastr benchmarks")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "sample_data" / "benchmark_20mb.csv",
    )
    parser.add_argument("--rows", type=int, default=400_000)
    args = parser.parse_args()
    out = generate_big_csv(args.output, n_rows=args.rows)
    size_mb = out.stat().st_size / (1024 * 1024)
    print(f"Generated {out} ({args.rows:,} rows, {size_mb:.2f} MB)")
