"""Parametrized tests for layered column detection, quality guards, Layer 3 isolation, and SQLite memory."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Dict, Optional
from unittest import mock

import pandas as pd
import pytest

from forecast_app.data import column_detector
from forecast_app.data.column_detector import (
    compute_header_signature,
    detect_columns,
    detect_columns_detailed,
    normalize_header,
)
from forecast_app.storage.database import ForecastDatabase


def _make_online_retail_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Invoice": ["489434", "489434", "C489435", "489436", "489437", "489438"],
            "StockCode": ["85048", "85048", "85048", "48173C", "79323P", "48173C"],
            "Description": [
                "15CM CHRISTMAS GLASS BALL",
                "15CM CHRISTMAS GLASS BALL",
                "15CM CHRISTMAS GLASS BALL",
                "DOORMAT BLACK CAT",
                "PINK CHERRY LIGHTS",
                "DOORMAT BLACK CAT",
            ],
            "Quantity": [12, 8, -3, 10, 6, 4],
            "InvoiceDate": [
                "2009-12-01 07:45:00",
                "2009-12-03 11:10:00",
                "2009-12-04 09:00:00",
                "2009-12-08 12:00:00",
                "2010-01-08 14:20:00",
                "2010-01-15 10:05:00",
            ],
            "Price": [6.95, 6.95, 6.95, 5.95, 3.75, 5.95],
            "Customer ID": [13085, 13085, 13085, 13090, 14111, 13090],
            "Country": ["United Kingdom", "United Kingdom", "United Kingdom", "France", "Germany", "France"],
        }
    )


def _make_weekly_sku_store_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Order_Date": ["2025-01-05", "2025-01-12", "2025-01-19", "2025-01-26", "2025-02-02", "2025-02-09"],
            "SKU": ["SKU-001", "SKU-002", "SKU-001", "SKU-002", "SKU-001", "SKU-002"],
            "Store": ["S01", "S01", "S02", "S02", "S01", "S01"],
            "Units_Sold": [15, 22, 18, 30, 19, 25],
        }
    )


def _make_shorthand_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Wk Ending": ["2025-01-05", "2025-01-12", "2025-01-19", "2025-01-26", "2025-02-02", "2025-02-09"],
            "Item #": ["1001", "1002", "1001", "1002", "1001", "1002"],
            "DC": ["DC-EAST", "DC-WEST", "DC-EAST", "DC-WEST", "DC-EAST", "DC-WEST"],
            "Vol": [100, 240, 115, 260, 130, 250],
        }
    )


def _make_spanish_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Fecha": ["2025-01-05", "2025-01-12", "2025-01-19", "2025-01-26", "2025-02-02", "2025-02-09"],
            "Código": ["ART-10", "ART-20", "ART-10", "ART-20", "ART-10", "ART-20"],
            "Tienda": ["Madrid", "Barcelona", "Madrid", "Barcelona", "Madrid", "Barcelona"],
            "Cantidad": [42, 31, 45, 29, 50, 34],
        }
    )


def _make_desc_only_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Sale Date": ["2025-01-01", "2025-02-01", "2025-03-01", "2025-04-01", "2025-05-01", "2025-06-01"],
            "Product Description": [
                "Organic Almond Milk 1L",
                "Whole Wheat Bread Loaf",
                "Organic Almond Milk 1L",
                "Whole Wheat Bread Loaf",
                "Organic Almond Milk 1L",
                "Whole Wheat Bread Loaf",
            ],
            "Demand": [120, 85, 135, 92, 140, 88],
        }
    )


def _make_price_and_qty_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Date": ["2025-01-05", "2025-01-12", "2025-01-19", "2025-01-26", "2025-02-02", "2025-02-09"],
            "Invoice": [90001, 90002, 90003, 90004, 90005, 90006],
            "Customer ID": [501, 502, 503, 501, 502, 503],
            "Product ID": ["P10", "P20", "P10", "P20", "P10", "P20"],
            "Price": [19.99, 29.50, 19.99, 29.50, 19.99, 29.50],
            "Amount": [399.80, 442.50, 299.85, 531.00, 499.75, 413.00],
            "Total Revenue": [399.80, 442.50, 299.85, 531.00, 499.75, 413.00],
            "Quantity": [20, 15, 15, 18, 25, 14],
        }
    )


def _make_fuzzy_typo_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Transacton Date": ["2025-01-05", "2025-01-12", "2025-01-19", "2025-01-26", "2025-02-02", "2025-02-09"],
            "Prodcut ID": ["SKU1", "SKU2", "SKU1", "SKU2", "SKU1", "SKU2"],
            "Locaton": ["WH1", "WH2", "WH1", "WH2", "WH1", "WH2"],
            "Quantty": [10, 12, 14, 16, 18, 20],
        }
    )


EASY_CASES = [
    pytest.param(
        _make_online_retail_df(),
        {
            "date": "InvoiceDate",
            "product_id": "StockCode",
            "product_desc": "Description",
            "quantity": "Quantity",
            "location_id": "Country",
        },
        False,
        id="online_retail_II",
    ),
    pytest.param(
        _make_weekly_sku_store_df(),
        {
            "date": "Order_Date",
            "product_id": "SKU",
            "product_desc": None,
            "quantity": "Units_Sold",
            "location_id": "Store",
        },
        False,
        id="weekly_sku_store_units",
    ),
    pytest.param(
        _make_shorthand_df(),
        {
            "date": "Wk Ending",
            "product_id": "Item #",
            "product_desc": None,
            "quantity": "Vol",
            "location_id": "DC",
        },
        False,
        id="shorthand_wk_item_dc_vol",
    ),
    pytest.param(
        _make_spanish_df(),
        {
            "date": "Fecha",
            "product_id": "Código",
            "product_desc": None,
            "quantity": "Cantidad",
            "location_id": "Tienda",
        },
        False,
        id="spanish_headers",
    ),
    pytest.param(
        _make_desc_only_df(),
        {
            "date": "Sale Date",
            "product_id": "Product Description",
            "product_desc": "Product Description",
            "quantity": "Demand",
            "location_id": None,
        },
        True,
        id="description_only_fallback",
    ),
    pytest.param(
        _make_price_and_qty_df(),
        {
            "date": "Date",
            "product_id": "Product ID",
            "product_desc": None,
            "quantity": "Quantity",
            "location_id": None,
        },
        False,
        id="price_amount_revenue_vs_quantity",
    ),
    pytest.param(
        _make_fuzzy_typo_df(),
        {
            "date": "Transacton Date",
            "product_id": "Prodcut ID",
            "product_desc": None,
            "quantity": "Quantty",
            "location_id": "Locaton",
        },
        False,
        id="fuzzy_typos_layer1",
    ),
]


@pytest.mark.parametrize("df,expected,allow_desc_id_reuse", EASY_CASES)
def test_layered_detection_easy_cases_skip_layer3(
    df: pd.DataFrame,
    expected: Dict[str, Optional[str]],
    allow_desc_id_reuse: bool,
) -> None:
    """Easy/standard/multilingual schemas must resolve via Layers 1-2 without invoking Layer 3."""
    with mock.patch.object(
        column_detector,
        "suggest_mapping",
        side_effect=AssertionError("Layer 3 suggest_mapping must NOT be called for easy cases"),
    ):
        res = detect_columns_detailed(df)
        compat = detect_columns(df)

    assert res.mapping == expected
    assert compat == expected
    assert res.ai_called is False
    assert res.unresolved_required == []

    # Quality guard: no column used twice (except explicit desc -> product_id fallback)
    assigned = [v for v in res.mapping.values() if v is not None]
    if allow_desc_id_reuse:
        non_id = {k: v for k, v in res.mapping.items() if v is not None and k != "product_id"}
        assert len(set(non_id.values())) == len(non_id)
    else:
        assert len(set(assigned)) == len(assigned)


def test_normalization_rules() -> None:
    assert normalize_header("Customer ID") == "customer id"
    assert normalize_header("InvoiceDate") == "invoice date"
    assert normalize_header("SKU #") == "sku"
    assert normalize_header("Units_Sold_01") == "units sold"
    assert normalize_header("Código") == "codigo"


def test_ambiguous_headers_invoke_layer3_and_validate_columns() -> None:
    df = pd.DataFrame(
        {
            "col_a": ["2025-01-05", "2025-01-12", "2025-01-19", "2025-01-26", "2025-02-02"],
            "col_b": ["X1", "X2", "X1", "X2", "X1"],
            "col_c": [12, 18, 22, 16, 25],
            "col_d": ["North", "South", "North", "South", "North"],
        }
    )

    def _fake_suggest(columns, profiles, fields_needed=None):
        return {
            "date": ("col_a", 0.90),
            "product_id": ("HALLUCINATED_COL", 0.99),  # must be rejected!
            "quantity": ("col_c", 0.88),
        }

    with mock.patch.object(column_detector, "suggest_mapping", side_effect=_fake_suggest) as mocked_ai:
        res = detect_columns_detailed(df)

    assert mocked_ai.called
    assert res.ai_called is True
    assert res.confident_mapping["date"] == "col_a"
    assert res.confident_mapping["quantity"] == "col_c"
    assert res.confident_mapping["product_id"] is None  # hallucinated column ignored
    assert "product_id" in res.unresolved_required


def test_quality_guard_never_selects_numeric_id_for_date() -> None:
    df = pd.DataFrame(
        {
            "date_id": [20250101, 20250102, 20250103, 20250104, 20250105],
            "sku": ["A1", "A2", "A1", "A2", "A1"],
            "qty": [5, 8, 9, 4, 7],
        }
    )
    res = detect_columns_detailed(df, enable_ai=False)
    assert res.confident_mapping["date"] is None
    assert "date" in res.unresolved_required


def test_sqlite_mapping_memory_and_learned_aliases() -> None:
    df = pd.DataFrame(
        {
            "f_cal": ["2025-01-05", "2025-01-12", "2025-01-19", "2025-01-26", "2025-02-02"],
            "f_mat": ["M1", "M2", "M1", "M2", "M1"],
            "f_mov": [11, 22, 33, 44, 55],
        }
    )
    with tempfile.TemporaryDirectory() as tmp:
        db = ForecastDatabase(Path(tmp) / "memory.db")
        try:
            res1 = detect_columns_detailed(df, db=db, enable_ai=False)
            assert res1.needs_confirmation is True

            # User confirms custom mapping -> saved in mapping_memory + learned_aliases
            sig = compute_header_signature(list(df.columns))
            confirmed = {
                "date": "f_cal",
                "product_id": "f_mat",
                "quantity": "f_mov",
                "product_desc": None,
                "location_id": None,
            }
            norm_hdrs = {c: normalize_header(c) for c in df.columns}
            db.learn_user_mapping(sig, confirmed, normalized_headers=norm_hdrs)

            # Re-uploading file with identical headers hits SQLite mapping_memory immediately
            res2 = detect_columns_detailed(df, db=db, enable_ai=False)
            assert res2.needs_confirmation is False
            assert res2.mapping == confirmed
            assert res2.layer_used["date"] == "memory"
            assert res2.ai_called is False

            # A brand new file reusing 'f_mov' benefits from learned_aliases in Layer 1
            df_new = pd.DataFrame(
                {
                    "Date": ["2025-01-05", "2025-01-12", "2025-01-19", "2025-01-26", "2025-02-02"],
                    "SKU": ["M1", "M2", "M1", "M2", "M1"],
                    "f_mov": [10, 20, 30, 40, 50],
                }
            )
            res3 = detect_columns_detailed(df_new, db=db, enable_ai=False)
            assert res3.confident_mapping["quantity"] == "f_mov"
            assert res3.needs_confirmation is False
        finally:
            db.close()
