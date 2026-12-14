from __future__ import annotations

from pathlib import Path

import pandas as pd

from config.settings import FRED_CACHE_DIR
from data_engine.data_storage import file_exists, load_dataframe, save_dataframe
from data_engine.fred_cache import load_cached_fred_frame

try:
    from fredapi import Fred
except Exception:  # pragma: no cover
    Fred = None


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.index = pd.to_datetime(out.index)
    out = out.sort_index()
    out = out[~out.index.duplicated(keep="last")]
    out = out.dropna(how="all")
    return out


def _load_local_fallback(filename: str) -> pd.DataFrame:
    if file_exists(filename):
        try:
            return _clean(load_dataframe(filename))
        except Exception as e:
            print(f"[WARN] Failed to load local liquidity fallback '{filename}': {e}")
    return pd.DataFrame()


def load_fred_series(
    series_map: dict[str, str],
    api_key: str | None,
    save_local: bool = True,
    filename: str = "macro_liquidity.csv",
    *,
    point_in_time: bool = False,
    cache_dir: str | Path | None = None,
) -> pd.DataFrame:
    """Load FRED series.

    ``point_in_time=True`` reads ``data/fred/<SERIES>_first_release.csv`` and
    indexes each value by its first release date. The live API path stays
    available when a key is set and the revised-data mode is off: ``get_series``
    returns the revised vintage, which is what a decision made today can see.
    """
    cache = Path(cache_dir) if cache_dir is not None else FRED_CACHE_DIR

    if point_in_time:
        if api_key:
            print("[INFO] FRED_API_KEY is set, but the revised-data lag uses the local ALFRED cache.")
        frame, _coverage = load_cached_fred_frame(series_map, cache, point_in_time=True)
        if frame.empty:
            print(f"[WARN] No revised-publication FRED cache in {cache}.")
        return frame

    cached_latest, _coverage = load_cached_fred_frame(series_map, cache, point_in_time=False)
    if Fred is None or not api_key:
        if not cached_latest.empty:
            print(f"[INFO] FRED API key missing. Using revised cache in {cache}.")
            return _clean(cached_latest)
        print("[WARN] FRED unavailable or API key missing. Using local fallback if available.")
        return _load_local_fallback(filename)

    try:
        fred = Fred(api_key=api_key)
        frames: list[pd.Series] = []

        for alias, series_id in series_map.items():
            try:
                s = fred.get_series(series_id)
                s.index = pd.to_datetime(s.index)
                s.name = alias
                frames.append(s)
            except Exception as e:
                print(f"[WARN] Failed to fetch FRED series '{series_id}' ({alias}): {e}")

        if not frames:
            print("[WARN] No FRED series downloaded successfully. Using local cache if available.")
            if not cached_latest.empty:
                return _clean(cached_latest)
            return _load_local_fallback(filename)

        out = pd.concat(frames, axis=1)
        out = _clean(out)

        if save_local and not out.empty:
            try:
                save_dataframe(out, filename)
            except Exception as e:
                print(f"[WARN] Failed to save liquidity data locally: {e}")

        return out

    except Exception as e:
        print(f"[WARN] FRED loader failed completely: {e}. Using local cache if available.")
        if not cached_latest.empty:
            return _clean(cached_latest)
        return _load_local_fallback(filename)
