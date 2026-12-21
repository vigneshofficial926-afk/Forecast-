"""Lightweight wall-clock timing helper for pipeline profiling."""

from __future__ import annotations

import logging
import os
import time
from contextlib import contextmanager
from typing import Dict, Iterator

logger = logging.getLogger("forecastr.timing")

_TIMINGS: Dict[str, float] = {}


def is_debug_enabled() -> bool:
    return os.environ.get("FORECASTR_DEBUG", "").strip() == "1"


def get_timings() -> Dict[str, float]:
    """Return latest recorded stage wall times (in seconds)."""
    return dict(_TIMINGS)


def record_timing(label: str, elapsed_s: float) -> None:
    _TIMINGS[label] = round(float(elapsed_s), 4)
    if is_debug_enabled():
        print(f"[TIMING] {label}: {elapsed_s:.4f}s", flush=True)


@contextmanager
def timed(label: str) -> Iterator[None]:
    """Context manager measuring wall time (perf_counter) into _TIMINGS and debug output."""
    t0 = time.perf_counter()
    try:
        yield
    finally:
        record_timing(label, time.perf_counter() - t0)
