"""Helpers for revised data with a publication lag.

Publication lags are calendar days added to the FRED observation date. They are
a lower bound on when a print could have been known. They do not remove later
revisions: that would require ALFRED vintages.
"""

from __future__ import annotations

import pandas as pd

# Conservative public-release delays. Daily market series are next-day.
# Monthly series wait until the following month's release window.
FRED_PUBLICATION_LAG_DAYS = {
    "FED_BALANCE_SHEET": 7,
    "M2": 35,
    "US_CPI": 21,
    "US_CORE_CPI": 21,
    "US_PPI": 21,
    "US_BREAKEVEN_10Y": 1,
    "FED_FUNDS": 35,
    "US_2Y": 1,
    "US_10Y": 1,
    "US_30Y": 1,
    "UNEMPLOYMENT": 35,
    "INDUSTRIAL_PRODUCTION": 21,
    "RETAIL_SALES": 21,
    "HY_SPREAD": 1,
    "IG_SPREAD": 1,
    "NFCI": 7,
}
DEFAULT_FRED_LAG_DAYS = 21


def apply_publication_lag(
    liquidity: pd.DataFrame,
    lags: dict[str, int] | None = None,
) -> pd.DataFrame:
    if liquidity is None or liquidity.empty:
        return liquidity.copy() if liquidity is not None else pd.DataFrame()

    lag_map = FRED_PUBLICATION_LAG_DAYS if lags is None else lags
    frames: list[pd.Series] = []
    for column in liquidity.columns:
        series = pd.to_numeric(liquidity[column], errors="coerce").dropna()
        if series.empty:
            continue
        delay = int(lag_map.get(str(column), DEFAULT_FRED_LAG_DAYS))
        series.index = pd.to_datetime(series.index) + pd.Timedelta(days=delay)
        frames.append(series.rename(column))

    if not frames:
        return pd.DataFrame(index=pd.to_datetime(liquidity.index))

    out = pd.concat(frames, axis=1).sort_index()
    return out[~out.index.duplicated(keep="last")]


def month_end_dates(index: pd.DatetimeIndex, min_history: int = 252) -> pd.DatetimeIndex:
    """Last trading day of each month, starting once `min_history` bars exist."""
    dates = pd.DatetimeIndex(pd.to_datetime(index)).sort_values().unique()
    if len(dates) < min_history:
        return pd.DatetimeIndex([])

    first_allowed = dates[min_history - 1]
    eligible = dates[dates >= first_allowed]
    grouped = pd.Series(eligible, index=eligible).groupby(eligible.to_period("M")).max()
    return pd.DatetimeIndex(pd.to_datetime(grouped.to_numpy()))


def tradable_weights(allocation: pd.DataFrame, price_row: pd.Series) -> pd.Series:
    """Drop names without a positive price on the decision date and renormalize.

    The decision uses only that row. It does not look at the price at the end
    of the holding period.
    """
    if allocation is None or allocation.empty or "asset" not in allocation.columns:
        return pd.Series({"CASH": 1.0}, dtype=float)

    weights = allocation.set_index("asset")["weight"].astype(float)
    weights = weights[weights > 0]
    kept: dict[str, float] = {}
    for asset, weight in weights.items():
        if asset == "CASH":
            kept[str(asset)] = float(weight)
            continue
        price = price_row.get(asset, float("nan"))
        if pd.notna(price) and float(price) > 0:
            kept[str(asset)] = float(weight)

    out = pd.Series(kept, dtype=float)
    total = float(out.sum()) if not out.empty else 0.0
    if total <= 0:
        return pd.Series({"CASH": 1.0}, dtype=float)
    return out / total


def one_way_turnover(previous: pd.Series, new: pd.Series) -> float:
    keys = set(previous.index) | set(new.index)
    traded = sum(abs(float(new.get(key, 0.0)) - float(previous.get(key, 0.0))) for key in keys)
    return 0.5 * traded
