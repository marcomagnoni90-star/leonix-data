"""Causal z-scores. A change after date t cannot move the score at t."""

from __future__ import annotations

import pandas as pd

# Ten years and five years on a Friday grid. Six months and one year in weeks.
WINDOW = 520
MIN_OBS = 260
YOY_WEEKS = 52
DIFF_WEEKS = 26
GRID = "W-FRI"
WINSOR = 3.0
# Real neutral rate, in percent. Fixed before either sample window.
# One percentage point of stance (real rate minus this neutral) is one score unit.
REAL_NEUTRAL = 0.5
STANCE_SCALE = 1.0
# How long the last print stays usable, in weeks. The old month limits
# (2, 2, 4, 7) converted at 52/12 and rounded.
STALE_LIMIT_WEEKS = {"daily": 9, "weekly": 9, "monthly": 17, "quarterly": 30}


def _friday_index(start: pd.Timestamp, end: pd.Timestamp) -> pd.DatetimeIndex:
    """Fridays from the first Friday on or after ``start`` through ``end``."""
    start = pd.Timestamp(start).normalize()
    end = pd.Timestamp(end).normalize()
    first = start + pd.Timedelta(days=(4 - start.weekday()) % 7)
    if first > end:
        return pd.DatetimeIndex([])
    return pd.date_range(first, end, freq=GRID)


def _on_fridays(published: pd.Series) -> pd.Series:
    """Last print whose publication date is on or before each Friday.

    A Friday before the publication date does not see that print.
    """
    published = published.sort_index()
    published = published[~published.index.duplicated(keep="last")]
    if published.empty:
        return published
    fridays = _friday_index(published.index.min(), published.index.max())
    if len(fridays) == 0:
        return published.iloc[0:0]
    combined = published.reindex(published.index.union(fridays)).sort_index().ffill()
    return combined.reindex(fridays).dropna()


def publish(series: pd.Series, lag_months: int, frequency: str = "monthly") -> pd.Series:
    """Place each print on the Friday grid after its publication lag.

    Daily and weekly series take the last observation of the week ending
    Friday. A monthly print dated month t is used from the first Friday on
    or after month-end t+lag, and then carried forward until the next print.
    """
    clean = pd.to_numeric(series, errors="coerce").dropna().sort_index()
    if clean.empty:
        return clean
    if frequency in {"daily", "weekly"}:
        weekly = clean.resample(GRID).last().dropna()
        if lag_months:
            weekly.index = weekly.index + pd.DateOffset(months=int(lag_months))
            return _on_fridays(weekly)
        return weekly[~weekly.index.duplicated(keep="last")]
    monthly = clean.resample("ME").last().dropna()
    if lag_months:
        monthly.index = (monthly.index.to_period("M") + int(lag_months)).to_timestamp("M")
    else:
        monthly.index = monthly.index.to_period("M").to_timestamp("M")
    monthly = monthly[~monthly.index.duplicated(keep="last")]
    return _on_fridays(monthly)


def transform(series: pd.Series, kind: str) -> pd.Series:
    if kind == "level":
        return series
    if kind == "yoy":
        return series.pct_change(YOY_WEEKS)
    if kind == "diff6":
        return series.diff(DIFF_WEEKS)
    raise ValueError(kind)


def rolling_z(series: pd.Series, window: int = WINDOW, min_obs: int = MIN_OBS) -> pd.Series:
    """Z-score against the trailing window, including the current point only."""
    values = pd.to_numeric(series, errors="coerce")
    mean = values.rolling(window, min_periods=min_obs).mean()
    std = values.rolling(window, min_periods=min_obs).std(ddof=1)
    z = (values - mean) / std
    z = z.where(std > 0)
    return z.clip(-WINSOR, WINSOR)


def stale_limit(frequency: str) -> int:
    return STALE_LIMIT_WEEKS.get(frequency, STALE_LIMIT_WEEKS["monthly"])


def hold_last(series: pd.Series, limit: int) -> pd.Series:
    """Carry the last print forward for at most ``limit`` weeks.

    Internal gaps and the stretch after the last print are filled only from
    earlier observations. A print dated after Friday t cannot appear at t.
    """
    values = pd.to_numeric(series, errors="coerce").sort_index()
    known = values.dropna()
    if known.empty or limit <= 0:
        return known
    last = known.index.max()
    end = last + pd.Timedelta(weeks=int(limit))
    start = known.index.min()
    full = values.reindex(_friday_index(start, max(last, end)))
    return full.ffill(limit=int(limit))


def _regular_weeks(series: pd.Series) -> pd.Series:
    values = pd.to_numeric(series, errors="coerce").sort_index()
    if values.dropna().empty:
        return values.dropna()
    start = values.dropna().index.min()
    end = values.dropna().index.max()
    return values.reindex(_friday_index(start, end))


def variable_components(series: pd.Series, kind: str, sign: int, hold_weeks: int = 0) -> pd.DataFrame:
    """Level, both z-scores and the signed score. Same formula as ``variable_score``."""
    level = transform(_regular_weeks(series), kind)
    if hold_weeks:
        level = hold_last(level, hold_weeks)
    level_z = rolling_z(level)
    change_z = rolling_z(level.diff(DIFF_WEEKS))
    score = sign * pd.concat([level_z, change_z], axis=1).mean(axis=1, skipna=True)
    return pd.DataFrame({"level": level, "z_level": level_z, "z_change": change_z, "score": score})


def fixed_scale_components(level: pd.Series, sign: int, scale: float = STANCE_SCALE) -> pd.DataFrame:
    """Score a percentage-point gap on a fixed scale, not against its own history."""
    values = pd.to_numeric(level, errors="coerce")
    z_level = (values / scale).clip(-WINSOR, WINSOR)
    z_change = (values.diff(DIFF_WEEKS) / scale).clip(-WINSOR, WINSOR)
    score = sign * pd.concat([z_level, z_change], axis=1).mean(axis=1, skipna=True)
    return pd.DataFrame({"level": values, "z_level": z_level, "z_change": z_change, "score": score})


def is_policy_rate(series_id: str) -> bool:
    """Official policy rate, not a yield spread."""
    if series_id.endswith("_SLOPE") or series_id == "USA_S2":
        return False
    return series_id.endswith("_RATE") or series_id == "EZ_DFR"


def policy_stance_components(rate: pd.Series, inflation_pp: pd.Series | None, sign: int) -> pd.DataFrame:
    """Stance = policy rate − inflation − a fixed 0.5% real neutral.

    The result is in percentage points and is divided by ``STANCE_SCALE``.
    It is not a z-score against the last decade, so a nominal rate of 2.5%
    is not called tight merely because earlier years were negative. The
    near-zero-variance rule is not used: the scale is fixed.
    """
    rate = pd.to_numeric(rate, errors="coerce")
    if inflation_pp is None:
        empty = pd.Series(index=rate.index, dtype=float)
        frame = fixed_scale_components(empty, sign)
        frame["rule"] = "no_inflation"
        return frame
    inflation = pd.to_numeric(inflation_pp, errors="coerce").reindex(rate.index)
    stance = rate - inflation - REAL_NEUTRAL
    frame = fixed_scale_components(stance, sign, STANCE_SCALE)
    frame["rule"] = "real_neutral_0.5"
    return frame


def variable_score(series: pd.Series, kind: str, sign: int) -> pd.Series:
    """Average of the level z-score and the 26-week-change z-score.

    The level uses ``kind``. The change is a 26-week difference of that
    transformed series, then a trailing z-score. Both are signed so that a
    positive number always means "more of this pillar".
    """
    return variable_components(series, kind, sign)["score"]


def signed_mean(frame: pd.DataFrame, weights: dict[str, float]) -> pd.Series:
    """Weighted sum divided by the sum of absolute weights of the columns present.

    Negative weights subtract. A missing column is dropped rather than treated as zero.
    """
    if frame.empty:
        return pd.Series(dtype=float)
    numer = pd.Series(0.0, index=frame.index)
    denom = pd.Series(0.0, index=frame.index)
    for column, weight in weights.items():
        if column not in frame.columns:
            continue
        values = frame[column]
        present = values.notna()
        numer = numer.add(values.fillna(0.0) * weight, fill_value=0.0)
        denom = denom.add(present.astype(float) * abs(weight), fill_value=0.0)
    return numer.div(denom.where(denom > 0))


def weighted_mean(frame: pd.DataFrame, weights: dict[str, float]) -> pd.Series:
    """Row-wise mean of the columns that are present. Missing weights are dropped."""
    if frame.empty:
        return pd.Series(dtype=float)
    usable = [column for column in frame.columns if column in weights]
    if not usable:
        return pd.Series(index=frame.index, dtype=float)
    values = frame[usable]
    weight = pd.Series({column: weights[column] for column in usable})
    mask = values.notna()
    weighted = values.mul(weight, axis=1)
    denom = mask.mul(weight, axis=1).sum(axis=1)
    numer = weighted.sum(axis=1, min_count=1)
    out = numer / denom.where(denom > 0)
    return pd.to_numeric(out, errors="coerce")
