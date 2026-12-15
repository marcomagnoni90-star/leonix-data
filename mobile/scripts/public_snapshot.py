"""Riduce lo snapshot per il repository pubblico.

Il file pubblico tiene regime, pilastri, pesi didattici e il blocco backtest
aggregato (indici e metriche). Non tiene prezzi Yahoo grezzi.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

DROP_KEYS = {
    "equityMonthly",
    "daily",
    "prices",
    "periods",
    "regimesMonthly",
    "focusPeriods",
    "momentum",
    "drawdown",
    "equityCurve",
    "adjustedCloses",
}

YAHOO_MARKERS = ("yahoo", "yfinance")


def _yahoo_row(row: object) -> bool:
    if not isinstance(row, dict):
        return False
    blob = " ".join(str(row.get(key) or "") for key in ("source", "provider", "vendor")).lower()
    return any(mark in blob for mark in YAHOO_MARKERS)


def _strip(value: object) -> object:
    if isinstance(value, dict):
        kept = {}
        for key, item in value.items():
            if key in DROP_KEYS:
                continue
            if key == "series" and isinstance(item, list):
                kept[key] = [_strip(row) for row in item if not _yahoo_row(row)]
                continue
            if key == "mercati":
                kept[key] = []
                continue
            if key == "backtest" and isinstance(item, dict):
                kept[key] = _strip({name: value for name, value in item.items() if name not in {"prices", "levels", "daily", "adjustedCloses"}})
                continue
            kept[key] = _strip(item)
        return kept
    if isinstance(value, list):
        return [_strip(item) for item in value]
    return value


def public_snapshot(snapshot: dict) -> dict:
    reduced = _strip(snapshot)
    if not isinstance(reduced, dict):
        raise TypeError("snapshot")
    meta = dict(reduced.get("meta") or {})
    meta["public"] = True
    meta["equityCurveMd5"] = None
    reduced["meta"] = meta
    return reduced


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 2:
        print("uso: public_snapshot.py <snapshot.json> <snapshot_public.json>", file=sys.stderr)
        return 2
    source = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    Path(args[1]).write_text(json.dumps(public_snapshot(source), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
