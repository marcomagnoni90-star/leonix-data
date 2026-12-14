"""Preregistered weekly evaluation. Thresholds in classify.py stay as written.

Definitions are in research/PREREGISTRAZIONE.md, commit 2db8820.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from config.macro_global import EQUITY_SLEEVES, ONE_WAY_COST
from regime_engine.macro_global.allocate import apply_region_tilt, apply_risk_off, base_weights
from regime_engine.macro_global.backtest import buy_and_hold, month_end_prices, performance, run_backtest
from regime_engine.macro_global.classify import THRESHOLDS, classify_regime
from regime_engine.macro_global.fetch import fetch_world_bank_gdp, fetch_world_bank_gdp_history, fetch_yahoo_daily
from regime_engine.macro_global.panel import _closed_week, assemble, gdp_asof, gdp_weights, load_raw

ROOT = Path(__file__).resolve().parents[1]
IS_END = pd.Timestamp("2016-12-31")
OOS_START = pd.Timestamp("2017-01-01")
REGIONS = ("USA", "EZ", "UK", "CH", "JP", "CN", "EM")
TARGET_60 = {"SPY": 0.6, "AGG": 0.4}


def _none(value):
    if value is None or pd.isna(value):
        return None
    return float(value)


def _changes(regimes: pd.Series) -> int:
    clean = regimes.dropna()
    if len(clean) < 2:
        return 0
    return int((clean != clean.shift()).sum() - 1)


def _year_return(returns: pd.Series, year: int) -> float | None:
    window = returns[returns.index.year == year].dropna()
    if window.empty:
        return None
    return float((1.0 + window).prod() - 1.0)


def _worst_year(returns: pd.Series) -> dict | None:
    years = sorted({int(stamp.year) for stamp in returns.dropna().index})
    worst = None
    for year in years:
        value = _year_return(returns, year)
        if value is None:
            continue
        if worst is None or value < worst["return"]:
            worst = {"year": year, "return": value}
    return worst


def _metrics(result: pd.DataFrame, start, end) -> dict:
    window = result.loc[(result.index >= start) & (result.index <= end)]
    stats = performance(window["net"])
    years = stats["weeks"] / 52.0 if stats["weeks"] else 0.0
    changes = _changes(window["regime"]) if "regime" in window else 0
    turnover = float(window["turnover"].mean()) if len(window) and "turnover" in window else 0.0
    cost = turnover * ONE_WAY_COST
    stats.update({
        "ret_2022": _year_return(window["net"], 2022),
        "worst_year": _worst_year(window["net"]),
        "turnover_ann": turnover * 52.0,
        "cost_ann": cost * 52.0,
        "regime_changes_per_year": (changes / years) if years else None,
        "regime_changes": changes,
    })
    return stats


def _benchmark_frame(levels: pd.DataFrame, weights: dict[str, float]) -> pd.DataFrame:
    """Rebalance to fixed weights every Friday and charge 10 bp one-way."""
    returns = levels[list(weights)].pct_change()
    held = dict(weights)
    rows = []
    for date in returns.index:
        if any(pd.isna(returns.at[date, name]) for name in weights):
            continue
        gross = sum(held[name] * float(returns.at[date, name]) for name in weights)
        growth = {name: held[name] * (1.0 + float(returns.at[date, name])) for name in weights}
        total = sum(growth.values())
        drifted = {name: value / total for name, value in growth.items()} if total else held
        turnover = 0.5 * sum(abs(drifted.get(name, 0.0) - weights.get(name, 0.0)) for name in set(drifted) | set(weights))
        rows.append({"date": date, "net": gross - turnover * ONE_WAY_COST, "turnover": turnover, "regime": None})
        held = dict(weights)
    return pd.DataFrame(rows).set_index("date") if rows else pd.DataFrame()


def _equity(weights: dict[str, float]) -> float:
    return float(sum(weights.get(asset, 0.0) for asset in EQUITY_SLEEVES))


def _reweight(panel: pd.DataFrame, bundle: dict, date, code: str, region_regimes: dict) -> dict[str, float]:
    scores = {region: _none(panel.at[date, f"health_{region}"]) for region in REGIONS}
    weights = apply_region_tilt(base_weights(code), scores)
    return apply_risk_off(weights, region_regimes, gdp_asof(bundle, date))


def _codes(panel: pd.DataFrame, date, classify) -> tuple[str | None, dict]:
    code = classify(
        _none(panel.at[date, "growth"]),
        _none(panel.at[date, "inflation"]),
        _none(panel.at[date, "stress"]),
        _none(panel.at[date, "liquidity"]),
        _none(panel.at[date, "impulse"]),
    )
    regions = {}
    for region in REGIONS:
        regions[region] = classify(
            _none(panel.at[date, f"{region}_growth"]),
            _none(panel.at[date, f"{region}_inflation"]),
            _none(panel.at[date, f"{region}_stress"]),
            _none(panel.at[date, f"{region}_liquidity"]),
            _none(panel.at[date, f"{region}_impulse"]),
        )
    return code, regions


def _shifted(delta: float, key: str | None = None) -> dict:
    out = dict(THRESHOLDS)
    if key is None:
        return {name: value + delta for name, value in out.items()}
    out[key] = out[key] + delta
    return out


class _Confirm:
    def __init__(self, weeks: int = 2):
        self.weeks = weeks
        self.published = None
        self.pending = None
        self.count = 0

    def __call__(self, growth, inflation, stress, liquidity, impulse):
        raw = classify_regime(growth, inflation, stress, liquidity, impulse)
        if self.published is None:
            self.published = raw
            return raw
        if raw == self.published:
            self.pending = None
            self.count = 0
            return self.published
        if raw == self.pending:
            self.count += 1
        else:
            self.pending = raw
            self.count = 1
        if self.count >= self.weeks:
            self.published = raw
            self.pending = None
            self.count = 0
        return self.published


def _summary(panel: pd.DataFrame, codes: pd.Series, equity: pd.Series, baseline: pd.Series) -> dict:
    oos = codes.index >= OOS_START
    common = codes[oos].dropna().index.intersection(baseline.dropna().index)
    differ = float((codes.loc[common] != baseline.loc[common]).mean()) if len(common) else None
    last = codes.dropna().index.max() if codes.dropna().shape[0] else None
    return {
        "oos_share_regime_differs": differ,
        "oos_equity_mean": float(equity.loc[equity.index >= OOS_START].mean()) if equity.loc[equity.index >= OOS_START].shape[0] else None,
        "oos_equity_max": float(equity.loc[equity.index >= OOS_START].max()) if equity.loc[equity.index >= OOS_START].shape[0] else None,
        "latest_date": None if last is None else last.date().isoformat(),
        "latest_regime": None if last is None else codes.loc[last],
        "latest_equity": None if last is None else float(equity.loc[last]),
    }


def _row(run_id: str, status: str, reason: str, book: str, sample: str, stats: dict, benchmark: str) -> dict:
    return {
        "run_id": run_id,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "prereg_commit": "2db8820e699b0b7a34d66747231aa7f88e7661db",
        "status": status,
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
    tickers = ["SPY", "EFA", "VGK", "EWJ", "FXI", "EEM", "TLT", "TIP", "GLD", "LQD", "DBC", "ACWI", "AGG"]
    prices = {}
    for ticker in tickers:
        series = fetch_yahoo_daily(ticker, refresh=False)
        if series is not None:
            prices[ticker] = series
    if "AGG" not in prices:
        raise SystemExit("AGG mancante: il 60/40 preregistrato non si sostituisce")
    levels = month_end_prices(prices)
    result = run_backtest(panel, levels)
    spy = buy_and_hold(prices["SPY"]).reindex(result.index).dropna()
    spy_frame = pd.DataFrame({"net": spy, "turnover": 0.0, "regime": None})
    balanced = _benchmark_frame(levels, TARGET_60).reindex(result.index).dropna(subset=["net"])
    windows = {
        "in_sample": (result.index.min(), IS_END),
        "out_of_sample": (OOS_START, result.index.max()),
    }
    books = {"macro": result, "spy": spy_frame, "balanced": balanced}
    rows = []
    packed = {}
    for sample, (start, end) in windows.items():
        packed[sample] = {}
        for name, frame in books.items():
            stats = _metrics(frame, start, end)
            packed[sample][name] = stats
            rows.append(_row("prereg-2016", "kept", "divisione preregistrata", name, sample, stats, "SPY and 60% SPY / 40% AGG"))

    confirm = _Confirm(2)
    hyst = panel.copy()
    for date in hyst.index.sort_values():
        raw, regions = _codes(hyst, date, classify_regime)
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
    hyst_oos = _metrics(hyst_result, OOS_START, hyst_result.index.max())
    rows.append(_row("hysteresis-2w", "comparison_not_used", "conferma due settimane, non entra nel modello", "macro", "out_of_sample", hyst_oos, "n/a"))

    baseline_regime = panel["regime"]
    baseline_equity = panel.apply(lambda row: sum(float(row[asset]) for asset in EQUITY_SLEEVES if asset in panel.columns and pd.notna(row[asset])), axis=1)
    sensitivity = []
    scenarios = [("all", 0.1, None), ("all", -0.1, None)]
    for key in THRESHOLDS:
        scenarios.append((key, 0.1, key))
        scenarios.append((key, -0.1, key))
    for name, delta, key in scenarios:
        cuts = _shifted(delta, key)
        def classify(g, i, s, liq, imp, cuts=cuts):
            return classify_regime(g, i, s, liq, imp, cuts)
        codes = {}
        equity = {}
        for date in panel.index:
            code, regions = _codes(panel, date, classify)
            weights = _reweight(panel, bundle, date, code, regions)
            codes[date] = code
            equity[date] = _equity(weights)
        sensitivity.append({
            "name": name,
            "delta": delta,
            **_summary(panel, pd.Series(codes), pd.Series(equity), baseline_regime),
        })

    model_oos = packed["out_of_sample"]["macro"]["sharpe"]
    bal_oos = packed["out_of_sample"]["balanced"]["sharpe"]
    common = result.loc[result.index >= OOS_START, "net"].dropna().index
    common = common.intersection(balanced.loc[balanced.index >= OOS_START, "net"].dropna().index)
    model_common = performance(result.loc[common, "net"])["sharpe"]
    bal_common = performance(balanced.loc[common, "net"])["sharpe"]
    show = bool(model_common is not None and bal_common is not None and model_common > bal_common)
    payload = {
        "frequency": "W-FRI",
        "costBp": 10,
        "benchmark6040": "60% SPY / 40% AGG",
        "rule": "Il rendimento di un venerdì usa i pesi del venerdì precedente. Dati rivisti con ritardo di pubblicazione.",
        "inSample": {"start": str(result.index.min().date()), "end": "2016-12-31"},
        "outOfSample": {"start": "2017-01-01", "end": str(result.index.max().date())},
        "showPerformance": show,
        "windows": {
            sample: {
                name: {
                    "cagr": stats.get("cagr"),
                    "volatility": stats.get("vol"),
                    "maxDrawdown": stats.get("max_drawdown"),
                    "sharpe": stats.get("sharpe"),
                    "ret2022": stats.get("ret_2022"),
                    "worstYear": stats.get("worst_year"),
                    "turnoverAnn": stats.get("turnover_ann"),
                    "costAnn": stats.get("cost_ann"),
                    "regimeChangesPerYear": stats.get("regime_changes_per_year"),
                    "weeks": stats.get("weeks"),
                }
                for name, stats in books.items()
            }
            for sample, books in packed.items()
        },
    }
    dest = ROOT / "mobile" / "src" / "data" / "macro_backtest.json"
    dest.write_text(json.dumps(payload), encoding="utf-8")
    report = {
        "showPerformance": show,
        "model_oos_sharpe": model_oos,
        "balanced_oos_sharpe": bal_oos,
        "model_oos_sharpe_common_weeks": model_common,
        "balanced_oos_sharpe_common_weeks": bal_common,
        "common_oos_weeks": int(len(common)),
        "windows": payload["windows"],
        "hysteresis_oos": hyst_oos,
        "sensitivity": sensitivity,
        "baseline_oos_equity_mean": float(baseline_equity.loc[baseline_equity.index >= OOS_START].mean()),
        "baseline_oos_equity_max": float(baseline_equity.loc[baseline_equity.index >= OOS_START].max()),
        "baseline_latest_regime": str(panel["regime"].dropna().iloc[-1]),
        "baseline_latest_equity": float(baseline_equity.dropna().iloc[-1]),
        "baseline_latest_date": panel.index.max().date().isoformat(),
    }
    (ROOT / "research" / "preregistered_results.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    log_path = ROOT / "research" / "runs_log.csv"
    fields = list(rows[0].keys())
    discarded = _discarded_rows(fields)
    with log_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(discarded + rows)
    print("showPerformance", show)
    print("oos_sharpe_model", model_oos)
    print("oos_sharpe_60_40", bal_oos)
    print("wrote", dest)
    print("wrote", log_path)


def _discarded_rows(fields: list[str]) -> list[dict]:
    """Earlier split, logged as discarded. It is not the preregistered design."""
    path = Path("/opt/cursor/artifacts/macro_global_oos.csv")
    if not path.is_file():
        return []
    frame = pd.read_csv(path)
    mapping = {
        ("macro_globale", "in_sample_2006_2018"): ("macro", "in_sample"),
        ("spy", "in_sample_2006_2018"): ("spy", "in_sample"),
        ("sessanta_quaranta", "in_sample_2006_2018"): ("balanced_tlt", "in_sample"),
        ("macro_globale", "out_of_sample_2019_2026"): ("macro", "out_of_sample"),
        ("spy", "out_of_sample_2019_2026"): ("spy", "out_of_sample"),
        ("sessanta_quaranta", "out_of_sample_2019_2026"): ("balanced_tlt", "out_of_sample"),
    }
    rows = []
    for _, item in frame.iterrows():
        key = (item["book"], item["sample"])
        if key not in mapping:
            continue
        book, sample = mapping[key]
        stats = {
            "cagr": item.get("cagr"),
            "sharpe": item.get("sharpe"),
            "max_drawdown": item.get("max_drawdown"),
            "weeks": item.get("weeks"),
            "ret_2022": None,
            "turnover_ann": None,
            "cost_ann": None,
            "regime_changes_per_year": None,
        }
        row = _row("pre-2019-tlt", "discarded", "split 2006-2018/2019 e 60/40 SPY/TLT non preregistrati", book, sample, stats, "60% SPY / 40% TLT")
        row["is_end"] = "2018-12-31"
        row["oos_start"] = "2019-01-31"
        rows.append({name: row.get(name) for name in fields})
    return rows


if __name__ == "__main__":
    main()
