import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mobile" / "scripts"))

from daily_narrative import _prompt, template_narrative

ACTION = re.compile(
    r"\b(compra|vendi|acquista|buy now|sell now|should buy|should sell|ribilancia ora|entra ora|esci ora)\b",
    re.I,
)


def test_prompt_vieta_i_verbi_di_azione():
    text = _prompt({"asOf": "2026-12-11", "regime": {}, "pillars": {}, "themes": [], "headlines": []})
    assert "compra" in text
    assert "ribilancia ora" in text
    assert "Non dai consigli" in text or "Nessun consiglio" in text


def test_narrativa_template_non_usa_verbi_di_azione():
    inputs = {
        "asOf": "2026-12-11",
        "day": 11,
        "month": 12,
        "year": 2026,
        "regime": {"label": "Espansione", "plain": "crescita e inflazione contenute"},
        "pillars": {"growth": 0.1, "inflation": 0.2, "policy": -0.2, "liquidity": 0.0, "stress": 0.3},
        "inflation": {},
        "sentiment": {},
        "behavior": {},
        "themes": [],
        "headlines": [],
        "markets": [],
    }
    story = template_narrative(inputs)
    blob = json.dumps(story, ensure_ascii=False)
    assert ACTION.search(blob) is None


def test_i18n_non_ha_inviti_imperativi():
    banned = re.compile(r"\b(compra ora|vendi ora|buy now|sell now|ribilancia ora|devi comprare|devi vendere)\b", re.I)
    for name in ("it.json", "en.json"):
        text = (ROOT / "mobile" / "src" / "i18n" / name).read_text(encoding="utf-8")
        assert banned.search(text) is None, name
