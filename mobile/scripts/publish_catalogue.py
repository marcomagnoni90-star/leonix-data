#!/usr/bin/env python3
"""Align catalogue.json with the latest closed daily bars and publish both catalogues.

Yahoo monthly bars are labelled with the start of the month. The app reads the
last catalogue entry as the latest close, so append the actual latest daily close,
as the previously bundled catalogue did.
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def next_month(month: str) -> str:
    first = date.fromisoformat(month + "-01")
    return (first.replace(day=28) + timedelta(days=4)).isoformat()[:7]


def previous_month(month: str) -> str:
    first = date.fromisoformat(month + "-01")
    return (first - timedelta(days=1)).isoformat()[:7]


def month_start(ticker: str, month: str) -> str:
    """UTC date Yahoo uses for local midnight on the first day of a month."""
    first = date.fromisoformat(month + "-01")
    suffix = ticker.rsplit(".", 1)[-1] if "." in ticker else ""
    # European and Japanese exchanges east of UTC, and London during summer time.
    shifted = suffix in {"DE", "SW", "AS", "T", "MI", "PA"} or (
        suffix == "L" and 4 <= first.month <= 10
    )
    return (first - timedelta(days=1) if shifted else first).isoformat()


def classify(ticker: str, prices: list[dict]) -> list[tuple[str, bool]]:
    """Return (represented month, is monthly start bar) for each entry."""
    labels = []
    current = None
    for row in prices:
        day = row["date"]
        same = day[:7]
        following = next_month(same)
        candidates = [m for m in (same, following) if day == month_start(ticker, m)]
        chosen = next((m for m in candidates if current is None or m > current), None)
        if chosen is not None:
            current = chosen
            labels.append((chosen, True))
        else:
            labels.append((same, False))
            if current is None or same > current:
                current = same
    return labels


def reconcile(ticker: str, prices: list[dict], daily: dict | None) -> list[dict]:
    if not prices or not daily or not daily.get("dates"):
        return prices
    if len(daily["dates"]) != len(daily.get("adj") or []):
        raise ValueError(f"{ticker}: daily dates and prices differ in length")
    latest_day = daily["dates"][-1]
    latest_price = daily["adj"][-1]
    current = latest_day[:7]
    ends: dict[str, tuple[str, float]] = {}
    for day, price in zip(daily["dates"], daily["adj"]):
        ends[day[:7]] = (day, price)

    rows = [dict(row) for row in prices]
    labels = classify(ticker, rows)

    # Remove monthly bars for a new month that has no completed daily session yet,
    # e.g. a manual run during the first trading session of the month.
    while rows and labels[-1][0] > current:
        rows.pop()
        labels.pop()

    previous = previous_month(current)
    result: dict[str, float] = {}
    months = [m for m in (previous, current) if m in ends]

    for row, (month, is_start) in zip(rows, labels):
        if not is_start and month in months:
            continue
        price = row["adj"]
        if is_start and month in months and row["date"][:7] == month:
            price = ends[month][1]
        result[row["date"]] = price

    # Yahoo monthly data can lag its daily data. Keep the previous month aligned
    # with the daily closes too, including across a month boundary.
    for month in months:
        day, price = ends[month]
        if month == previous:
            start = month_start(ticker, month)
            had_close = any(not is_start and m == previous for m, is_start in labels)
            original = next((r["adj"] for r, (m, st) in zip(rows, labels) if st and m == previous), None)
            if not had_close and start[:7] == month and original == price:
                continue
        result[day] = price

    # The latest close must always be the final entry.
    result[latest_day] = latest_price
    return [{"date": d, "adj": result[d]} for d in sorted(result)]


def read_json(path: Path) -> dict:
    def reject(value: str):
        raise ValueError(f"{path}: invalid JSON number {value}")
    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject)


def validate_series(label: str, dates: list, prices: list) -> None:
    if len(dates) < 2 or len(dates) != len(prices):
        raise ValueError(f"{label}: missing or mismatched prices")
    for day in dates:
        date.fromisoformat(day)
    if dates != sorted(set(dates)):
        raise ValueError(f"{label}: dates are not strictly increasing")
    for price in prices:
        if isinstance(price, bool) or not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
            raise ValueError(f"{label}: invalid price {price!r}")


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--stale-file", type=Path)
    args = parser.parse_args()
    root = args.root
    source = root / "mobile" / "src" / "data"
    catalogue = read_json(source / "catalogue.json")
    daily_text = (source / "catalogue.daily.json").read_text(encoding="utf-8")
    daily = read_json(source / "catalogue.daily.json")
    stale = set(json.loads(args.stale_file.read_text(encoding="utf-8"))) if args.stale_file else set()

    instruments = catalogue["instruments"]
    ids = [item["id"] for item in instruments]
    series = daily["series"]
    if not ids or len(ids) != len(set(ids)) or set(ids) != set(series):
        raise ValueError("Monthly and daily catalogues do not contain the same ETFs")

    for item in instruments:
        ticker = item["id"]
        d = series[ticker]
        validate_series(ticker + " daily", d["dates"], d["adj"])
        prices = item.get("prices") or []
        is_stooq = str(item.get("priceSource") or "").startswith("Stooq")
        if not is_stooq:
            if ticker not in stale:
                item["prices"] = reconcile(ticker, prices, d)
            elif prices and prices[-1]["date"] < d["dates"][-1] and classify(ticker, prices)[-1][0] == d["dates"][-1][:7]:
                # Only add a dated closing marker; do not overwrite a possibly
                # fresher monthly value with a cached daily price.
                last = prices[-1]
                labels = classify(ticker, prices)
                if labels[-1][1] and last["date"][:7] == d["dates"][-1][:7]:
                    item["prices"] = prices + [{"date": d["dates"][-1], "adj": last["adj"]}]
        prices = item.get("prices") or []
        validate_series(ticker + " monthly", [p["date"] for p in prices], [p["adj"] for p in prices])

    for pair, prices in (catalogue.get("fx") or {}).items():
        if prices:
            validate_series(pair, [p["date"] for p in prices], [p["adj"] for p in prices])

    monthly_text = json.dumps(catalogue, allow_nan=False)
    atomic_write(source / "catalogue.json", monthly_text)
    atomic_write(root / "data" / "catalogue.json", monthly_text)
    atomic_write(root / "data" / "catalogue.daily.json", daily_text)
    print(f"published {len(ids)} ETFs; daily fallback {len(stale)}")


if __name__ == "__main__":
    main()
