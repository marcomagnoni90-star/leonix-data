#!/usr/bin/env python3
"""Weekly backtest of the global macro regime. Writes artifacts only.

Uses revised data delayed by the publication lag, not a vintage archive.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from regime_engine.macro_global.backtest import buy_and_hold, fixed_mix, month_end_prices, performance, run_backtest
from regime_engine.macro_global.catalog import EXCLUDED
from regime_engine.macro_global.fetch import fetch_world_bank_gdp, fetch_world_bank_gdp_history, fetch_yahoo_daily
from regime_engine.macro_global.panel import assemble, gdp_weights, latest_reading, load_raw

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = Path("/opt/cursor/artifacts")
CURVE = ROOT / "results_v3" / "equity_curves.csv"


def _fmt(value, digits=2, pct=False):
    if value is None or pd.isna(value):
        return ""
    if pct:
        return f"{100 * value:.2f}%"
    return f"{value:.{digits}f}"


def _wealth(returns: pd.Series) -> pd.Series:
    clean = returns.dropna()
    return (1.0 + clean).cumprod()


def _drawdown(wealth: pd.Series) -> pd.Series:
    return wealth / wealth.cummax() - 1.0


def _month_end_strategy() -> pd.Series:
    frame = pd.read_csv(CURVE)
    date_col = frame.columns[0]
    frame[date_col] = pd.to_datetime(frame[date_col])
    frame["strategy"] = pd.to_numeric(frame["strategy"], errors="coerce")
    frame = frame.dropna(subset=["strategy"]).set_index(date_col).sort_index()
    monthly = frame["strategy"].resample("ME").last().dropna()
    monthly.index = monthly.index.to_period("M").to_timestamp("M")
    return monthly.pct_change().dropna()


def _num(value):
    if value is None or pd.isna(value):
        return None
    return float(value)


def _pack(row: dict) -> dict:
    return {
        "cagr": _num(row.get("cagr")),
        "volatility": _num(row.get("vol")),
        "maxDrawdown": _num(row.get("max_drawdown")),
        "sharpe": _num(row.get("sharpe")),
        "weeks": None if row.get("weeks") is None or pd.isna(row.get("weeks")) else int(row.get("weeks")),
        "regimeChanges": None if row.get("regime_changes") is None or pd.isna(row.get("regime_changes")) else int(row.get("regime_changes")),
    }


def _write_app_backtest(table: pd.DataFrame, samples: list[dict], books: dict) -> None:
    """Numbers the app shows. This file is not results_v3."""
    windows = {
        "full": {},
        "in_sample": {},
        "out_of_sample": {},
    }
    names = {"macro_globale": "macro", "spy": "spy", "sessanta_quaranta": "balanced"}
    for book, key in names.items():
        if book in table.index:
            windows["full"][key] = _pack(table.loc[book].to_dict())
    sample_key = {"in_sample_2006_2018": "in_sample", "out_of_sample_2019_2026": "out_of_sample"}
    for row in samples:
        window = sample_key.get(row.get("sample"))
        key = names.get(row.get("book"))
        if window and key:
            windows[window][key] = _pack(row)
    curve = pd.DataFrame({
        name: _wealth(books[src])
        for name, src in (("macro", "macro_globale"), ("spy", "spy"), ("balanced", "sessanta_quaranta"))
        if src in books
    }).dropna(how="any")
    if not curve.empty:
        curve = curve.div(curve.iloc[0]) * 100.0
    payload = {
        "frequency": "W-FRI",
        "costBp": 10,
        "rule": "Il rendimento di un venerdì usa i pesi del venerdì precedente.",
        "inSample": {"start": "2006-01-31", "end": "2018-12-31"},
        "outOfSample": {"start": "2019-01-31", "end": "2026-12-31"},
        "windows": windows,
        "dates": [stamp.date().isoformat() for stamp in curve.index] if not curve.empty else [],
        "macro": [round(float(value), 2) for value in curve["macro"]] if "macro" in curve else [],
        "spy": [round(float(value), 2) for value in curve["spy"]] if "spy" in curve else [],
        "balanced": [round(float(value), 2) for value in curve["balanced"]] if "balanced" in curve else [],
    }
    dest = ROOT / "mobile" / "src" / "data" / "macro_backtest.json"
    dest.write_text(json.dumps(payload), encoding="utf-8")
    (ARTIFACTS / "macro_backtest.json").write_text(dest.read_text(encoding="utf-8"), encoding="utf-8")


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    bundle = load_raw(refresh=False)
    history = fetch_world_bank_gdp_history()
    bundle["gdp_by_year"] = {year: gdp_weights(raw) for year, raw in history.items()}
    bundle["gdp"] = gdp_weights(fetch_world_bank_gdp())
    panel = assemble(bundle)
    tickers = ["SPY", "EFA", "VGK", "EWJ", "FXI", "EEM", "TLT", "TIP", "GLD", "LQD", "DBC", "ACWI"]
    prices = {}
    for ticker in tickers:
        series = fetch_yahoo_daily(ticker, refresh=False)
        if series is not None:
            prices[ticker] = series
    price_frame = month_end_prices(prices)
    result = run_backtest(panel, price_frame)
    if result.empty:
        raise SystemExit("backtest vuoto")

    books = {"macro_globale": result["net"]}
    if "SPY" in prices:
        books["spy"] = buy_and_hold(prices["SPY"]).reindex(result.index)
    old = _month_end_strategy()
    common = result.index.intersection(old.index)
    books["modello_attuale"] = old.reindex(common)
    mix_60 = fixed_mix(price_frame, {"SPY": 0.6, "TLT": 0.4})
    books["sessanta_quaranta"] = mix_60.reindex(result.index)
    if "ACWI" in price_frame:
        acwi = buy_and_hold(prices["ACWI"])
        books["acwi"] = acwi.reindex(result.index)
    if {"SPY", "EFA"}.issubset(price_frame.columns):
        proxy = fixed_mix(price_frame, {"SPY": 0.55, "EFA": 0.45})
        books["proxy_globale"] = proxy.reindex(result.index)

    overlap = result.index
    for name in ("modello_attuale", "sessanta_quaranta"):
        if name in books:
            overlap = overlap.intersection(books[name].dropna().index)
    rows = []
    for name, series in books.items():
        stats = performance(series.dropna())
        stats["book"] = name
        stats["window"] = "intero"
        if name == "macro_globale":
            stats["turnover"] = float(result["turnover"].mean())
            stats["regime_changes"] = int((result["regime"] != result["regime"].shift()).sum() - 1)
        rows.append(stats)
        if name in {"macro_globale", "spy", "sessanta_quaranta", "modello_attuale"} and len(overlap) > 12:
            common_stats = performance(series.reindex(overlap).dropna())
            common_stats["book"] = f"{name}_comune"
            common_stats["window"] = "comune"
            if name == "macro_globale":
                common = result.reindex(overlap)
                common_stats["turnover"] = float(common["turnover"].mean())
                common_stats["regime_changes"] = int((common["regime"] != common["regime"].shift()).sum() - 1)
            rows.append(common_stats)

    table = pd.DataFrame(rows).set_index("book")
    order = ["cagr", "vol", "max_drawdown", "sharpe", "calmar", "turnover", "regime_changes", "weeks"]
    table = table[[column for column in order if column in table.columns]]
    table.to_csv(ARTIFACTS / "macro_global_backtest.csv")
    samples = []
    for label, start, end in (
        ("in_sample_2006_2018", "2006-01-31", "2018-12-31"),
        ("out_of_sample_2019_2026", "2019-01-31", "2026-12-31"),
    ):
        for name in ("macro_globale", "spy", "sessanta_quaranta", "modello_attuale", "acwi"):
            if name not in books:
                continue
            series = books[name]
            window = series.loc[(series.index >= start) & (series.index <= end)].dropna()
            stats = performance(window)
            stats["book"] = name
            stats["sample"] = label
            if name == "macro_globale":
                part = result.loc[(result.index >= start) & (result.index <= end)]
                stats["turnover"] = float(part["turnover"].mean()) if len(part) else None
                stats["regime_changes"] = int((part["regime"] != part["regime"].shift()).sum() - 1) if len(part) else None
            samples.append(stats)
    pd.DataFrame(samples).to_csv(ARTIFACTS / "macro_global_oos.csv", index=False)

    new_name = "macro_globale_comune" if "macro_globale_comune" in table.index else "macro_globale"
    old_name = "modello_attuale_comune" if "modello_attuale_comune" in table.index else "modello_attuale"
    bal_name = "sessanta_quaranta_comune" if "sessanta_quaranta_comune" in table.index else "sessanta_quaranta"
    new = table.loc[new_name]
    old_row = table.loc[old_name] if old_name in table.index else None
    bal_row = table.loc[bal_name] if bal_name in table.index else None
    accept = False
    reason = "confronto incompleto"
    if old_row is not None and bal_row is not None and pd.notna(new["cagr"]) and pd.notna(old_row["cagr"]):
        dd_ok = new["max_drawdown"] > old_row["max_drawdown"] and new["max_drawdown"] > bal_row["max_drawdown"]
        cagr_ok = new["cagr"] >= old_row["cagr"] - 0.01
        accept = bool(dd_ok and cagr_ok)
        reason = (
            f"drawdown nuovo {new['max_drawdown']:.3f}, attuale {old_row['max_drawdown']:.3f}, "
            f"60/40 {bal_row['max_drawdown']:.3f}; CAGR nuovo {new['cagr']:.3f}, attuale {old_row['cagr']:.3f}."
        )

    lines = [
        "# Backtest modello macro globale",
        "",
        "Fatti del calcolo. Griglia W-FRI. Cash a rendimento zero. Costo 10 bp one-way. Il rendimento della settimana usa i pesi del venerdì precedente.",
        "In-sample: 2006-01-31 – 2018-12-31. Out-of-sample: 2019-01-31 – 2026-12-31. Le soglie del classificatore non sono state ristimate.",
        "I pesi PIL sono quelli della Banca Mondiale dell'anno precedente.",
        "Il criterio usa la finestra comune tra modello nuovo, modello attuale e 60/40.",
        "Lo Sharpe sottrae un tasso privo di rischio pari a zero, come nella Run 3.",
        "Il modello attuale è la curva `strategy` di `results_v3/equity_curves.csv`, riportata a fine mese.",
        "Il 60/40 è 60% SPY e 40% TLT. ACWI è il buy and hold dell'ETF dove il prezzo c'è.",
        "Il proxy globale è 55% SPY + 45% EFA, usato perché l'ETF ACWI non parte nel 2006.",
        "",
        f"Criterio di accettazione soddisfatto: {'sì' if accept else 'no'}.",
        "",
        reason,
        "",
        "| Libro | CAGR | Vol | Max DD | Sharpe | Calmar | Turnover | Cambi regime | Settimane |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, row in table.iterrows():
        lines.append(
            "| {name} | {cagr} | {vol} | {dd} | {sharpe} | {calmar} | {turn} | {changes} | {weeks} |".format(
                name=name,
                cagr=_fmt(row.get("cagr"), pct=True),
                vol=_fmt(row.get("vol"), pct=True),
                dd=_fmt(row.get("max_drawdown"), pct=True),
                sharpe=_fmt(row.get("sharpe")),
                calmar=_fmt(row.get("calmar")),
                turn=_fmt(row.get("turnover"), pct=True),
                changes="" if pd.isna(row.get("regime_changes")) else str(int(row.get("regime_changes"))),
                weeks="" if pd.isna(row.get("weeks")) else str(int(row.get("weeks"))),
            )
        )
    _write_app_backtest(table, samples, books)
    reading = latest_reading(refresh=False)
    lines.extend(["", "## Lettura più recente", "", "```json", json.dumps({k: reading[k] for k in reading if k != "series"}, indent=2, ensure_ascii=False), "```"])
    (ARTIFACTS / "macro_global_backtest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    wealth = pd.DataFrame({name: _wealth(series) for name, series in books.items() if series.dropna().shape[0] > 3})
    wealth = wealth.div(wealth.iloc[0])
    fig, ax = plt.subplots(figsize=(10, 5))
    wealth.plot(ax=ax)
    ax.set_title("Capitale, base 1")
    ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    fig.savefig(ARTIFACTS / "macro_global_equity.png", dpi=120)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(10, 5))
    pd.DataFrame({name: _drawdown(series) for name, series in wealth.items()}).plot(ax=ax)
    ax.set_title("Drawdown")
    ax.legend(loc="lower left", fontsize=8)
    fig.tight_layout()
    fig.savefig(ARTIFACTS / "macro_global_drawdown.png", dpi=120)
    plt.close(fig)

    sources = ["# Fonti del modello macro globale", "", "Serie usate solo se il file pubblico ha risposto e l'ultimo dato non è più vecchio di 18 mesi.", ""]
    sources.append("| Id | Regione | Pilastro | Stato | Inizio | Fine | Fonte | Licenza | Lag mesi |")
    sources.append("| --- | --- | --- | --- | --- | --- | --- | --- | ---: |")
    for item in bundle["report"]:
        sources.append(
            "| {id} | {region} | {pillar} | {status} | {start} | {last} | {source} | {license} | {lag} |".format(
                id=item.get("id"),
                region=item.get("region", ""),
                pillar=item.get("pillar", ""),
                status=item.get("status"),
                start=item.get("start") or "",
                last=item.get("last") or "",
                source=(item.get("source") or "").replace("|", "/"),
                license=(item.get("license") or "").replace("|", "/"),
                lag=item.get("lag_months", ""),
            )
        )
    sources.extend(["", "## Escluse", ""])
    for item in EXCLUDED:
        sources.append(f"- `{item['id']}`: {item['reason']}")
    sources.extend(["", "## Pesi PIL dell'ultimo anno scaricato", "", "```json", json.dumps(bundle.get("gdp") or {}, indent=2), "```", ""])
    text = "\n".join(sources) + "\n"
    (ARTIFACTS / "SOURCES.md").write_text(text, encoding="utf-8")
    data_doc = ROOT / "data" / "SOURCES.md"
    data_doc.parent.mkdir(parents=True, exist_ok=True)
    data_doc.write_text(text, encoding="utf-8")
    print(table.to_string())
    print("accept", accept)
    print("asof", reading.get("asOf"), reading.get("regime"))


if __name__ == "__main__":
    main()
