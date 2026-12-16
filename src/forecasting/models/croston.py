"""Croston's Method (and SBA variant) for intermittent demand forecasting."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import numpy as np
import pandas as pd

from src.forecasting.base import BaseForecaster, ForecastResult, diagnose_series


class CrostonForecaster(BaseForecaster):
    name = "Croston's Method"
    description = "Intermittent demand method separately smoothing demand size and inter-arrival interval."
    supports_intervals = False

    def validate_eligibility(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        ok, msg = super().validate_eligibility(series, horizon, params)
        if not ok:
            return False, msg

        cfg = params or {}
        alpha = float(cfg.get("alpha", 0.1))
        require_intermittent = bool(cfg.get("require_intermittent", True))

        if not (0.0 < alpha < 1.0):
            return False, f"Croston smoothing alpha must be strictly between 0 and 1 (received {alpha})."

        diag = diagnose_series(series)
        if diag.all_zeros:
            return False, "All historical demand values are zero; Croston's Method requires positive demand events."
        if diag.nonzero_count < 2:
            return (
                False,
                f"Insufficient non-zero demand events: Croston's Method requires at least 2 positive periods, got {diag.nonzero_count}.",
            )
        if require_intermittent and diag.zero_ratio < 0.10:
            return (
                False,
                f"Demand is continuous ({diag.zero_ratio:.0%} zero periods); Croston's Method is intended for intermittent demand (>= 10% zeros).",
            )
        if np.any(np.asarray(series, dtype=float) < 0):
            return False, "Croston's Method requires non-negative demand values."

        return True, ""

    def fit_predict(
        self,
        series: pd.Series,
        horizon: int,
        params: Optional[Dict[str, Any]] = None,
    ) -> ForecastResult:
        cfg = params or {}
        alpha = float(cfg.get("alpha", 0.1))
        variant = str(cfg.get("variant", "standard")).lower()

        ok, msg = self.validate_eligibility(series, horizon, cfg)
        if not ok:
            return ForecastResult(
                model_name=self.name,
                forecast=np.array([]),
                status="Inapplicable",
                reason=msg,
                params_used={"alpha": alpha, "variant": variant},
            )

        y = np.asarray(series, dtype=float)
        n = len(y)
        nz_indices = np.where(y > 0)[0]
        first_nz = int(nz_indices[0])

        z = float(y[first_nz])
        p = float(first_nz + 1)
        q = 1
        fitted = np.full(n, np.nan, dtype=float)

        bias_factor = (1.0 - alpha / 2.0) if variant == "sba" else 1.0
        fitted[first_nz] = bias_factor * (z / p)

        for t in range(first_nz + 1, n):
            fitted[t] = bias_factor * (z / p)
            if y[t] > 0:
                z = alpha * y[t] + (1.0 - alpha) * z
                p = alpha * q + (1.0 - alpha) * p
                q = 1
            else:
                q += 1

        rate = max(bias_factor * (z / p), 0.0)
        forecast = np.full(horizon, rate, dtype=float)

        return ForecastResult(
            model_name=self.name,
            forecast=forecast,
            lower_bound=None,
            upper_bound=None,
            fitted_values=fitted,
            status="Valid",
            params_used={
                "alpha": alpha,
                "variant": variant,
                "final_demand_size": round(z, 4),
                "final_interval": round(p, 4),
            },
        )
