"""Layered, header + value-profile + optional AI column detector for Forecastr."""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from forecast_app.utils.timing import timed

ALIASES_PATH = Path(__file__).resolve().parent / "aliases.json"

ALL_FIELDS: Tuple[str, ...] = ("date", "quantity", "product_id", "product_desc", "location_id")
REQUIRED_FIELDS: Tuple[str, ...] = ("date", "product_id", "quantity")
OPTIONAL_FIELDS: Tuple[str, ...] = ("product_desc", "location_id")

ACCEPT_THRESHOLD = 0.75
MARGIN_THRESHOLD = 0.15
SAMPLE_ROWS = 2000

_ALIASES_CACHE: Optional[Dict[str, Any]] = None
_EMBEDDING_CACHE: Dict[str, np.ndarray] = {}
_EMBEDDER_CACHE: Optional[Tuple[str, Any]] = None
_EMBEDDER_INIT_ATTEMPTED: bool = False
_EMBEDDER_LOCK = threading.Lock()

try:
    from rapidfuzz import fuzz as _RAPIDFUZZ_FUZZ
except ImportError:
    _RAPIDFUZZ_FUZZ = None


@dataclass
class ColumnProfile:
    """Statistical and type profile built from a 2,000-row sample."""

    name: str
    normalized: str
    compact: str
    tokens: Tuple[str, ...]
    dtype_str: str
    non_null_count: int
    sample_values: Tuple[str, ...]
    is_datetime_dtype: bool
    is_bool_dtype: bool
    is_numeric_dtype: bool
    is_integer_dtype: bool
    parse_date_rate: float
    distinct_dates: int
    parse_numeric_rate: float
    int_like_rate: float
    has_negatives: bool
    std_val: float
    unique_count: int
    unique_ratio: float
    avg_str_len: float


@dataclass
class DetectionResult:
    """Full layered detection output with confidences, suggestions, and debug trace."""

    mapping: Dict[str, Optional[str]]
    confident_mapping: Dict[str, Optional[str]]
    unresolved_required: List[str]
    confidences: Dict[str, float]
    suggestions: Dict[str, Tuple[Optional[str], float]]
    signature: str
    layer_used: Dict[str, str]
    ai_called: bool
    debug: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    elapsed_ms: float = 0.0

    @property
    def needs_confirmation(self) -> bool:
        return len(self.unresolved_required) > 0


def load_aliases_config(path: Path = ALIASES_PATH) -> Dict[str, Any]:
    """Load alias definitions and forbidden rules from JSON with pre-normalized index (cached)."""
    global _ALIASES_CACHE
    if _ALIASES_CACHE is not None and path == ALIASES_PATH:
        return _ALIASES_CACHE
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)

    compiled_aliases: Dict[str, List[Tuple[str, str, frozenset[str]]]] = {}
    for f_name, f_obj in data.get("fields", {}).items():
        items: List[Tuple[str, str, frozenset[str]]] = []
        for alias in f_obj.get("aliases", []):
            an = normalize_header(alias)
            if an:
                items.append((an, an.replace(" ", ""), frozenset(an.split())))
        compiled_aliases[f_name] = items
    data["_compiled_aliases"] = compiled_aliases

    compiled_forbidden: Dict[str, List[Tuple[str, str]]] = {}
    for f_name, bad_list in data.get("forbidden_substrings", {}).items():
        b_items: List[Tuple[str, str]] = []
        for bad in bad_list:
            bn = normalize_header(bad)
            if bn:
                b_items.append((bn, bn.replace(" ", "")))
        compiled_forbidden[f_name] = b_items
    data["_compiled_forbidden"] = compiled_forbidden

    if path == ALIASES_PATH:
        _ALIASES_CACHE = data
    return data


def normalize_header(name: Any) -> str:
    """
    Normalize a column header: lowercase, split camelCase/snake_case/spaces/punctuation,
    fold Latin accents, and strip trailing digits-only suffixes.
    Example: 'Customer ID' -> 'customer id', 'InvoiceDate' -> 'invoice date'.
    """
    raw = str(name or "").strip()
    if not raw:
        return ""
    # Fold diacritics (Código -> Codigo)
    folded = unicodedata.normalize("NFKD", raw)
    ascii_text = "".join(ch for ch in folded if not unicodedata.combining(ch))
    # Split camelCase / PascalCase boundaries
    split_camel = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", ascii_text)
    split_acronym = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", split_camel)
    lowered = split_acronym.lower()
    cleaned = re.sub(r"[^a-z0-9]+", " ", lowered).strip()
    # Strip trailing digits-only suffix tokens (e.g. 'sales 1' -> 'sales', 'col 02' -> 'col')
    stripped = re.sub(r"(?:\s+\d+)+$", "", cleaned).strip()
    if not stripped and cleaned:
        return cleaned
    return re.sub(r"\s+", " ", stripped)


def compute_header_signature(columns: Sequence[Any]) -> str:
    """Compute stable SHA-1 signature of sorted normalized column headers."""
    norm_sorted = sorted(normalize_header(c) for c in columns if normalize_header(c))
    payload = "|".join(norm_sorted).encode("utf-8")
    return hashlib.sha1(payload).hexdigest()


def _fuzzy_similarity(a: str, b: str) -> float:
    """Return 0-100 fuzzy similarity via rapidfuzz (or length-guarded difflib fallback)."""
    max_len = max(len(a), len(b), 1)
    if abs(len(a) - len(b)) > max(2, int(0.25 * max_len)):
        return 0.0
    if _RAPIDFUZZ_FUZZ is not None:
        return float(max(_RAPIDFUZZ_FUZZ.WRatio(a, b), _RAPIDFUZZ_FUZZ.token_sort_ratio(a, b)))
    return float(SequenceMatcher(None, a, b).ratio() * 100.0)


def _is_header_forbidden(norm_header: str, compact_header: str, field_name: str, cfg: Dict[str, Any]) -> bool:
    """Enforce strict quality guards on forbidden header keywords."""
    tokens = set(norm_header.split())
    # Explicit description headers belong to product_desc (only used as product_id via explicit fallback)
    if field_name == "product_id" and bool(tokens & {"description", "desc", "descripcion"}):
        return True
    compiled = cfg.get("_compiled_forbidden", {}).get(field_name)
    if compiled is None:
        compiled = [
            (normalize_header(b), normalize_header(b).replace(" ", ""))
            for b in cfg.get("forbidden_substrings", {}).get(field_name, [])
            if normalize_header(b)
        ]
    date_override = field_name == "date" and bool(tokens & {"date", "fecha", "datum"})
    for bad_norm, bad_compact in compiled:
        if date_override and bad_norm in {"invoice", "factura"}:
            continue
        if bad_norm in tokens or (len(bad_compact) >= 4 and bad_compact in compact_header):
            return True
    return False


# ---------------------------------------------------------------------------
# Layer 1: Fast Header Rules + JSON Aliases + Learned Aliases + RapidFuzz
# ---------------------------------------------------------------------------
def score_header(
    norm_header: str,
    field_name: str,
    cfg: Dict[str, Any],
    learned_aliases: Optional[Dict[str, List[str]]] = None,
) -> float:
    """Score normalized header against pre-compiled alias table, learned aliases, and fuzzy similarity."""
    if not norm_header:
        return 0.0
    compact = norm_header.replace(" ", "")
    if _is_header_forbidden(norm_header, compact, field_name, cfg):
        return 0.0

    compiled_items: List[Tuple[str, str, frozenset[str]]] = list(
        cfg.get("_compiled_aliases", {}).get(field_name, [])
    )
    if not compiled_items:
        for alias in cfg.get("fields", {}).get(field_name, {}).get("aliases", []):
            an = normalize_header(alias)
            if an:
                compiled_items.append((an, an.replace(" ", ""), frozenset(an.split())))

    if learned_aliases and field_name in learned_aliases:
        learned_items: List[Tuple[str, str, frozenset[str]]] = []
        for alias in learned_aliases[field_name]:
            an = normalize_header(alias)
            if an:
                learned_items.append((an, an.replace(" ", ""), frozenset(an.split())))
        compiled_items = learned_items + compiled_items

    col_tokens = frozenset(norm_header.split())
    best = 0.0

    for alias_norm, alias_compact, alias_tokens in compiled_items:
        if norm_header == alias_norm:
            return 1.0
        if compact and compact == alias_compact:
            best = max(best, 0.98)
            continue

        if alias_tokens and alias_tokens.issubset(col_tokens):
            coverage = len(alias_tokens) / max(1, len(col_tokens))
            best = max(best, 0.80 + 0.14 * coverage)
        elif col_tokens and col_tokens.issubset(alias_tokens) and len(compact) >= 3:
            coverage = len(col_tokens) / max(1, len(alias_tokens))
            best = max(best, 0.72 + 0.15 * coverage)
        elif len(alias_compact) >= 4 and len(compact) >= 4 and (
            alias_compact in compact or compact in alias_compact
        ):
            ratio = min(len(alias_compact), len(compact)) / max(len(alias_compact), len(compact))
            best = max(best, 0.74 + 0.16 * ratio)

        sim = _fuzzy_similarity(norm_header, alias_norm)
        if sim >= 90.0:
            best = max(best, 0.86 + 0.10 * ((sim - 90.0) / 10.0))

    return min(1.0, float(best))


# ---------------------------------------------------------------------------
# Layer 2: Value Profiling (up to 2,000-row sample)
# ---------------------------------------------------------------------------
def profile_columns(df: pd.DataFrame, sample_rows: int = SAMPLE_ROWS) -> Dict[str, ColumnProfile]:
    """Build lightweight statistical profiles for every column from a 2,000-row sample."""
    sample_df = df.head(sample_rows)
    profiles: Dict[str, ColumnProfile] = {}

    for col in df.columns:
        col_name = str(col)
        s = sample_df[col]
        norm = normalize_header(col_name)
        compact = norm.replace(" ", "")
        tokens = tuple(norm.split())
        dtype_str = str(s.dtype)

        non_null = s.dropna()
        n_non_null = int(len(non_null))
        sample_vals = tuple(str(v).strip()[:40] for v in non_null.head(3).tolist())

        is_dt = bool(pd.api.types.is_datetime64_any_dtype(s))
        is_bool = bool(pd.api.types.is_bool_dtype(s))
        is_num = bool((not is_bool) and pd.api.types.is_numeric_dtype(s))
        is_int = bool((not is_bool) and pd.api.types.is_integer_dtype(s))

        # Date profiling
        parse_date_rate = 0.0
        distinct_dates = 0
        if is_dt:
            parse_date_rate = 1.0 if n_non_null > 0 else 0.0
            distinct_dates = int(non_null.nunique()) if n_non_null > 0 else 0
        elif (not is_num) and (not is_bool) and n_non_null > 0:
            dt_check = non_null.head(min(n_non_null, 250))
            str_vals = dt_check.astype(str).str.strip()
            # Require plausible date patterns so SKU codes like 'M1', 'Q1', 'ART-10' are never parsed as dates
            looks_like_date = str_vals.str.contains(
                r"(?:\d{2,4}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|[A-Za-z]{3,9}[\s,-]+\d{2,4}|\d{1,2}[\s,-]+[A-Za-z]{3,9})",
                regex=True,
            )
            if looks_like_date.any():
                parsed_dt = pd.to_datetime(str_vals[looks_like_date], errors="coerce", format="mixed")
                valid_dt = parsed_dt.dropna()
                parse_date_rate = float(len(valid_dt)) / float(len(dt_check))
                distinct_dates = int(valid_dt.nunique())

        # Numeric profiling
        parse_numeric_rate = 0.0
        int_like_rate = 0.0
        has_negatives = False
        std_val = 0.0
        if is_num and n_non_null > 0:
            num_vals = pd.to_numeric(non_null, errors="coerce").dropna().to_numpy(dtype=float)
            parse_numeric_rate = 1.0 if len(num_vals) > 0 else 0.0
            if len(num_vals) > 0:
                int_like_rate = float(np.mean(np.abs(num_vals - np.round(num_vals)) < 1e-6))
                has_negatives = bool(np.any(num_vals < 0))
                std_val = float(np.std(num_vals)) if len(num_vals) > 1 else 0.0
        elif (not is_dt) and (not is_bool) and n_non_null > 0:
            num_check = non_null.head(min(n_non_null, 250))
            parsed_num = pd.to_numeric(num_check, errors="coerce").dropna().to_numpy(dtype=float)
            parse_numeric_rate = float(len(parsed_num)) / float(len(num_check))
            if parse_numeric_rate >= 0.90 and len(parsed_num) > 0:
                int_like_rate = float(np.mean(np.abs(parsed_num - np.round(parsed_num)) < 1e-6))
                has_negatives = bool(np.any(parsed_num < 0))
                std_val = float(np.std(parsed_num)) if len(parsed_num) > 1 else 0.0

        # Cardinality & string length profiling
        unique_count = int(non_null.astype(str).str.strip().nunique()) if n_non_null > 0 else 0
        unique_ratio = float(unique_count) / float(n_non_null) if n_non_null > 0 else 0.0
        if is_num or is_dt or n_non_null == 0:
            avg_len = 0.0 if n_non_null == 0 else float(non_null.astype(str).str.len().mean())
        else:
            avg_len = float(non_null.astype(str).str.strip().str.len().mean())

        profiles[col_name] = ColumnProfile(
            name=col_name,
            normalized=norm,
            compact=compact,
            tokens=tokens,
            dtype_str=dtype_str,
            non_null_count=n_non_null,
            sample_values=sample_vals,
            is_datetime_dtype=is_dt,
            is_bool_dtype=is_bool,
            is_numeric_dtype=is_num,
            is_integer_dtype=is_int,
            parse_date_rate=parse_date_rate,
            distinct_dates=distinct_dates,
            parse_numeric_rate=parse_numeric_rate,
            int_like_rate=int_like_rate,
            has_negatives=has_negatives,
            std_val=std_val,
            unique_count=unique_count,
            unique_ratio=unique_ratio,
            avg_str_len=avg_len,
        )

    return profiles


def score_profile(
    prof: ColumnProfile,
    field_name: str,
    cfg: Dict[str, Any],
    all_profiles: Dict[str, ColumnProfile],
) -> Tuple[bool, float]:
    """Return (is_eligible, profile_score in 0..1) for a column-field pair."""
    if prof.non_null_count == 0 or prof.is_bool_dtype:
        return False, 0.0
    if _is_header_forbidden(prof.normalized, prof.compact, field_name, cfg):
        return False, 0.0

    if field_name == "date":
        # Quality guard: date must never be a pure numeric ID
        if prof.is_numeric_dtype and not prof.is_datetime_dtype:
            return False, 0.0
        if prof.is_datetime_dtype:
            return True, 1.0
        if prof.parse_date_rate < 0.90:
            return False, 0.0
        if prof.non_null_count >= 5 and prof.distinct_dates <= 1:
            return False, 0.0
        date_diversity = min(1.0, prof.distinct_dates / max(2, min(prof.non_null_count, 30)))
        return True, min(1.0, 0.78 + 0.22 * date_diversity)

    if field_name == "quantity":
        if prof.is_datetime_dtype or prof.parse_date_rate >= 0.80:
            return False, 0.0
        if prof.parse_numeric_rate < 0.90:
            return False, 0.0
        # Quantity must be numeric; prefer integer-ish values; negatives (returns) allowed
        score = 0.72 + 0.22 * prof.int_like_rate + (0.06 if prof.std_val > 0 else 0.0)
        return True, min(1.0, score)

    if field_name == "product_id":
        if prof.is_datetime_dtype or prof.parse_date_rate >= 0.85:
            return False, 0.0
        if prof.avg_str_len > 40.0:
            return False, 0.0
        # Float decimals (prices/quantities) are poor Product ID candidates
        if prof.is_numeric_dtype and not prof.is_integer_dtype and prof.int_like_rate < 0.99:
            return False, 0.0
        if 0.001 <= prof.unique_ratio <= 0.5:
            score = 0.94
        elif prof.non_null_count <= 25:
            score = 0.82
        elif prof.unique_ratio > 0.5:
            score = 0.58 if prof.unique_ratio < 0.9 else 0.45
        else:
            score = 0.65
        if 2.0 <= prof.avg_str_len <= 18.0:
            score = min(1.0, score + 0.04)
        return True, score

    if field_name == "product_desc":
        if prof.is_datetime_dtype or prof.is_numeric_dtype or prof.parse_date_rate >= 0.85:
            return False, 0.0
        if prof.parse_numeric_rate >= 0.90:
            return False, 0.0
        len_bonus = 0.22 if prof.avg_str_len >= 10.0 else (0.10 if prof.avg_str_len >= 5.0 else 0.0)
        score = 0.65 + len_bonus
        # Check correspondence to likely product_id candidate
        best_id_count = max(
            (
                p.unique_count
                for c, p in all_profiles.items()
                if c != prof.name and (not p.is_datetime_dtype) and p.avg_str_len <= 20.0
            ),
            default=0,
        )
        if best_id_count > 0 and prof.unique_count > 0:
            ratio = min(best_id_count, prof.unique_count) / max(best_id_count, prof.unique_count)
            score = min(1.0, score + 0.13 * ratio)
        return True, min(1.0, score)

    if field_name == "location_id":
        if prof.is_datetime_dtype or prof.parse_date_rate >= 0.80:
            return False, 0.0
        if prof.avg_str_len > 40.0:
            return False, 0.0
        if prof.is_numeric_dtype and not prof.is_integer_dtype and prof.int_like_rate < 0.99:
            return False, 0.0
        if prof.unique_ratio <= 0.40 or prof.unique_count <= 60:
            score = 0.88 if prof.unique_count >= 1 else 0.5
        else:
            score = 0.45
        return True, score

    return False, 0.0


# ---------------------------------------------------------------------------
# Layer 3: Small AI Model (Local Embeddings OR Optional Anthropic Haiku)
# ---------------------------------------------------------------------------
def _get_local_embedder() -> Optional[Tuple[str, Any]]:
    """Lazily load and cache CPU embedding model once per process (never at import time)."""
    global _EMBEDDER_CACHE, _EMBEDDER_INIT_ATTEMPTED
    if _EMBEDDER_INIT_ATTEMPTED:
        return _EMBEDDER_CACHE
    with _EMBEDDER_LOCK:
        if _EMBEDDER_INIT_ATTEMPTED:
            return _EMBEDDER_CACHE
        loaded: Optional[Tuple[str, Any]] = None
        try:
            from fastembed import TextEmbedding

            loaded = ("fastembed", TextEmbedding(model_name="BAAI/bge-small-en-v1.5"))
        except Exception:
            loaded = None
        if loaded is None:
            try:
                from sentence_transformers import SentenceTransformer

                loaded = ("sentence_transformers", SentenceTransformer("all-MiniLM-L6-v2", device="cpu"))
            except Exception:
                loaded = None
        _EMBEDDER_CACHE = loaded
        _EMBEDDER_INIT_ATTEMPTED = True
        return _EMBEDDER_CACHE


def _embed_texts(texts: List[str], backend_pair: Tuple[str, Any]) -> np.ndarray:
    kind, model = backend_pair
    uncached = [t for t in texts if t not in _EMBEDDING_CACHE]
    if uncached:
        if kind == "fastembed":
            vecs = list(model.embed(uncached))
        else:
            vecs = model.encode(uncached, normalize_embeddings=True)
        for t, v in zip(uncached, vecs):
            arr = np.asarray(v, dtype=float)
            norm = np.linalg.norm(arr)
            _EMBEDDING_CACHE[t] = arr / norm if norm > 0 else arr
    return np.vstack([_EMBEDDING_CACHE[t] for t in texts])


def _suggest_via_local_embeddings(
    columns: Sequence[str],
    profiles: Dict[str, ColumnProfile],
    fields_needed: Sequence[str],
    cfg: Dict[str, Any],
) -> Dict[str, Tuple[Optional[str], float]]:
    backend = _get_local_embedder()
    if backend is None or not columns or not fields_needed:
        return {}

    col_prompts = [
        f"{c}: {', '.join(profiles[c].sample_values)}" if profiles[c].sample_values else str(c)
        for c in columns
    ]
    field_prompts = [
        str(cfg.get("fields", {}).get(f, {}).get("description", f.replace("_", " ")))
        for f in fields_needed
    ]
    all_vecs = _embed_texts(col_prompts + field_prompts, backend)
    col_vecs = all_vecs[: len(columns)]
    fld_vecs = all_vecs[len(columns) :]
    sim_matrix = fld_vecs @ col_vecs.T

    out: Dict[str, Tuple[Optional[str], float]] = {}
    for f_idx, field_name in enumerate(fields_needed):
        best_col: Optional[str] = None
        best_score = 0.0
        for c_idx, col_name in enumerate(columns):
            eligible, prof_score = score_profile(profiles[col_name], field_name, cfg, profiles)
            if not eligible:
                continue
            cos = max(0.0, float(sim_matrix[f_idx, c_idx]))
            combined = 0.60 * cos + 0.40 * prof_score
            if combined > best_score:
                best_score = combined
                best_col = col_name
        out[field_name] = (best_col, round(min(1.0, best_score), 4))
    return out


def _suggest_via_anthropic(
    columns: Sequence[str],
    profiles: Dict[str, ColumnProfile],
    fields_needed: Sequence[str],
    cfg: Dict[str, Any],
) -> Optional[Dict[str, Tuple[Optional[str], float]]]:
    """Optional Layer 3 backend when FORECASTR_AI_MAPPING=anthropic and ANTHROPIC_API_KEY is set."""
    if os.environ.get("FORECASTR_AI_MAPPING", "").strip().lower() != "anthropic":
        return None
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        import anthropic

        schema_summary = [
            {
                "column": str(c),
                "dtype": profiles[c].dtype_str,
                "samples": list(profiles[c].sample_values[:3]),
            }
            for c in columns
        ]
        prompt = (
            "Map these dataset columns to the requested demand forecasting fields. "
            f"Fields needed: {list(fields_needed)}. Columns: {json.dumps(schema_summary)}. "
            'Return strict JSON only: {"<field>": {"column": "<exact_column_or_null>", "confidence": 0.0-1.0, "reason": "..."}}'
        )
        client = anthropic.Anthropic(api_key=api_key, timeout=5.0)
        resp = client.messages.create(
            model="claude-haiku-5-5",
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(getattr(block, "text", "") for block in getattr(resp, "content", []))
        m = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not m:
            return None
        parsed = json.loads(m.group(0))
        valid_cols = set(map(str, columns))
        out: Dict[str, Tuple[Optional[str], float]] = {}
        for f in fields_needed:
            entry = parsed.get(f)
            if isinstance(entry, dict):
                col = entry.get("column")
                conf = float(entry.get("confidence", 0.0))
            else:
                col = entry
                conf = 0.8 if col else 0.0
            if col is not None and str(col) in valid_cols:
                eligible, _ = score_profile(profiles[str(col)], f, cfg, profiles)
                if eligible:
                    out[f] = (str(col), max(0.0, min(1.0, conf)))
                    continue
            out[f] = (None, 0.0)
        return out
    except Exception:
        return None


def suggest_mapping(
    columns: Sequence[str],
    profiles: Dict[str, ColumnProfile],
    fields_needed: Optional[Sequence[str]] = None,
) -> Dict[str, Tuple[Optional[str], float]]:
    """
    Layer 3 interchangeable AI mapping backend.
    Uses Anthropic Haiku if FORECASTR_AI_MAPPING=anthropic & ANTHROPIC_API_KEY is set,
    otherwise defaults to local CPU embeddings (fastembed / sentence-transformers).
    """
    cfg = load_aliases_config()
    target_fields = list(fields_needed or ALL_FIELDS)
    anthropic_res = _suggest_via_anthropic(columns, profiles, target_fields, cfg)
    if anthropic_res is not None:
        return anthropic_res
    return _suggest_via_local_embeddings(columns, profiles, target_fields, cfg)


# ---------------------------------------------------------------------------
# Public Orchestrator: Memory -> Layer 1+2 -> Layer 3 -> Quality Fallbacks
# ---------------------------------------------------------------------------
def detect_columns_detailed(
    df: pd.DataFrame,
    db: Any = None,
    enable_ai: bool = True,
) -> DetectionResult:
    """Run layered column detection and return full confidence + debug metadata."""
    t0 = time.perf_counter()
    columns = [str(c) for c in df.columns]
    signature = compute_header_signature(columns)
    cfg = load_aliases_config()

    # 0. Check SQLite mapping_memory first (skip all layers on exact hit)
    if db is not None and hasattr(db, "get_learned_mapping"):
        try:
            mem = db.get_learned_mapping(signature)
        except Exception:
            mem = None
        if isinstance(mem, dict):
            col_set = set(columns)
            valid_mem = {
                f: (mem.get(f) if mem.get(f) in col_set else None) for f in ALL_FIELDS
            }
            if all(valid_mem.get(req) is not None for req in REQUIRED_FIELDS):
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                return DetectionResult(
                    mapping=valid_mem,
                    confident_mapping=dict(valid_mem),
                    unresolved_required=[],
                    confidences={f: (1.0 if valid_mem[f] else 0.0) for f in ALL_FIELDS},
                    suggestions={f: (valid_mem[f], 1.0 if valid_mem[f] else 0.0) for f in ALL_FIELDS},
                    signature=signature,
                    layer_used={f: ("memory" if valid_mem[f] else "none") for f in ALL_FIELDS},
                    ai_called=False,
                    debug={
                        f: {
                            "winner": valid_mem[f],
                            "layer_used": "memory" if valid_mem[f] else "none",
                            "confidence": 1.0 if valid_mem[f] else 0.0,
                            "reason": "Exact header signature hit in mapping_memory",
                        }
                        for f in ALL_FIELDS
                    },
                    elapsed_ms=elapsed_ms,
                )

    learned_aliases: Dict[str, List[str]] = {}
    if db is not None and hasattr(db, "get_learned_aliases"):
        try:
            learned_aliases = db.get_learned_aliases() or {}
        except Exception:
            learned_aliases = {}

    profiles = profile_columns(df, sample_rows=SAMPLE_ROWS)

    # Layer 1 + Layer 2 scoring matrix
    candidate_scores: Dict[str, List[Tuple[str, float, float, float]]] = {}
    for field_name in ALL_FIELDS:
        field_rows: List[Tuple[str, float, float, float]] = []
        for col in columns:
            prof = profiles[col]
            eligible, prof_score = score_profile(prof, field_name, cfg, profiles)
            if not eligible:
                continue
            hdr_score = score_header(prof.normalized, field_name, cfg, learned_aliases=learned_aliases)
            final_score = 0.5 * hdr_score + 0.5 * prof_score
            field_rows.append((col, final_score, hdr_score, prof_score))
        field_rows.sort(key=lambda item: item[1], reverse=True)
        candidate_scores[field_name] = field_rows

    # Resolve confident winners uniquely without assigning one column twice
    # Order by top margin descending so clear winners claim their column first
    confident_mapping: Dict[str, Optional[str]] = {f: None for f in ALL_FIELDS}
    suggestions: Dict[str, Tuple[Optional[str], float]] = {f: (None, 0.0) for f in ALL_FIELDS}
    confidences: Dict[str, float] = {f: 0.0 for f in ALL_FIELDS}
    layer_used: Dict[str, str] = {f: "unresolved" for f in ALL_FIELDS}
    debug: Dict[str, Dict[str, Any]] = {}
    used_cols: set[str] = set()

    # Pass A: confident winners (final >= 0.75 and beats runner-up by >= 0.15)
    prioritized_fields = sorted(
        ALL_FIELDS,
        key=lambda f: (
            candidate_scores[f][0][1] if candidate_scores[f] else 0.0,
            (
                candidate_scores[f][0][1] - candidate_scores[f][1][1]
                if len(candidate_scores[f]) > 1
                else (candidate_scores[f][0][1] if candidate_scores[f] else 0.0)
            ),
        ),
        reverse=True,
    )
    for field_name in prioritized_fields:
        avail = [row for row in candidate_scores[field_name] if row[0] not in used_cols]
        if not avail:
            continue
        top_col, top_final, top_hdr, top_prof = avail[0]
        ru_col, ru_final = (avail[1][0], avail[1][1]) if len(avail) > 1 else (None, 0.0)
        margin = top_final - ru_final
        suggestions[field_name] = (top_col, round(top_final, 4))
        confidences[field_name] = round(top_final, 4)

        is_confident = top_final >= ACCEPT_THRESHOLD and (len(avail) == 1 or margin >= MARGIN_THRESHOLD)
        if is_confident:
            confident_mapping[field_name] = top_col
            used_cols.add(top_col)
            layer_used[field_name] = "layer1+2"
            debug[field_name] = {
                "winner": top_col,
                "layer_used": "layer1+2",
                "header_score": round(top_hdr, 3),
                "profile_score": round(top_prof, 3),
                "final_score": round(top_final, 3),
                "runner_up": ru_col,
                "runner_up_score": round(ru_final, 3),
                "confidence": round(top_final, 3),
            }
        else:
            debug[field_name] = {
                "winner": None,
                "suggested": top_col,
                "layer_used": "ambiguous_l1_l2",
                "header_score": round(top_hdr, 3),
                "profile_score": round(top_prof, 3),
                "final_score": round(top_final, 3),
                "runner_up": ru_col,
                "runner_up_score": round(ru_final, 3),
                "confidence": round(top_final, 3),
            }

    # Check if product_desc fallback applies before calling Layer 3
    if (
        confident_mapping["product_id"] is None
        and confident_mapping["product_desc"] is not None
        and suggestions["product_id"][1] < 0.65
    ):
        confident_mapping["product_id"] = confident_mapping["product_desc"]
        confidences["product_id"] = round(confidences["product_desc"] * 0.95, 4)
        suggestions["product_id"] = (confident_mapping["product_desc"], confidences["product_id"])
        layer_used["product_id"] = "fallback_desc_to_id"
        debug["product_id"] = {
            "winner": confident_mapping["product_desc"],
            "layer_used": "fallback_desc_to_id",
            "confidence": confidences["product_id"],
            "reason": "Used confident product_desc as product_id (no standalone ID column)",
        }

    unresolved_req = [req for req in REQUIRED_FIELDS if confident_mapping.get(req) is None]

    # Layer 3: Small AI Model ONLY when required fields remain unresolved/ambiguous
    ai_called = False
    if unresolved_req and enable_ai:
        ai_called = True
        unused_cols = [c for c in columns if c not in used_cols]
        ai_suggestions = suggest_mapping(unused_cols, profiles, fields_needed=unresolved_req)
        backend_tag = (
            "layer3_anthropic"
            if (
                os.environ.get("FORECASTR_AI_MAPPING", "").strip().lower() == "anthropic"
                and os.environ.get("ANTHROPIC_API_KEY", "").strip()
            )
            else "layer3_local"
        )
        for req in list(unresolved_req):
            ai_col, ai_conf = ai_suggestions.get(req, (None, 0.0))
            if ai_col and ai_col in unused_cols:
                eligible, prof_s = score_profile(profiles[ai_col], req, cfg, profiles)
                if eligible:
                    blended = max(ai_conf, 0.5 * ai_conf + 0.5 * prof_s)
                    if blended > suggestions[req][1]:
                        suggestions[req] = (ai_col, round(blended, 4))
                        confidences[req] = round(blended, 4)
                    if blended >= ACCEPT_THRESHOLD and ai_col not in used_cols:
                        confident_mapping[req] = ai_col
                        used_cols.add(ai_col)
                        layer_used[req] = backend_tag
                        debug[req] = {
                            "winner": ai_col,
                            "layer_used": backend_tag,
                            "ai_score": round(ai_conf, 3),
                            "profile_score": round(prof_s, 3),
                            "confidence": round(blended, 3),
                        }

        unresolved_req = [req for req in REQUIRED_FIELDS if confident_mapping.get(req) is None]

    # Assemble best-effort mapping (preserving legacy fallback behavior for detect_columns(df))
    best_mapping: Dict[str, Optional[str]] = dict(confident_mapping)
    used_for_best = {v for k, v in best_mapping.items() if v is not None and k != "product_id"}
    if best_mapping["product_id"] is not None:
        used_for_best.add(best_mapping["product_id"])

    # Fill required fields cleanly from valid dtype/numeric fallbacks without guessing unrelated string IDs
    for field_name in ("date", "quantity", "product_id", "product_desc", "location_id"):
        if best_mapping[field_name] is not None:
            continue
        for col, f_score, hdr_s, prof_s in candidate_scores.get(field_name, []):
            if col in used_for_best:
                continue
            # Require at least a header clue for product_id / product_desc / location_id in auto-mapping
            if field_name in ("product_id", "product_desc", "location_id") and hdr_s <= 0.0:
                continue
            if field_name in ("product_desc", "location_id") and f_score < 0.55:
                continue
            if field_name == "date" and prof_s < 0.75:
                continue
            if field_name == "quantity" and prof_s < 0.70:
                continue
            best_mapping[field_name] = col
            used_for_best.add(col)
            if field_name not in debug or debug[field_name].get("winner") is None:
                layer_used[field_name] = "fallback"
                debug[field_name] = {
                    "winner": col,
                    "layer_used": "fallback",
                    "header_score": round(hdr_s, 3),
                    "profile_score": round(prof_s, 3),
                    "final_score": round(f_score, 3),
                    "confidence": round(f_score, 3),
                }
            break

    if best_mapping["product_id"] is None and best_mapping["product_desc"] is not None:
        best_mapping["product_id"] = best_mapping["product_desc"]
        layer_used["product_id"] = "fallback_desc_to_id"

    for f in ALL_FIELDS:
        debug.setdefault(
            f,
            {
                "winner": best_mapping[f],
                "layer_used": layer_used.get(f, "none"),
                "confidence": confidences.get(f, 0.0),
            },
        )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return DetectionResult(
        mapping=best_mapping,
        confident_mapping=confident_mapping,
        unresolved_required=unresolved_req,
        confidences=confidences,
        suggestions=suggestions,
        signature=signature,
        layer_used=layer_used,
        ai_called=ai_called,
        debug=debug,
        elapsed_ms=round(elapsed_ms, 2),
    )


def detect_columns(
    df: pd.DataFrame,
    db: Any = None,
    enable_ai: bool = True,
) -> Dict[str, Optional[str]]:
    """
    Automatically detect standard columns from an uploaded DataFrame.

    Returns exact shape:
        {"date": ..., "quantity": ..., "product_id": ..., "product_desc": ..., "location_id": ...}
    """
    with timed("detect_columns"):
        return detect_columns_detailed(df, db=db, enable_ai=enable_ai).mapping
