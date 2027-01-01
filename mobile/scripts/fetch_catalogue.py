#!/usr/bin/env python3
"""Build the instrument catalogue from Yahoo chart metadata and monthly closes.

Fields Yahoo does not return stay null. firstTradeDate is the first session
Yahoo lists, not the legal inception date.
"""

from __future__ import annotations

import csv
import io
import json
import math
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "data" / "catalogue.json"
META = Path(__file__).resolve().parents[1] / "src" / "data" / "catalogue.meta.json"

# Classification is the index family the ticker is known to track.
# Names, currency, exchange and first session come from Yahoo or stay empty.
SPECS = [
    ("SPY", "Azionario", "USA", "Ampio", "USA"),
    ("IVV", "Azionario", "USA", "Ampio", "USA"),
    ("VOO", "Azionario", "USA", "Ampio", "USA"),
    ("VTI", "Azionario", "USA", "Ampio", "USA"),
    ("QQQ", "Azionario", "USA", "Nasdaq 100", "USA"),
    ("DIA", "Azionario", "USA", "Dow", "USA"),
    ("IWM", "Azionario", "USA", "Small cap", "USA"),
    ("VB", "Azionario", "USA", "Small cap", "USA"),
    ("XLK", "Azionario", "USA", "Tecnologia", "USA"),
    ("XLF", "Azionario", "USA", "Finanza", "USA"),
    ("XLE", "Azionario", "USA", "Energia", "USA"),
    ("XLV", "Azionario", "USA", "Salute", "USA"),
    ("XLY", "Azionario", "USA", "Consumo discrezionale", "USA"),
    ("XLP", "Azionario", "USA", "Consumo di base", "USA"),
    ("XLI", "Azionario", "USA", "Industria", "USA"),
    ("XLB", "Azionario", "USA", "Materiali", "USA"),
    ("XLU", "Azionario", "USA", "Utility", "USA"),
    ("XLRE", "Azionario", "USA", "Immobiliare", "USA"),
    ("XLC", "Azionario", "USA", "Comunicazioni", "USA"),
    ("IWD", "Azionario", "USA", "Value", "USA"),
    ("IWF", "Azionario", "USA", "Growth", "USA"),
    ("MTUM", "Azionario", "USA", "Momentum", "USA"),
    ("QUAL", "Azionario", "USA", "Qualità", "USA"),
    ("USMV", "Azionario", "USA", "Minima volatilità", "USA"),
    ("VUG", "Azionario", "USA", "Growth", "USA"),
    ("VTV", "Azionario", "USA", "Value", "USA"),
    ("ACWI", "Azionario", "Mondo", "ACWI", "USA"),
    ("VT", "Azionario", "Mondo", "ACWI", "USA"),
    ("EFA", "Azionario", "Sviluppati ex USA", "Ampio", "USA"),
    ("VEA", "Azionario", "Sviluppati ex USA", "Ampio", "USA"),
    ("VGK", "Azionario", "Europa", "Ampio", "USA"),
    ("EZU", "Azionario", "Eurozona", "Ampio", "USA"),
    ("EWG", "Azionario", "Europa", "Germania", "USA"),
    ("EWU", "Azionario", "Europa", "Regno Unito", "USA"),
    ("EWQ", "Azionario", "Europa", "Francia", "USA"),
    ("EWP", "Azionario", "Europa", "Spagna", "USA"),
    ("EWI", "Azionario", "Europa", "Italia", "USA"),
    ("EWN", "Azionario", "Europa", "Paesi Bassi", "USA"),
    ("EWD", "Azionario", "Europa", "Svezia", "USA"),
    ("EWL", "Azionario", "Europa", "Svizzera", "USA"),
    ("EWK", "Azionario", "Europa", "Belgio", "USA"),
    ("EWJ", "Azionario", "Giappone", "Ampio", "USA"),
    ("DXJ", "Azionario", "Giappone", "Coperto USD", "USA"),
    ("MCHI", "Azionario", "Cina", "Ampio", "USA"),
    ("FXI", "Azionario", "Cina", "Grandi società", "USA"),
    ("AAXJ", "Azionario", "Asia ex Giappone", "Ampio", "USA"),
    ("EEM", "Azionario", "Emergenti", "Ampio", "USA"),
    ("VWO", "Azionario", "Emergenti", "Ampio", "USA"),
    ("INDA", "Azionario", "Emergenti", "India", "USA"),
    ("EWZ", "Azionario", "Emergenti", "Brasile", "USA"),
    ("EWY", "Azionario", "Emergenti", "Corea", "USA"),
    ("EWT", "Azionario", "Emergenti", "Taiwan", "USA"),
    ("EWA", "Azionario", "Pacifico", "Australia", "USA"),
    ("EWC", "Azionario", "America", "Canada", "USA"),
    ("EWH", "Azionario", "Asia", "Hong Kong", "USA"),
    ("BIL", "Obbligazionario", "USA", "T-bill", "USA"),
    ("SGOV", "Obbligazionario", "USA", "T-bill", "USA"),
    ("SHV", "Obbligazionario", "USA", "0-1 anni", "USA"),
    ("SHY", "Obbligazionario", "USA", "1-3 anni", "USA"),
    ("VGSH", "Obbligazionario", "USA", "1-3 anni", "USA"),
    ("IEI", "Obbligazionario", "USA", "3-7 anni", "USA"),
    ("VGIT", "Obbligazionario", "USA", "3-7 anni", "USA"),
    ("IEF", "Obbligazionario", "USA", "7-10 anni", "USA"),
    ("TLH", "Obbligazionario", "USA", "10-20 anni", "USA"),
    ("TLT", "Obbligazionario", "USA", "20+ anni", "USA"),
    ("VGLT", "Obbligazionario", "USA", "Lunghi", "USA"),
    ("EDV", "Obbligazionario", "USA", "STRIPS lunghi", "USA"),
    ("ZROZ", "Obbligazionario", "USA", "STRIPS 25 anni", "USA"),
    ("GOVT", "Obbligazionario", "USA", "Treasury aggregati", "USA"),
    ("TIP", "Obbligazionario", "USA", "TIPS", "USA"),
    ("SCHP", "Obbligazionario", "USA", "TIPS", "USA"),
    ("VTIP", "Obbligazionario", "USA", "TIPS brevi", "USA"),
    ("STIP", "Obbligazionario", "USA", "TIPS 0-5 anni", "USA"),
    ("LTPZ", "Obbligazionario", "USA", "TIPS lunghi", "USA"),
    ("LQD", "Obbligazionario", "USA", "Societari IG", "USA"),
    ("VCSH", "Obbligazionario", "USA", "Societari IG brevi", "USA"),
    ("VCIT", "Obbligazionario", "USA", "Societari IG intermedi", "USA"),
    ("VCLT", "Obbligazionario", "USA", "Societari IG lunghi", "USA"),
    ("HYG", "Obbligazionario", "USA", "High yield", "USA"),
    ("JNK", "Obbligazionario", "USA", "High yield", "USA"),
    ("USHY", "Obbligazionario", "USA", "High yield", "USA"),
    ("EMB", "Obbligazionario", "Emergenti", "Debito in USD", "USA"),
    ("PCY", "Obbligazionario", "Emergenti", "Debito sovrano USD", "USA"),
    ("VWOB", "Obbligazionario", "Emergenti", "Debito in USD", "USA"),
    ("MUB", "Obbligazionario", "USA", "Municipali", "USA"),
    ("SUB", "Obbligazionario", "USA", "Municipali brevi", "USA"),
    ("AGG", "Obbligazionario", "USA", "Aggregato", "USA"),
    ("BND", "Obbligazionario", "USA", "Aggregato", "USA"),
    ("BNDX", "Obbligazionario", "Mondo", "Aggregato coperto USD", "USA"),
    ("IGOV", "Obbligazionario", "Mondo", "Titoli di Stato ex USA", "USA"),
    ("BWX", "Obbligazionario", "Mondo", "Titoli di Stato locali", "USA"),
    ("IAGG", "Obbligazionario", "Mondo", "Aggregato ex USA", "USA"),
    ("VGEA.DE", "Obbligazionario", "Eurozona", "Titoli di Stato", "Germania"),
    ("EXHA.DE", "Obbligazionario", "Germania", "Titoli di Stato", "Germania"),
    ("IBGS.L", "Obbligazionario", "Eurozona", "1-3 anni", "Londra"),
    ("IBGM.L", "Obbligazionario", "Eurozona", "7-10 anni", "Londra"),
    ("IBGL.L", "Obbligazionario", "Eurozona", "15-30 anni", "Londra"),
    ("IBCX.DE", "Obbligazionario", "Eurozona", "Societari IG", "Germania"),
    ("IEAC.L", "Obbligazionario", "Eurozona", "Societari IG", "Londra"),
    ("IHYG.L", "Obbligazionario", "Eurozona", "High yield", "Londra"),
    ("CSBGC0.SW", "Obbligazionario", "Svizzera", "7-15 anni", "Svizzera"),
    ("CHCORP.SW", "Obbligazionario", "Svizzera", "Societari IG", "Svizzera"),
    ("2561.T", "Obbligazionario", "Giappone", "Titoli di Stato", "Giappone"),
    ("2510.T", "Obbligazionario", "Giappone", "Indice NOMURA-BPI", "Giappone"),
    ("GLD", "Materie prime", "Mondo", "Oro", "USA"),
    ("IAU", "Materie prime", "Mondo", "Oro", "USA"),
    ("SLV", "Materie prime", "Mondo", "Argento", "USA"),
    ("PDBC", "Materie prime", "Mondo", "Paniere", "USA"),
    ("DBC", "Materie prime", "Mondo", "Paniere", "USA"),
    ("USO", "Materie prime", "Mondo", "Petrolio WTI", "USA"),
    ("BNO", "Materie prime", "Mondo", "Petrolio Brent", "USA"),
    ("VNQ", "Immobiliare", "USA", "REIT", "USA"),
    ("VNQI", "Immobiliare", "Mondo", "REIT ex USA", "USA"),
    ("IYR", "Immobiliare", "USA", "REIT", "USA"),
    ("SXR8.DE", "Azionario", "USA", "S&P 500", "Germania"),
    ("VWCE.DE", "Azionario", "Mondo", "FTSE All-World", "Germania"),
    ("EUNL.DE", "Azionario", "Sviluppati", "MSCI World", "Germania"),
    ("SXRV.DE", "Azionario", "USA", "Nasdaq 100", "Germania"),
    ("EXS1.DE", "Azionario", "Europa", "DAX", "Germania"),
    ("SGLD.L", "Materie prime", "Mondo", "Oro", "Londra"),
    ("IWDA.AS", "Azionario", "Sviluppati", "MSCI World", "Amsterdam"),
]


def distribution_from_name(name: str | None) -> tuple[str | None, str | None]:
    """Read accumulating/distributing only when the Yahoo name says so."""
    if not name:
        return None, None
    lowered = name.lower()
    source = "Parola nel nome Yahoo. Non è stata letta sul prospetto."
    if "(acc)" in lowered or "accumulation" in lowered or "accumulating" in lowered:
        return "accumulazione", source
    if "(dist)" in lowered or "distributing" in lowered:
        return "distribuzione", source
    return None, None


YAHOO_SOURCE = "Yahoo Finance chart API, adjusted close monthly"
STOOQ_SOURCE = "Stooq monthly close"
CACHED_SOURCE = "serie già scaricata, Yahoo Finance chart API"


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def fetch_yahoo(symbol: str) -> dict | None:
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        f"{urllib.parse.quote(symbol, safe='')}?period1=0&period2=2000000000&interval=1mo"
    )
    payload = json.loads(_get(url).decode("utf-8"))
    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return None
    result = result[0]
    meta = result.get("meta") or {}
    stamps = result.get("timestamp") or []
    closes = ((result.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose") or []
    rows = []
    for stamp, close in zip(stamps, closes):
        if close is None:
            continue
        price = float(close)
        if price <= 0:
            continue
        rows.append({"date": datetime.fromtimestamp(stamp, timezone.utc).date().isoformat(), "adj": round(price, 6)})
    first = meta.get("firstTradeDate")
    first_iso = datetime.fromtimestamp(first, timezone.utc).date().isoformat() if first else None
    name = meta.get("longName") or meta.get("shortName")
    return {
        "name": name,
        "nameSource": "Yahoo Finance chart meta longName" if meta.get("longName") else ("Yahoo Finance chart meta shortName" if name else None),
        "currency": meta.get("currency"),
        "currencySource": "Yahoo Finance chart meta currency" if meta.get("currency") else None,
        "exchange": meta.get("exchangeName"),
        "exchangeSource": "Yahoo Finance chart meta exchangeName" if meta.get("exchangeName") else None,
        "firstTrade": first_iso,
        "firstTradeSource": "Yahoo Finance chart meta firstTradeDate. È la prima seduta nel file Yahoo, non la data legale di lancio." if first_iso else None,
        "prices": rows,
        "priceSource": YAHOO_SOURCE,
    }


def stooq_symbol(symbol: str) -> str:
    if symbol.endswith("=X"):
        return symbol.replace("=X", "").lower()
    if symbol.endswith(".DE"):
        return symbol[:-3].lower() + ".de"
    if symbol.endswith(".L"):
        return symbol[:-2].lower() + ".uk"
    if symbol.endswith(".AS"):
        return symbol[:-3].lower() + ".nl"
    if symbol.endswith(".MI"):
        return symbol[:-3].lower() + ".it"
    if symbol.endswith(".SW"):
        return symbol[:-3].lower() + ".sw"
    if symbol.endswith(".PA"):
        return symbol[:-3].lower() + ".fr"
    return symbol.lower() + ".us"


def fetch_stooq(symbol: str) -> list[dict] | None:
    """Monthly closes. Stooq may answer with a browser check instead of CSV."""
    url = "https://stooq.com/q/d/l/?" + urllib.parse.urlencode({"s": stooq_symbol(symbol), "i": "m"})
    body = _get(url).decode("utf-8", "replace")
    if not body.startswith("Date"):
        return None
    rows = []
    for row in csv.DictReader(io.StringIO(body)):
        close = row.get("Close")
        date = row.get("Date")
        if not date or close in (None, "", "N/D"):
            continue
        price = float(close)
        if price <= 0:
            continue
        rows.append({"date": date, "adj": round(price, 6)})
    return rows or None


def fetch(symbol: str, keep_cached: bool = False) -> dict | None:
    for attempt in range(2):
        try:
            got = fetch_yahoo(symbol)
            if got and len(got["prices"]) >= 2:
                return got
        except Exception as error:
            print("YAHOO MISS", symbol, type(error).__name__)
        if attempt == 0:
            time.sleep(1)
    # A transient Yahoo failure must not replace adjusted Yahoo history with another source.
    if keep_cached:
        return None
    try:
        rows = fetch_stooq(symbol)
    except Exception as error:
        print("STOOQ MISS", symbol, type(error).__name__)
        rows = None
    if not rows or len(rows) < 2:
        return None
    return {
        "name": None,
        "nameSource": None,
        "currency": None,
        "currencySource": None,
        "exchange": None,
        "exchangeSource": None,
        "firstTrade": rows[0]["date"],
        "firstTradeSource": "Prima data nella serie Stooq. Non è la data legale di lancio.",
        "prices": rows,
        "priceSource": STOOQ_SOURCE,
    }


def previous_catalogue() -> dict:
    if not OUT.exists():
        return {"instruments": [], "fx": {}}
    return json.loads(OUT.read_text(encoding="utf-8"))


def usable(prices: list | None) -> bool:
    if not prices or len(prices) < 2:
        return False
    return all(isinstance(row.get("adj"), (int, float)) and math.isfinite(row["adj"]) and row["adj"] > 0 and row.get("date") for row in prices)


def main() -> None:
    previous = {row["id"]: row for row in previous_catalogue().get("instruments", [])}
    instruments = []
    refreshed = 0
    cached = 0
    missing = []
    for ticker, asset_class, region, sleeve, listing in SPECS:
        old = previous.get(ticker) or {}
        got = fetch(ticker, keep_cached=usable(old.get("prices")) and old.get("priceSource") in (YAHOO_SOURCE, CACHED_SOURCE))
        time.sleep(0.12)
        if got and usable(old.get("prices")):
            old_prices = old["prices"]
            new_prices = got.get("prices") or []
            if len(new_prices) < max(2, int(len(old_prices) * 0.8)):
                print("YAHOO SHORT", ticker)
                got = None
            elif usable(new_prices):
                last_new = datetime.fromisoformat(new_prices[-1]["date"])
                last_old = datetime.fromisoformat(old_prices[-1]["date"])
                if (last_old - last_new).days > 31:
                    print("YAHOO STALE", ticker)
                    got = None
        if got and usable(got.get("prices")):
            refreshed += 1
            source = got.get("priceSource")
        elif usable(old.get("prices")):
            got = {
                "name": old.get("name"),
                "nameSource": old.get("nameSource"),
                "currency": old.get("currency"),
                "currencySource": old.get("currencySource"),
                "exchange": old.get("exchange"),
                "exchangeSource": old.get("exchangeSource"),
                "firstTrade": old.get("firstTrade"),
                "firstTradeSource": old.get("firstTradeSource"),
                "prices": old["prices"],
                "priceSource": old.get("priceSource") or CACHED_SOURCE,
            }
            cached += 1
            source = got["priceSource"]
            print("KEEP", ticker, "n=", len(got["prices"]))
        else:
            missing.append(ticker)
            got = {
                "name": old.get("name"),
                "nameSource": old.get("nameSource"),
                "currency": old.get("currency"),
                "currencySource": old.get("currencySource"),
                "exchange": old.get("exchange"),
                "exchangeSource": old.get("exchangeSource"),
                "firstTrade": old.get("firstTrade"),
                "firstTradeSource": old.get("firstTradeSource"),
                "prices": [],
                "priceSource": None,
            }
            source = None
            print("MISS", ticker)
        name = got.get("name") or old.get("name")
        distribution, distribution_source = distribution_from_name(name)
        instruments.append({
            "id": ticker,
            "assetClass": asset_class,
            "region": region,
            "sleeve": sleeve,
            "listing": listing,
            "distribution": distribution,
            "distributionSource": distribution_source,
            "ter": None,
            "inception": None,
            "domicile": None,
            **{key: got.get(key) if got.get(key) is not None else old.get(key) for key in (
                "name", "nameSource", "currency", "currencySource", "exchange", "exchangeSource", "firstTrade", "firstTradeSource"
            )},
            "prices": got.get("prices") or [],
            "priceSource": source,
        })
        if source:
            print(f"OK {ticker} {name} n={len(got.get('prices') or [])} {source}")
    fx = {}
    old_fx = previous_catalogue().get("fx") or {}
    for pair in ("EURUSD=X", "USDCHF=X", "USDJPY=X", "GBPUSD=X"):
        got = fetch(pair, keep_cached=usable(old_fx.get(pair)))
        time.sleep(0.12)
        if got and usable(got.get("prices")):
            fx[pair] = got["prices"]
        elif usable(old_fx.get(pair)):
            fx[pair] = old_fx[pair]
            print("FX KEEP", pair)
        else:
            fx[pair] = []
            print("FX MISS", pair)
    payload = {
        "fetchedAt": datetime.now(timezone.utc).date().isoformat(),
        "note": "TER, domicilio, politica dei proventi e data legale di lancio restano vuoti se Yahoo non li fornisce. Non sono stati stimati. I prezzi mensili non vengono inventati: se una fonte non risponde resta la serie già scaricata, altrimenti lo strumento resta senza prezzi.",
        "fx": fx,
        "instruments": instruments,
    }
    OUT.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
    meta = {
        "fetchedAt": payload["fetchedAt"],
        "note": payload["note"],
        "fx": {},
        "instruments": [{key: value for key, value in row.items() if key != "prices"} for row in instruments],
    }
    META.write_text(json.dumps(meta, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("wrote", len(instruments), "refreshed", refreshed, "cached", cached, "missing", missing, OUT)
    if SPECS and refreshed == 0:
        raise SystemExit("No monthly ETF prices refreshed; previous series retained.")


if __name__ == "__main__":
    main()
