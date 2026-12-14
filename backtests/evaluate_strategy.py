"""Walk-forward evaluation of the current regime-and-allocation strategy.

Decision at the month-end close, using only prices and macro series up to that
close. Weights earn the subsequent close-to-close returns. A one-day execution
delay is reported separately. FRED series, when present, are shifted by a
publication lag. Transaction cost is a flat one-way slippage on turnover.

    python -m backtests.evaluate_strategy
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from backtests.performance import compound, summarize
from backtests.point_in_time import (
    month_end_dates,
    one_way_turnover,
    tradable_weights,
)
from copilot_engine.pipeline import build_market_state
from regime_engine.illustrative_allocation import equity_fraction, implementation_blend
from data_engine.data_loader import load_macro_data, load_price_data
from data_engine.fred_cache import splice_official_spreads
from data_engine.liquidity_loader import load_fred_series
from config.settings import ASSETS, FRED_SERIES, MACRO_TICKERS, START_DATE, get_fred_api_key
from regime_engine import hmm_regime, regime_features
from regime_engine.hmm_regime import compute_hmm_regime_outputs
from regime_engine.regime_probability import compute_regime_probability_history

PERIODS = [
    ("gfc", "GFC 2007-2009", "2007-10-01", "2009-03-31"),
    ("bull_2010s", "Rialzo 2010-2019", "2010-01-01", "2019-12-31"),
    ("covid_2020", "COVID 2020", "2020-02-01", "2020-12-31"),
    ("rates_2022", "Rialzo tassi 2022", "2022-01-01", "2022-12-31"),
    ("post_2023", "2023-oggi", "2023-01-01", None),
    ("full", "Storia intera", None, None),
    ("in_sample", "In-sample 2007-2016", "2007-01-01", "2016-12-31"),
    ("out_of_sample", "Out-of-sample 2017-2026", "2017-01-01", None),
]

# A cut to a more defensive map is traded in full. An increase covers three
# quarters of the gap. A small change still uses the older halfway step.
# A leftover move under 10% one-way is ignored. Round choices, not a search.
REBALANCE_BLEND = 0.50
NO_TRADE_TURNOVER = 0.10

RISK_ON = {"Expansion", "Bubble Risk"}
RISK_OFF = {"Deleveraging", "Stress", "Crash", "Panic"}

BOOK_LABELS = {
    "strategy": "Strategia",
    "strategy_delay_1d": "Strategia, close successivo",
    "strategy_leaky": "Strategia con look-ahead",
    "spy": "SPY",
    "balanced_60_40": "60/40 SPY/TLT",
}


def _load_inputs(save_local: bool) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    prices = load_price_data(ASSETS, START_DATE, save_local=save_local, filename="asset_prices.csv")
    macro = load_macro_data(MACRO_TICKERS, START_DATE, save_local=save_local, filename="macro_prices.csv")
    liquidity = load_fred_series(
        FRED_SERIES,
        get_fred_api_key(required=False),
        save_local=False,
        filename="macro_liquidity.csv",
        point_in_time=True,
    )
    prices.index = pd.to_datetime(prices.index)
    macro.index = pd.to_datetime(macro.index)
    prices = prices.sort_index()
    macro = macro.sort_index().reindex(prices.index).ffill()

    notes = {
        "price_start": str(prices.index.min().date()),
        "price_end": str(prices.index.max().date()),
        "n_price_rows": int(len(prices)),
        "macro_columns": list(macro.columns),
        "missing_macro": sorted(set(MACRO_TICKERS) - set(macro.columns)),
        "fred_available": bool(liquidity is not None and not liquidity.empty),
        "fred_point_in_time": True,
    }
    if liquidity is None or liquidity.empty:
        liquidity = pd.DataFrame(index=prices.index)
        notes["fred_note"] = (
            "Cache FRED dei dati rivisti con ritardo di pubblicazione assente. Il backtest non usa liquidità, "
            "inflazione, spread di credito né NFCI."
        )
    else:
        liquidity, spread_info = splice_official_spreads(liquidity, prices)
        coverage = list(liquidity.attrs.get("coverage", []))
        # Keep weekend release dates, carry the last known print onto the next session,
        # then drop non-trading days. ffill never reads a later release.
        liquidity = liquidity.sort_index()
        calendar = liquidity.index.union(prices.index).sort_values()
        liquidity = liquidity.reindex(calendar).ffill().reindex(prices.index)
        notes["fred_coverage"] = coverage
        notes["credit_spread_proxy"] = spread_info
        notes["fred_note"] = (
            "Valori FRED usabili solo dalla first_release_date. "
            "Le serie giornaliere senza vintage (tassi, breakeven, spread ICE) "
            "entrano il giorno lavorativo successivo. "
            "HY_SPREAD e IG_SPREAD prima del primo print ICE usano il proxy HYG/LQD contro TLT."
        )
    return prices, macro, liquidity, notes


def _cache_causal_histories(
    prices: pd.DataFrame,
    macro: pd.DataFrame,
    liquidity: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    features = regime_features.build_regime_feature_history(prices, macro, liquidity)
    probability_history = compute_regime_probability_history(features)
    hmm = compute_hmm_regime_outputs(features)
    return features, probability_history, hmm["regime_history"]


def _implement_weights(previous: pd.Series, target: pd.Series) -> tuple[pd.Series, float]:
    """Move toward the new map. Cuts are immediate; additions take most of one step."""
    if previous.empty or (len(previous) == 1 and float(previous.get("CASH", 0.0)) == 1.0):
        turnover = one_way_turnover(previous, target) if not previous.empty else 1.0
        return target, turnover
    blend = implementation_blend(equity_fraction(previous), equity_fraction(target))
    keys = set(previous.index) | set(target.index)
    blended = pd.Series(
        {
            key: (1.0 - blend) * float(previous.get(key, 0.0))
            + blend * float(target.get(key, 0.0))
            for key in keys
        },
        dtype=float,
    )
    blended = blended[blended > 1e-6]
    blended = blended / float(blended.sum())
    turnover = one_way_turnover(previous, blended)
    if turnover < NO_TRADE_TURNOVER:
        return previous, 0.0
    return blended, turnover


def _weights_on_dates(
    prices: pd.DataFrame,
    macro: pd.DataFrame,
    liquidity: pd.DataFrame,
    dates: pd.DatetimeIndex,
    *,
    causal: bool,
    features: pd.DataFrame | None = None,
    probability_history: pd.DataFrame | None = None,
    hmm_regimes: pd.Series | None = None,
) -> pd.DataFrame:
    previous = pd.Series({"CASH": 1.0}, dtype=float)
    rows = []
    regime_features.CAUSAL_FEATURE_FILL = causal
    hmm_regime.CAUSAL_STANDARDIZE = causal
    try:
        for i, decision in enumerate(dates, start=1):
            price_slice = prices.loc[:decision]
            macro_slice = macro.loc[:decision]
            liquidity_slice = liquidity.loc[:decision] if liquidity is not None else pd.DataFrame()
            use_cache = causal and features is not None
            state = build_market_state(
                price_slice,
                macro_slice,
                liquidity_slice,
                precomputed_features=features if use_cache else None,
                precomputed_probability_history=probability_history if use_cache else None,
                precomputed_hmm_regimes=hmm_regimes if use_cache else None,
            )
            target = tradable_weights(state["allocation"], prices.loc[decision])
            weights, turnover = _implement_weights(previous, target)
            rows.append(
                {
                    "date": pd.Timestamp(decision),
                    "regime": state["final_regime"],
                    "risk_state": state["risk_state"],
                    "hmm_regime": state["hmm_regime"],
                    "probability_regime": state["probability_regime"],
                    "turnover": turnover,
                    "allocation_key": state.get("allocation_key"),
                    "weights": weights,
                }
            )
            previous = weights
            if i == 1 or i % 12 == 0 or i == len(dates):
                print(f"  [{i}/{len(dates)}] {pd.Timestamp(decision).date()} {state['final_regime']}", flush=True)
    finally:
        regime_features.CAUSAL_FEATURE_FILL = True
        hmm_regime.CAUSAL_STANDARDIZE = True

    return pd.DataFrame(rows).set_index("date")


def _execution_map(index: pd.DatetimeIndex, decisions: pd.DatetimeIndex, lag_days: int) -> dict[pd.Timestamp, pd.Timestamp]:
    positions = {pd.Timestamp(date): i for i, date in enumerate(index)}
    mapping = {}
    for decision in decisions:
        slot = positions[pd.Timestamp(decision)] + lag_days
        if slot < len(index):
            mapping[pd.Timestamp(decision)] = pd.Timestamp(index[slot])
    return mapping


def daily_book_returns(
    prices: pd.DataFrame,
    decisions: pd.DataFrame,
    cost_rate: float,
    execution_lag: int = 0,
) -> tuple[pd.Series, pd.Series]:
    """Close-to-close returns, letting weights drift between rebalances.

    On the execution close the book still earns the pre-trade weights, then
    pays slippage against the drifted weights and resets to the new target.
    `execution_lag=0` trades that close. `execution_lag=1` trades the next close.
    The second series is one-way turnover on execution dates.
    """
    traded = prices.sort_index().ffill()
    returns = traded.pct_change()
    index = pd.DatetimeIndex(traded.index)
    mapping = _execution_map(index, pd.DatetimeIndex(decisions.index), execution_lag)
    if not mapping:
        return pd.Series(dtype=float), pd.Series(dtype=float)

    executed = {execution: decisions.loc[decision, "weights"] for decision, execution in mapping.items()}
    first = min(executed)
    held = pd.Series({"CASH": 1.0}, dtype=float)
    out = []
    turnover_rows = []
    for date, row in returns.iterrows():
        if date < first:
            continue
        growth: dict[str, float] = {}
        asset_return = 0.0
        for asset, weight in held.items():
            change = 0.0
            if asset != "CASH":
                observed = row.get(asset, np.nan)
                change = 0.0 if pd.isna(observed) else float(observed)
                asset_return += float(weight) * change
            growth[asset] = float(weight) * (1.0 + change)
        gross = sum(growth.values())
        drifted = pd.Series({key: value / gross for key, value in growth.items()}) if gross > 0 else held
        cost = 0.0
        if date in executed:
            target = executed[date]
            turnover = one_way_turnover(drifted, target)
            cost = turnover * cost_rate
            turnover_rows.append((date, turnover))
            held = target
        else:
            held = drifted
        out.append((date, (1.0 + asset_return) * (1.0 - cost) - 1.0))
    daily = pd.Series({date: value for date, value in out}, dtype=float).sort_index()
    turnover = pd.Series({date: value for date, value in turnover_rows}, dtype=float).sort_index()
    return daily, turnover


def _period_mask(index: pd.DatetimeIndex, start: str | None, end: str | None) -> pd.Series:
    mask = pd.Series(True, index=index)
    if start is not None:
        mask &= index >= pd.Timestamp(start)
    if end is not None:
        mask &= index <= pd.Timestamp(end)
    return mask


def _holding_returns(daily: pd.Series, rebalance_index: pd.DatetimeIndex) -> pd.Series:
    """Compound daily returns from one rebalance date to the next."""
    if daily.empty:
        return pd.Series(dtype=float)
    dates = [pd.Timestamp(date) for date in pd.DatetimeIndex(rebalance_index) if date >= daily.index.min() and date <= daily.index.max()]
    if len(dates) < 2:
        return pd.Series(dtype=float)
    values = {}
    for left, right in zip(dates[:-1], dates[1:]):
        window = daily.loc[(daily.index > left) & (daily.index <= right)]
        if window.empty:
            continue
        values[right] = float((1.0 + window).prod() - 1.0)
    return pd.Series(values, dtype=float)


def _metrics_table(books: dict[str, pd.Series], rebalance_returns: dict[str, pd.Series], turnovers: dict[str, pd.Series]) -> pd.DataFrame:
    rows = []
    spy_holdings = rebalance_returns.get("spy")
    for period_id, label, start, end in PERIODS:
        for name, daily in books.items():
            mask = _period_mask(daily.index, start, end)
            window = daily.loc[mask]
            holdings = rebalance_returns.get(name, pd.Series(dtype=float))
            holding_window = holdings.loc[_period_mask(holdings.index, start, end).to_numpy()] if len(holdings) else holdings
            spy_window = None
            if spy_holdings is not None and len(spy_holdings):
                spy_window = spy_holdings.loc[_period_mask(spy_holdings.index, start, end).to_numpy()]
            stats = summarize(window, holding_window, spy_window)
            turnover = turnovers.get(name, pd.Series(dtype=float))
            turnover_window = turnover.loc[_period_mask(turnover.index, start, end)] if len(turnover) else turnover
            # Drop only the global funding trade from cash, not the first trade of each window.
            if len(turnover) and len(turnover_window):
                ongoing = turnover_window.drop(labels=[turnover.index[0]], errors="ignore")
            else:
                ongoing = turnover_window
            years = stats["n_days"] / 252 if stats["n_days"] else float("nan")
            stats.update(
                {
                    "period": period_id,
                    "period_label": label,
                    "book": name,
                    "book_label": BOOK_LABELS.get(name, name),
                    "start": str(window.index.min().date()) if len(window) else None,
                    "end": str(window.index.max().date()) if len(window) else None,
                    "avg_turnover": float(ongoing.mean()) if len(ongoing) else 0.0,
                    "annual_turnover": float(ongoing.sum() / years) if years and len(ongoing) else 0.0,
                }
            )
            rows.append(stats)
    columns = [
        "period",
        "period_label",
        "book",
        "book_label",
        "start",
        "end",
        "n_days",
        "cagr",
        "volatility",
        "sharpe",
        "sortino",
        "max_drawdown",
        "calmar",
        "hit_rate",
        "beat_benchmark",
        "avg_turnover",
        "annual_turnover",
    ]
    return pd.DataFrame(rows)[columns]


def _regime_quality(decisions: pd.DataFrame, spy: pd.Series) -> pd.DataFrame:
    spy = spy.ffill()
    dates = list(decisions.index)
    records = []
    for left, right in zip(dates[:-1], dates[1:]):
        if left not in spy.index or right not in spy.index:
            continue
        forward = float(spy.loc[right] / spy.loc[left] - 1.0)
        regime = str(decisions.loc[left, "regime"])
        if regime in RISK_ON:
            hit = forward > 0
            direction = "risk_on"
        elif regime in RISK_OFF:
            hit = forward <= 0
            direction = "risk_off"
        else:
            hit = np.nan
            direction = "neutral"
        records.append(
            {
                "date": left,
                "next_date": right,
                "regime": regime,
                "direction": direction,
                "spy_forward": forward,
                "hit": hit,
            }
        )
    detail = pd.DataFrame(records)
    if detail.empty:
        return detail

    rows = []
    for period_id, label, start, end in PERIODS:
        mask = _period_mask(pd.DatetimeIndex(detail["date"]), start, end)
        window = detail.loc[mask.to_numpy()]
        directional = window[window["direction"] != "neutral"]
        rows.append(
            {
                "period": period_id,
                "period_label": label,
                "n_rebalances": int(len(window)),
                "directional_hit_rate": float(directional["hit"].mean()) if len(directional) else float("nan"),
                "neutral_share": float((window["direction"] == "neutral").mean()) if len(window) else float("nan"),
                "risk_on_share": float((window["direction"] == "risk_on").mean()) if len(window) else float("nan"),
                "risk_off_share": float((window["direction"] == "risk_off").mean()) if len(window) else float("nan"),
                "spy_when_risk_on": float(window.loc[window["direction"] == "risk_on", "spy_forward"].mean()) if (window["direction"] == "risk_on").any() else float("nan"),
                "spy_when_risk_off": float(window.loc[window["direction"] == "risk_off", "spy_forward"].mean()) if (window["direction"] == "risk_off").any() else float("nan"),
            }
        )
    by_regime = (
        detail.groupby("regime", dropna=False)
        .agg(n=("spy_forward", "size"), avg_spy_forward=("spy_forward", "mean"), hit_rate=("hit", "mean"))
        .reset_index()
    )
    by_regime.insert(0, "period", "full_by_regime")
    summary = pd.DataFrame(rows)
    return pd.concat([summary, by_regime], ignore_index=True)


def _plot(equity: pd.DataFrame, output_dir: Path, metrics: pd.DataFrame) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    shown = [column for column in ["strategy", "spy", "balanced_60_40", "strategy_delay_1d"] if column in equity.columns]
    curves = equity[shown]
    normalized = pd.DataFrame(index=curves.index)
    for column in shown:
        series = curves[column].dropna()
        normalized[column] = curves[column] / float(series.iloc[0])

    fig, ax = plt.subplots(figsize=(11, 6))
    for column in shown:
        ax.plot(normalized.index, normalized[column], label=BOOK_LABELS.get(column, column), linewidth=1.6)
    ax.set_yscale("log")
    ax.set_title("Curve di equity, base 1 al primo ribilanciamento")
    ax.set_ylabel("Capitale (scala log)")
    ax.legend(frameon=False)
    ax.grid(True, which="both", axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(output_dir / "equity_curves.png", dpi=140)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 6))
    for column in ["strategy", "spy", "balanced_60_40"]:
        if column not in equity.columns:
            continue
        level = equity[column].dropna()
        drawdown = level / level.cummax() - 1.0
        ax.plot(drawdown.index, drawdown, label=BOOK_LABELS.get(column, column), linewidth=1.4)
    ax.set_title("Drawdown")
    ax.set_ylabel("Drawdown")
    ax.legend(frameon=False)
    ax.grid(True, axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(output_dir / "drawdowns.png", dpi=140)
    plt.close(fig)

    period_order = [item[0] for item in PERIODS]
    plot_metrics = metrics[metrics["book"].isin(["strategy", "spy", "balanced_60_40"])].copy()
    fig, ax = plt.subplots(figsize=(11, 6))
    width = 0.25
    x = np.arange(len(period_order))
    for offset, book in enumerate(["strategy", "spy", "balanced_60_40"]):
        subset = plot_metrics[plot_metrics["book"] == book].set_index("period").reindex(period_order)
        ax.bar(x + (offset - 1) * width, subset["cagr"] * 100, width=width, label=BOOK_LABELS[book])
    ax.axhline(0, color="black", linewidth=0.6)
    ax.set_xticks(x)
    ax.set_xticklabels([dict((item[0], item[1]) for item in PERIODS)[key] for key in period_order], rotation=20, ha="right")
    ax.set_ylabel("CAGR %")
    ax.set_title("CAGR per periodo")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(output_dir / "cagr_by_period.png", dpi=140)
    plt.close(fig)


def _forward_spy(spy: pd.Series, date: pd.Timestamp, sessions: int) -> float:
    if date not in spy.index:
        return float("nan")
    position = spy.index.get_loc(date)
    if isinstance(position, slice) or not isinstance(position, (int, np.integer)):
        return float("nan")
    end = position + sessions
    if end >= len(spy.index):
        return float("nan")
    start_px = float(spy.iloc[position])
    end_px = float(spy.iloc[end])
    if start_px <= 0:
        return float("nan")
    return end_px / start_px - 1.0


def _regime_validation(decisions: pd.DataFrame, prices: pd.DataFrame) -> pd.DataFrame:
    spy = prices["SPY"].ffill()
    rows = []
    detail = []
    for date, row in decisions.iterrows():
        detail.append(
            {
                "date": pd.Timestamp(date),
                "regime": row["regime"],
                "forward_1m": _forward_spy(spy, pd.Timestamp(date), 21),
                "forward_3m": _forward_spy(spy, pd.Timestamp(date), 63),
            }
        )
    frame = pd.DataFrame(detail)
    n = max(len(frame), 1)
    for regime, group in frame.groupby("regime"):
        one = group["forward_1m"].dropna()
        three = group["forward_3m"].dropna()
        rows.append(
            {
                "kind": "regime",
                "name": regime,
                "months": int(len(group)),
                "share": len(group) / n,
                "mean_forward_1m_spy": float(one.mean()) if len(one) else float("nan"),
                "mean_forward_3m_spy": float(three.mean()) if len(three) else float("nan"),
                "drawdown_hit_rate": float((one < 0).mean()) if len(one) else float("nan"),
            }
        )
    episodes = [
        ("2008-09-01", "2009-03-31", "GFC acuto", {"Crash", "Panic"}),
        ("2007-12-01", "2009-06-30", "NBER 2007-2009", {"Crash", "Panic", "Stress"}),
        ("2013-01-01", "2016-12-31", "Espansione in-sample", {"Expansion", "Neutral", "Bubble Risk"}),
        ("2020-02-01", "2020-04-30", "COVID", {"Crash", "Panic", "Stress"}),
        ("2020-02-01", "2020-04-30", "NBER 2020", {"Crash", "Panic", "Stress"}),
        ("2022-01-01", "2022-10-31", "Stretta 2022", {"Deleveraging", "Stress", "Crash"}),
        ("2017-01-01", "2019-12-31", "Espansione out-of-sample", {"Expansion", "Neutral", "Bubble Risk"}),
    ]
    for start, end, name, expected in episodes:
        window = frame[(frame["date"] >= pd.Timestamp(start)) & (frame["date"] <= pd.Timestamp(end))]
        if window.empty:
            continue
        rows.append(
            {
                "kind": "episode",
                "name": name,
                "months": int(len(window)),
                "share": float(window["regime"].isin(expected).mean()),
                "mean_forward_1m_spy": float(window["forward_1m"].mean()),
                "mean_forward_3m_spy": float(window["forward_3m"].mean()),
                "drawdown_hit_rate": float((window["forward_1m"] < 0).mean()),
            }
        )
    return pd.DataFrame(rows)


def _flatten_rebalances(decisions: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for date, row in decisions.iterrows():
        weights = row["weights"]
        flat = {
            "date": pd.Timestamp(date).date().isoformat(),
            "regime": row["regime"],
            "risk_state": row.get("risk_state"),
            "hmm_regime": row.get("hmm_regime"),
            "probability_regime": row.get("probability_regime"),
            "turnover": row["turnover"],
            "allocation_key": row.get("allocation_key"),
        }
        for asset, weight in weights.items():
            flat[f"w_{asset}"] = float(weight)
        rows.append(flat)
    return pd.DataFrame(rows)


def run_evaluation(
    output_dir: Path,
    cost_bps: float = 10.0,
    min_history: int = 252,
    compare_leakage: bool = True,
    save_local: bool = True,
) -> pd.DataFrame:
    output_dir.mkdir(parents=True, exist_ok=True)
    print("Carico i prezzi e le serie macro...", flush=True)
    prices, macro, liquidity, notes = _load_inputs(save_local=save_local)
    dates = month_end_dates(prices.index, min_history=min_history)
    if len(dates) < 3:
        raise RuntimeError("Storico troppo corto per un backtest mensile.")

    print(f"Precomputo feature e regimi causali ({len(dates)} mesi)...", flush=True)
    features, probability_history, hmm_regimes = _cache_causal_histories(prices, macro, liquidity)
    print("Ribilanciamenti della strategia...", flush=True)
    strategy = _weights_on_dates(
        prices,
        macro,
        liquidity,
        dates,
        causal=True,
        features=features,
        probability_history=probability_history,
        hmm_regimes=hmm_regimes,
    )

    leaky = None
    if compare_leakage:
        print("Confronto con la versione che guarda avanti nel campione...", flush=True)
        leaky = _weights_on_dates(prices, macro, liquidity, dates, causal=False)

    cost_rate = cost_bps / 10_000.0
    balanced = []
    for date in dates:
        weights = tradable_weights(
            pd.DataFrame({"asset": ["SPY", "TLT"], "weight": [0.6, 0.4]}),
            prices.loc[date],
        )
        balanced.append({"date": date, "weights": weights, "regime": "benchmark"})
    balanced_weights = pd.DataFrame(balanced).set_index("date")
    spy_target = tradable_weights(pd.DataFrame({"asset": ["SPY"], "weight": [1.0]}), prices.loc[dates[0]])
    spy_weights = pd.DataFrame(
        [{"date": date, "weights": spy_target, "regime": "benchmark"} for date in dates]
    ).set_index("date")

    simulated = {
        "strategy": daily_book_returns(prices, strategy, cost_rate, execution_lag=1),
        "spy": daily_book_returns(prices, spy_weights, cost_rate, execution_lag=0),
        "balanced_60_40": daily_book_returns(prices, balanced_weights, cost_rate, execution_lag=0),
    }
    if leaky is not None:
        simulated["strategy_leaky"] = daily_book_returns(prices, leaky, cost_rate, execution_lag=1)

    books_daily = {name: pair[0] for name, pair in simulated.items()}
    turnovers = {name: pair[1] for name, pair in simulated.items()}
    equity = pd.DataFrame({name: compound(series) for name, series in books_daily.items()})
    rebalance_returns = {name: _holding_returns(series, dates) for name, series in books_daily.items()}

    metrics = _metrics_table(books_daily, rebalance_returns, turnovers)
    quality = _regime_quality(strategy, prices["SPY"])
    agreement = None
    if leaky is not None:
        causal_regimes = strategy[["regime"]].rename(columns={"regime": "regime_causal"})
        leaky_regimes = leaky[["regime"]].rename(columns={"regime": "regime_leaky"})
        both = causal_regimes.join(leaky_regimes, how="inner")
        agreement = float((both["regime_causal"] == both["regime_leaky"]).mean())
        notes["regime_agreement_causal_vs_leaky"] = agreement

    notes.update(
        {
            "cost_bps_one_way": cost_bps,
            "rebalance": "month_end_close",
            "execution": "next close after the decision date",
            "rebalance_blend": "1.0 when equity weight falls by more than 5 points, 0.75 when it rises by more than 5 points, 0.50 otherwise",
            "no_trade_turnover": NO_TRADE_TURNOVER,
            "risk_free_rate": 0.0,
            "cash_yield": 0.0,
            "min_history_days": min_history,
            "n_rebalances": int(len(dates)),
            "first_rebalance": str(pd.Timestamp(dates[0]).date()),
            "last_rebalance": str(pd.Timestamp(dates[-1]).date()),
            "survivorship": (
                "Universo ETF fisso di oggi. Un nome entra solo dal primo prezzo Yahoo "
                "positivo; prima il peso viene azzerato e rinormalizzato. Non ci sono "
                "ETF delistati alternativi."
            ),
            "lookahead_fix": (
                "Standardizzazione HMM a media/varianza expanding, senza bfill delle feature. "
                "Il confronto strategy_leaky riaccende bfill e la z-score sull'intero campione."
            ),
        }
    )

    metrics.to_csv(output_dir / "metrics.csv", index=False)
    equity.to_csv(output_dir / "equity_curves.csv")
    _flatten_rebalances(strategy).to_csv(output_dir / "rebalances.csv", index=False)
    quality.to_csv(output_dir / "regime_quality.csv", index=False)
    validation = _regime_validation(strategy, prices)
    validation.to_csv(output_dir / "regime_validation.csv", index=False)
    (output_dir / "assumptions.json").write_text(json.dumps(notes, indent=2), encoding="utf-8")
    _plot(equity, output_dir, metrics)

    print("\n=== CAGR / Sharpe / Max DD ===", flush=True)
    preview = metrics.pivot(index="period_label", columns="book", values="cagr")
    print((preview * 100).round(2).to_string(), flush=True)
    print(f"\nRisultati in {output_dir}", flush=True)
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="Valutazione walk-forward della strategia macro")
    parser.add_argument("--output-dir", default="outputs/evaluation")
    parser.add_argument("--cost-bps", type=float, default=10.0, help="Costo one-way in basis point sul turnover")
    parser.add_argument("--min-history", type=int, default=252)
    parser.add_argument("--no-leakage", action="store_true", help="Non ricalcolare la versione con look-ahead")
    parser.add_argument("--no-save-cache", action="store_true")
    args = parser.parse_args()
    run_evaluation(
        output_dir=Path(args.output_dir),
        cost_bps=args.cost_bps,
        min_history=args.min_history,
        compare_leakage=not args.no_leakage,
        save_local=not args.no_save_cache,
    )


if __name__ == "__main__":
    main()
