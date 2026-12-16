"""SQLite persistence for forecast configurations and forecast run history."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import DB_PATH


class ForecastStore:
    """Manages SQLite storage for configurations and forecast history."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS forecast_configs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    frequency TEXT NOT NULL,
                    horizon INTEGER NOT NULL,
                    primary_metric TEXT NOT NULL,
                    model_params_json TEXT NOT NULL,
                    selected_models_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS forecast_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_timestamp TEXT NOT NULL,
                    frequency TEXT NOT NULL,
                    horizon INTEGER NOT NULL,
                    primary_metric TEXT NOT NULL,
                    series_count INTEGER NOT NULL,
                    total_actual_qty REAL NOT NULL,
                    total_forecast_qty REAL NOT NULL,
                    best_overall_model TEXT,
                    avg_wape REAL,
                    config_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS forecast_series_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER NOT NULL,
                    product_id TEXT NOT NULL,
                    location_id TEXT NOT NULL,
                    selected_model TEXT NOT NULL,
                    best_model TEXT,
                    wape REAL,
                    mae REAL,
                    rmse REAL,
                    forecast_total REAL NOT NULL,
                    results_json TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES forecast_runs(id) ON DELETE CASCADE
                );
                """
            )

    def save_config(
        self,
        name: str,
        frequency: str,
        horizon: int,
        primary_metric: str,
        model_params: Dict[str, Any],
        selected_models: List[str],
    ) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO forecast_configs
                    (name, frequency, horizon, primary_metric, model_params_json, selected_models_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    frequency,
                    int(horizon),
                    primary_metric,
                    json.dumps(model_params),
                    json.dumps(selected_models),
                    now,
                ),
            )
            return int(cur.lastrowid)

    def list_configs(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM forecast_configs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        result = []
        for r in rows:
            item = dict(r)
            item["model_params"] = json.loads(item.pop("model_params_json"))
            item["selected_models"] = json.loads(item.pop("selected_models_json"))
            result.append(item)
        return result

    def save_forecast_run(
        self,
        frequency: str,
        horizon: int,
        primary_metric: str,
        series_count: int,
        total_actual_qty: float,
        total_forecast_qty: float,
        best_overall_model: Optional[str],
        avg_wape: Optional[float],
        config_snapshot: Dict[str, Any],
        series_summaries: List[Dict[str, Any]],
    ) -> int:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO forecast_runs
                    (run_timestamp, frequency, horizon, primary_metric, series_count,
                     total_actual_qty, total_forecast_qty, best_overall_model, avg_wape, config_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    frequency,
                    int(horizon),
                    primary_metric,
                    int(series_count),
                    float(total_actual_qty),
                    float(total_forecast_qty),
                    best_overall_model,
                    float(avg_wape) if avg_wape is not None else None,
                    json.dumps(config_snapshot, default=str),
                ),
            )
            run_id = int(cur.lastrowid)
            for s in series_summaries:
                conn.execute(
                    """
                    INSERT INTO forecast_series_results
                        (run_id, product_id, location_id, selected_model, best_model,
                         wape, mae, rmse, forecast_total, results_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        str(s["product_id"]),
                        str(s["location_id"]),
                        str(s["selected_model"]),
                        s.get("best_model"),
                        s.get("wape"),
                        s.get("mae"),
                        s.get("rmse"),
                        float(s["forecast_total"]),
                        json.dumps(s.get("details", {}), default=str),
                    ),
                )
            return run_id

    def list_forecast_runs(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM forecast_runs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        results = []
        for r in rows:
            item = dict(r)
            item["config"] = json.loads(item.pop("config_json"))
            results.append(item)
        return results
