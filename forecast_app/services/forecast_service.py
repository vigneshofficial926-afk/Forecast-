"""Orchestration service for multi-series backtesting, automatic best-fit selection, and workbench assembly."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd

from forecast_app.config import MODEL_NAMES, ModelParameters
from forecast_app.data.aggregator import extract_series_list
from forecast_app.evaluation.backtester import BacktestConfig, BacktestSummary, run_series_backtest
from forecast_app.forecasting.base import ForecastResult
from forecast_app.forecasting.registry import get_all_forecasters

INELIGIBLE_LABEL = "No Eligible Best Fit"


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
    """Build the interactive Forecast Workbench summary grid per Product + Location."""
    rows: List[Dict[str, Any]] = []
    if aggregated_df.empty:
        return pd.DataFrame()

    for (prod_id, loc_id), grp in aggregated_df.groupby(["Product ID", "Location ID"], sort=True):
        s_key = f"{prod_id} | {loc_id}"
        hist_total = float(grp["Actual Quantity"].sum())
        fc_sub = (
            all_forecasts_df[all_forecasts_df["Series Key"] == s_key]
            if not all_forecasts_df.empty
            else pd.DataFrame()
        )

        def _sum_model(m_name: str) -> Optional[float]:
            if fc_sub.empty:
                return None
            m_rows = fc_sub[(fc_sub["Model Name"] == m_name) & (fc_sub["Record Type"] == "Forecast")]
            if m_rows.empty:
                return None
            return round(float(m_rows["Forecast"].sum()), 2)

        best_model = series_best_models.get(s_key, INELIGIBLE_LABEL)
        sel_model = series_selected_models.get(s_key, best_model)
        best_fc = _sum_model(best_model) if best_model not in ("N/A", INELIGIBLE_LABEL) else None
        sel_fc = _sum_model(sel_model) if sel_model not in ("N/A", INELIGIBLE_LABEL) else None
        is_overridden = sel_model not in ("N/A", INELIGIBLE_LABEL) and sel_model != best_model

        rows.append(
            {
                "Series Key": s_key,
                "Product ID": prod_id,
                "Location ID": loc_id,
                "Historical Actual": round(hist_total, 2),
                "Naive Forecast": _sum_model("Naive Forecast"),
                "Seasonal Naive Forecast": _sum_model("Seasonal Naive Forecast"),
                "Moving Average Forecast": _sum_model("Simple Moving Average"),
                "Weighted Moving Average Forecast": _sum_model("Weighted Moving Average"),
                "Exponential Smoothing Forecast": _sum_model("Simple Exponential Smoothing"),
                "Holt Forecast": _sum_model("Holt's Linear Trend"),
                "Holt-Winters Forecast": _sum_model("Holt-Winters Exponential Smoothing"),
                "Linear Regression Forecast": _sum_model("Linear Regression"),
                "Croston Forecast": _sum_model("Croston's Method"),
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
    """Combine historical actuals, Best Fit Forecast, and Manually Adjusted Forecast per series."""
    records: List[Dict[str, Any]] = []
    if aggregated_df.empty:
        return pd.DataFrame()

    for (prod_id, loc_id), grp in aggregated_df.groupby(["Product ID", "Location ID"], sort=True):
        s_key = f"{prod_id} | {loc_id}"
        best_model = series_best_models.get(s_key, INELIGIBLE_LABEL)
        sel_model = series_selected_models.get(s_key, best_model)
        is_overridden = sel_model not in ("N/A", INELIGIBLE_LABEL) and sel_model != best_model
        grp_sorted = grp.sort_values("Period")

        for _, r in grp_sorted.iterrows():
            records.append(
                {
                    "Series Key": s_key,
                    "Product ID": prod_id,
                    "Location ID": loc_id,
                    "Period": pd.Timestamp(r["Period"]).strftime("%Y-%m-%d"),
                    "Record Type": "Historical",
                    "Actual": round(float(r["Actual Quantity"]), 2),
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

        if sel_model not in ("N/A", INELIGIBLE_LABEL) and not all_forecasts_df.empty:
            fc_rows = all_forecasts_df[
                (all_forecasts_df["Series Key"] == s_key)
                & (all_forecasts_df["Model Name"] == sel_model)
                & (all_forecasts_df["Record Type"] == "Forecast")
            ].sort_values("Period")

            best_map: Dict[str, float] = {}
            if best_model not in ("N/A", INELIGIBLE_LABEL):
                best_rows = all_forecasts_df[
                    (all_forecasts_df["Series Key"] == s_key)
                    & (all_forecasts_df["Model Name"] == best_model)
                    & (all_forecasts_df["Record Type"] == "Forecast")
                ]
                best_map = {
                    str(br["Period"]): round(float(br["Forecast"]), 2)
                    for _, br in best_rows.iterrows()
                    if pd.notna(br["Forecast"])
                }

            for _, r in fc_rows.iterrows():
                p_str = str(r["Period"])
                fc_val = round(float(r["Forecast"]), 2) if pd.notna(r["Forecast"]) else None
                best_val = best_map.get(p_str, fc_val if not is_overridden else None)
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
                        "Lower Bound": round(float(r["Lower Bound"]), 2) if pd.notna(r["Lower Bound"]) else None,
                        "Upper Bound": round(float(r["Upper Bound"]), 2) if pd.notna(r["Upper Bound"]) else None,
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
) -> ForecastRunOutput:
    """
    Execute chronological backtesting and automatic Best Fit selection
    independently for each Product + Location combination.
    """
    run_id = f"run-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    created_at = datetime.now(timezone.utc).isoformat()

    models_to_run = list(MODEL_NAMES) if auto_compare else (selected_models or list(MODEL_NAMES))
    forecasters = get_all_forecasters(models_to_run)

    series_list = extract_series_list(aggregated_df)
    comparison_frames: List[pd.DataFrame] = []
    backtest_pred_frames: List[pd.DataFrame] = []
    all_forecast_records: List[Dict[str, Any]] = []
    series_best_models: Dict[str, str] = {}
    series_selected_models: Dict[str, str] = {}
    series_best_parameters: Dict[str, Dict[str, Any]] = {}
    series_eligibility_status: Dict[str, str] = {}
    series_messages: Dict[str, str] = {}
    manual_overrides = manual_model_overrides or {}

    for s_key, prod_id, loc_id, ts in series_list:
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

        # Fit candidate models on full historical series for future horizon
        full_results: Dict[str, ForecastResult] = {}
        for forecaster in forecasters:
            res = forecaster.safe_fit_predict(
                series=ts,
                horizon=horizon,
                frequency=frequency,
                params=params,
            )
            full_results[forecaster.name] = res
            if res.is_valid and res.forecast is not None:
                for dt, fc_val in res.forecast.items():
                    lb_val = float(res.lower_bound.loc[dt]) if res.lower_bound is not None else None
                    ub_val = float(res.upper_bound.loc[dt]) if res.upper_bound is not None else None
                    all_forecast_records.append(
                        {
                            "Series Key": s_key,
                            "Product ID": prod_id,
                            "Location ID": loc_id,
                            "Period": pd.Timestamp(dt).strftime("%Y-%m-%d"),
                            "Record Type": "Forecast",
                            "Actual": None,
                            "Forecast": float(fc_val),
                            "Lower Bound": lb_val,
                            "Upper Bound": ub_val,
                            "Model Name": forecaster.name,
                            "Parameters": json.dumps(res.parameters_used, default=str),
                        }
                    )

        # Strict backtesting-only Best Fit selection (never select on training fit)
        ranked_best = _choose_ranked_best_model(bt_summary.comparison_df, full_results)
        if ranked_best is None:
            best_model = INELIGIBLE_LABEL
            series_eligibility_status[s_key] = "Ineligible — Insufficient History / Failed Evaluation"
            series_messages[s_key] = (
                bt_summary.metric_fallback_note
                or f"No model met backtesting eligibility criteria for {s_key} ({len(ts)} period(s))."
            )
        else:
            best_model = ranked_best
            series_eligibility_status[s_key] = "Eligible"
            series_best_parameters[s_key] = full_results[best_model].parameters_used
            if bt_summary.metric_fallback_note:
                series_messages[s_key] = bt_summary.metric_fallback_note

        override = manual_overrides.get(s_key)
        if override and full_results.get(override, ForecastResult(model_name="")).is_valid:
            selected_model = override
        else:
            selected_model = best_model

        series_best_models[s_key] = best_model
        series_selected_models[s_key] = selected_model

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
            comp_df["Selection Status"] = comp_df.apply(
                lambda r: _compute_selection_status(
                    model_name=str(r["Model Name"]),
                    backtest_status=str(r["Model Status"]),
                    full_status=str(r["Full Forecast Status"]),
                    best_model=best_model,
                    selected_model=selected_model,
                ),
                axis=1,
            )
            comparison_frames.append(comp_df)

        if not bt_summary.backtest_predictions_df.empty:
            backtest_pred_frames.append(bt_summary.backtest_predictions_df)

    comparison_df = pd.concat(comparison_frames, ignore_index=True) if comparison_frames else pd.DataFrame()
    all_forecasts_df = pd.DataFrame(all_forecast_records)
    backtest_predictions_df = (
        pd.concat(backtest_pred_frames, ignore_index=True) if backtest_pred_frames else pd.DataFrame()
    )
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
