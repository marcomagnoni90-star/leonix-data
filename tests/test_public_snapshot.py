import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mobile" / "scripts"))

from public_snapshot import public_snapshot


def test_public_snapshot_drops_yahoo_prices_and_backtest():
    source = {
        "meta": {"asOf": "2026-12-11", "equityCurveMd5": "abc", "run": "3", "generatedAt": "t", "missing": []},
        "regime": {"label": "Espansione", "asOf": "2026-12-11"},
        "equityMonthly": [{"date": "2026-12-01", "model": 100, "spy": 110}],
        "prices": {"SPY": {"source": "yahoo", "levels": [{"date": "2026-12-01", "value": 1}]}},
        "daily": {"dates": ["2026-12-11"], "spy": [0.01]},
        "periods": [{"book": "spy", "cagr": 0.1, "sharpe": 0.8}],
        "regimesMonthly": [{"date": "2026-12-01", "regime": "Expansion"}],
        "focusPeriods": ["full"],
        "backtest": {"showPerformance": False, "sharpe": 0.8},
        "macroGlobal": {
            "asOf": "2026-12-11",
            "weights": {"equity": 0.68},
            "series": [
                {"id": "WALCL", "source": "FRED"},
                {"id": "SPY", "source": "Yahoo Finance"},
            ],
        },
        "narrative": {
            "it": {"title": "Lettura", "mercati": [{"name": "SPY", "text": "+1%"}]},
            "en": {"title": "Reading", "mercati": [{"name": "SPY", "text": "+1%"}]},
        },
    }
    reduced = public_snapshot(source)
    blob = json.dumps(reduced).lower()
    assert reduced["meta"]["public"] is True
    assert reduced["meta"]["equityCurveMd5"] is None
    for key in ("equityMonthly", "prices", "daily", "periods", "regimesMonthly", "focusPeriods"):
        assert key not in reduced
    assert reduced["backtest"]["sharpe"] == 0.8
    assert "prices" not in reduced["backtest"]
    assert "yahoo" not in blob
    assert reduced["macroGlobal"]["weights"]["equity"] == 0.68
    assert reduced["macroGlobal"]["series"] == [{"id": "WALCL", "source": "FRED"}]
    assert reduced["narrative"]["it"]["mercati"] == []
    assert reduced["narrative"]["it"]["title"] == "Lettura"
    assert reduced["regime"]["label"] == "Espansione"
