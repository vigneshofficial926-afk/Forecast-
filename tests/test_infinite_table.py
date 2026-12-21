"""Unit and AppTest checks for forecast_app.ui.infinite_table."""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import pytest
from streamlit.proto.WidgetStates_pb2 import WidgetState, WidgetStates
from streamlit.testing.v1 import AppTest

from forecast_app.ui.infinite_table import (
    _render_export_button,
    compute_df_version,
    compute_row_order,
    format_window_records,
    slice_table_window,
)


def _sample_df(n: int = 2_350) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    return pd.DataFrame(
        {
            "Product ID": pd.Categorical([f"P{i % 50:03d}" for i in range(n)]),
            "Location ID": pd.Categorical([f"LOC{i % 5}" for i in range(n)]),
            "Period": pd.date_range("2020-01-05", periods=n, freq="D"),
            "Actual Quantity": np.round(rng.uniform(10.0, 500.0, size=n), 2).astype("float32"),
            "Note": ["Promo" if i % 7 == 0 else "Regular" for i in range(n)],
        }
    )


def _extract_bidi_components(at: AppTest) -> List[Tuple[str, Dict[str, Any]]]:
    """Extract (component_id, parsed_data_payload) tuples from the last AppTest run."""
    found: List[Tuple[str, Dict[str, Any]]] = []
    for msg in getattr(at, "_last_run_msgs", []):
        if msg.WhichOneof("type") == "delta":
            delta = msg.delta
            if delta.WhichOneof("type") == "new_element":
                elem = delta.new_element
                if elem.WhichOneof("type") == "bidi_component":
                    bc = elem.bidi_component
                    payload = json.loads(bc.json) if bc.json else {}
                    found.append((bc.id, payload))
    return found


def _fire_bidi_action(at: AppTest, comp_id: str, action_payload: Dict[str, Any]) -> None:
    """Dispatch a component trigger event into AppTest and rerun."""
    agg_id = f"$$STREAMLIT_INTERNAL_KEY_{comp_id}__events"
    ws: WidgetStates = at._tree.get_widget_states()
    ws.widgets.append(
        WidgetState(
            id=agg_id,
            json_trigger_value=json.dumps(
                [{"event": "action", "value": json.dumps(action_payload)}]
            ),
        )
    )
    at._run(widget_state=ws)


def test_offset_slicing_has_no_duplicates_or_gaps() -> None:
    df = _sample_df(1_320)
    page_size = 500
    seen_indices: list[int] = []
    collected_frames: list[pd.DataFrame] = []

    for start in range(0, len(df), page_size):
        chunk = slice_table_window(df, None, start, start + page_size, max_rows=50_000)
        collected_frames.append(chunk)
        seen_indices.extend(chunk.index.tolist())

    assert len(seen_indices) == len(df)
    assert len(set(seen_indices)) == len(df)
    assert seen_indices == list(range(len(df)))
    reconstructed = pd.concat(collected_frames, axis=0)
    pd.testing.assert_frame_equal(reconstructed, df)


def test_server_side_sort_and_search_match_full_df() -> None:
    df = _sample_df(2_400)
    ver = compute_df_version(df)

    # Search for "Promo" + sort descending by Actual Quantity
    idx_order = compute_row_order(df, ver, sort_col="Actual Quantity", sort_asc=False, search_query="promo")
    got = slice_table_window(df, idx_order, 0, len(idx_order), max_rows=50_000).reset_index(drop=True)

    expected = (
        df[df["Note"] == "Promo"]
        .sort_values("Actual Quantity", ascending=False, kind="mergesort")
        .reset_index(drop=True)
    )
    pd.testing.assert_frame_equal(got, expected)

    # Fast re-slice on first page only matches full sorted head
    head_page = slice_table_window(df, idx_order, 0, 100, max_rows=50_000).reset_index(drop=True)
    pd.testing.assert_frame_equal(head_page, expected.iloc[:100].reset_index(drop=True))


@pytest.mark.parametrize(
    "sort_col,sort_asc",
    [
        ("Num", True),
        ("Num", False),
        ("Txt", True),
        ("Txt", False),
        ("Dt", True),
        ("Dt", False),
    ],
)
def test_sort_ascending_and_descending_with_ties_and_nulls(sort_col: str, sort_asc: bool) -> None:
    df = pd.DataFrame(
        {
            "RowID": list(range(12)),
            "Num": [10.0, 5.0, float("nan"), 10.0, 20.0, 5.0, float("nan"), 10.0, 1.0, 5.0, 20.0, 1.0],
            "Txt": ["beta", "alpha", None, "beta", "gamma", "alpha", np.nan, "beta", "alpha", "gamma", None, "beta"],
            "Dt": pd.to_datetime(
                [
                    "2024-02-01",
                    "2024-01-01",
                    pd.NaT,
                    "2024-02-01",
                    "2024-03-01",
                    "2024-01-01",
                    pd.NaT,
                    "2024-02-01",
                    "2024-01-01",
                    "2024-03-01",
                    pd.NaT,
                    "2024-02-01",
                ]
            ),
        }
    )
    ver = compute_df_version(df)
    idx_order = compute_row_order(df, ver, sort_col=sort_col, sort_asc=sort_asc, search_query="")
    got = slice_table_window(df, idx_order, 0, len(df), max_rows=len(df)).reset_index(drop=True)
    expected = df.sort_values(sort_col, ascending=sort_asc, kind="mergesort", na_position="last").reset_index(drop=True)
    pd.testing.assert_frame_equal(got, expected)


@pytest.mark.parametrize(
    "query,expected_ids",
    [
        ("sku_b", [1, 4]),         # pd.Categorical (case-insensitive)
        ("promo", [0, 3]),         # string/object
        ("42.5", [2]),             # numeric float
        ("-17", [5]),              # negative numeric
        ("2024-03", [1, 5]),       # datetime substring
        ("no_such_value", []),     # empty result
    ],
)
def test_vectorized_search_across_dtypes(query: str, expected_ids: List[int]) -> None:
    df = pd.DataFrame(
        {
            "ID": [0, 1, 2, 3, 4, 5],
            "CatCol": pd.Categorical(["SKU_A", "SKU_B", "SKU_C", "SKU_A", "SKU_B", "SKU_C"]),
            "StrCol": ["Promo Deal", "Standard", "Clearance", "Summer Promo", "Regular", "Baseline"],
            "NumCol": [10.0, 20.0, 42.5, 100.0, 15.0, -17.0],
            "DateCol": pd.to_datetime(
                ["2024-01-05", "2024-03-10", "2024-02-14", "2024-04-01", "2024-05-20", "2024-03-28"]
            ),
        }
    )
    ver = compute_df_version(df)
    idx_order = compute_row_order(df, ver, sort_col=None, sort_asc=True, search_query=query)
    got_ids = slice_table_window(df, idx_order, 0, len(df), max_rows=len(df))["ID"].tolist()
    assert got_ids == expected_ids


def test_compute_df_version_detects_interior_row_change() -> None:
    # Case 1: small frame where single interior row changes while shape/dtypes/first/last match
    df_small_1 = pd.DataFrame({"A": [f"R{i}" for i in range(16)], "Val": list(range(16))})
    df_small_2 = df_small_1.copy()
    df_small_2.loc[8, "Val"] = 99_999
    assert df_small_1.iloc[0].equals(df_small_2.iloc[0])
    assert df_small_1.iloc[-1].equals(df_small_2.iloc[-1])
    assert compute_df_version(df_small_1) != compute_df_version(df_small_2)

    # Case 2: large frame with identical shape, columns, dtypes, iloc[0], iloc[-1], differing interior rows
    n = 2_000
    df_big_1 = pd.DataFrame({"A": [f"R{i}" for i in range(n)], "Val": np.arange(n, dtype=np.int64)})
    df_big_2 = df_big_1.copy()
    df_big_2.iloc[1:-1, 1] = df_big_2.iloc[1:-1, 1] + 7
    assert df_big_1.shape == df_big_2.shape
    assert df_big_1.iloc[0].equals(df_big_2.iloc[0])
    assert df_big_1.iloc[-1].equals(df_big_2.iloc[-1])
    assert compute_df_version(df_big_1) != compute_df_version(df_big_2)


def test_non_string_column_names_formatting_and_sorting() -> None:
    df = pd.DataFrame(
        {
            0: ["b", "a", "a", "c"],
            1: [20.0, 10.0, 5.0, float("nan")],
            2: [100, 200, 300, 400],
        }
    )
    specs, records = format_window_records(df)
    assert [s["name"] for s in specs] == ["0", "1", "2"]
    assert records[3]["cells"][1] == "—"

    ver = compute_df_version(df)
    idx_order = compute_row_order(df, ver, sort_col=1, sort_asc=False, search_query="")
    got = slice_table_window(df, idx_order, 0, len(df), max_rows=len(df)).reset_index(drop=True)
    expected = df.sort_values(1, ascending=False, kind="mergesort", na_position="last").reset_index(drop=True)
    pd.testing.assert_frame_equal(got, expected)

    def _script() -> None:
        import pandas as pd
        from forecast_app.ui.infinite_table import render_infinite_table

        big_int_df = pd.DataFrame(
            {
                0: [f"P{i:04d}" for i in range(1_200)],
                1: list(range(1_200)),
            }
        )
        render_infinite_table(big_int_df, key="t_int", page_size=500, max_rows=50_000)

    at = AppTest.from_function(_script, default_timeout=30).run()
    assert not at.exception
    sort_col_box = next(w for w in at.selectbox if w.key == "t_int__sort_col")
    sort_col_box.set_value("1").run()
    assert not at.exception
    sort_dir_box = next(w for w in at.selectbox if w.key == "t_int__sort_dir")
    sort_dir_box.set_value("Descending").run()
    assert not at.exception
    components = _extract_bidi_components(at)
    assert components
    assert not any("more rows" in b.label for b in at.button)
    _, payload = components[-1]
    assert payload["rows"][0]["cells"][0] == "P1199"


def test_max_rows_cap_and_empty_and_small_df() -> None:
    # 1. Cap at max_rows
    big_df = pd.DataFrame({"ID": np.arange(60_000), "Val": np.arange(60_000, dtype=float)})
    tail_capped = slice_table_window(big_df, None, 49_500, 55_000, max_rows=50_000)
    assert len(tail_capped) == 500
    assert int(tail_capped["ID"].iloc[-1]) == 49_999
    beyond = slice_table_window(big_df, None, 50_000, 50_500, max_rows=50_000)
    assert beyond.empty

    # 2. Empty DataFrame
    empty_df = pd.DataFrame(columns=["ID", "Val"])
    empty_idx = compute_row_order(empty_df, compute_df_version(empty_df), "Val", True, "")
    assert len(empty_idx) == 0
    assert slice_table_window(empty_df, empty_idx, 0, 500).empty

    # 3. Smaller than one page
    small_df = _sample_df(120)
    ver_small = compute_df_version(small_df)
    idx_small = compute_row_order(small_df, ver_small, "Period", True, "")
    one_page = slice_table_window(small_df, idx_small, 0, 500)
    assert len(one_page) == 120


def test_empty_and_small_df_routing_in_streamlit() -> None:
    def _empty_script() -> None:
        import pandas as pd
        from forecast_app.ui.infinite_table import render_infinite_table

        render_infinite_table(pd.DataFrame(columns=["A", "B"]), key="t_empty")

    at_empty = AppTest.from_function(_empty_script, default_timeout=30).run()
    assert not at_empty.exception
    assert any("No rows match." in el.value for el in at_empty.info)

    def _small_script() -> None:
        import pandas as pd
        from forecast_app.ui.infinite_table import render_infinite_table

        df = pd.DataFrame({"A": [f"R{i}" for i in range(250)], "B": list(range(250))})
        render_infinite_table(df, key="t_small", export_df_fn=lambda: df.to_csv(index=False).encode("utf-8"))

    at_small = AppTest.from_function(_small_script, default_timeout=30).run()
    assert not at_small.exception
    assert len(at_small.dataframe) == 1
    assert not any(w.key == "t_small__search_input" for w in at_small.text_input)
    assert not any(w.key == "t_small__sort_col" for w in at_small.selectbox)
    assert not any("more rows" in b.label for b in at_small.button)
    assert any(d.key == "t_small__export_btn" for d in at_small.download_button)


def test_format_window_nan_inf_dates_and_workbench_sticky_pills() -> None:
    wb_df = pd.DataFrame(
        {
            "Product ID": ["P001", "P002"],
            "Location ID": ["S001", "S002"],
            "As Of": pd.to_datetime(["2025-01-05", "2025-01-12"]),
            "Historical Actual": [1234.5, float("nan")],
            "Best Fit Forecast": [float("inf"), 88.2],
            "Manually Adjusted Forecast": [float("-inf"), 90.0],
            "Selected Forecast": [1200.0, 90.0],
            "Selected Model": ["Naive Forecast", "Holt's Linear Trend"],
            "Best Model": ["Naive Forecast", "Naive Forecast"],
            "Eligibility Status": ["Eligible", "Ineligible — Insufficient History"],
            "Col11": [1, 2],
            "Col12": [3, 4],
            "Col13": [5, 6],
        }
    )
    specs, records = format_window_records(wb_df)
    spec_by_name = {s["name"]: s for s in specs}

    assert spec_by_name["Product ID"]["stickyIdx"] == 0
    assert spec_by_name["Location ID"]["stickyIdx"] == 1
    assert spec_by_name["Eligibility Status"]["role"] == "pill_elig"
    assert spec_by_name["Selected Model"]["role"] == "pill_model"
    assert spec_by_name["Selected Forecast"]["role"] == "selected_forecast"
    assert spec_by_name["Manually Adjusted Forecast"]["role"] == "manual_adj"

    # NaN / +Inf / -Inf -> "—", Datetime -> ISO YYYY-MM-DD
    assert records[0]["cells"][2] == "2025-01-05"
    assert records[0]["cells"][4] == "—"
    assert records[0]["cells"][5] == "—"
    assert records[1]["cells"][3] == "—"
    assert records[0]["__meta"]["modelDiffers"] is False
    assert records[1]["__meta"]["modelDiffers"] is True


def test_sort_and_search_reset_rows_loaded_in_streamlit() -> None:
    def _script() -> None:
        import pandas as pd
        import streamlit as st
        from forecast_app.ui.infinite_table import render_infinite_table

        df = st.session_state.get("test_df")
        if df is None:
            df = pd.DataFrame(
                {
                    "Product ID": [f"P{i:04d}" for i in range(1_500)],
                    "Location ID": ["LOC1"] * 1_500,
                    "Val": list(range(1_500)),
                }
            )
            st.session_state["test_df"] = df
        render_infinite_table(df, key="t_inf", page_size=500, max_rows=50_000)

    at = AppTest.from_function(_script, default_timeout=30)
    at.run()
    assert not at.exception
    assert _extract_bidi_components(at)
    assert not any("more rows" in b.label for b in at.button)
    assert at.session_state["t_inf__rows_loaded"] == 500
    ver_initial = at.session_state["t_inf__version"]

    # 1. Search with >= page_size matches ("P0" -> 1,000 matches) resets scrolled 1000 -> 500
    at.session_state["t_inf__rows_loaded"] = 1000
    search_box = next(w for w in at.text_input if w.key == "t_inf__search_input")
    search_box.set_value("P0").run()
    assert not at.exception
    assert at.session_state["t_inf__rows_loaded"] == 500
    assert at.session_state["t_inf__window_start"] == 0
    assert at.session_state["t_inf__version"] != ver_initial
    assert at.session_state["t_inf__search"] == "P0"

    # 2. Narrow search ("P001" -> 10 matches < page_size) clamps rows_loaded to 10
    ver_after_p0 = at.session_state["t_inf__version"]
    at.session_state["t_inf__rows_loaded"] = 1000
    search_box = next(w for w in at.text_input if w.key == "t_inf__search_input")
    search_box.set_value("P001").run()
    assert not at.exception
    assert at.session_state["t_inf__rows_loaded"] == 10
    assert at.session_state["t_inf__window_start"] == 0
    assert at.session_state["t_inf__version"] != ver_after_p0
    assert at.session_state["t_inf__search"] == "P001"

    # 3. Clear search, simulate scroll, then change sort column/direction -> resets to page 1 (500)
    search_box = next(w for w in at.text_input if w.key == "t_inf__search_input")
    search_box.set_value("").run()
    at.session_state["t_inf__rows_loaded"] = 1000
    ver_before_sort = at.session_state["t_inf__version"]
    sort_col_box = next(w for w in at.selectbox if w.key == "t_inf__sort_col")
    sort_col_box.set_value("Val").run()
    assert not at.exception
    assert at.session_state["t_inf__rows_loaded"] == 500
    assert at.session_state["t_inf__window_start"] == 0
    assert at.session_state["t_inf__version"] != ver_before_sort

    at.session_state["t_inf__rows_loaded"] = 1000
    ver_before_dir = at.session_state["t_inf__version"]
    sort_dir_box = next(w for w in at.selectbox if w.key == "t_inf__sort_dir")
    sort_dir_box.set_value("Descending").run()
    assert not at.exception
    assert at.session_state["t_inf__rows_loaded"] == 500
    assert at.session_state["t_inf__window_start"] == 0
    assert at.session_state["t_inf__version"] != ver_before_dir


def test_bidirectional_window_triggers_and_persistence_in_streamlit() -> None:
    def _script() -> None:
        import pandas as pd
        import streamlit as st
        from forecast_app.ui.infinite_table import render_infinite_table

        if "ping_count" not in st.session_state:
            st.session_state["ping_count"] = 0
        if st.button("Unrelated Ping", key="btn_ping"):
            st.session_state["ping_count"] += 1

        df = st.session_state.get("win_df")
        if df is None:
            df = pd.DataFrame(
                {
                    "ID": list(range(5_000)),
                    "Label": [f"Row-{i:04d}" for i in range(5_000)],
                }
            )
            st.session_state["win_df"] = df
        render_infinite_table(df, key="t_win", page_size=500, max_rows=50_000)

    at = AppTest.from_function(_script, default_timeout=30).run()
    assert not at.exception
    assert not any("more rows" in b.label for b in at.button)
    comp_id, payload = _extract_bidi_components(at)[-1]
    assert payload["start_offset"] == 0
    assert payload["end_offset"] == 500
    assert len(payload["rows"]) == 500

    # 1. Advance via need_more past 2,998 data-row cap (to 4,000)
    prev_end = payload["end_offset"]
    for seq in range(1, 8):
        _fire_bidi_action(
            at,
            comp_id,
            {
                "action": "need_more",
                "loaded": prev_end,
                "version": payload["version_token"],
                "seq": seq,
            },
        )
        assert not at.exception
        comp_id, payload = _extract_bidi_components(at)[-1]
        if payload.get("append"):
            assert payload["batch_start"] == prev_end
            assert payload["batch_end"] == prev_end + 500
            assert payload["end_offset"] - payload["start_offset"] <= 2_998
            assert len(payload["rows"]) == 500
            assert payload["rows"][0]["cells"][0] == f"{prev_end:,}"
        else:
            assert payload["end_offset"] - payload["start_offset"] <= 2_998
            assert len(payload["rows"]) <= 2_998
        prev_end = payload["end_offset"]

    assert at.session_state["t_win__rows_loaded"] == 4_000
    win_start = at.session_state["t_win__window_start"]
    win_end = at.session_state["t_win__window_end"]
    assert win_start > 0
    assert win_end == 4_000
    assert (win_end - win_start) <= 2_998

    # 2. Unrelated rerun preserves [window_start, window_end] and rows_loaded
    ping_btn = next(b for b in at.button if b.key == "btn_ping")
    ping_btn.click().run()
    assert not at.exception
    assert at.session_state["ping_count"] == 1
    assert at.session_state["t_win__window_start"] == win_start
    assert at.session_state["t_win__window_end"] == win_end
    assert at.session_state["t_win__rows_loaded"] == 4_000
    comp_id, payload = _extract_bidi_components(at)[-1]
    assert payload["start_offset"] == win_start
    assert payload["end_offset"] == win_end
    assert len(payload["rows"]) == (win_end - win_start)

    # 3. Scroll back up via need_prev
    _fire_bidi_action(
        at,
        comp_id,
        {
            "action": "need_prev",
            "start": win_start,
            "version": payload["version_token"],
            "seq": 100,
        },
    )
    assert not at.exception
    new_start = at.session_state["t_win__window_start"]
    new_end = at.session_state["t_win__window_end"]
    assert new_start < win_start
    assert (new_end - new_start) <= 2_998
    comp_id, payload = _extract_bidi_components(at)[-1]
    assert payload["mode"] == "prepend"
    assert payload["batch_start"] == new_start
    assert payload["batch_end"] == win_start
    assert payload["rows"][0]["cells"][0] == f"{new_start:,}"
    assert len(payload["rows"]) == (win_start - new_start)

    # 4. Fast jump via seek_window (down to 4,500 then back up to 200)
    _fire_bidi_action(
        at,
        comp_id,
        {
            "action": "seek_window",
            "target_row": 4_500,
            "version": payload["version_token"],
            "seq": 101,
        },
    )
    assert not at.exception
    s1 = at.session_state["t_win__window_start"]
    e1 = at.session_state["t_win__window_end"]
    assert s1 <= 4_500 < e1
    assert (e1 - s1) <= 2_998
    comp_id, payload = _extract_bidi_components(at)[-1]
    assert payload["start_offset"] == s1
    assert payload["end_offset"] == e1
    assert len(payload["rows"]) == (e1 - s1)
    assert payload["rows"][0]["cells"][0] == f"{s1:,}"

    _fire_bidi_action(
        at,
        comp_id,
        {
            "action": "seek_window",
            "target_row": 200,
            "version": payload["version_token"],
            "seq": 102,
        },
    )
    assert not at.exception
    s2 = at.session_state["t_win__window_start"]
    e2 = at.session_state["t_win__window_end"]
    assert s2 <= 200 < e2
    assert (e2 - s2) <= 2_998
    _, payload = _extract_bidi_components(at)[-1]
    assert payload["start_offset"] == s2
    assert payload["end_offset"] == e2
    assert len(payload["rows"]) == (e2 - s2)
    assert payload["rows"][0]["cells"][0] == f"{s2:,}"


def test_export_df_fn_returns_full_dataset_beyond_max_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    df = pd.DataFrame({"ID": np.arange(60_000), "Val": np.arange(60_000, dtype=float)})
    captured: Dict[str, Any] = {}

    def _fake_download_button(**kwargs: Any) -> bool:
        captured.update(kwargs)
        return False

    import streamlit as st

    with monkeypatch.context() as mp:
        mp.setattr(st, "download_button", _fake_download_button)
        _render_export_button(df, key="t_exp", export_df_fn=lambda: df)
        assert callable(captured.get("data"))
        csv_bytes = captured["data"]()
        lines = csv_bytes.decode("utf-8").strip().splitlines()
        assert len(lines) == 60_001

    def _app_script() -> None:
        import numpy as np
        import pandas as pd
        from forecast_app.ui.infinite_table import render_infinite_table

        big = pd.DataFrame({"ID": np.arange(60_000), "Val": np.arange(60_000, dtype=float)})
        render_infinite_table(
            big,
            key="t_exp_ui",
            page_size=500,
            max_rows=50_000,
            export_df_fn=lambda: big.to_csv(index=False).encode("utf-8"),
        )

    at = AppTest.from_function(_app_script, default_timeout=30).run()
    assert not at.exception
    assert _extract_bidi_components(at)
    assert not any("more rows" in b.label for b in at.button)
    assert any("50,000" in c.value for c in at.caption)
    dl_btn = next(d for d in at.download_button if d.key == "t_exp_ui__export_btn")
    assert dl_btn.proto.deferred_file_id
