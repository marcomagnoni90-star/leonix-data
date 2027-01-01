#!/usr/bin/env python3
"""Download the last year of real daily adjusted closes for the Lab catalogue.

Monthly history in catalogue.json stays untouched. A missing session is left
out. Nothing is interpolated. If Yahoo does not answer, the previous daily
series is kept when it is still a real series.
"""

from __future__ import annotations

import argparse
import json
import math
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "data"
CATALOGUE = ROOT / "catalogue.json"
OUT = ROOT / "catalogue.daily.json"
SOURCE = "Yahoo Finance chart API, adjusted close daily"


def session_zone(meta: dict) -> timezone:
    # Daily bars for all catalogue exchanges open during the UTC day.
    # Use the exchange offset only to identify a session that is still open.
    return timezone(timedelta(seconds=int(meta.get("gmtoffset") or 0)))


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
    meta = result.get("meta") or {}
    stamps = result.get("timestamp") or []
    closes = ((result.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose") or []
    now = datetime.now(timezone.utc)
    regular = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    session_end = regular.get("end")
    zone = session_zone(meta)
    open_day = None
    if isinstance(session_end, (int, float)) and now.timestamp() < session_end:
        open_day = datetime.fromtimestamp(session_end, zone).date()
    rows = []
    seen = set()
    for stamp, close in zip(stamps, closes):
        if close is None:
            continue
        price = float(close)
        if not math.isfinite(price) or price <= 0:
            continue
        if stamp > now.timestamp():
            continue
        if open_day is not None and datetime.fromtimestamp(stamp, zone).date() == open_day:
            continue
        date = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
        if date in seen:
            continue
        seen.add(date)
        rows.append({"date": date, "adj": round(price, 6)})
    rows.sort(key=lambda row: row["date"])
    return rows or None


def fetch_with_retry(symbol: str) -> list[dict] | None:
    last_error = None
    for attempt in range(2):
        try:
            rows = fetch_daily(symbol)
            if rows:
                return rows
        except Exception as error:
            last_error = error
        if attempt == 0:
            time.sleep(1)
    if last_error is not None:
        raise last_error
    return None


def usable(rows: list | None) -> bool:
    if not rows or len(rows) < 2:
        return False
    return all(row.get("date") and isinstance(row.get("adj"), (int, float)) and math.isfinite(row["adj"]) and row["adj"] > 0 for row in rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stale-file", type=Path, help="Write tickers whose daily prices were not refreshed")
    args = parser.parse_args()
    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    previous = {}
    if OUT.exists():
        previous = json.loads(OUT.read_text(encoding="utf-8")).get("series") or {}
    series = {}
    refreshed = 0
    cached = 0
    missing = []
    stale_tickers = []
    for item in catalogue["instruments"]:
        ticker = item["id"]
        rows = None
        try:
            rows = fetch_with_retry(ticker)
        except Exception as error:
            print("YAHOO MISS", ticker, type(error).__name__)
        time.sleep(0.12)
        old = previous.get(ticker)
        if usable(rows) and old and old.get("dates"):
            old_dates = old.get("dates") or []
            if rows[-1]["date"] < old_dates[-1] or (len(old_dates) >= 180 and len(rows) < 180):
                print("YAHOO STALE OR SHORT", ticker)
                rows = None
        if usable(rows):
            series[ticker] = {"dates": [row["date"] for row in rows], "adj": [row["adj"] for row in rows]}
            refreshed += 1
            print(f"OK {ticker} n={len(rows)} {rows[0]['date']} {rows[-1]['date']}")
            continue
        stale_tickers.append(ticker)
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
    text = json.dumps(payload, separators=(",", ":"), allow_nan=False)
    temporary = OUT.with_suffix(OUT.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(OUT)
    if args.stale_file:
        args.stale_file.write_text(json.dumps(stale_tickers), encoding="utf-8")
    print("wrote", len(series), "refreshed", refreshed, "cached", cached, "missing", missing, OUT)
    if catalogue["instruments"] and refreshed == 0:
        raise SystemExit("No daily ETF prices refreshed; previous series retained.")


if __name__ == "__main__":
    main()
