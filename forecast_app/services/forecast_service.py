"""Orchestration service for multi-series backtesting, automatic best-fit selection, and workbench assembly."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import pandas as pd

from forecast_app.config import MODEL_NAMES, ModelParameters
from forecast_app.data.aggregator import extract_series_list
from forecast_app.evaluation.backtester import BacktestConfig
from forecast_app.services.parallel import (
    INELIGIBLE_LABEL,
    _choose_ranked_best_model,
    _compute_selection_status,
    _process_one_series,
    execute_series_tasks,
)
from forecast_app.utils.timing import timed


@dataclass
class ForecastRunOutput:
    """Complete output of a forecast execution across one or more Product + Location series."""

    run_id: str
    created_at: str
    frequency: str
    horizon: int
    primary_metric: str
    auto_compare: bool
    params: ModelParameters
    backtest_config: BacktestConfig
    comparison_df: pd.DataFrame
    all_forecasts_df: pd.DataFrame
    selected_forecasts_df: pd.DataFrame
    workbench_df: pd.DataFrame
    series_best_models: Dict[str, str] = field(default_factory=dict)
    series_selected_models: Dict[str, str] = field(default_factory=dict)
    series_best_parameters: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    series_eligibility_status: Dict[str, str] = field(default_factory=dict)
    series_messages: Dict[str, str] = field(default_factory=dict)
    backtest_predictions_df: pd.DataFrame = field(default_factory=pd.DataFrame)


def _choose_ranked_best_model(
    comparison_df: pd.DataFrame,
    full_results: Dict[str, ForecastResult],
) -> Optional[str]:
    """Select the highest-ranked backtested model that also produces a valid future forecast."""
    if comparison_df is None or comparison_df.empty:
        return None
    ranked = comparison_df[comparison_df["Model Status"] == "Valid"].sort_values("Rank", na_position="last")
    for _, row in ranked.iterrows():
        m_name = str(row["Model Name"])
        res = full_results.get(m_name)
        if res is not None and res.is_valid:
            return m_name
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


def _build_workbench_df(
    aggregated_df: pd.DataFrame,
    all_forecasts_df: pd.DataFrame,
    series_best_models: Dict[str, str],
    series_selected_models: Dict[str, str],
    series_eligibility_status: Dict[str, str],
) -> pd.DataFrame:
    """Build the interactive Forecast Workbench summary grid in O(N) time."""
    if aggregated_df.empty:
        return pd.DataFrame()

    hist_totals = aggregated_df.groupby(["Product ID", "Location ID"], sort=True, observed=True)[
        "Actual Quantity"
    ].sum()

    sum_lookup: Dict[tuple[str, str], float] = {}
    if all_forecasts_df is not None and not all_forecasts_df.empty:
        fc_only = all_forecasts_df[all_forecasts_df["Record Type"] == "Forecast"]
        if not fc_only.empty:
            fc_sums = fc_only.groupby(["Series Key", "Model Name"], sort=False)["Forecast"].sum()
            sum_lookup = {
                (str(sk), str(mn)): round(float(val), 2)
                for (sk, mn), val in fc_sums.items()
                if pd.notna(val)
            }

    rows: List[Dict[str, Any]] = []
    for (prod_id, loc_id), hist_val in hist_totals.items():
        prod_str = str(prod_id)
        loc_str = str(loc_id)
        s_key = f"{prod_str} | {loc_str}"
        best_model = series_best_models.get(s_key, INELIGIBLE_LABEL)
        sel_model = series_selected_models.get(s_key, best_model)
        best_fc = (
            sum_lookup.get((s_key, best_model))
            if best_model not in ("N/A", INELIGIBLE_LABEL)
            else None
        )
        sel_fc = (
            sum_lookup.get((s_key, sel_model))
            if sel_model not in ("N/A", INELIGIBLE_LABEL)
            else None
        )
        is_overridden = sel_model not in ("N/A", INELIGIBLE_LABEL) and sel_model != best_model

        rows.append(
            {
                "Series Key": s_key,
                "Product ID": prod_str,
                "Location ID": loc_str,
                "Historical Actual": round(float(hist_val), 2),
                "Naive Forecast": sum_lookup.get((s_key, "Naive Forecast")),
                "Seasonal Naive Forecast": sum_lookup.get((s_key, "Seasonal Naive Forecast")),
                "Moving Average Forecast": sum_lookup.get((s_key, "Simple Moving Average")),
                "Weighted Moving Average Forecast": sum_lookup.get((s_key, "Weighted Moving Average")),
                "Exponential Smoothing Forecast": sum_lookup.get((s_key, "Simple Exponential Smoothing")),
                "Holt Forecast": sum_lookup.get((s_key, "Holt's Linear Trend")),
                "Holt-Winters Forecast": sum_lookup.get((s_key, "Holt-Winters Exponential Smoothing")),
                "Linear Regression Forecast": sum_lookup.get((s_key, "Linear Regression")),
                "Croston Forecast": sum_lookup.get((s_key, "Croston's Method")),
                "Best Fit Forecast": best_fc,
                "Manually Adjusted Forecast": sel_fc if is_overridden else None,
                "Selected Forecast": sel_fc,
                "Selected Model": sel_model,
                "Best Model": best_model,
                "Eligibility Status": series_eligibility_status.get(s_key, "Eligible"),
            }
        )

    return pd.DataFrame(rows)


def _assemble_selected_forecasts_df(
    aggregated_df: pd.DataFrame,
    all_forecasts_df: pd.DataFrame,
    series_best_models: Dict[str, str],
    series_selected_models: Dict[str, str],
) -> pd.DataFrame:
    """Combine historical actuals, Best Fit Forecast, and Manually Adjusted Forecast in O(N) time."""
    if aggregated_df.empty:
        return pd.DataFrame()

    # Pre-index forecast rows once by (Series Key, Model Name) sorted by Period
    fc_lookup: Dict[tuple[str, str], List[Dict[str, Any]]] = {}
    if all_forecasts_df is not None and not all_forecasts_df.empty:
        fc_only = all_forecasts_df[all_forecasts_df["Record Type"] == "Forecast"]
        if not fc_only.empty:
            fc_sorted = fc_only[
                ["Series Key", "Model Name", "Period", "Forecast", "Lower Bound", "Upper Bound"]
            ].sort_values(["Series Key", "Model Name", "Period"], kind="mergesort")
            for rec in fc_sorted.to_dict("records"):
                key = (str(rec["Series Key"]), str(rec["Model Name"]))
                fc_lookup.setdefault(key, []).append(rec)

    sorted_hist = aggregated_df.sort_values(["Product ID", "Location ID", "Period"], kind="mergesort")
    period_strs = pd.to_datetime(sorted_hist["Period"]).dt.strftime("%Y-%m-%d").tolist()
    actual_vals = [round(float(v), 2) for v in sorted_hist["Actual Quantity"].tolist()]
    prod_vals = [str(v) for v in sorted_hist["Product ID"].tolist()]
    loc_vals = [str(v) for v in sorted_hist["Location ID"].tolist()]

    records: List[Dict[str, Any]] = []
    n_rows = len(sorted_hist)
    i = 0
    while i < n_rows:
        prod_id = prod_vals[i]
        loc_id = loc_vals[i]
        s_key = f"{prod_id} | {loc_id}"
        best_model = series_best_models.get(s_key, INELIGIBLE_LABEL)
        sel_model = series_selected_models.get(s_key, best_model)
        is_overridden = sel_model not in ("N/A", INELIGIBLE_LABEL) and sel_model != best_model

        while i < n_rows and prod_vals[i] == prod_id and loc_vals[i] == loc_id:
            records.append(
                {
                    "Series Key": s_key,
                    "Product ID": prod_id,
                    "Location ID": loc_id,
                    "Period": period_strs[i],
                    "Record Type": "Historical",
                    "Actual": actual_vals[i],
                    "Forecast": None,
                    "Best Fit Forecast": None,
                    "Manually Adjusted Forecast": None,
                    "Lower Bound": None,
                    "Upper Bound": None,
                    "Model Name": sel_model,
                    "Best Fit Model": best_model,
                    "Forecast Source": "Historical Actual",
                }
            )
            i += 1

        if sel_model not in ("N/A", INELIGIBLE_LABEL) and fc_lookup:
            fc_rows = fc_lookup.get((s_key, sel_model), [])
            best_map: Dict[str, float] = {}
            if best_model not in ("N/A", INELIGIBLE_LABEL):
                for br in fc_lookup.get((s_key, best_model), []):
                    if pd.notna(br["Forecast"]):
                        best_map[str(br["Period"])] = round(float(br["Forecast"]), 2)

            for r in fc_rows:
                p_str = str(r["Period"])
                fc_val = round(float(r["Forecast"]), 2) if pd.notna(r["Forecast"]) else None
                best_val = best_map.get(p_str, fc_val if not is_overridden else None)
                lb_raw = r["Lower Bound"]
                ub_raw = r["Upper Bound"]
                records.append(
                    {
                        "Series Key": s_key,
                        "Product ID": prod_id,
                        "Location ID": loc_id,
                        "Period": p_str,
                        "Record Type": "Forecast",
                        "Actual": None,
                        "Forecast": fc_val,
                        "Best Fit Forecast": best_val,
                        "Manually Adjusted Forecast": fc_val if is_overridden else None,
                        "Lower Bound": round(float(lb_raw), 2) if pd.notna(lb_raw) else None,
                        "Upper Bound": round(float(ub_raw), 2) if pd.notna(ub_raw) else None,
                        "Model Name": sel_model,
                        "Best Fit Model": best_model,
                        "Forecast Source": "Manually Adjusted Forecast" if is_overridden else "Best Fit Forecast",
                    }
                )

    return pd.DataFrame(records)


def run_forecast_pipeline(
    aggregated_df: pd.DataFrame,
    frequency: str,
    horizon: int,
    selected_models: List[str],
    auto_compare: bool,
    params: ModelParameters,
    backtest_config: BacktestConfig,
    manual_model_overrides: Optional[Dict[str, str]] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    max_workers: Optional[int] = None,
) -> ForecastRunOutput:
    """
    Execute chronological backtesting and automatic Best Fit selection
    independently for each Product + Location combination.
    """
    run_id = f"run-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    created_at = datetime.now(timezone.utc).isoformat()

    models_to_run = tuple(MODEL_NAMES) if auto_compare else tuple(selected_models or MODEL_NAMES)
    series_list = extract_series_list(aggregated_df)
    manual_overrides = manual_model_overrides or {}

    tasks = [
        {
            "idx": idx,
            "series_key": s_key,
            "product_id": prod_id,
            "location_id": loc_id,
            "periods": ts.index.to_numpy(),
            "values": ts.to_numpy(dtype=float),
            "frequency": frequency,
            "horizon": int(horizon),
            "models_to_run": models_to_run,
            "params": params,
            "backtest_config": backtest_config,
            "override": manual_overrides.get(s_key),
        }
        for idx, (s_key, prod_id, loc_id, ts) in enumerate(series_list)
    ]

    with timed("run_forecast_pipeline"):
        with timed("forecast_backtest_and_fit"):
            results = execute_series_tasks(
                tasks=tasks,
                max_workers=max_workers,
                progress_callback=progress_callback,
            )

        comparison_frames: List[pd.DataFrame] = []
        backtest_pred_frames: List[pd.DataFrame] = []
        all_forecast_records: List[Dict[str, Any]] = []
        series_best_models: Dict[str, str] = {}
        series_selected_models: Dict[str, str] = {}
        series_best_parameters: Dict[str, Dict[str, Any]] = {}
        series_eligibility_status: Dict[str, str] = {}
        series_messages: Dict[str, str] = {}

        for res in results:
            s_key = res["series_key"]
            series_best_models[s_key] = res["best_model"]
            series_selected_models[s_key] = res["selected_model"]
            series_eligibility_status[s_key] = res["eligibility_status"]
            if res["best_parameters"] is not None:
                series_best_parameters[s_key] = res["best_parameters"]
            if res["message"]:
                series_messages[s_key] = res["message"]
            comp_df = res["comparison_df"]
            if comp_df is not None and not comp_df.empty:
                comparison_frames.append(comp_df)
            bt_pred = res["backtest_predictions_df"]
            if bt_pred is not None and not bt_pred.empty:
                backtest_pred_frames.append(bt_pred)
            if res["forecast_records"]:
                all_forecast_records.extend(res["forecast_records"])

        comparison_df = pd.concat(comparison_frames, ignore_index=True) if comparison_frames else pd.DataFrame()
        all_forecasts_df = pd.DataFrame(all_forecast_records)
        backtest_predictions_df = (
            pd.concat(backtest_pred_frames, ignore_index=True) if backtest_pred_frames else pd.DataFrame()
        )
        with timed("forecast_postprocess_workbench"):
            selected_forecasts_df = _assemble_selected_forecasts_df(
                aggregated_df=aggregated_df,
                all_forecasts_df=all_forecasts_df,
                series_best_models=series_best_models,
                series_selected_models=series_selected_models,
            )
            workbench_df = _build_workbench_df(
                aggregated_df=aggregated_df,
                all_forecasts_df=all_forecasts_df,
                series_best_models=series_best_models,
                series_selected_models=series_selected_models,
                series_eligibility_status=series_eligibility_status,
            )

    return ForecastRunOutput(
        run_id=run_id,
        created_at=created_at,
        frequency=frequency,
        horizon=horizon,
        primary_metric=backtest_config.primary_metric,
        auto_compare=auto_compare,
        params=params,
        backtest_config=backtest_config,
        comparison_df=comparison_df,
        all_forecasts_df=all_forecasts_df,
        selected_forecasts_df=selected_forecasts_df,
        workbench_df=workbench_df,
        series_best_models=series_best_models,
        series_selected_models=series_selected_models,
        series_best_parameters=series_best_parameters,
        series_eligibility_status=series_eligibility_status,
        series_messages=series_messages,
        backtest_predictions_df=backtest_predictions_df,
    )


def update_selected_models(
    run_output: ForecastRunOutput,
    aggregated_df: pd.DataFrame,
    new_selections: Dict[str, str],
) -> ForecastRunOutput:
    """Update manually selected models per series without re-running backtests."""
    updated_selections = dict(run_output.series_selected_models)
    updated_selections.update(new_selections)

    comp_df = run_output.comparison_df.copy()
    if not comp_df.empty:
        comp_df["Is Selected"] = comp_df.apply(
            lambda r: r["Model Name"] == updated_selections.get(r["Series Key"], ""),
            axis=1,
        )
        comp_df["Selection Status"] = comp_df.apply(
            lambda r: _compute_selection_status(
                model_name=str(r["Model Name"]),
                backtest_status=str(r["Model Status"]),
                full_status=str(r.get("Full Forecast Status", "Valid")),
                best_model=run_output.series_best_models.get(r["Series Key"], INELIGIBLE_LABEL),
                selected_model=updated_selections.get(r["Series Key"], INELIGIBLE_LABEL),
            ),
            axis=1,
        )

    selected_forecasts_df = _assemble_selected_forecasts_df(
        aggregated_df=aggregated_df,
        all_forecasts_df=run_output.all_forecasts_df,
        series_best_models=run_output.series_best_models,
        series_selected_models=updated_selections,
    )
    workbench_df = _build_workbench_df(
        aggregated_df=aggregated_df,
        all_forecasts_df=run_output.all_forecasts_df,
        series_best_models=run_output.series_best_models,
        series_selected_models=updated_selections,
        series_eligibility_status=run_output.series_eligibility_status,
    )

    return ForecastRunOutput(
        run_id=run_output.run_id,
        created_at=run_output.created_at,
        frequency=run_output.frequency,
        horizon=run_output.horizon,
        primary_metric=run_output.primary_metric,
        auto_compare=run_output.auto_compare,
        params=run_output.params,
        backtest_config=run_output.backtest_config,
        comparison_df=comp_df,
        all_forecasts_df=run_output.all_forecasts_df,
        selected_forecasts_df=selected_forecasts_df,
        workbench_df=workbench_df,
        series_best_models=run_output.series_best_models,
        series_selected_models=updated_selections,
        series_best_parameters=run_output.series_best_parameters,
        series_eligibility_status=run_output.series_eligibility_status,
        series_messages=run_output.series_messages,
        backtest_predictions_df=run_output.backtest_predictions_df,
    )
