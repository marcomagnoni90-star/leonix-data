import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE = ROOT / "mobile" / "src" / "data" / "catalogue.json"
DAILY = ROOT / "mobile" / "src" / "data" / "catalogue.daily.json"
CATALOGUE_TS = ROOT / "mobile" / "src" / "data" / "catalogue.ts"


def test_lab_catalogue_ships_real_monthly_prices():
    payload = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    instruments = payload["instruments"]
    assert len(instruments) >= 100
    missing = []
    for item in instruments:
        prices = item.get("prices") or []
        good = [
            row for row in prices
            if row.get("date") and isinstance(row.get("adj"), (int, float)) and row["adj"] > 0
        ]
        if len(good) < 2:
            missing.append(item["id"])
        else:
            assert item.get("priceSource"), item["id"]
    assert missing == []
    if CATALOGUE_TS.is_file():
        source = CATALOGUE_TS.read_text(encoding="utf-8")
        assert 'from "./catalogue.json"' in source
        assert "hasPriceSeries" in source


def test_daily_year_covers_every_catalogue_etf():
    catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    daily = json.loads(DAILY.read_text(encoding="utf-8"))
    assert daily.get("source")
    series = daily.get("series") or {}
    missing = []
    short = []
    for item in catalogue["instruments"]:
        row = series.get(item["id"])
        if not row:
            missing.append(item["id"])
            continue
        dates = row.get("dates") or []
        prices = row.get("adj") or []
        if len(dates) != len(prices) or len(dates) < 180:
            short.append(item["id"])
            continue
        if any(not isinstance(price, (int, float)) or price <= 0 for price in prices):
            short.append(item["id"])
        if dates != sorted(dates) or len(set(dates)) != len(dates):
            short.append(item["id"])
    assert missing == []
    assert short == []
