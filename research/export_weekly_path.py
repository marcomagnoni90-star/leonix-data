"""Write the aggregate weekly path used by the app.

Net returns in USD, 10 bp one-way. No raw Yahoo prices in the output.
The static mix is the published equal-volatility mix, 48.20% SPY / 51.80% AGG,
rebalanced every Friday. It is not refitted on each window.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pandas as pd

from regime_engine.macro_global.backtest import month_end_prices, run_backtest
from regime_engine.macro_global.fetch import fetch_world_bank_gdp, fetch_world_bank_gdp_history, fetch_yahoo_daily
from regime_engine.macro_global.panel import assemble, gdp_weights, load_raw

_spec = importlib.util.spec_from_file_location(
    "evaluate_preregistered",
    Path(__file__).resolve().parent / "evaluate_preregistered.py",
)
_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_eval)
_benchmark_frame = _eval._benchmark_frame
_metrics = _eval._metrics

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "mobile" / "src" / "data" / "weekly_path.json"
STATIC_SPY = 0.4820359945297241
EQUITY = ("SPY", "EFA", "VGK", "EWJ", "FXI", "EEM")
BONDS = ("TLT", "TIP", "LQD")


def _sum(row: pd.Series, names: tuple[str, ...]) -> float:
    total = 0.0
    for name in names:
        if name in row and pd.notna(row[name]):
            total += float(row[name])
    return total


def _book(stats: dict) -> dict:
    return {
        "cagr": stats.get("cagr"),
        "sharpe": stats.get("sharpe"),
        "maxDrawdown": stats.get("max_drawdown"),
        "volatility": stats.get("vol"),
        "ret2022": stats.get("ret_2022"),
        "turnoverAnn": stats.get("turnover_ann"),
        "costAnn": stats.get("cost_ann"),
        "regimeChangesPerYear": stats.get("regime_changes_per_year"),
        "weeks": stats.get("weeks"),
    }


def main() -> None:
    bundle = load_raw(refresh=False)
    history = fetch_world_bank_gdp_history()
    bundle["gdp_by_year"] = {year: gdp_weights(raw) for year, raw in history.items()}
    bundle["gdp"] = gdp_weights(fetch_world_bank_gdp())
    panel = assemble(bundle)
    prices = {}
    for ticker in ("SPY", "EFA", "VGK", "EWJ", "FXI", "EEM", "TLT", "TIP", "GLD", "LQD", "DBC", "AGG"):
        series = fetch_yahoo_daily(ticker, refresh=False)
        if series is not None:
            prices[ticker] = series
    levels = month_end_prices(prices)
    result = run_backtest(panel, levels)
    spy = levels["SPY"].pct_change().reindex(result.index)
    balanced = _benchmark_frame(levels, {"SPY": 0.6, "AGG": 0.4}).reindex(result.index)
    static = _benchmark_frame(levels, {"SPY": STATIC_SPY, "AGG": 1.0 - STATIC_SPY}).reindex(result.index)
    known = json.loads((ROOT / "mobile" / "src" / "data" / "macro_backtest.json").read_text(encoding="utf-8"))
    stored = known["windows"]["out_of_sample"]["macro"]["sharpe"]
    check = _metrics(result, pd.Timestamp("2017-01-01"), result.index.max())["sharpe"]
    if abs(check - stored) > 1e-9:
        raise SystemExit(f"Sharpe modello OOS {check} diverso da {stored}")

    ordered = list(panel.index.sort_values())
    left_for = {right: left for left, right in zip(ordered, ordered[1:])}
    dates = []
    regimes = []
    macro = []
    spy_r = []
    bal_r = []
    sta_r = []
    weights = []
    for date in result.index:
        if pd.isna(result.at[date, "net"]) or pd.isna(spy.at[date]) or pd.isna(balanced.at[date, "net"]) or pd.isna(static.at[date, "net"]):
            continue
        prev = left_for.get(date)
        if prev is None:
            continue
        row = panel.loc[prev]
        dates.append(date.date().isoformat())
        regimes.append(None if pd.isna(result.at[date, "regime"]) else str(result.at[date, "regime"]))
        macro.append(round(float(result.at[date, "net"]), 8))
        spy_r.append(round(float(spy.at[date]), 8))
        bal_r.append(round(float(balanced.at[date, "net"]), 8))
        sta_r.append(round(float(static.at[date, "net"]), 8))
        weights.append([
            round(_sum(row, EQUITY), 4),
            round(_sum(row, BONDS), 4),
            round(_sum(row, ("GLD",)), 4),
            round(_sum(row, ("DBC",)), 4),
            round(_sum(row, ("CASH",)), 4),
        ])

    frame = pd.DataFrame({
        "net_macro": macro,
        "net_spy": spy_r,
        "net_balanced": bal_r,
        "net_static": sta_r,
        "regime": regimes,
    }, index=pd.to_datetime(dates))

    def window_metrics(start: str, end: str) -> dict:
        books = {}
        for name, column, turnover in (
            ("macro", "net_macro", result["turnover"]),
            ("spy", "net_spy", None),
            ("balanced", "net_balanced", balanced["turnover"]),
            ("static", "net_static", static["turnover"]),
        ):
            series = frame.loc[start:end, column]
            stats = _metrics(pd.DataFrame({"net": series, "turnover": 0.0, "regime": frame.loc[series.index, "regime"]}), series.index.min(), series.index.max())
            if turnover is not None:
                aligned = turnover.reindex(series.index).dropna()
                if len(aligned):
                    stats["turnover_ann"] = float(aligned.mean()) * 52.0
                    stats["cost_ann"] = stats["turnover_ann"] * 0.001
            if name != "macro":
                stats["regime_changes_per_year"] = 0.0
            books[name] = _book(stats)
        return books

    # Published IS/OOS figures for the three preregistered books stay as computed
    # in the preregistered run. The static mix and the full sample are computed here.
    published = known["windows"]
    metrics = {
        "out_of_sample": window_metrics("2017-01-01", "2026-12-31"),
        "in_sample": window_metrics("1900-01-01", "2016-12-31"),
        "full": window_metrics("1900-01-01", "2026-12-31"),
        "gfc": window_metrics("2007-10-01", "2009-03-31"),
        "covid": window_metrics("2020-02-01", "2020-04-30"),
        "y2022": window_metrics("2022-01-01", "2022-12-31"),
    }
    for sample in ("out_of_sample", "in_sample"):
        for book in ("macro", "spy", "balanced"):
            src = published[sample][book]
            metrics[sample][book] = {
                "cagr": src["cagr"],
                "sharpe": src["sharpe"],
                "maxDrawdown": src["maxDrawdown"],
                "volatility": src["volatility"],
                "ret2022": src["ret2022"],
                "turnoverAnn": src["turnoverAnn"],
                "costAnn": src["costAnn"],
                "regimeChangesPerYear": src["regimeChangesPerYear"],
                "weeks": src["weeks"],
            }

    payload = {
        "liveFrom": "2026-12-12",
        "equalVolSpy": STATIC_SPY,
        "equalVolAgg": 1.0 - STATIC_SPY,
        "rebalance": "weekly Friday",
        "classes": ["equity", "bonds", "gold", "commodities", "cash"],
        "metrics": metrics,
        "dates": dates,
        "regime": regimes,
        "macro": macro,
        "spy": spy_r,
        "balanced": bal_r,
        "static": sta_r,
        "weights": weights,
    }
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("weeks", len(dates), "bytes", OUT.stat().st_size)
    print("static oos sharpe", metrics["out_of_sample"]["static"]["sharpe"])
    print("static oos dd", metrics["out_of_sample"]["static"]["maxDrawdown"])


if __name__ == "__main__":
    main()
