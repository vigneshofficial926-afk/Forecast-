"""End-to-end throughput & memory benchmark for Forecastr (2,000 series x 104 weeks default)."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from forecast_app.config import MODEL_NAMES, ModelParameters  # noqa: E402
from forecast_app.data.aggregator import aggregate_by_granularity, aggregate_historical_data  # noqa: E402
from forecast_app.data.loader import (  # noqa: E402
    apply_column_mapping,
    detect_csv_schema_from_sample,
    load_uploaded_file,
)
from forecast_app.data.validator import validate_mapped_data  # noqa: E402
from forecast_app.evaluation.backtester import BacktestConfig  # noqa: E402
from forecast_app.export.excel_exporter import generate_excel_report  # noqa: E402
from forecast_app.services.forecast_service import (  # noqa: E402
    _assemble_selected_forecasts_df,
    _build_workbench_df,
    run_forecast_pipeline,
)
from forecast_app.services.parallel import _get_or_create_pool, resolve_worker_count  # noqa: E402
from forecast_app.storage.database import ForecastDatabase  # noqa: E402


def _get_peak_rss_mb() -> float:
    """Read OS-level peak memory (zero allocation overhead unlike tracemalloc)."""
    if os.name == "nt":
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.wintypes.DWORD),
                ("PageFaultCount", ctypes.wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        kernel32.GetCurrentProcess.restype = ctypes.wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            ctypes.wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            ctypes.wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = ctypes.wintypes.BOOL
        handle = kernel32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return counters.PeakWorkingSetSize / (1024.0 * 1024.0)
    else:
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    return 0.0


def generate_synthetic_csv(path: Path, n_series: int, n_weeks: int) -> None:
    rng = np.random.default_rng(123)
    dates = pd.date_range("2024-01-07", periods=n_weeks, freq="W-SUN").strftime("%Y-%m-%d")
    total_rows = n_series * n_weeks

    prods = np.repeat([f"P{i:04d}" for i in range(n_series)], n_weeks)
    locs = np.repeat([f"LOC{i % 10:02d}" for i in range(n_series)], n_weeks)
    dt_col = np.tile(dates, n_series)
    t = np.tile(np.arange(n_weeks, dtype=float), n_series)
    base = np.repeat(rng.uniform(40.0, 200.0, size=n_series), n_weeks)
    qty = np.maximum(
        0.0,
        np.round(base + 0.4 * t + 15.0 * np.sin(2.0 * np.pi * t / 52.0) + rng.normal(0.0, 5.0, size=total_rows), 2),
    )

    df = pd.DataFrame(
        {
            "Date": dt_col,
            "Product ID": prods,
            "Location ID": locs,
            "Actual Sales Quantity": qty,
        }
    )
    df.to_csv(path, index=False)


def run_benchmark(n_series: int, n_weeks: int, compare_serial_subset: int) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    print(f"Forecastr CPU Benchmark | series={n_series:,}, weeks={n_weeks} ({n_series * n_weeks:,} rows)", flush=True)
    print(f"CPU cores={os.cpu_count()} | Default parallel workers={resolve_worker_count()}", flush=True)
    print("-" * 72, flush=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        csv_path = Path(tmpdir) / "synthetic_actuals.csv"
        t0 = time.perf_counter()
        generate_synthetic_csv(csv_path, n_series=n_series, n_weeks=n_weeks)
        print(f"Dataset generation: {time.perf_counter() - t0:.2f}s ({csv_path.stat().st_size / (1024*1024):.1f} MB)", flush=True)

        # 1. Load
        t_load0 = time.perf_counter()
        raw_df = load_uploaded_file(
            csv_path,
            usecols=["Date", "Product ID", "Location ID", "Actual Sales Quantity"],
        )
        t_load = time.perf_counter() - t_load0
        print(f"Load CSV (pyarrow/usecols):      {t_load:7.2f}s", flush=True)

        # 2. Aggregate
        t_agg0 = time.perf_counter()
        agg_df = aggregate_historical_data(raw_df, frequency="Weekly", fill_missing_periods=True)
        t_agg = time.perf_counter() - t_agg0
        print(f"Aggregate ({n_series:,} x {n_weeks}):         {t_agg:7.2f}s", flush=True)

        params = ModelParameters(seasonal_period=52)
        bt_cfg = BacktestConfig(strategy="expanding", n_splits=2, primary_metric="WAPE")

        # 3a. Serial timing baseline (run on subset & extrapolate full wall time)
        serial_subset = min(n_series, compare_serial_subset)
        sub_keys = sorted(agg_df["Series Key"].unique())[:serial_subset]
        sub_df = agg_df[agg_df["Series Key"].isin(sub_keys)].copy()

        t_ser0 = time.perf_counter()
        run_forecast_pipeline(
            aggregated_df=sub_df,
            frequency="Weekly",
            horizon=12,
            selected_models=list(MODEL_NAMES),
            auto_compare=True,
            params=params,
            backtest_config=bt_cfg,
            max_workers=1,
        )
        t_ser_sub = time.perf_counter() - t_ser0
        est_ser_full = t_ser_sub * (n_series / max(1, serial_subset))
        print(
            f"Forecast Serial ({serial_subset} series):   {t_ser_sub:7.2f}s  "
            f"(estimated full {n_series:,}: {est_ser_full:.1f}s)",
            flush=True,
        )

        # 3b. Warm up long-lived pool once (simulating persistent Streamlit/FastAPI session), then time parallel
        workers = resolve_worker_count()
        t_warm0 = time.perf_counter()
        pool = _get_or_create_pool(workers)
        for fut in [pool.submit(int, 0) for _ in range(workers)]:
            fut.result()
        print(f"Pool startup ({workers} workers, 1-time): {time.perf_counter() - t_warm0:6.2f}s", flush=True)

        t_par0 = time.perf_counter()
        run_out = run_forecast_pipeline(
            aggregated_df=agg_df,
            frequency="Weekly",
            horizon=12,
            selected_models=list(MODEL_NAMES),
            auto_compare=True,
            params=params,
            backtest_config=bt_cfg,
            max_workers=workers,
            progress_callback=lambda d, tot: print(
                f"  [Parallel progress] {d:,}/{tot:,} ({time.perf_counter()-t_par0:.1f}s)",
                flush=True,
            ),
        )
        t_par = time.perf_counter() - t_par0
        print(
            f"Forecast Parallel ({n_series:,} series): {t_par:7.2f}s  "
            f"(speedup vs est. serial: {est_ser_full / max(t_par, 1e-6):.2f}x)",
            flush=True,
        )

        # 3c. Post-processing micro-benchmark on full 2,000 series
        t_post0 = time.perf_counter()
        _assemble_selected_forecasts_df(
            aggregated_df=agg_df,
            all_forecasts_df=run_out.all_forecasts_df,
            series_best_models=run_out.series_best_models,
            series_selected_models=run_out.series_selected_models,
        )
        _build_workbench_df(
            aggregated_df=agg_df,
            all_forecasts_df=run_out.all_forecasts_df,
            series_best_models=run_out.series_best_models,
            series_selected_models=run_out.series_selected_models,
            series_eligibility_status=run_out.series_eligibility_status,
        )
        t_post = time.perf_counter() - t_post0
        print(f"Post-process ({n_series:,} series):     {t_post:7.2f}s", flush=True)

        # 4. Excel Export
        t_exp0 = time.perf_counter()
        xlsx_bytes = generate_excel_report(raw_df, agg_df, run_out)
        t_exp = time.perf_counter() - t_exp0

        peak_mb = _get_peak_rss_mb()

    print(f"Export 5-Sheet Excel ({len(xlsx_bytes)/(1024*1024):.1f} MB):  {t_exp:7.2f}s", flush=True)
    print(f"Peak Parent RSS Memory:          {peak_mb:7.1f} MB", flush=True)


def run_big_csv_benchmark(csv_path: Path, max_forecast_series: int = 200) -> None:
    """Run full load -> detect -> validate -> aggregate -> forecast -> save -> export on 20MB CSV."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    size_mb = csv_path.stat().st_size / (1024 * 1024)
    print(f"Forecastr 20MB CSV Benchmark | {csv_path} ({size_mb:.2f} MB)", flush=True)
    print(f"CPU cores={os.cpu_count()} | Default parallel workers={resolve_worker_count()}", flush=True)
    print("-" * 72, flush=True)

    t_up0 = time.perf_counter()
    t0 = time.perf_counter()
    raw_cols, detected, date_fmt = detect_csv_schema_from_sample(csv_path, sample_rows=2000)
    t_detect = time.perf_counter() - t0

    usecols = list(dict.fromkeys(c for c in detected.values() if c))
    dtype_map = {
        c: "string"
        for k in ("date", "product_id", "product_desc", "location_id")
        if (c := detected.get(k))
    }
    t0 = time.perf_counter()
    raw_df = load_uploaded_file(csv_path, usecols=usecols, dtype=dtype_map)
    t_read = time.perf_counter() - t0

    mapping = {
        "Date": detected["date"],
        "Product ID": detected["product_id"],
        "Product Description": detected["product_desc"],
        "Location ID": detected["location_id"],
        "Actual Sales Quantity": detected["quantity"],
    }
    t0 = time.perf_counter()
    mapped_df = apply_column_mapping(raw_df, mapping, date_format=date_fmt)
    t_map = time.perf_counter() - t0

    t0 = time.perf_counter()
    val_res = validate_mapped_data(mapped_df, frequency="Weekly")
    t_val = time.perf_counter() - t0

    t0 = time.perf_counter()
    agg_df = aggregate_by_granularity(val_res.cleaned_df, granularity="Weekly")
    t_agg = time.perf_counter() - t0
    t_upload_total = time.perf_counter() - t_up0

    n_series_total = agg_df["Series Key"].nunique()
    print(f"Rows loaded: {len(raw_df):,} | Aggregated rows: {len(agg_df):,} | Series: {n_series_total:,}", flush=True)
    print(f"  detect_columns (sample):     {t_detect:7.3f}s", flush=True)
    print(f"  file_read (pyarrow/usecols): {t_read:7.3f}s", flush=True)
    print(f"  apply_column_mapping:        {t_map:7.3f}s", flush=True)
    print(f"  validate_mapped_data:        {t_val:7.3f}s", flush=True)
    print(f"  aggregate_by_granularity:    {t_agg:7.3f}s", flush=True)
    print(f"  TOTAL upload+validate+agg:   {t_upload_total:7.3f}s", flush=True)

    # Forecast benchmark (serial 50 series vs parallel subset & full)
    params = ModelParameters(seasonal_period=52)
    bt_cfg = BacktestConfig(strategy="expanding", n_splits=2, primary_metric="WAPE")
    subset_keys = sorted(agg_df["Series Key"].astype(str).unique())[:max_forecast_series]
    sub_df = agg_df[agg_df["Series Key"].astype(str).isin(subset_keys)].copy()

    sub50_keys = subset_keys[:50]
    sub50_df = agg_df[agg_df["Series Key"].astype(str).isin(sub50_keys)].copy()

    t0 = time.perf_counter()
    run_forecast_pipeline(
        aggregated_df=sub50_df,
        frequency="Weekly",
        horizon=12,
        selected_models=list(MODEL_NAMES),
        auto_compare=True,
        params=params,
        backtest_config=bt_cfg,
        max_workers=1,
    )
    t_fc_ser_50 = time.perf_counter() - t0

    workers = resolve_worker_count()
    pool = _get_or_create_pool(workers)
    for fut in [pool.submit(int, 0) for _ in range(workers)]:
        fut.result()

    t0 = time.perf_counter()
    run_out_50 = run_forecast_pipeline(
        aggregated_df=sub50_df,
        frequency="Weekly",
        horizon=12,
        selected_models=list(MODEL_NAMES),
        auto_compare=True,
        params=params,
        backtest_config=bt_cfg,
        max_workers=workers,
    )
    t_fc_par_50 = time.perf_counter() - t0

    t0 = time.perf_counter()
    run_out = run_forecast_pipeline(
        aggregated_df=sub_df,
        frequency="Weekly",
        horizon=12,
        selected_models=list(MODEL_NAMES),
        auto_compare=True,
        params=params,
        backtest_config=bt_cfg,
        max_workers=workers,
    )
    t_fc_par_sub = time.perf_counter() - t0

    print(f"Forecast Serial (50 series, 9 models):     {t_fc_ser_50:7.3f}s", flush=True)
    print(
        f"Forecast Parallel (50 series, {workers}w):       {t_fc_par_50:7.3f}s "
        f"({t_fc_ser_50 / max(t_fc_par_50, 1e-6):.2f}x)",
        flush=True,
    )
    print(f"Forecast Parallel ({len(subset_keys)} series, {workers}w):    {t_fc_par_sub:7.3f}s", flush=True)

    with tempfile.TemporaryDirectory() as tmpdir:
        db = ForecastDatabase(Path(tmpdir) / "bench.db")
        try:
            t0 = time.perf_counter()
            db.save_forecast_run(
                run_id=run_out.run_id,
                frequency=run_out.frequency,
                horizon=run_out.horizon,
                primary_metric=run_out.primary_metric,
                config={"max_forecast_series": len(subset_keys)},
                summary={"series_count": len(run_out.series_best_models)},
                comparison_df=run_out.comparison_df,
                forecast_df=run_out.selected_forecasts_df,
                all_forecasts_df=run_out.all_forecasts_df,
            )
            t_save = time.perf_counter() - t0
        finally:
            db.close()

    t0 = time.perf_counter()
    xlsx_bytes = generate_excel_report(raw_df, agg_df, run_out)
    t_export = time.perf_counter() - t0

    peak_mb = _get_peak_rss_mb()
    print(f"SQLite save ({len(subset_keys)} series):              {t_save:7.3f}s", flush=True)
    print(f"Excel 5-sheet export ({len(xlsx_bytes)/1024:.0f} KB):     {t_export:7.3f}s", flush=True)
    print(f"Peak Parent RSS Memory:                    {peak_mb:7.1f} MB", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Benchmark Forecastr CPU throughput")
    parser.add_argument("--series", type=int, default=2000)
    parser.add_argument("--weeks", type=int, default=104)
    parser.add_argument("--serial-subset", type=int, default=100)
    parser.add_argument("--big-csv", type=str, default="", help="Path to 20MB synthetic CSV")
    parser.add_argument("--max-forecast-series", type=int, default=200)
    args = parser.parse_args()
    if args.big_csv:
        run_big_csv_benchmark(Path(args.big_csv), max_forecast_series=args.max_forecast_series)
    else:
        run_benchmark(args.series, args.weeks, args.serial_subset)
