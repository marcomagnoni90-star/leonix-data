"""Aggregated news tone from titles only.

Full article text is never stored. GDELT 2.0 is tried first for a tone
timeline. If it does not answer, official RSS feeds supply headline titles
and links, scored with the small lexicon in this file. That lexicon is a
transparent list of finance words, not a copy of the Loughran-McDonald file.
"""

from __future__ import annotations

import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

POSITIVE = {
    "growth", "expand", "expansion", "gain", "gains", "rise", "rises", "rising", "rally",
    "stable", "stability", "ease", "easing", "cool", "cooling", "strong", "strength",
    "surplus", "upgrade", "recovery", "crescita", "rialzo", "stabile", "ripresa",
}
NEGATIVE = {
    "recession", "inflation", "war", "crisis", "crash", "default", "downgrade", "layoff",
    "unemployment", "hike", "tightening", "sanction", "invasion", "slowdown", "bear",
    "recessione", "inflazione", "guerra", "crisi", "rialzo dei tassi", "stagnazione",
}

FEEDS = [
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("ECB", "https://www.ecb.europa.eu/rss/press.html"),
]


def _get(url: str, timeout: int = 25) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "LeonixResearch/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _contains(word: str, text: str) -> bool:
    """Whole words only. A phrase still has to appear as written."""
    if " " in word:
        return word in text
    return re.search(rf"\b{re.escape(word)}\b", text) is not None


def score_title(title: str) -> int:
    text = title.lower()
    score = 0
    for word in POSITIVE:
        if _contains(word, text):
            score += 1
    for word in NEGATIVE:
        if _contains(word, text):
            score -= 1
    return score


# One 15-minute GKG file per weekday. The DOC API answers 429; the raw files do not.
GDELT_STAMP = "154500"
GDELT_THEMES = {
    "economia": ("ECON_",),
    "inflazione": ("INFLATION", "ECON_INFLATION"),
    "banca_centrale": ("CENTRAL_BANK", "ECON_CENTRALBANK"),
    "dazi": ("TARIFF",),
    "guerra": ("ARMEDCONFLICT",),
    "crisi": ("ECON_CRISIS", "CRISISLEX_CRISIS"),
    "energia": ("ENV_OIL", "ECON_OILPRICE"),
}
_CACHE = Path(__file__).resolve().parents[1] / "data" / "gdelt_tone_daily.csv"


def _weekdays(end: date, count: int) -> list[date]:
    days: list[date] = []
    cursor = end
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor -= timedelta(days=1)
    return list(reversed(days))


def _parse_gkg(blob: bytes) -> dict | None:
    import io
    import zipfile

    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
        text = archive.read(archive.namelist()[0]).decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, KeyError, IndexError):
        return None
    n = 0
    tone_sum = 0.0
    themes = {key: 0 for key in GDELT_THEMES}
    links: list[tuple[str, str]] = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 16 or not parts[15]:
            continue
        try:
            tone = float(parts[15].split(",")[0])
        except ValueError:
            continue
        n += 1
        tone_sum += tone
        theme_field = parts[8] if len(parts) > 8 else ""
        hit = False
        for key, needles in GDELT_THEMES.items():
            if any(needle in theme_field for needle in needles):
                themes[key] += 1
                hit = True
        if hit and len(links) < 40 and len(parts) > 4 and parts[4].startswith("http"):
            links.append((parts[3] or "", parts[4]))
    if n == 0:
        return None
    ranked = sorted(themes.items(), key=lambda item: item[1], reverse=True)
    return {
        "n": n,
        "tone": tone_sum / n,
        "themes": [{"code": key, "share": round(count / n, 4)} for key, count in ranked if count],
        "links": links[:12],
    }


def _load_cache() -> dict[str, dict]:
    if not _CACHE.is_file():
        return {}
    rows: dict[str, dict] = {}
    for line in _CACHE.read_text(encoding="utf-8").splitlines()[1:]:
        pieces = line.split(",", 3)
        if len(pieces) < 3:
            continue
        day, tone, count = pieces[0], pieces[1], pieces[2]
        themes = pieces[3] if len(pieces) > 3 else "[]"
        try:
            rows[day] = {"tone": float(tone), "n": int(count), "themes": json.loads(themes or "[]")}
        except (ValueError, json.JSONDecodeError):
            continue
    return rows


def _save_cache(rows: dict[str, dict]) -> None:
    _CACHE.parent.mkdir(parents=True, exist_ok=True)
    lines = ["date,tone,n,themes"]
    for day in sorted(rows):
        row = rows[day]
        lines.append(f"{day},{row['tone']},{row['n']},{json.dumps(row.get('themes') or [], separators=(',', ':'))}")
    _CACHE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _page_title(url: str) -> str | None:
    try:
        raw = _get(url, timeout=8)[:80000].decode("utf-8", errors="replace")
    except Exception:
        return None
    match = re.search(r"<title[^>]*>(.*?)</title>", raw, flags=re.I | re.S)
    if not match:
        return None
    title = re.sub(r"\s+", " ", match.group(1)).strip()
    lowered = title.lower()
    if len(title) < 18 or len(title) > 180 or "access denied" in lowered or "just a moment" in lowered:
        return None
    return title


def gdelt_tone() -> dict | None:
    """Mean tone from one raw GKG file per weekday. No DOC API."""
    import time

    cached = _load_cache()
    end = datetime.now(timezone.utc).date()
    links: list[tuple[str, str]] = []
    for day in _weekdays(end, 24):
        key = day.isoformat()
        if key in cached:
            continue
        url = f"http://data.gdeltproject.org/gdeltv2/{day:%Y%m%d}{GDELT_STAMP}.gkg.csv.zip"
        try:
            parsed = _parse_gkg(_get(url, timeout=45))
        except Exception:
            parsed = None
        if parsed:
            cached[key] = {"tone": parsed["tone"], "n": parsed["n"], "themes": parsed["themes"]}
            links = parsed["links"] or links
        time.sleep(0.2)
    if len(cached) < 2:
        return None
    _save_cache(cached)
    cutoff = (end - timedelta(days=45)).isoformat()
    points = [{"date": day, "value": round(float(cached[day]["tone"]), 3)} for day in sorted(cached) if day >= cutoff]
    if len(points) < 2:
        return None
    last = points[-1]
    target = date.fromisoformat(last["date"]) - timedelta(days=30)
    previous = min(points[:-1] or points, key=lambda point: abs((date.fromisoformat(point["date"]) - target).days))
    headlines = []
    seen: set[str] = set()
    for source, link in links:
        if link in seen:
            continue
        seen.add(link)
        title = _page_title(link)
        if not title:
            continue
        headlines.append({"title": title, "url": link, "source": source or link, "date": last["date"]})
        if len(headlines) >= 4:
            break
    return {
        "source": "GDELT 2.0 GKG raw file",
        "score": last["value"],
        "previous": previous["value"],
        "points": points[-32:],
        "themes": cached[last["date"]].get("themes") or [],
        "headlines": headlines,
        "n": cached[last["date"]].get("n"),
    }


def rss_headlines(limit: int = 8) -> list[dict]:
    rows = []
    for source, url in FEEDS:
        try:
            root = ET.fromstring(_get(url))
        except Exception:
            continue
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not title or not link:
                continue
            rows.append({
                "title": title,
                "url": link,
                "source": source,
                "date": (item.findtext("pubDate") or "").strip(),
                "score": score_title(title),
            })
    return rows[:limit]


def sentiment_snapshot() -> dict:
    """Scores and titles. No article bodies."""
    tone = gdelt_tone()
    rss = rss_headlines(4)
    lexicon_score = None
    if rss:
        lexicon_score = sum(item["score"] for item in rss) / len(rss)
    gdelt_ok = tone is not None and tone.get("score") is not None
    score = tone["score"] if gdelt_ok else None
    previous = tone.get("previous") if gdelt_ok else None
    trend = None
    if score is not None and previous is not None:
        if score > previous + 0.15:
            trend = "in miglioramento negli ultimi 30 giorni"
        elif score < previous - 0.15:
            trend = "in peggioramento negli ultimi 30 giorni"
        else:
            trend = "stabile negli ultimi 30 giorni"
    headlines = list(tone.get("headlines") or []) if tone else []
    if len(headlines) < 3:
        for item in rss:
            headlines.append({key: item[key] for key in ("title", "url", "source", "date")})
    return {
        "asOf": (tone or {}).get("points", [{}])[-1].get("date") if gdelt_ok else datetime.now(timezone.utc).date().isoformat(),
        "score": score,
        "previous": previous,
        "trend": trend,
        "points": (tone or {}).get("points") or [],
        "themes": (tone or {}).get("themes") or [],
        "articles": (tone or {}).get("n"),
        "weightCap": 0.05,
        "appliedToAllocation": False,
        "note": (
            "Tono medio del file GDELT GKG delle 15:45 UTC, un giorno feriale alla volta. Non entra nei pesi: è una descrizione, non una regola di portafoglio."
            if gdelt_ok
            else "Il tono GDELT non è disponibile in questa corsa. I titoli istituzionali, se ci sono, restano solo come elenco."
        ),
        "gdelt": gdelt_ok,
        "headlines": headlines[:6],
        "lexiconScore": lexicon_score,
    }
