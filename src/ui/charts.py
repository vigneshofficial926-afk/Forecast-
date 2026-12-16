"""Interactive Plotly visualizations for demand history, forecasts, and accuracy."""

from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from src.evaluation.backtest import BacktestReport
from src.forecasting.base import ForecastResult

NAVY = "#0F2942"
FORECAST_BLUE = "#0284C7"
BAND_FILL = "rgba(2, 132, 199, 0.14)"
PALETTE = [
    "#0F2942",
    "#0284C7",
    "#0D9488",
    "#D97706",
    "#7C3AED",
    "#DC2626",
    "#059669",
    "#4F46E5",
    "#64748B",
]


def _base_layout(fig: go.Figure, title: str, yaxis_title: str = "Quantity") -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=15, color=NAVY)),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(color="#1E293B", size=12),
        xaxis=dict(
            title="Period",
            gridcolor="#E2E8F0",
            linecolor="#CBD5E1",
            showline=True,
        ),
        yaxis=dict(
            title=yaxis_title,
            gridcolor="#E2E8F0",
            linecolor="#CBD5E1",
            showline=True,
            rangemode="tozero",
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
        ),
        margin=dict(l=40, r=20, t=65, b=40),
        hovermode="x unified",
    )
    return fig


def plot_historical_demand(
    agg_df: pd.DataFrame,
    title: str = "Historical Demand Trend",
) -> go.Figure:
    fig = go.Figure()
    if agg_df.empty:
        return _base_layout(fig, title)

    totals = (
        agg_df.groupby("Period", as_index=False)["Actual Sales Quantity"]
        .sum()
        .sort_values("Period")
    )
    fig.add_trace(
        go.Scatter(
            x=totals["Period"],
            y=totals["Actual Sales Quantity"],
            mode="lines+markers",
            name="Historical Actuals",
            line=dict(color=NAVY, width=2.5),
            marker=dict(size=6, color=NAVY),
        )
    )
    return _base_layout(fig, title)


def plot_actual_vs_forecast(
    history: pd.Series,
    future_dates: pd.DatetimeIndex,
    forecast_result: ForecastResult,
    title: str = "Historical Actuals vs. Future Forecast",
) -> go.Figure:
    fig = go.Figure()

    # Historical Actuals (solid Navy line)
    fig.add_trace(
        go.Scatter(
            x=history.index,
            y=history.values,
            mode="lines+markers",
            name="Historical Actual",
            line=dict(color=NAVY, width=2.5, dash="solid"),
            marker=dict(size=6, color=NAVY, symbol="circle"),
        )
    )

    if forecast_result and forecast_result.is_valid and len(future_dates) > 0:
        # Connect last actual to first forecast visually using a dashed connector + forecast points
        x_conn = [history.index[-1]] + list(future_dates)
        y_conn = [float(history.iloc[-1])] + list(forecast_result.forecast)

        if forecast_result.lower_bound is not None and forecast_result.upper_bound is not None:
            fig.add_trace(
                go.Scatter(
                    x=list(future_dates) + list(future_dates)[::-1],
                    y=list(forecast_result.upper_bound) + list(forecast_result.lower_bound)[::-1],
                    fill="toself",
                    fillcolor=BAND_FILL,
                    line=dict(color="rgba(255,255,255,0)"),
                    hoverinfo="skip",
                    name="95% Prediction Interval",
                )
            )

        fig.add_trace(
            go.Scatter(
                x=x_conn,
                y=y_conn,
                mode="lines+markers",
                name=f"Forecast ({forecast_result.model_name})",
                line=dict(color=FORECAST_BLUE, width=2.5, dash="dash"),
                marker=dict(size=7, color=FORECAST_BLUE, symbol="diamond"),
            )
        )

        # Forecast horizon start boundary line
        fig.add_vline(
            x=history.index[-1],
            line_width=1.2,
            line_dash="dot",
            line_color="#64748B",
        )

    return _base_layout(fig, title)


def plot_portfolio_actual_vs_forecast(
    agg_actuals: pd.Series,
    agg_forecast: pd.Series,
    title: str = "Portfolio Actual vs. Forecast",
) -> go.Figure:
    fig = go.Figure()
    if not agg_actuals.empty:
        fig.add_trace(
            go.Scatter(
                x=agg_actuals.index,
                y=agg_actuals.values,
                mode="lines+markers",
                name="Historical Actuals",
                line=dict(color=NAVY, width=2.5),
                marker=dict(size=6, color=NAVY),
            )
        )
    if not agg_forecast.empty:
        x_vals = list(agg_forecast.index)
        y_vals = list(agg_forecast.values)
        if not agg_actuals.empty:
            x_vals = [agg_actuals.index[-1]] + x_vals
            y_vals = [float(agg_actuals.iloc[-1])] + y_vals
        fig.add_trace(
            go.Scatter(
                x=x_vals,
                y=y_vals,
                mode="lines+markers",
                name="Forecast",
                line=dict(color=FORECAST_BLUE, width=2.5, dash="dash"),
                marker=dict(size=7, color=FORECAST_BLUE, symbol="diamond"),
            )
        )
    return _base_layout(fig, title)


def plot_algorithm_comparison_series(
    history: pd.Series,
    future_dates: pd.DatetimeIndex,
    model_forecasts: Dict[str, ForecastResult],
    title: str = "Forecast Comparison by Algorithm",
) -> go.Figure:
    fig = go.Figure()
    recent = history.iloc[-min(len(history), 24):]
    fig.add_trace(
        go.Scatter(
            x=recent.index,
            y=recent.values,
            mode="lines+markers",
            name="Historical Actual",
            line=dict(color=NAVY, width=2.5),
            marker=dict(size=5, color=NAVY),
        )
    )
    color_idx = 1
    for name, res in model_forecasts.items():
        if not res.is_valid:
            continue
        color = PALETTE[color_idx % len(PALETTE)]
        color_idx += 1
        fig.add_trace(
            go.Scatter(
                x=future_dates,
                y=res.forecast,
                mode="lines+markers",
                name=name,
                line=dict(color=color, width=2, dash="dash"),
                marker=dict(size=5, color=color),
            )
        )
    return _base_layout(fig, title)


def plot_algorithm_totals_bar(
    totals_by_model: Dict[str, float],
    title: str = "Total Forecast Quantity by Algorithm",
) -> go.Figure:
    fig = go.Figure()
    if totals_by_model:
        names = list(totals_by_model.keys())
        vals = list(totals_by_model.values())
        fig.add_trace(
            go.Bar(
                x=names,
                y=vals,
                marker_color=FORECAST_BLUE,
                text=[f"{v:,.1f}" for v in vals],
                textposition="outside",
            )
        )
    fig = _base_layout(fig, title, yaxis_title="Total Forecast Quantity")
    fig.update_layout(xaxis_tickangle=-25)
    return fig


def plot_accuracy_comparison(
    comparison_df: pd.DataFrame,
    metric_col: str = "WAPE (%)",
    title: str = "Model Accuracy Comparison (Lower Error = Better)",
) -> go.Figure:
    fig = go.Figure()
    if comparison_df.empty or metric_col not in comparison_df.columns:
        return _base_layout(fig, title, yaxis_title=metric_col)

    valid = comparison_df.dropna(subset=[metric_col]).copy()
    if valid.empty:
        return _base_layout(fig, title, yaxis_title=metric_col)

    valid = valid.sort_values(metric_col, ascending=True)
    colors = [NAVY if i == 0 else FORECAST_BLUE for i in range(len(valid))]
    fig.add_trace(
        go.Bar(
            x=valid["Model Name"],
            y=valid[metric_col],
            marker_color=colors,
            text=[f"{v:.2f}" for v in valid[metric_col]],
            textposition="outside",
        )
    )
    fig = _base_layout(fig, title, yaxis_title=metric_col)
    fig.update_layout(xaxis_tickangle=-25)
    return fig


def plot_backtest_fit(
    history: pd.Series,
    backtest: BacktestReport,
    model_name: str,
    title: Optional[str] = None,
) -> go.Figure:
    fig = go.Figure()
    ev = backtest.evaluations.get(model_name)
    chart_title = title or f"Out-of-Sample Backtest: {model_name}"

    fig.add_trace(
        go.Scatter(
            x=history.index,
            y=history.values,
            mode="lines+markers",
            name="Actual Demand",
            line=dict(color=NAVY, width=2),
            marker=dict(size=5, color=NAVY),
        )
    )
    if ev and ev.status == "Valid" and len(ev.validation_predictions) > 0:
        fig.add_trace(
            go.Scatter(
                x=ev.validation_dates,
                y=ev.validation_predictions,
                mode="lines+markers",
                name=f"Backtest Prediction ({model_name})",
                line=dict(color="#D97706", width=2.5, dash="dash"),
                marker=dict(size=7, color="#D97706", symbol="x"),
            )
        )
    return _base_layout(fig, chart_title)
