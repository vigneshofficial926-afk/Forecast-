"""Interactive Plotly visualizations for demand history, backtests, and forecasts."""

from __future__ import annotations

from typing import List, Optional

import pandas as pd
import plotly.graph_objects as go

from forecast_app.config import ACCENT_BLUE, NAVY_PRIMARY, NAVY_SECONDARY, TEAL_ACCENT

PALETTE = [
    NAVY_PRIMARY,
    ACCENT_BLUE,
    TEAL_ACCENT,
    "#D97706",
    "#7C3AED",
    "#DC2626",
    "#059669",
    "#475569",
    "#DB2777",
]


_MAX_TRACE_POINTS = 5_000


def downsample_df(df: pd.DataFrame, max_points: int = _MAX_TRACE_POINTS) -> pd.DataFrame:
    """Uniformly cap trace rows to keep browser Plotly rendering smooth on large series."""
    if df is None or len(df) <= max_points:
        return df
    import numpy as np

    idx = np.linspace(0, len(df) - 1, num=max_points, dtype=int)
    return df.iloc[np.unique(idx)]


def _ensure_dt(series: pd.Series) -> pd.Series:
    return series if pd.api.types.is_datetime64_any_dtype(series) else pd.to_datetime(series)


def _apply_clean_layout(fig: go.Figure, title: str, yaxis_title: str = "Quantity") -> go.Figure:
    fig.update_layout(
        title=dict(
            text=title,
            font=dict(color=NAVY_PRIMARY, size=17),
            x=0.0,
            xanchor="left",
            xref="paper",
            y=0.985,
            yanchor="top",
            yref="container",
        ),
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(color="#1E293B", size=13),
        xaxis=dict(
            title=dict(text="Period", font=dict(size=13)),
            tickfont=dict(size=12),
            automargin=True,
            gridcolor="#E2E8F0",
            linecolor="#CBD5E1",
            showgrid=True,
        ),
        yaxis=dict(
            title=dict(text=yaxis_title, font=dict(size=13)),
            tickfont=dict(size=12),
            automargin=True,
            gridcolor="#E2E8F0",
            linecolor="#CBD5E1",
            showgrid=True,
            zeroline=True,
            zerolinecolor="#CBD5E1",
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.03,
            xanchor="left",
            x=0.0,
            font=dict(size=12),
            tracegroupgap=6,
            bgcolor="rgba(255,255,255,0)",
        ),
        margin=dict(l=56, r=24, t=104, b=48),
        hovermode="x unified",
    )
    return fig


def plot_historical_trend(historical_df: pd.DataFrame, title: str = "Historical Demand Trend") -> go.Figure:
    """Plot aggregated historical actual quantity over time."""
    fig = go.Figure()
    if historical_df is None or historical_df.empty:
        return _apply_clean_layout(fig, title)

    agg = downsample_df(
        historical_df.groupby("Period", as_index=False)["Actual Quantity"]
        .sum()
        .sort_values("Period")
    )
    fig.add_trace(
        go.Scatter(
            x=agg["Period"],
            y=agg["Actual Quantity"],
            mode="lines+markers",
            name="Historical Actuals",
            line=dict(color=NAVY_PRIMARY, width=2.5),
            marker=dict(size=6, color=NAVY_PRIMARY),
        )
    )
    return _apply_clean_layout(fig, title)


def plot_actual_vs_forecast(
    series_df: pd.DataFrame,
    title: str = "Actual Demand vs Statistical Forecast",
) -> go.Figure:
    """
    Plot historical actuals (solid navy line), future forecast (dashed teal/blue line),
    and shaded uncertainty interval where lower/upper bounds exist.
    """
    fig = go.Figure()
    if series_df is None or series_df.empty:
        return _apply_clean_layout(fig, title)

    df = series_df.copy()
    df["Period_dt"] = _ensure_dt(df["Period"])
    df = df.sort_values("Period_dt")

    hist = downsample_df(df[df["Record Type"] == "Historical"])
    fc = downsample_df(df[df["Record Type"] == "Forecast"])

    if not hist.empty:
        fig.add_trace(
            go.Scatter(
                x=hist["Period_dt"],
                y=hist["Actual"],
                mode="lines+markers",
                name="Historical Actuals",
                line=dict(color=NAVY_PRIMARY, width=2.8),
                marker=dict(size=6, symbol="circle", color=NAVY_PRIMARY),
            )
        )

    if not fc.empty:
        has_bounds = fc["Lower Bound"].notna().any() and fc["Upper Bound"].notna().any()
        if has_bounds:
            valid_b = fc.dropna(subset=["Lower Bound", "Upper Bound"])
            fig.add_trace(
                go.Scatter(
                    x=pd.concat([valid_b["Period_dt"], valid_b["Period_dt"].iloc[::-1]]),
                    y=pd.concat([valid_b["Upper Bound"], valid_b["Lower Bound"].iloc[::-1]]),
                    fill="toself",
                    fillcolor="rgba(37, 99, 235, 0.14)",
                    line=dict(color="rgba(255,255,255,0)"),
                    hoverinfo="skip",
                    name="Prediction Interval",
                    showlegend=True,
                )
            )

        # Bridge line from last historical point to first forecast point visually
        if not hist.empty:
            bridge_x = [hist["Period_dt"].iloc[-1]] + list(fc["Period_dt"])
            bridge_y = [hist["Actual"].iloc[-1]] + list(fc["Forecast"])
            fig.add_trace(
                go.Scatter(
                    x=bridge_x,
                    y=bridge_y,
                    mode="lines",
                    line=dict(color=TEAL_ACCENT, width=2.2, dash="dot"),
                    hoverinfo="skip",
                    showlegend=False,
                )
            )

        fig.add_trace(
            go.Scatter(
                x=fc["Period_dt"],
                y=fc["Forecast"],
                mode="lines+markers",
                name=f"Forecast ({fc['Model Name'].iloc[0]})",
                line=dict(color=TEAL_ACCENT, width=2.8, dash="dash"),
                marker=dict(size=7, symbol="diamond", color=TEAL_ACCENT),
            )
        )

    return _apply_clean_layout(fig, title)


def plot_dashboard_actual_vs_forecast(selected_forecasts_df: pd.DataFrame) -> go.Figure:
    """Portfolio-level aggregated Actual vs Selected Forecast over time."""
    fig = go.Figure()
    if selected_forecasts_df is None or selected_forecasts_df.empty:
        return _apply_clean_layout(fig, "Total Actual vs Total Forecast")

    df = selected_forecasts_df.copy()
    df["Period_dt"] = _ensure_dt(df["Period"])

    hist = downsample_df(df[df["Record Type"] == "Historical"].groupby("Period_dt", as_index=False)["Actual"].sum())
    fc = downsample_df(df[df["Record Type"] == "Forecast"].groupby("Period_dt", as_index=False)["Forecast"].sum())

    if not hist.empty:
        fig.add_trace(
            go.Scatter(
                x=hist["Period_dt"],
                y=hist["Actual"],
                mode="lines+markers",
                name="Total Historical Actuals",
                line=dict(color=NAVY_PRIMARY, width=2.8),
                marker=dict(size=6),
            )
        )
    if not fc.empty:
        fig.add_trace(
            go.Scatter(
                x=fc["Period_dt"],
                y=fc["Forecast"],
                mode="lines+markers",
                name="Total Selected Forecast",
                line=dict(color=TEAL_ACCENT, width=2.8, dash="dash"),
                marker=dict(size=7, symbol="diamond"),
            )
        )

    return _apply_clean_layout(fig, "Portfolio Actual vs Forecast")


def plot_algorithm_forecast_comparison(
    historical_df: pd.DataFrame,
    all_forecasts_df: pd.DataFrame,
    series_key: Optional[str] = None,
    models: Optional[List[str]] = None,
) -> go.Figure:
    """Compare forecast trajectories across multiple statistical algorithms."""
    title = f"Forecast Comparison by Algorithm ({series_key})" if series_key else "Total Forecast Comparison by Algorithm"
    fig = go.Figure()

    if historical_df is not None and not historical_df.empty:
        h_df = historical_df if not series_key else historical_df[historical_df["Series Key"] == series_key]
        h_agg = downsample_df(h_df.groupby("Period", as_index=False)["Actual Quantity"].sum().sort_values("Period"))
        fig.add_trace(
            go.Scatter(
                x=h_agg["Period"],
                y=h_agg["Actual Quantity"],
                mode="lines+markers",
                name="Historical Actual",
                line=dict(color=NAVY_PRIMARY, width=3),
                marker=dict(size=5),
            )
        )

    if all_forecasts_df is not None and not all_forecasts_df.empty:
        f_df = all_forecasts_df[all_forecasts_df["Record Type"] == "Forecast"].copy()
        if series_key:
            f_df = f_df[f_df["Series Key"] == series_key]
        if models:
            f_df = f_df[f_df["Model Name"].isin(models)]

        f_df["Period_dt"] = pd.to_datetime(f_df["Period"])
        agg_fc = f_df.groupby(["Model Name", "Period_dt"], as_index=False)["Forecast"].sum()

        for idx, (model_name, grp) in enumerate(agg_fc.groupby("Model Name", sort=True)):
            grp_sorted = grp.sort_values("Period_dt")
            fig.add_trace(
                go.Scatter(
                    x=grp_sorted["Period_dt"],
                    y=grp_sorted["Forecast"],
                    mode="lines+markers",
                    name=model_name,
                    line=dict(color=PALETTE[(idx + 1) % len(PALETTE)], width=2, dash="dash"),
                    marker=dict(size=5),
                )
            )

    return _apply_clean_layout(fig, title)


def plot_accuracy_comparison(
    comparison_df: pd.DataFrame,
    metric: str = "WAPE",
    series_key: Optional[str] = None,
) -> go.Figure:
    """Bar chart comparing model accuracy metric across evaluated algorithms."""
    title = f"Model Accuracy Comparison ({metric})"
    fig = go.Figure()
    if comparison_df is None or comparison_df.empty:
        return _apply_clean_layout(fig, title, yaxis_title=metric)

    df = comparison_df[comparison_df["Model Status"] == "Valid"].copy()
    if series_key:
        df = df[df["Series Key"] == series_key]
    if df.empty or metric not in df.columns:
        return _apply_clean_layout(fig, title, yaxis_title=metric)

    agg = df.groupby("Model Name", as_index=False)[metric].mean().dropna().sort_values(metric)
    colors = [NAVY_PRIMARY if i == 0 else ACCENT_BLUE for i in range(len(agg))]

    fig.add_trace(
        go.Bar(
            x=agg["Model Name"],
            y=agg[metric],
            marker_color=colors,
            text=[f"{v:.2f}" for v in agg[metric]],
            textposition="outside",
            name=metric,
        )
    )
    _apply_clean_layout(fig, title, yaxis_title=metric)
    fig.update_layout(xaxis_title="Forecasting Algorithm", showlegend=False)
    return fig


def plot_actuals_trend_with_ma(
    historical_df: pd.DataFrame,
    ma_window: int = 4,
    title: str = "Historical Sales & Trend Overlay",
) -> go.Figure:
    """Plot total historical sales alongside a rolling trend line."""
    fig = go.Figure()
    if historical_df is None or historical_df.empty:
        return _apply_clean_layout(fig, title)

    agg = historical_df.groupby("Period", as_index=False)["Actual Quantity"].sum().sort_values("Period")
    fig.add_trace(
        go.Scatter(
            x=agg["Period"],
            y=agg["Actual Quantity"],
            mode="lines+markers",
            name="Actual Sales",
            line=dict(color=NAVY_PRIMARY, width=2.5),
            marker=dict(size=6, color=NAVY_PRIMARY),
        )
    )
    if len(agg) >= max(2, ma_window):
        trend = agg["Actual Quantity"].rolling(window=max(2, ma_window), min_periods=1).mean()
        fig.add_trace(
            go.Scatter(
                x=agg["Period"],
                y=trend,
                mode="lines",
                name=f"{ma_window}-Period Moving Trend",
                line=dict(color=TEAL_ACCENT, width=2.2, dash="dash"),
            )
        )
    return _apply_clean_layout(fig, title)


def plot_actuals_by_dimension(
    historical_df: pd.DataFrame,
    dimension: str = "Product ID",
    top_n: int = 8,
    title: Optional[str] = None,
) -> go.Figure:
    """Plot historical sales time series broken down by Product ID or Location ID."""
    chart_title = title or f"Sales Trend by {dimension}"
    fig = go.Figure()
    if historical_df is None or historical_df.empty or dimension not in historical_df.columns:
        return _apply_clean_layout(fig, chart_title)

    totals = historical_df.groupby(dimension)["Actual Quantity"].sum().sort_values(ascending=False)
    top_keys = totals.head(top_n).index.tolist()
    sub = historical_df[historical_df[dimension].isin(top_keys)]
    grouped = sub.groupby([dimension, "Period"], as_index=False)["Actual Quantity"].sum()

    for idx, key in enumerate(top_keys):
        grp = grouped[grouped[dimension] == key].sort_values("Period")
        fig.add_trace(
            go.Scatter(
                x=grp["Period"],
                y=grp["Actual Quantity"],
                mode="lines+markers",
                name=str(key),
                line=dict(color=PALETTE[idx % len(PALETTE)], width=2.2),
                marker=dict(size=5),
            )
        )
    return _apply_clean_layout(fig, chart_title)


def plot_historical_vs_best_fit(
    selected_forecasts_df: pd.DataFrame,
    title: str = "A. Historical Actual vs Best Fit Forecast",
) -> go.Figure:
    """Plot Historical Actuals against Automatic Best Fit Forecast (and Manual Override if present)."""
    fig = go.Figure()
    if selected_forecasts_df is None or selected_forecasts_df.empty:
        return _apply_clean_layout(fig, title)

    df = selected_forecasts_df.copy()
    df["Period_dt"] = _ensure_dt(df["Period"])

    hist = df[df["Record Type"] == "Historical"].groupby("Period_dt", as_index=False)["Actual"].sum().sort_values("Period_dt")
    fc = df[df["Record Type"] == "Forecast"].copy()

    if not hist.empty:
        fig.add_trace(
            go.Scatter(
                x=hist["Period_dt"],
                y=hist["Actual"],
                mode="lines+markers",
                name="Historical Actual",
                line=dict(color=NAVY_PRIMARY, width=2.8),
                marker=dict(size=6),
            )
        )

    if not fc.empty and "Best Fit Forecast" in fc.columns:
        best_agg = fc.groupby("Period_dt", as_index=False)["Best Fit Forecast"].sum().sort_values("Period_dt")
        fig.add_trace(
            go.Scatter(
                x=best_agg["Period_dt"],
                y=best_agg["Best Fit Forecast"],
                mode="lines+markers",
                name="Best Fit Forecast",
                line=dict(color=TEAL_ACCENT, width=2.8, dash="dash"),
                marker=dict(size=7, symbol="diamond"),
            )
        )

        if "Manually Adjusted Forecast" in fc.columns and fc["Manually Adjusted Forecast"].notna().any():
            eff_agg = fc.groupby("Period_dt", as_index=False)["Forecast"].sum().sort_values("Period_dt")
            fig.add_trace(
                go.Scatter(
                    x=eff_agg["Period_dt"],
                    y=eff_agg["Forecast"],
                    mode="lines+markers",
                    name="Active Forecast (With Manual Overrides)",
                    line=dict(color="#D97706", width=2.4, dash="dot"),
                    marker=dict(size=6, symbol="square"),
                )
            )

    return _apply_clean_layout(fig, title)


def plot_future_forecast_trend(
    selected_forecasts_df: pd.DataFrame,
    title: str = "B. Future Forecast Trend",
) -> go.Figure:
    """Plot future forecast horizon trajectory with prediction interval bounds where available."""
    fig = go.Figure()
    if selected_forecasts_df is None or selected_forecasts_df.empty:
        return _apply_clean_layout(fig, title)

    fc = selected_forecasts_df[selected_forecasts_df["Record Type"] == "Forecast"].copy()
    if fc.empty:
        return _apply_clean_layout(fig, title)

    fc["Period_dt"] = pd.to_datetime(fc["Period"])
    agg = (
        fc.groupby("Period_dt", as_index=False)
        .agg(
            Forecast=("Forecast", "sum"),
            Best_Fit=("Best Fit Forecast", "sum"),
            Lower=("Lower Bound", "sum"),
            Upper=("Upper Bound", "sum"),
        )
        .sort_values("Period_dt")
    )

    has_bounds = fc["Lower Bound"].notna().any() and fc["Upper Bound"].notna().any()
    if has_bounds:
        fig.add_trace(
            go.Scatter(
                x=pd.concat([agg["Period_dt"], agg["Period_dt"].iloc[::-1]]),
                y=pd.concat([agg["Upper"], agg["Lower"].iloc[::-1]]),
                fill="toself",
                fillcolor="rgba(37, 99, 235, 0.14)",
                line=dict(color="rgba(255,255,255,0)"),
                hoverinfo="skip",
                name="Uncertainty Interval",
            )
        )

    fig.add_trace(
        go.Scatter(
            x=agg["Period_dt"],
            y=agg["Best_Fit"],
            mode="lines+markers",
            name="Best Fit Forecast",
            line=dict(color=TEAL_ACCENT, width=2.8, dash="dash"),
            marker=dict(size=7, symbol="diamond"),
        )
    )
    if "Manually Adjusted Forecast" in fc.columns and fc["Manually Adjusted Forecast"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=agg["Period_dt"],
                y=agg["Forecast"],
                mode="lines+markers",
                name="Manually Adjusted Forecast",
                line=dict(color="#D97706", width=2.5),
                marker=dict(size=6, symbol="square"),
            )
        )

    return _apply_clean_layout(fig, title)


def plot_best_fit_distribution(
    workbench_df: pd.DataFrame,
    title: str = "D. Product-wise Best Fit Model Distribution",
) -> go.Figure:
    """Plot distribution of Best Fit models across Product + Location demand series."""
    fig = go.Figure()
    if workbench_df is None or workbench_df.empty or "Best Model" not in workbench_df.columns:
        return _apply_clean_layout(fig, title, yaxis_title="Series Count")

    counts = workbench_df["Best Model"].value_counts().reset_index()
    counts.columns = ["Model", "Series Count"]
    colors = [PALETTE[i % len(PALETTE)] for i in range(len(counts))]

    fig.add_trace(
        go.Bar(
            x=counts["Model"],
            y=counts["Series Count"],
            marker_color=colors,
            text=counts["Series Count"],
            textposition="outside",
        )
    )
    _apply_clean_layout(fig, title, yaxis_title="Product-Location Series Count")
    fig.update_layout(xaxis_title="Best Fit Algorithm", showlegend=False)
    return fig
