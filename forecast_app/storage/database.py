"""SQLite storage for forecast configurations, model comparison results, and forecast history."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

import pandas as pd

from forecast_app.config import DEFAULT_DB_PATH
from forecast_app.utils.timing import timed


class ForecastDatabase:
    """Manages SQLite persistence for configurations and forecast runs."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn: Optional[sqlite3.Connection] = None
        self._initialize_schema()

    def _get_connection(self) -> sqlite3.Connection:
        if self._conn is None:
            conn = sqlite3.connect(self.db_path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA temp_store=MEMORY;")
            conn.execute("PRAGMA cache_size=-32768;")
            self._conn = conn
        return self._conn

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self._get_connection()
            with conn:
                yield conn

    def close(self) -> None:
        """Close the reusable database connection (if open)."""
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                finally:
                    self._conn = None

    def _initialize_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS saved_configs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    config_name TEXT UNIQUE NOT NULL,
                    updated_at TEXT NOT NULL,
                    config_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS forecast_runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    frequency TEXT NOT NULL,
                    horizon INTEGER NOT NULL,
                    primary_metric TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    summary_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS model_comparisons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    series_key TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    location_id TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    mae REAL,
                    rmse REAL,
                    wape REAL,
                    mape REAL,
                    forecast_bias REAL,
                    forecast_accuracy_pct REAL,
                    model_status TEXT NOT NULL,
                    rank INTEGER,
                    is_best INTEGER NOT NULL DEFAULT 0,
                    is_selected INTEGER NOT NULL DEFAULT 0,
                    selection_status TEXT,
                    parameters_json TEXT,
                    FOREIGN KEY (run_id) REFERENCES forecast_runs(run_id)
                );

                CREATE TABLE IF NOT EXISTS model_override_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    changed_at TEXT NOT NULL,
                    series_key TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    location_id TEXT NOT NULL,
                    best_fit_model TEXT NOT NULL,
                    previous_model TEXT NOT NULL,
                    new_model TEXT NOT NULL,
                    override_reason TEXT,
                    FOREIGN KEY (run_id) REFERENCES forecast_runs(run_id)
                );

                CREATE TABLE IF NOT EXISTS forecast_outputs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    series_key TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    location_id TEXT NOT NULL,
                    period_date TEXT NOT NULL,
                    record_type TEXT NOT NULL,
                    actual_value REAL,
                    forecast_value REAL,
                    lower_bound REAL,
                    upper_bound REAL,
                    model_name TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES forecast_runs(run_id)
                );

                CREATE TABLE IF NOT EXISTS candidate_forecasts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    series_key TEXT NOT NULL,
                    product_id TEXT NOT NULL,
                    location_id TEXT NOT NULL,
                    period_date TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    forecast_value REAL,
                    FOREIGN KEY (run_id) REFERENCES forecast_runs(run_id)
                );

                CREATE TABLE IF NOT EXISTS mapping_memory (
                    signature TEXT PRIMARY KEY,
                    mapping_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    used_count INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS learned_aliases (
                    normalized_header TEXT NOT NULL,
                    field_name TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    hit_count INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY (normalized_header, field_name)
                );
                """
            )
            # Safe additive migrations for existing DB files
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(model_comparisons)").fetchall()
            }
            if "selection_status" not in existing_cols:
                conn.execute("ALTER TABLE model_comparisons ADD COLUMN selection_status TEXT")
            if "parameters_json" not in existing_cols:
                conn.execute("ALTER TABLE model_comparisons ADD COLUMN parameters_json TEXT")
            conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_mc_run_id ON model_comparisons(run_id);
                CREATE INDEX IF NOT EXISTS idx_mc_run_series ON model_comparisons(run_id, series_key);
                CREATE INDEX IF NOT EXISTS idx_fo_run_id ON forecast_outputs(run_id);
                CREATE INDEX IF NOT EXISTS idx_fo_run_series ON forecast_outputs(run_id, series_key);
                CREATE INDEX IF NOT EXISTS idx_cf_run_id ON candidate_forecasts(run_id);
                CREATE INDEX IF NOT EXISTS idx_cf_run_series ON candidate_forecasts(run_id, series_key);
                CREATE INDEX IF NOT EXISTS idx_moa_run_id ON model_override_audit(run_id);
                CREATE INDEX IF NOT EXISTS idx_moa_run_series ON model_override_audit(run_id, series_key);
                """
            )

    def save_config(self, config_name: str, config: Dict[str, Any]) -> None:
        """Save or update a named forecast configuration."""
        now = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(config, default=str)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO saved_configs (config_name, updated_at, config_json)
                VALUES (?, ?, ?)
                ON CONFLICT(config_name) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    config_json = excluded.config_json
                """,
                (config_name, now, payload),
            )

    def load_config(self, config_name: str) -> Optional[Dict[str, Any]]:
        """Load a named configuration if it exists."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT config_json FROM saved_configs WHERE config_name = ?",
                (config_name,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row["config_json"])

    def list_configs(self) -> List[Dict[str, str]]:
        """List saved configuration names and timestamps."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT config_name, updated_at FROM saved_configs ORDER BY updated_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def save_forecast_run(
        self,
        run_id: str,
        frequency: str,
        horizon: int,
        primary_metric: str,
        config: Dict[str, Any],
        summary: Dict[str, Any],
        comparison_df: pd.DataFrame,
        forecast_df: pd.DataFrame,
        all_forecasts_df: Optional[pd.DataFrame] = None,
    ) -> None:
        """Persist a complete immutable forecast snapshot, model comparisons, and forecast series."""
        with timed("save_forecast_run"):
            self._save_forecast_run_impl(
                run_id=run_id,
                frequency=frequency,
                horizon=horizon,
                primary_metric=primary_metric,
                config=config,
                summary=summary,
                comparison_df=comparison_df,
                forecast_df=forecast_df,
                all_forecasts_df=all_forecasts_df,
            )

    def _save_forecast_run_impl(
        self,
        run_id: str,
        frequency: str,
        horizon: int,
        primary_metric: str,
        config: Dict[str, Any],
        summary: Dict[str, Any],
        comparison_df: pd.DataFrame,
        forecast_df: pd.DataFrame,
        all_forecasts_df: Optional[pd.DataFrame] = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO forecast_runs
                (run_id, created_at, frequency, horizon, primary_metric, config_json, summary_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    now,
                    frequency,
                    int(horizon),
                    primary_metric,
                    json.dumps(config, default=str),
                    json.dumps(summary, default=str),
                ),
            )

            conn.execute("DELETE FROM model_comparisons WHERE run_id = ?", (run_id,))
            conn.execute("DELETE FROM forecast_outputs WHERE run_id = ?", (run_id,))
            conn.execute("DELETE FROM candidate_forecasts WHERE run_id = ?", (run_id,))

            if not comparison_df.empty:
                comp_rows = [
                    (
                        run_id,
                        str(sk),
                        str(pid),
                        str(lid),
                        str(mn),
                        _none_if_na(mae),
                        _none_if_na(rmse),
                        _none_if_na(wape),
                        _none_if_na(mape),
                        _none_if_na(bias),
                        _none_if_na(acc),
                        str(status),
                        int(rk) if pd.notna(rk) else None,
                        1 if bool(ib) else 0,
                        1 if bool(isel) else 0,
                        str(sstat),
                        str(pjson),
                    )
                    for sk, pid, lid, mn, mae, rmse, wape, mape, bias, acc, status, rk, ib, isel, sstat, pjson in zip(
                        comparison_df["Series Key"] if "Series Key" in comparison_df.columns else [""] * len(comparison_df),
                        comparison_df["Product ID"] if "Product ID" in comparison_df.columns else [""] * len(comparison_df),
                        comparison_df["Location ID"] if "Location ID" in comparison_df.columns else [""] * len(comparison_df),
                        comparison_df["Model Name"] if "Model Name" in comparison_df.columns else [""] * len(comparison_df),
                        comparison_df["MAE"] if "MAE" in comparison_df.columns else [None] * len(comparison_df),
                        comparison_df["RMSE"] if "RMSE" in comparison_df.columns else [None] * len(comparison_df),
                        comparison_df["WAPE"] if "WAPE" in comparison_df.columns else [None] * len(comparison_df),
                        comparison_df["MAPE"] if "MAPE" in comparison_df.columns else [None] * len(comparison_df),
                        comparison_df["Forecast Bias"] if "Forecast Bias" in comparison_df.columns else [None] * len(comparison_df),
                        comparison_df["Forecast Accuracy %"] if "Forecast Accuracy %" in comparison_df.columns else [None] * len(comparison_df),
                        comparison_df["Model Status"] if "Model Status" in comparison_df.columns else [""] * len(comparison_df),
                        comparison_df["Rank"] if "Rank" in comparison_df.columns else [None] * len(comparison_df),
                        comparison_df["Is Best"] if "Is Best" in comparison_df.columns else [False] * len(comparison_df),
                        comparison_df["Is Selected"] if "Is Selected" in comparison_df.columns else [False] * len(comparison_df),
                        comparison_df["Selection Status"] if "Selection Status" in comparison_df.columns else [""] * len(comparison_df),
                        comparison_df["Parameters"] if "Parameters" in comparison_df.columns else ["{}"] * len(comparison_df),
                    )
                ]
                conn.executemany(
                    """
                    INSERT INTO model_comparisons (
                        run_id, series_key, product_id, location_id, model_name,
                        mae, rmse, wape, mape, forecast_bias, forecast_accuracy_pct,
                        model_status, rank, is_best, is_selected, selection_status, parameters_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    comp_rows,
                )

            if not forecast_df.empty:
                fc_rows = [
                    (
                        run_id,
                        str(sk),
                        str(pid),
                        str(lid),
                        str(per),
                        str(rt),
                        _none_if_na(act),
                        _none_if_na(fc),
                        _none_if_na(lb),
                        _none_if_na(ub),
                        str(mn),
                    )
                    for sk, pid, lid, per, rt, act, fc, lb, ub, mn in zip(
                        forecast_df["Series Key"] if "Series Key" in forecast_df.columns else [""] * len(forecast_df),
                        forecast_df["Product ID"] if "Product ID" in forecast_df.columns else [""] * len(forecast_df),
                        forecast_df["Location ID"] if "Location ID" in forecast_df.columns else [""] * len(forecast_df),
                        forecast_df["Period"] if "Period" in forecast_df.columns else [""] * len(forecast_df),
                        forecast_df["Record Type"] if "Record Type" in forecast_df.columns else ["Forecast"] * len(forecast_df),
                        forecast_df["Actual"] if "Actual" in forecast_df.columns else [None] * len(forecast_df),
                        forecast_df["Forecast"] if "Forecast" in forecast_df.columns else [None] * len(forecast_df),
                        forecast_df["Lower Bound"] if "Lower Bound" in forecast_df.columns else [None] * len(forecast_df),
                        forecast_df["Upper Bound"] if "Upper Bound" in forecast_df.columns else [None] * len(forecast_df),
                        forecast_df["Model Name"] if "Model Name" in forecast_df.columns else [""] * len(forecast_df),
                    )
                ]
                conn.executemany(
                    """
                    INSERT INTO forecast_outputs (
                        run_id, series_key, product_id, location_id, period_date,
                        record_type, actual_value, forecast_value, lower_bound, upper_bound, model_name
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    fc_rows,
                )

            if all_forecasts_df is not None and not all_forecasts_df.empty:
                fc_mask = (
                    (all_forecasts_df["Record Type"].astype(str) == "Forecast")
                    if "Record Type" in all_forecasts_df.columns
                    else pd.Series(True, index=all_forecasts_df.index)
                )
                fc_sub = all_forecasts_df[fc_mask]
                if not fc_sub.empty:
                    cand_rows = [
                        (run_id, str(sk), str(pid), str(lid), str(per), str(mn), _none_if_na(fc))
                        for sk, pid, lid, per, mn, fc in zip(
                            fc_sub["Series Key"] if "Series Key" in fc_sub.columns else [""] * len(fc_sub),
                            fc_sub["Product ID"] if "Product ID" in fc_sub.columns else [""] * len(fc_sub),
                            fc_sub["Location ID"] if "Location ID" in fc_sub.columns else [""] * len(fc_sub),
                            fc_sub["Period"] if "Period" in fc_sub.columns else [""] * len(fc_sub),
                            fc_sub["Model Name"] if "Model Name" in fc_sub.columns else [""] * len(fc_sub),
                            fc_sub["Forecast"] if "Forecast" in fc_sub.columns else [None] * len(fc_sub),
                        )
                    ]
                    conn.executemany(
                        """
                        INSERT INTO candidate_forecasts (
                            run_id, series_key, product_id, location_id, period_date, model_name, forecast_value
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        cand_rows,
                    )

    def load_forecast_snapshot(self, run_id: str) -> Optional[Dict[str, Any]]:
        """Load an immutable saved forecast snapshot by run_id."""
        with self._connect() as conn:
            meta_row = conn.execute(
                """
                SELECT run_id, created_at, frequency, horizon, primary_metric, config_json, summary_json
                FROM forecast_runs
                WHERE run_id = ?
                """,
                (run_id,),
            ).fetchone()
            if meta_row is None:
                return None

            comp_rows = conn.execute(
                """
                SELECT series_key, product_id, location_id, model_name,
                       mae, rmse, wape, mape, forecast_bias, forecast_accuracy_pct,
                       model_status, rank, is_best, is_selected, selection_status, parameters_json
                FROM model_comparisons
                WHERE run_id = ?
                """,
                (run_id,),
            ).fetchall()

            fc_rows = conn.execute(
                """
                SELECT series_key, product_id, location_id, period_date, record_type,
                       actual_value, forecast_value, lower_bound, upper_bound, model_name
                FROM forecast_outputs
                WHERE run_id = ?
                """,
                (run_id,),
            ).fetchall()

            cand_rows = conn.execute(
                """
                SELECT series_key, product_id, location_id, period_date, model_name, forecast_value
                FROM candidate_forecasts
                WHERE run_id = ?
                """,
                (run_id,),
            ).fetchall()

        comp_df = pd.DataFrame(
            [
                {
                    "Series Key": r["series_key"],
                    "Product ID": r["product_id"],
                    "Location ID": r["location_id"],
                    "Model Name": r["model_name"],
                    "MAE": r["mae"],
                    "RMSE": r["rmse"],
                    "WAPE": r["wape"],
                    "MAPE": r["mape"],
                    "Forecast Bias": r["forecast_bias"],
                    "Forecast Accuracy %": r["forecast_accuracy_pct"],
                    "Model Status": r["model_status"],
                    "Rank": r["rank"],
                    "Is Best": bool(r["is_best"]),
                    "Is Selected": bool(r["is_selected"]),
                    "Selection Status": r["selection_status"] or "",
                    "Parameters": r["parameters_json"] or "{}",
                }
                for r in comp_rows
            ]
        )

        fc_df = pd.DataFrame(
            [
                {
                    "Series Key": r["series_key"],
                    "Product ID": r["product_id"],
                    "Location ID": r["location_id"],
                    "Period": r["period_date"],
                    "Record Type": r["record_type"],
                    "Actual": r["actual_value"],
                    "Forecast": r["forecast_value"],
                    "Lower Bound": r["lower_bound"],
                    "Upper Bound": r["upper_bound"],
                    "Model Name": r["model_name"],
                }
                for r in fc_rows
            ]
        )

        cand_df = pd.DataFrame(
            [
                {
                    "Series Key": r["series_key"],
                    "Product ID": r["product_id"],
                    "Location ID": r["location_id"],
                    "Period": r["period_date"],
                    "Model Name": r["model_name"],
                    "Forecast": r["forecast_value"],
                }
                for r in cand_rows
            ]
        )

        return {
            "run_id": meta_row["run_id"],
            "created_at": meta_row["created_at"],
            "frequency": meta_row["frequency"],
            "horizon": meta_row["horizon"],
            "primary_metric": meta_row["primary_metric"],
            "config": json.loads(meta_row["config_json"]),
            "summary": json.loads(meta_row["summary_json"]),
            "comparison_df": comp_df,
            "forecast_df": fc_df,
            "candidate_forecasts_df": cand_df,
        }

    def list_forecast_runs(self, limit: int = 25) -> pd.DataFrame:
        """Return recent forecast run metadata."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT run_id, created_at, frequency, horizon, primary_metric, summary_json
                FROM forecast_runs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        records: List[Dict[str, Any]] = []
        for row in rows:
            summary = json.loads(row["summary_json"])
            records.append(
                {
                    "Run ID": row["run_id"],
                    "Created At (UTC)": row["created_at"],
                    "Frequency": row["frequency"],
                    "Horizon": row["horizon"],
                    "Primary Metric": row["primary_metric"],
                    "Series Count": summary.get("series_count"),
                    "Best Model (Overall)": summary.get("top_model"),
                    "Average WAPE (%)": summary.get("avg_wape"),
                }
            )
        return pd.DataFrame(records)

    def record_manual_override(
        self,
        run_id: str,
        series_key: str,
        product_id: str,
        location_id: str,
        best_fit_model: str,
        previous_model: str,
        new_model: str,
        override_reason: str = "",
    ) -> None:
        """Record a manual model override event in the SQLite audit history."""
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO model_override_audit (
                    run_id, changed_at, series_key, product_id, location_id,
                    best_fit_model, previous_model, new_model, override_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    now,
                    series_key,
                    product_id,
                    location_id,
                    best_fit_model,
                    previous_model,
                    new_model,
                    override_reason.strip(),
                ),
            )

    def list_override_audit(self, run_id: Optional[str] = None, limit: int = 100) -> pd.DataFrame:
        """Return manual model override audit log entries."""
        with self._connect() as conn:
            if run_id:
                rows = conn.execute(
                    """
                    SELECT changed_at, run_id, series_key, product_id, location_id,
                           best_fit_model, previous_model, new_model, override_reason
                    FROM model_override_audit
                    WHERE run_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (run_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT changed_at, run_id, series_key, product_id, location_id,
                           best_fit_model, previous_model, new_model, override_reason
                    FROM model_override_audit
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return pd.DataFrame(
            [
                {
                    "Timestamp (UTC)": r["changed_at"],
                    "Run ID": r["run_id"],
                    "Series Key": r["series_key"],
                    "Product ID": r["product_id"],
                    "Location ID": r["location_id"],
                    "Auto Best Fit": r["best_fit_model"],
                    "Previous Model": r["previous_model"],
                    "Override Model": r["new_model"],
                    "Override Reason": r["override_reason"] or "-",
                }
                for r in rows
            ]
        )

    def get_learned_mapping(self, signature: str) -> Optional[Dict[str, Optional[str]]]:
        """Look up a previously confirmed column mapping by sorted-header SHA-1 signature."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT mapping_json FROM mapping_memory WHERE signature = ?",
                (signature,),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE mapping_memory SET used_count = used_count + 1 WHERE signature = ?",
                (signature,),
            )
        loaded = json.loads(row["mapping_json"])
        return dict(loaded) if isinstance(loaded, dict) else None

    def save_learned_mapping(
        self,
        signature: str,
        mapping: Dict[str, Optional[str]],
    ) -> None:
        """Persist a confirmed column mapping keyed by sorted-header SHA-1 signature."""
        now = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(mapping, sort_keys=True)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO mapping_memory (signature, mapping_json, created_at, used_count)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(signature) DO UPDATE SET
                    mapping_json = excluded.mapping_json,
                    used_count = mapping_memory.used_count + 1
                """,
                (signature, payload, now),
            )

    def get_learned_aliases(self) -> Dict[str, List[str]]:
        """Return learned (normalized_header -> field_name) pairs grouped by canonical field."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT normalized_header, field_name FROM learned_aliases ORDER BY hit_count DESC"
            ).fetchall()
        grouped: Dict[str, List[str]] = {}
        for row in rows:
            grouped.setdefault(str(row["field_name"]), []).append(str(row["normalized_header"]))
        return grouped

    def save_learned_alias(self, normalized_header: str, field_name: str) -> None:
        """Persist a single user-corrected normalized header -> field pair."""
        norm = normalized_header.strip()
        if not norm:
            return
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO learned_aliases (normalized_header, field_name, updated_at, hit_count)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(normalized_header, field_name) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    hit_count = learned_aliases.hit_count + 1
                """,
                (norm, field_name, now),
            )

    def learn_user_mapping(
        self,
        signature: str,
        mapping: Dict[str, Optional[str]],
        normalized_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Persist both the file signature mapping and individual header-to-field learned aliases."""
        now = datetime.now(timezone.utc).isoformat()
        payload = json.dumps(mapping, sort_keys=True)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO mapping_memory (signature, mapping_json, created_at, used_count)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(signature) DO UPDATE SET
                    mapping_json = excluded.mapping_json,
                    used_count = mapping_memory.used_count + 1
                """,
                (signature, payload, now),
            )
            if normalized_headers:
                for field_name, col_name in mapping.items():
                    if not col_name:
                        continue
                    norm_hdr = normalized_headers.get(str(col_name), "").strip()
                    if not norm_hdr:
                        continue
                    conn.execute(
                        """
                        INSERT INTO learned_aliases (normalized_header, field_name, updated_at, hit_count)
                        VALUES (?, ?, ?, 1)
                        ON CONFLICT(normalized_header, field_name) DO UPDATE SET
                            updated_at = excluded.updated_at,
                            hit_count = learned_aliases.hit_count + 1
                        """,
                        (norm_hdr, field_name, now),
                    )


def _none_if_na(value: Any) -> Optional[float]:
    if value is None or pd.isna(value):
        return None
    return float(value)
