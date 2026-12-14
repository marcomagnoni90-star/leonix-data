"""Static SPY/AGG mix with the same volatility as the model.

Weekly Friday rebalance, 10 bp one-way, USD. This does not change the model,
the preregistered 60/40, or showPerformance.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import importlib.util

import pandas as pd

from regime_engine.macro_global.backtest import month_end_prices, performance, run_backtest
from regime_engine.macro_global.classify import classify_regime
from regime_engine.macro_global.fetch import fetch_world_bank_gdp, fetch_world_bank_gdp_history, fetch_yahoo_daily
from regime_engine.macro_global.panel import assemble, gdp_weights, load_raw

_spec = importlib.util.spec_from_file_location(
    "evaluate_preregistered",
    Path(__file__).resolve().parent / "evaluate_preregistered.py",
)
_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_eval)
IS_END = _eval.IS_END
OOS_START = _eval.OOS_START
_benchmark_frame = _eval._benchmark_frame
_codes = _eval._codes
_metrics = _eval._metrics
_none = _eval._none
_Confirm = _eval._Confirm
_reweight = _eval._reweight

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "research" / "preregistered_results.json"
LOG = ROOT / "research" / "runs_log.csv"


def _match(levels: pd.DataFrame, target: float, dates: pd.DatetimeIndex) -> dict:
    """SPY weight whose weekly-rebalanced net volatility matches target on dates."""
    low, high = 0.0, 1.0
    best = None
    for _ in range(60):
        mid = (low + high) / 2.0
        frame = _benchmark_frame(levels, {"SPY": mid, "AGG": 1.0 - mid})
        common = frame.index.intersection(dates)
        vol = performance(frame.loc[common, "net"])["vol"]
        gap = None if vol is None else vol - target
        best = {"spy": mid, "vol": vol, "gap": gap, "frame": frame}
        if gap is None:
            break
        if abs(gap) < 1e-8:
            break
        if gap < 0:
            low = mid
        else:
            high = mid
    if best is None or best["frame"] is None:
        raise RuntimeError("mix non trovato")
    return best


def _pack(stats: dict, spy: float, target: float, matched_vol: float) -> dict:
    return {
        "rebalance": "weekly Friday",
        "spy": spy,
        "agg": 1.0 - spy,
        "targetVolatility": target,
        "matchedVolatility": matched_vol,
        "volatilityGap": None if matched_vol is None else matched_vol - target,
        "cagr": stats.get("cagr"),
        "sharpe": stats.get("sharpe"),
        "maxDrawdown": stats.get("max_drawdown"),
        "ret2022": stats.get("ret_2022"),
        "turnoverAnn": stats.get("turnover_ann"),
        "costAnn": stats.get("cost_ann"),
        "weeks": stats.get("weeks"),
        "volatility": stats.get("vol"),
    }


def _log_row(run_id: str, reason: str, book: str, sample: str, stats: dict, benchmark: str, when: str) -> dict:
    return {
        "run_id": run_id,
        "timestamp_utc": when,
        "prereg_commit": "2db8820e699b0b7a34d66747231aa7f88e7661db",
        "status": "comparison_not_used",
        "reason": reason,
        "is_end": "2016-12-31",
        "oos_start": "2017-01-01",
        "benchmark": benchmark,
        "cost_bp": 10,
        "book": book,
        "sample": sample,
        "cagr": stats.get("cagr"),
        "sharpe": stats.get("sharpe"),
        "max_drawdown": stats.get("max_drawdown"),
        "ret_2022": stats.get("ret_2022"),
        "turnover_ann": stats.get("turnover_ann"),
        "cost_ann": stats.get("cost_ann"),
        "regime_changes_per_year": stats.get("regime_changes_per_year"),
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
    if "AGG" not in prices or "SPY" not in prices:
        raise SystemExit("SPY o AGG mancante")
    levels = month_end_prices(prices)
    result = run_backtest(panel, levels)
    balanced = _benchmark_frame(levels, {"SPY": 0.6, "AGG": 0.4})
    check = _metrics(balanced, OOS_START, result.index.max())
    known = json.loads(RESULTS.read_text(encoding="utf-8"))
    stored = known["windows"]["out_of_sample"]["balanced"]["volatility"]
    if abs(check["vol"] - stored) > 1e-9:
        raise SystemExit(f"il 60/40 non torna: {check['vol']} contro {stored}")

    confirm = _Confirm(2)
    hyst = panel.copy()
    for date in hyst.index.sort_values():
        _raw, regions = _codes(hyst, date, classify_regime)
        published = confirm(
            _none(hyst.at[date, "growth"]),
            _none(hyst.at[date, "inflation"]),
            _none(hyst.at[date, "stress"]),
            _none(hyst.at[date, "liquidity"]),
            _none(hyst.at[date, "impulse"]),
        )
        weights = _reweight(hyst, bundle, date, published, regions)
        hyst.at[date, "regime"] = published
        for asset, weight in weights.items():
            hyst.at[date, asset] = weight
    hyst_result = run_backtest(hyst, levels)

    def block(frame: pd.DataFrame, start, end) -> tuple[dict, dict]:
        stats = _metrics(frame, start, end)
        window = frame.loc[(frame.index >= start) & (frame.index <= end), "net"].dropna()
        matched = _match(levels, float(stats["vol"]), window.index)
        mix_stats = _metrics(matched["frame"], start, end)
        return stats, _pack(mix_stats, matched["spy"], float(stats["vol"]), float(matched["vol"]))

    model_oos, mix_oos = block(result, OOS_START, result.index.max())
    hyst_oos, mix_hyst_oos = block(hyst_result, OOS_START, hyst_result.index.max())
    hyst_is, mix_hyst_is = block(hyst_result, hyst_result.index.min(), IS_END)
    payload = {
        "rebalance": "settimanale, ogni venerdì, 10 punti base one-way, USD",
        "note": "Il peso è quello che eguaglia la volatilità annualizzata netta del libro indicato, sulla stessa finestra. Non sostituisce il 60/40 preregistrato.",
        "model_out_of_sample": {
            "book": {key: model_oos.get(key) for key in ("cagr", "vol", "sharpe", "max_drawdown", "ret_2022", "turnover_ann", "weeks")},
            "static": mix_oos,
        },
        "hysteresis_2w_out_of_sample": {
            "book": {key: hyst_oos.get(key) for key in ("cagr", "vol", "sharpe", "max_drawdown", "ret_2022", "turnover_ann", "weeks")},
            "static": mix_hyst_oos,
        },
        "hysteresis_2w_in_sample": {
            "book": {key: hyst_is.get(key) for key in ("cagr", "vol", "sharpe", "max_drawdown", "ret_2022", "turnover_ann", "cost_ann", "regime_changes_per_year", "weeks")},
            "static": mix_hyst_is,
        },
    }
    known["equal_volatility"] = payload
    RESULTS.write_text(json.dumps(known, indent=2, default=str) + "\n", encoding="utf-8")

    when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    reason = "mix statico SPY/AGG a pari volatilità, ribilanciamento settimanale, non entra nel modello"
    rows = [
        _log_row("volmatch-model-oos", reason, "static_spy_agg", "out_of_sample", _metrics(_benchmark_frame(levels, {"SPY": mix_oos["spy"], "AGG": mix_oos["agg"]}), OOS_START, result.index.max()), f"{mix_oos['spy']:.6f} SPY / {mix_oos['agg']:.6f} AGG", when),
        _log_row("volmatch-hyst2w-oos", reason, "static_spy_agg", "out_of_sample", _metrics(_benchmark_frame(levels, {"SPY": mix_hyst_oos["spy"], "AGG": mix_hyst_oos["agg"]}), OOS_START, result.index.max()), f"{mix_hyst_oos['spy']:.6f} SPY / {mix_hyst_oos['agg']:.6f} AGG", when),
        _log_row("hysteresis-2w", "conferma due settimane, in-sample, non entra nel modello", "macro", "in_sample", hyst_is, "n/a", when),
        _log_row("volmatch-hyst2w-is", reason, "static_spy_agg", "in_sample", _metrics(_benchmark_frame(levels, {"SPY": mix_hyst_is["spy"], "AGG": mix_hyst_is["agg"]}), hyst_result.index.min(), IS_END), f"{mix_hyst_is['spy']:.6f} SPY / {mix_hyst_is['agg']:.6f} AGG", when),
    ]
    with LOG.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writerows(rows)
    print(json.dumps(payload, indent=2, default=str))


if __name__ == "__main__":
    main()
