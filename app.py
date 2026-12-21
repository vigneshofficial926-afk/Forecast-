"""Main Streamlit entrypoint for Forecastr — 4-stage Demand Planning Application."""

from __future__ import annotations

from typing import Dict

import streamlit as st

from forecast_app.config import APP_TITLE, NAV_PAGES
from forecast_app.storage.database import ForecastDatabase
from forecast_app.ui.pages import (
    render_actuals_analysis,
    render_data_validation,
    render_forecast_configuration,
    render_forecast_results,
)
from forecast_app.ui.sidebar import render_enterprise_sidebar
from forecast_app.ui.styles import apply_enterprise_theme
from forecast_app.utils.timing import get_timings, is_debug_enabled, timed


def _get_database() -> ForecastDatabase:
    if "db" not in st.session_state:
        st.session_state["db"] = ForecastDatabase()
    return st.session_state["db"]


def _compute_stage_maps(db: ForecastDatabase) -> tuple[Dict[str, bool], Dict[str, bool]]:
    agg_df = st.session_state.get("aggregated_df")
    val_res = st.session_state.get("validation_result")
    run_out = st.session_state.get("run_output")

    has_actuals = agg_df is not None and not agg_df.empty
    has_validation = val_res is not None and bool(val_res.is_valid) and val_res.valid_rows > 0
    has_forecast = run_out is not None

    completed_map = {
        "Actuals Analysis": has_actuals,
        "Data Validation": has_validation,
        "Forecast Configuration": has_forecast,
        "Forecast Results": has_forecast,
    }
    unlocked_map = {
        "Actuals Analysis": True,
        "Data Validation": has_actuals,
        "Forecast Configuration": has_validation,
        "Forecast Results": has_forecast,
    }
    return completed_map, unlocked_map


def main() -> None:
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon="📈",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    apply_enterprise_theme()
    db = _get_database()

    completed_map, unlocked_map = _compute_stage_maps(db)
    active_page = render_enterprise_sidebar(
        db=db,
        completed_map=completed_map,
        unlocked_map=unlocked_map,
    )

    with timed(f"page:{active_page}"):
        if active_page == "Actuals Analysis":
            render_actuals_analysis()
        elif active_page == "Data Validation":
            render_data_validation()
        elif active_page == "Forecast Configuration":
            render_forecast_configuration(db)
        elif active_page == "Forecast Results":
            render_forecast_results(db)

    if is_debug_enabled():
        timings = get_timings()
        det_debug = st.session_state.get("column_detection_debug")
        with st.expander("Performance & Detection Debug (FORECASTR_DEBUG=1)", expanded=False):
            if timings:
                st.table([{"Stage": k, "Seconds": f"{v:.4f}s"} for k, v in timings.items()])
            else:
                st.caption("No stage timings recorded yet.")
            if det_debug:
                st.markdown("**Column Detection Trace**")
                st.json(det_debug)


if __name__ == "__main__":
    main()
