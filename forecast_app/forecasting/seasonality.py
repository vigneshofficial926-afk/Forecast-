"""Data-driven seasonal period detection via detrended autocorrelation."""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Iterable, Optional, Tuple

import numpy as np
import pandas as pd

from forecast_app.config import default_seasonal_period


def detect_series_seasonal_period(
    series_or_vals: pd.Series | Iterable[float] | np.ndarray,
    default_m: int = 52,
    min_acf: float = 0.30,
    max_lag: int = 60,
) -> Tuple[int, Optional[float]]:
    """
    Detect dominant seasonal cycle length from detrended autocorrelation.

    Returns ``(period, peak_acf)`` if a statistically significant repeating cycle
    with at least 2 full cycles exists; otherwise returns ``(default_m, None)``.
    """
    vals = np.asarray(series_or_vals, dtype=float)
    vals = vals[np.isfinite(vals)]
    n = len(vals)
    if n < 8 or float(np.std(vals)) < 1e-9:
        return int(default_m), None

    upper_lag = min(int(max_lag), n // 2)
    if upper_lag < 2:
        return int(default_m), None

    # Remove linear trend so trending series don't produce spurious low-lag ACF
    t = np.arange(n, dtype=float)
    slope, intercept = np.polyfit(t, vals, 1)
    residuals = vals - (slope * t + intercept)
    residuals = residuals - float(np.mean(residuals))
    denom = float(np.dot(residuals, residuals))
    if denom <= 1e-12:
        return int(default_m), None

    acfs: Dict[int, float] = {}
    for lag in range(1, upper_lag + 1):
        a = residuals[:-lag]
        c = residuals[lag:]
        lag_denom = float(np.sqrt(np.dot(a, a) * np.dot(c, c)))
        acfs[lag] = float(np.dot(a, c) / lag_denom) if lag_denom > 1e-12 else 0.0

    significance_floor = max(float(min_acf), 0.35, 1.96 / float(np.sqrt(n)))
    local_peaks: list[tuple[int, float]] = []
    for lag in range(2, upper_lag + 1):
        val = acfs[lag]
        if val < significance_floor:
            continue
        left_ok = val > acfs[lag - 1]
        right_ok = lag == upper_lag or val >= acfs[lag + 1]
        if left_ok and right_ok:
            local_peaks.append((lag, val))

    if not local_peaks:
        return int(default_m), None

    best_lag, best_acf = max(local_peaks, key=lambda item: item[1])

    # Prefer the fundamental period over an integer harmonic (e.g. 12 over 24)
    # when the fundamental is also a strong local peak.
    for factor in (2, 3, 4):
        if best_lag % factor == 0:
            sub_lag = best_lag // factor
            if sub_lag >= 2 and any(k == sub_lag and v >= best_acf - 0.06 for k, v in local_peaks):
                best_lag = sub_lag
                best_acf = acfs[sub_lag]
                break

    return int(best_lag), round(float(best_acf), 3)


def detect_dataset_seasonal_period(
    df: Optional[pd.DataFrame],
    frequency: str,
    sample_limit: int = 40,
) -> Dict[str, Any]:
    """Infer representative dataset seasonal period across up to ``sample_limit`` series."""
    fallback = default_seasonal_period(frequency)
    if df is None or df.empty or "Series Key" not in df.columns or "Actual Quantity" not in df.columns:
        return {
            "suggested_period": fallback,
            "default_period": fallback,
            "detected_count": 0,
            "sampled_count": 0,
            "top_acf": None,
        }

    detected: list[tuple[int, float]] = []
    sampled = 0
    for _, grp in df.groupby("Series Key", observed=True, sort=False):
        if sampled >= sample_limit:
            break
        sampled += 1
        ordered = grp.sort_values("Period") if "Period" in grp.columns else grp
        m, acf_val = detect_series_seasonal_period(
            ordered["Actual Quantity"].to_numpy(dtype=float),
            default_m=fallback,
        )
        if acf_val is not None:
            detected.append((m, acf_val))

    if not detected:
        return {
            "suggested_period": fallback,
            "default_period": fallback,
            "detected_count": 0,
            "sampled_count": sampled,
            "top_acf": None,
        }

    # Choose mode weighted slightly by peak ACF confidence
    scores: Counter[int] = Counter()
    max_acf_by_m: Dict[int, float] = {}
    for m, acf_val in detected:
        scores[m] += int(round(acf_val * 1000))
        if m not in max_acf_by_m or acf_val > max_acf_by_m[m]:
            max_acf_by_m[m] = acf_val

    suggested_m = max(scores.items(), key=lambda kv: (kv[1], -kv[0]))[0]
    return {
        "suggested_period": int(suggested_m),
        "default_period": int(fallback),
        "detected_count": len(detected),
        "sampled_count": sampled,
        "top_acf": max_acf_by_m.get(suggested_m),
    }
