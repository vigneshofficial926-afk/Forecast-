"""Cross-platform CPU-parallel execution engine for Forecastr series forecasting.

Pure Python worker module so Windows ``spawn`` workers stay lean and
fast, reuse a single lazily created module-level ``ProcessPoolExecutor``, cap
BLAS/OpenMP threads per worker, and cleanly fall back to serial execution on
small batches or pool failures.
"""

from __future__ import annotations

import atexit
import json
import math
import os
import pickle
import threading
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from dataclasses import replace
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from forecast_app.config import ModelParameters
from forecast_app.evaluation.backtester import (
    BacktestConfig,
    BacktestSummary,
    build_chronological_folds,
    run_series_backtest,
)
from forecast_app.forecasting.base import BaseForecaster, ForecastResult
from forecast_app.forecasting.registry import get_all_forecasters
from forecast_app.forecasting.seasonality import detect_series_seasonal_period

INELIGIBLE_LABEL = "No Eligible Best Fit"
PARALLEL_MIN_SERIES = 8

_POOL_LOCK = threading.Lock()
_POOL: Optional[ProcessPoolExecutor] = None
_POOL_WORKERS: Optional[int] = None

# Per-worker cache of instantiated forecaster objects keyed by model-name tuple
_WORKER_FORECASTERS_CACHE: Dict[Tuple[str, ...], List[BaseForecaster]] = {}

ProgressCallback = Optional[Callable[[int, int], None]]


def resolve_worker_count(max_workers: Optional[int] = None) -> int:
    """Resolve worker count from argument, ``FORECASTR_MAX_WORKERS``, or CPU count."""
    if max_workers is not None:
        return max(1, int(max_workers))

    env_val = os.environ.get("FORECASTR_MAX_WORKERS", "").strip()
    if env_val:
        try:
            parsed = int(env_val)
            if parsed >= 1:
                return parsed
        except ValueError:
            pass

    cpus = os.cpu_count() or 1
    if cpus > 2:
        return cpus - 1
    return max(1, cpus)


def _worker_initializer() -> None:
    """Prevent BLAS/OpenMP oversubscription and silence noisy fitting warnings in workers."""
    warnings.filterwarnings("ignore")
    try:
        from threadpoolctl import threadpool_limits

        threadpool_limits(limits=1)
    except Exception:
        pass


def _get_worker_forecasters(models_to_run: Tuple[str, ...]) -> List[BaseForecaster]:
    cached = _WORKER_FORECASTERS_CACHE.get(models_to_run)
    if cached is None:
        cached = get_all_forecasters(list(models_to_run))
        _WORKER_FORECASTERS_CACHE[models_to_run] = cached
    return cached


def _choose_ranked_best_model(
    comparison_df: pd.DataFrame,
    full_results: Dict[str, ForecastResult],
) -> Optional[str]:
    """Select the highest-ranked backtested model that also produces a valid future forecast."""
    if comparison_df is None or comparison_df.empty:
        return None
    valid = comparison_df[comparison_df["Model Status"] == "Valid"]
    if valid.empty:
        return None
    ranked = valid.sort_values("Rank", na_position="last")
    for m_name in ranked["Model Name"].tolist():
        key = str(m_name)
        res = full_results.get(key)
        if res is not None and res.is_valid:
            return key
    return None


def _compute_selection_status(
    model_name: str,
    backtest_status: str,
    full_status: str,
    best_model: str,
    selected_model: str,
) -> str:
    if backtest_status != "Valid":
        return backtest_status.replace("Skipped - ", "Ineligible — ").replace("Failed - ", "Ineligible — ")
    if full_status != "Valid":
        return full_status.replace("Skipped - ", "Ineligible — ").replace("Failed - ", "Ineligible — ")
    if model_name == selected_model and model_name == best_model:
        return "Best Fit (Auto-Selected)"
    if model_name == selected_model and model_name != best_model:
        return "Manual Override (Selected)"
    if model_name == best_model:
        return "Best Fit (Overridden)"
    return "Eligible"


def _process_one_series(task: Dict[str, Any]) -> Dict[str, Any]:
    """Backtest and fit all candidate models for one independent Product + Location series."""
    idx: int = int(task["idx"])
    s_key: str = str(task["series_key"])
    prod_id: str = str(task["product_id"])
    loc_id: str = str(task["location_id"])
    periods = pd.DatetimeIndex(task["periods"])
    values = np.asarray(task["values"], dtype=float)
    frequency: str = str(task["frequency"])
    horizon: int = int(task["horizon"])
    models_to_run: Tuple[str, ...] = tuple(task["models_to_run"])
    params: ModelParameters = task["params"]
    backtest_config: BacktestConfig = task["backtest_config"]
    override: Optional[str] = task.get("override")

    ts = pd.Series(values, index=periods, name=s_key)
    forecasters = _get_worker_forecasters(models_to_run)

    # Smart skip for series too short to backtest (< 3 periods): skip fitting all models
    if len(ts) < 3:
        bt_summary: BacktestSummary = run_series_backtest(
            series=ts,
            forecasters=forecasters,
            horizon=horizon,
            frequency=frequency,
            params=params,
            config=backtest_config,
            series_key=s_key,
            product_id=prod_id,
            location_id=loc_id,
        )
        comp_df = bt_summary.comparison_df.copy()
        if not comp_df.empty:
            comp_df["Model Rank"] = comp_df["Rank"]
            comp_df["Is Best"] = False
            comp_df["Is Selected"] = False
            comp_df["Full Forecast Status"] = "Skipped - Insufficient History for Backtest"
            comp_df["Parameters"] = "{}"
            comp_df["Selection Status"] = "Ineligible — Insufficient History for Backtest"
        return {
            "idx": idx,
            "series_key": s_key,
            "best_model": INELIGIBLE_LABEL,
            "selected_model": INELIGIBLE_LABEL,
            "eligibility_status": "Ineligible — Insufficient History / Failed Evaluation",
            "message": bt_summary.metric_fallback_note
            or f"No model met backtesting eligibility criteria for {s_key} ({len(ts)} period(s)).",
            "best_parameters": None,
            "comparison_df": comp_df,
            "backtest_predictions_df": bt_summary.backtest_predictions_df,
            "forecast_records": [],
        }

    bt_params = params
    full_params = params
    if getattr(params, "auto_seasonal_period", False) and len(ts) >= 8:
        folds = build_chronological_folds(len(ts), horizon, backtest_config)
        if folds:
            first_train_end = folds[0][1]
            bt_m, _ = detect_series_seasonal_period(
                ts.iloc[:first_train_end],
                default_m=params.seasonal_period,
            )
            bt_params = replace(params, seasonal_period=bt_m)
        full_m, _ = detect_series_seasonal_period(ts, default_m=params.seasonal_period)
        full_params = replace(params, seasonal_period=full_m)

    bt_summary = run_series_backtest(
        series=ts,
        forecasters=forecasters,
        horizon=horizon,
        frequency=frequency,
        params=bt_params,
        config=backtest_config,
        series_key=s_key,
        product_id=prod_id,
        location_id=loc_id,
    )

    full_results: Dict[str, ForecastResult] = {}
    forecast_records: List[Dict[str, Any]] = []
    for forecaster in forecasters:
        res = forecaster.safe_fit_predict(
            series=ts,
            horizon=horizon,
            frequency=frequency,
            params=full_params,
        )
        full_results[forecaster.name] = res
        if res.is_valid and res.forecast is not None:
            params_json = json.dumps(res.parameters_used, default=str)
            fc_idx = pd.DatetimeIndex(res.forecast.index).strftime("%Y-%m-%d")
            fc_vals = res.forecast.to_numpy(dtype=float)
            lb_vals = res.lower_bound.to_numpy(dtype=float) if res.lower_bound is not None else None
            ub_vals = res.upper_bound.to_numpy(dtype=float) if res.upper_bound is not None else None
            for i in range(len(fc_vals)):
                forecast_records.append(
                    {
                        "Series Key": s_key,
                        "Product ID": prod_id,
                        "Location ID": loc_id,
                        "Period": fc_idx[i],
                        "Record Type": "Forecast",
                        "Actual": None,
                        "Forecast": float(fc_vals[i]),
                        "Lower Bound": float(lb_vals[i]) if lb_vals is not None else None,
                        "Upper Bound": float(ub_vals[i]) if ub_vals is not None else None,
                        "Model Name": forecaster.name,
                        "Parameters": params_json,
                    }
                )

    ranked_best = _choose_ranked_best_model(bt_summary.comparison_df, full_results)
    if ranked_best is None:
        best_model = INELIGIBLE_LABEL
        eligibility_status = "Ineligible — Insufficient History / Failed Evaluation"
        message: Optional[str] = (
            bt_summary.metric_fallback_note
            or f"No model met backtesting eligibility criteria for {s_key} ({len(ts)} period(s))."
        )
        best_parameters: Optional[Dict[str, Any]] = None
    else:
        best_model = ranked_best
        eligibility_status = "Eligible"
        best_parameters = full_results[best_model].parameters_used
        message = bt_summary.metric_fallback_note

    if override and full_results.get(override, ForecastResult(model_name="")).is_valid:
        selected_model = override
    else:
        selected_model = best_model

    comp_df = bt_summary.comparison_df.copy()
    if not comp_df.empty:
        comp_df["Model Rank"] = comp_df["Rank"]
        comp_df["Is Best"] = comp_df["Model Name"] == best_model
        comp_df["Is Selected"] = comp_df["Model Name"] == selected_model
        comp_df["Full Forecast Status"] = comp_df["Model Name"].map(
            lambda n: full_results[n].status if n in full_results else "Not Run"
        )
        comp_df["Parameters"] = comp_df["Model Name"].map(
            lambda n: json.dumps(full_results[n].parameters_used, default=str) if n in full_results else "{}"
        )
        comp_df["Selection Status"] = [
            _compute_selection_status(
                model_name=str(m_name),
                backtest_status=str(bt_st),
                full_status=str(full_st),
                best_model=best_model,
                selected_model=selected_model,
            )
            for m_name, bt_st, full_st in zip(
                comp_df["Model Name"],
                comp_df["Model Status"],
                comp_df["Full Forecast Status"],
            )
        ]

    return {
        "idx": idx,
        "series_key": s_key,
        "best_model": best_model,
        "selected_model": selected_model,
        "eligibility_status": eligibility_status,
        "message": message,
        "best_parameters": best_parameters,
        "comparison_df": comp_df,
        "backtest_predictions_df": bt_summary.backtest_predictions_df,
        "forecast_records": forecast_records,
    }


def _process_series_chunk(chunk_payload: Tuple[int, List[Dict[str, Any]]]) -> Tuple[int, List[Dict[str, Any]]]:
    chunk_idx, tasks = chunk_payload
    return chunk_idx, [_process_one_series(task) for task in tasks]


def _get_or_create_pool(worker_count: int) -> ProcessPoolExecutor:
    global _POOL, _POOL_WORKERS
    with _POOL_LOCK:
        if _POOL is not None and _POOL_WORKERS != worker_count:
            try:
                _POOL.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
            _POOL = None
            _POOL_WORKERS = None

        if _POOL is None:
            _POOL = ProcessPoolExecutor(
                max_workers=worker_count,
                initializer=_worker_initializer,
            )
            _POOL_WORKERS = worker_count
        return _POOL


def reset_worker_pool() -> None:
    """Tear down the cached module-level ProcessPoolExecutor cleanly."""
    global _POOL, _POOL_WORKERS
    with _POOL_LOCK:
        if _POOL is not None:
            try:
                _POOL.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
            _POOL = None
            _POOL_WORKERS = None


def shutdown_worker_pool() -> None:
    """Registered via atexit to cleanly terminate worker processes on interpreter exit."""
    global _POOL, _POOL_WORKERS
    with _POOL_LOCK:
        if _POOL is not None:
            try:
                _POOL.shutdown(wait=True, cancel_futures=True)
            except Exception:
                pass
            _POOL = None
            _POOL_WORKERS = None


atexit.register(shutdown_worker_pool)


def _split_into_chunks(tasks: Sequence[Dict[str, Any]], worker_count: int) -> List[Tuple[int, List[Dict[str, Any]]]]:
    n_tasks = len(tasks)
    if n_tasks == 0:
        return []
    # Keep chunks small (~16 series max) on large runs so progress updates stream smoothly
    n_chunks = min(n_tasks, max(worker_count * 4, math.ceil(n_tasks / 16)), 2000)
    n_chunks = max(1, n_chunks)
    chunk_size, remainder = divmod(n_tasks, n_chunks)
    chunks: List[Tuple[int, List[Dict[str, Any]]]] = []
    start = 0
    for c_idx in range(n_chunks):
        end = start + chunk_size + (1 if c_idx < remainder else 0)
        chunks.append((c_idx, list(tasks[start:end])))
        start = end
    return chunks


def execute_series_tasks(
    tasks: List[Dict[str, Any]],
    max_workers: Optional[int] = None,
    progress_callback: ProgressCallback = None,
) -> List[Dict[str, Any]]:
    """
    Execute per-series forecasting tasks either serially (< 8 series or 1 worker)
    or via chunked ProcessPoolExecutor, preserving exact input ordering.
    """
    total = len(tasks)
    if total == 0:
        return []

    worker_count = resolve_worker_count(max_workers)
    if total < PARALLEL_MIN_SERIES or worker_count <= 1:
        results: List[Dict[str, Any]] = []
        for idx, task in enumerate(tasks, start=1):
            results.append(_process_one_series(task))
            if progress_callback is not None:
                progress_callback(idx, total)
        return results

    chunks = _split_into_chunks(tasks, worker_count)
    ordered_results: List[Optional[Dict[str, Any]]] = [None] * total
    done_count = 0
    futures: List[Any] = []

    try:
        pool = _get_or_create_pool(worker_count)
        futures = [pool.submit(_process_series_chunk, chunk) for chunk in chunks]
        for fut in as_completed(futures):
            _, chunk_results = fut.result()
            for res in chunk_results:
                ordered_results[int(res["idx"])] = res
            done_count += len(chunk_results)
            if progress_callback is not None:
                progress_callback(done_count, total)
        return [r for r in ordered_results if r is not None]
    except (BrokenProcessPool, pickle.PicklingError, TypeError, PermissionError, OSError, RuntimeError):
        for fut in futures:
            fut.cancel()
        reset_worker_pool()
        serial_results: List[Dict[str, Any]] = []
        for idx, task in enumerate(tasks, start=1):
            serial_results.append(_process_one_series(task))
            if progress_callback is not None:
                progress_callback(idx, total)
        return serial_results
    except BaseException:
        # Handle cancellation / user interrupts without wedging the shared pool
        for fut in futures:
            fut.cancel()
        reset_worker_pool()
        raise
