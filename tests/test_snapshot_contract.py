import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
def published_snapshot() -> Path:
    """This repo bundles mobile/src/data/snapshot.json. leonix-data publishes data/snapshot.json."""
    bundled = ROOT / "mobile" / "src" / "data" / "snapshot.json"
    data = ROOT / "data" / "snapshot.json"
    if bundled.is_file():
        return bundled
    return data


def test_published_snapshot_has_no_missing_placeholder():
    path = published_snapshot()
    assert path.is_file(), "manca data/snapshot.json o mobile/src/data/snapshot.json"
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    assert "backtest" in snapshot
    assert snapshot["backtest"].get("dates")
    regime = snapshot["regime"]
    blob = json.dumps(regime, ensure_ascii=False).lower()
    assert "dato mancante" not in blob
    assert "non disponibile" not in blob
    macro = snapshot["macroGlobal"]
    assert macro["available"] is True
    as_of = pd.Timestamp(macro["asOf"])
    assert as_of.weekday() == 4
    assert regime["asOf"] == macro["asOf"]
    assert snapshot["meta"]["asOf"]
    for driver in regime["drivers"]:
        assert driver["asOf"] == macro["asOf"]
        assert driver["frequency"] == "settimanale"
