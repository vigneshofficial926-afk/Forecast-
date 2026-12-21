"""Lightweight wall-clock timing helper for Streamlit reruns and pipeline profiling."""

from __future__ import annotations

import logging
import os
import sys
import time
from contextlib import contextmanager
from typing import Dict, Iterator

logger = logging.getLogger("forecastr.timing")

_TIMINGS: Dict[str, float] = {}


def is_debug_enabled() -> bool:
    return os.environ.get("FORECASTR_DEBUG", "").strip() == "1"


def _in_streamlit_runtime() -> bool:
    if "streamlit" not in sys.modules:
        return False
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        return get_script_run_ctx(suppress_warning=True) is not None
    except Exception:
        return False


def get_timings() -> Dict[str, float]:
    """Return latest recorded stage wall times (in seconds)."""
    if _in_streamlit_runtime():
        try:
            import streamlit as st

            return dict(st.session_state.get("timings", _TIMINGS))
        except Exception:
            pass
    return dict(_TIMINGS)


def record_timing(label: str, elapsed_s: float) -> None:
    _TIMINGS[label] = round(float(elapsed_s), 4)
    if is_debug_enabled():
        print(f"[TIMING] {label}: {elapsed_s:.4f}s", flush=True)
    if _in_streamlit_runtime():
        try:
            import streamlit as st

            timings = st.session_state.setdefault("timings", {})
            timings[label] = round(float(elapsed_s), 4)
        except Exception:
            pass


@contextmanager
def timed(label: str) -> Iterator[None]:
    """Context manager measuring wall time (perf_counter) into console and session_state."""
    t0 = time.perf_counter()
    try:
        yield
    finally:
        record_timing(label, time.perf_counter() - t0)
