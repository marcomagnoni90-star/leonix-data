#!/usr/bin/env python3
"""Download the last year of real daily adjusted closes for the Lab catalogue.

Monthly history in catalogue.json stays untouched. A missing session is left
out. Nothing is interpolated. If Yahoo does not answer, the previous daily
series is kept when it is still a real series.
"""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "data"
CATALOGUE = ROOT / "catalogue.json"
OUT = ROOT / "catalogue.daily.json"
SOURCE = "Yahoo Finance chart API, adjusted close daily"


def fetch_daily(symbol: str) -> list[dict] | None:
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{urllib.parse.quote(symbol, safe='')}?range=1y&interval=1d"
    )
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return None
    result = result[0]
    stamps = result.get("timestamp") or []
    closes = ((result.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose") or []
    rows = []
    seen = set()
    for stamp, close in zip(stamps, closes):
        if close is None:
            continue
        price = float(close)
        if price <= 0:
            continue
        date = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
        if date in seen:
            continue
        seen.add(date)
        rows.append({"date": date, "adj": round(price, 6)})
    return rows or None


def usable(rows: list | None) -> bool:
    if not rows or len(rows) < 2:
        return False
    return all(row.get("date") and isinstance(row.get("adj"), (int, float)) and row["adj"] > 0 for row in rows)


def main() -> None:
    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    previous = {}
    if OUT.exists():
        previous = json.loads(OUT.read_text(encoding="utf-8")).get("series") or {}
    series = {}
    refreshed = 0
    cached = 0
    missing = []
    for item in catalogue["instruments"]:
        ticker = item["id"]
        rows = None
        try:
            rows = fetch_daily(ticker)
        except Exception as error:
            print("YAHOO MISS", ticker, type(error).__name__)
        time.sleep(0.12)
        if usable(rows):
            series[ticker] = {"dates": [row["date"] for row in rows], "adj": [row["adj"] for row in rows]}
            refreshed += 1
            print(f"OK {ticker} n={len(rows)} {rows[0]['date']} {rows[-1]['date']}")
            continue
        old = previous.get(ticker)
        if old and usable([{"date": date, "adj": price} for date, price in zip(old.get("dates") or [], old.get("adj") or [])]):
            series[ticker] = old
            cached += 1
            print("KEEP", ticker)
            continue
        missing.append(ticker)
        print("MISS", ticker)
    payload = {
        "fetchedAt": datetime.now(timezone.utc).date().isoformat(),
        "source": SOURCE,
        "note": "Chiusure giornaliere adjusted dell'ultimo anno. Le sedute senza prezzo non sono state riempite.",
        "series": series,
    }
    OUT.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    print("wrote", len(series), "refreshed", refreshed, "cached", cached, "missing", missing, OUT)


if __name__ == "__main__":
    main()
