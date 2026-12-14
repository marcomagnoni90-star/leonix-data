import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "mobile" / "src" / "data" / "snapshot.json"


def test_published_snapshot_has_no_missing_placeholder():
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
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
