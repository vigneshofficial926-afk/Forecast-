"""End-to-end multi-series forecasting pipeline coordinating backtesting and future forecasts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.data.aggregator import extract_series, get_pandas_freq
from src.evaluation.backtest import BacktestReport, run_backtest
from src.forecasting.base import ForecastResult
from src.forecasting.registry import get_all_forecasters, merge_model_params, run_models_for_series


@dataclass
class SeriesForecastBundle:
    """All backtest evaluations, future forecasts, and selected model for one Product+Location."""

    product_id: str
    location_id: str
    product_description: str
    history: pd.Series
    future_dates: pd.DatetimeIndex
    backtest: Optional[BacktestReport]
    model_forecasts: Dict[str, ForecastResult]
    best_model: Optional[str]
    selected_model: Optional[str]
    manual_override: bool = False

    @property
    def active_result(self) -> Optional[ForecastResult]:
        if not self.selected_model:
            return None
        return self.model_forecasts.get(self.selected_model)


@dataclass
class ForecastRunOutput:
    """Complete multi-series forecast run result."""

    run_timestamp: str
    frequency: str
    horizon: int
    primary_metric: str
    auto_select_best: bool
    selected_models: List[str]
    model_params: Dict[str, Dict[str, Any]]
    seasonal_period: int
    window_mode: str
    series_bundles: Dict[Tuple[str, str], SeriesForecastBundle] = field(default_factory=dict)

    def get_bundle(self, product_id: str, location_id: str) -> Optional[SeriesForecastBundle]:
        return self.series_bundles.get((product_id, location_id))

    def override_model(self, product_id: str, location_id: str, model_name: str) -> bool:
        bundle = self.get_bundle(product_id, location_id)
        if not bundle:
            return False
        res = bundle.model_forecasts.get(model_name)
        if res and res.is_valid:
            bundle.selected_model = model_name
            bundle.manual_override = (model_name != bundle.best_model)
            return True
        return False

    def build_workbench_df(self) -> pd.DataFrame:
        """Build the interactive Forecast Workbench summary grid."""
        rows = []
        for (prod_id, loc_id), b in self.series_bundles.items():
            hist_total = float(b.history.sum())

            def _model_total(model_name: str) -> Optional[float]:
                res = b.model_forecasts.get(model_name)
                if res and res.is_valid:
                    return round(float(np.sum(res.forecast)), 2)
                return None

            sel_res = b.active_result
            sel_total = round(float(np.sum(sel_res.forecast)), 2) if (sel_res and sel_res.is_valid) else None

            sel_wape = None
            if b.backtest and b.selected_model and b.selected_model in b.backtest.evaluations:
                ev = b.backtest.evaluations[b.selected_model]
                if ev.metrics and ev.metrics.wape is not None:
                    sel_wape = round(ev.metrics.wape * 100.0, 2)

            rows.append(
                {
                    "Product ID": prod_id,
                    "Location ID": loc_id,
                    "Historical Actual": round(hist_total, 2),
                    "Naive Forecast": _model_total("Naive Forecast"),
                    "Moving Average Forecast": _model_total("Simple Moving Average"),
                    "Weighted MA Forecast": _model_total("Weighted Moving Average"),
                    "Exponential Smoothing Forecast": _model_total("Simple Exponential Smoothing"),
                    "Holt Forecast": _model_total("Holt's Linear Trend"),
                    "Holt-Winters Forecast": _model_total("Holt-Winters Exponential Smoothing"),
                    "Linear Regression Forecast": _model_total("Linear Regression"),
                    "Croston Forecast": _model_total("Croston's Method"),
                    "Selected Forecast": sel_total,
                    "Selected Model": b.selected_model or "None",
                    "Best Model": b.best_model or "None",
                    "Selected WAPE (%)": sel_wape,
                }
            )
        return pd.DataFrame(rows)

    def build_future_forecasts_df(self) -> pd.DataFrame:
        """Build long-form future forecast DataFrame across all series."""
        rows = []
        for (prod_id, loc_id), b in self.series_bundles.items():
            sel_res = b.active_result
            if not sel_res or not sel_res.is_valid:
                continue
            for idx, dt in enumerate(b.future_dates):
                rows.append(
                    {
                        "Period": dt.strftime("%Y-%m-%d"),
                        "Product ID": prod_id,
                        "Product Description": b.product_description,
                        "Location ID": loc_id,
                        "Selected Model": b.selected_model,
                        "Best Model": b.best_model or b.selected_model,
                        "Forecast": round(float(sel_res.forecast[idx]), 2),
                        "Lower Bound": (
                            round(float(sel_res.lower_bound[idx]), 2)
                            if sel_res.lower_bound is not None
                            else None
                        ),
                        "Upper Bound": (
                            round(float(sel_res.upper_bound[idx]), 2)
                            if sel_res.upper_bound is not None
                            else None
                        ),
                    }
                )
        return pd.DataFrame(rows)

    def build_all_model_comparison_df(self) -> pd.DataFrame:
        """Combine backtest model comparison tables across all series."""
        frames = []
        for (prod_id, loc_id), b in self.series_bundles.items():
            if not b.backtest:
                continue
            df = b.backtest.to_comparison_dataframe()
            if not df.empty:
                df.insert(0, "Location ID", loc_id)
                df.insert(0, "Product ID", prod_id)
                frames.append(df)
        if not frames:
            return pd.DataFrame()
        combined = pd.concat(frames, ignore_index=True)
        drop_cols = [c for c in combined.columns if c.startswith("_")]
        return combined.drop(columns=drop_cols, errors="ignore")

    def summary_kpis(self) -> Dict[str, Any]:
        """Compute portfolio-level KPIs for the Dashboard."""
        total_actual = sum(float(b.history.sum()) for b in self.series_bundles.values())
        total_forecast = 0.0
        wapes: List[float] = []
        best_model_counts: Dict[str, int] = {}
        period_set = set()

        for b in self.series_bundles.values():
            for dt in b.history.index:
                period_set.add(dt)
            res = b.active_result
            if res and res.is_valid:
                total_forecast += float(np.sum(res.forecast))
            if b.best_model:
                best_model_counts[b.best_model] = best_model_counts.get(b.best_model, 0) + 1
            if b.backtest and b.selected_model and b.selected_model in b.backtest.evaluations:
                ev = b.backtest.evaluations[b.selected_model]
                if ev.metrics and ev.metrics.wape is not None:
                    wapes.append(ev.metrics.wape * 100.0)

        top_model = (
            max(best_model_counts.items(), key=lambda kv: kv[1])[0]
            if best_model_counts
            else None
        )
        avg_wape = float(np.mean(wapes)) if wapes else None

        return {
            "total_actual": total_actual,
            "total_forecast": total_forecast,
            "series_count": len(self.series_bundles),
            "period_count": len(period_set),
            "best_overall_model": top_model,
            "avg_wape": avg_wape,
        }


def compute_future_dates(
    last_period: pd.Timestamp,
    horizon: int,
    frequency: str,
) -> pd.DatetimeIndex:
    """Generate consecutive future period timestamps strictly after last_period."""
    freq_code = get_pandas_freq(frequency)
    # Generate horizon + 1 starting from last_period, then slice [1:]
    full = pd.date_range(start=last_period, periods=horizon + 1, freq=freq_code)
    return full[1:]


def execute_forecast_pipeline(
    aggregated_df: pd.DataFrame,
    series_keys: List[Tuple[str, str]],
    frequency: str,
    horizon: int,
    selected_models: List[str],
    model_params: Dict[str, Dict[str, Any]],
    seasonal_period: int,
    primary_metric: str = "WAPE",
    auto_select_best: bool = True,
    manual_default_model: Optional[str] = None,
    window_mode: str = "expanding",
    rolling_train_window: Optional[int] = None,
    validation_steps: Optional[int] = None,
) -> ForecastRunOutput:
    """Run backtesting + future forecasting across all requested Product + Location series."""
    desc_lookup = (
        aggregated_df.groupby("Product ID")["Product Description"]
        .agg(lambda s: next((str(x) for x in s if str(x).strip()), ""))
        .to_dict()
        if not aggregated_df.empty
        else {}
    )

    run_out = ForecastRunOutput(
        run_timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        frequency=frequency,
        horizon=int(horizon),
        primary_metric=primary_metric,
        auto_select_best=auto_select_best,
        selected_models=list(selected_models),
        model_params=model_params,
        seasonal_period=int(seasonal_period),
        window_mode=window_mode,
    )

    all_registry = get_all_forecasters()
    valid_requested = [m for m in selected_models if m in all_registry]

    for prod_id, loc_id in series_keys:
        series = extract_series(aggregated_df, prod_id, loc_id, frequency=frequency)
        if series.empty:
            continue

        future_dates = compute_future_dates(
            pd.Timestamp(series.index[-1]), horizon=horizon, frequency=frequency
        )

        # 1. Backtesting (strictly out-of-sample, no leakage)
        backtest_report = run_backtest(
            series=series,
            model_names=valid_requested,
            user_params=model_params,
            seasonal_period=seasonal_period,
            primary_metric=primary_metric,
            window_mode=window_mode,
            rolling_train_window=rolling_train_window,
            validation_steps=validation_steps,
        )

        # 2. Full-history future forecast generation for each requested model
        model_forecasts = run_models_for_series(
            series=series,
            horizon=horizon,
            model_names=valid_requested,
            user_params=model_params,
            seasonal_period=seasonal_period,
        )

        # Determine best model from out-of-sample backtest (never in-sample fit)
        best_model = backtest_report.best_model
        # Ensure best_model also produced a valid full-history forecast
        if best_model and not (model_forecasts.get(best_model) and model_forecasts[best_model].is_valid):
            best_model = None

        if not best_model and backtest_report:
            # Pick highest-ranked backtested model that produced a valid full forecast
            for m_name, ev in sorted(
                backtest_report.evaluations.items(),
                key=lambda kv: kv[1].rank if kv[1].rank is not None else 9999,
            ):
                if ev.status == "Valid" and model_forecasts.get(m_name) and model_forecasts[m_name].is_valid:
                    best_model = m_name
                    break

        # Determine active selected model
        chosen_model: Optional[str] = None
        if not auto_select_best and manual_default_model:
            res_manual = model_forecasts.get(manual_default_model)
            if res_manual and res_manual.is_valid:
                chosen_model = manual_default_model

        if chosen_model is None:
            chosen_model = best_model

        # Last-resort fallback if series too short for backtesting (<4 pts)
        if chosen_model is None:
            for m_name in valid_requested:
                res = model_forecasts.get(m_name)
                if res and res.is_valid:
                    chosen_model = m_name
                    break

        bundle = SeriesForecastBundle(
            product_id=prod_id,
            location_id=loc_id,
            product_description=desc_lookup.get(prod_id, ""),
            history=series,
            future_dates=future_dates,
            backtest=backtest_report,
            model_forecasts=model_forecasts,
            best_model=best_model,
            selected_model=chosen_model,
            manual_override=(not auto_select_best and chosen_model != best_model and chosen_model is not None),
        )
        run_out.series_bundles[(prod_id, loc_id)] = bundle

    return run_out
