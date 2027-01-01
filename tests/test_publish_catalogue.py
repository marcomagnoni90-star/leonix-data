import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mobile" / "scripts"))

import fetch_catalogue
import fetch_daily_prices
from publish_catalogue import reconcile


@pytest.mark.parametrize(
    "ticker,prices",
    [
        ("SPY", [{"date": "2026-11-01", "adj": 10.0}, {"date": "2026-12-01", "adj": 11.0}]),
        ("X.DE", [{"date": "2026-10-31", "adj": 10.0}, {"date": "2026-11-30", "adj": 11.0}]),
    ],
)
def test_catalogue_ends_with_actual_latest_close_and_rolls_into_new_month(ticker, prices):
    daily = {
        "dates": ["2026-10-30", "2026-11-30", "2026-12-18", "2026-12-31"],
        "adj": [9.0, 10.0, 11.0, 12.0],
    }
    first = reconcile(ticker, prices, {k: v[:-1] for k, v in daily.items()})
    assert first[-1] == {"date": "2026-12-18", "adj": 11.0}
    second = reconcile(ticker, first, daily)
    assert second[-1] == {"date": "2026-12-31", "adj": 12.0}
    assert not any(row["date"] == "2026-12-18" for row in second)
    assert reconcile(ticker, second, daily) == second

    january = {
        "dates": daily["dates"] + ["2027-01-04"],
        "adj": daily["adj"] + [13.0],
    }
    third = reconcile(ticker, second, january)
    assert third[-1] == {"date": "2027-01-04", "adj": 13.0}
    by_month = {row["date"][:7]: row["adj"] for row in third}
    assert by_month["2026-12"] == 12.0
    assert by_month["2027-01"] == 13.0


def test_transient_yahoo_failure_is_retried(monkeypatch):
    calls = []

    def daily(symbol):
        calls.append(symbol)
        if len(calls) == 1:
            raise TimeoutError()
        return [{"date": "2026-12-30", "adj": 1.0}, {"date": "2026-12-31", "adj": 2.0}]

    monkeypatch.setattr(fetch_daily_prices, "fetch_daily", daily)
    monkeypatch.setattr(fetch_daily_prices.time, "sleep", lambda _: None)
    assert fetch_daily_prices.fetch_with_retry("SPY")[-1]["adj"] == 2.0
    assert len(calls) == 2


def test_monthly_timeout_keeps_existing_yahoo_source(monkeypatch):
    def fail(symbol):
        raise TimeoutError()

    def unexpected(symbol):
        raise AssertionError("should not switch source")

    monkeypatch.setattr(fetch_catalogue, "fetch_yahoo", fail)
    monkeypatch.setattr(fetch_catalogue, "fetch_stooq", unexpected)
    monkeypatch.setattr(fetch_catalogue.time, "sleep", lambda _: None)
    assert fetch_catalogue.fetch("SPY", keep_cached=True) is None


def test_published_catalogues_match_bundled_catalogues():
    for name in ("catalogue.json", "catalogue.daily.json"):
        published = ROOT / "data" / name
        bundled = ROOT / "mobile" / "src" / "data" / name
        assert published.read_bytes() == bundled.read_bytes()
        payload = json.loads(published.read_text(encoding="utf-8"))
        assert payload


def test_existing_github_workflow_enables_catalogue_job(monkeypatch):
    import daily_catalogue_job

    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert not daily_catalogue_job.enabled()
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", "marcomagnoni90-star/leonix-data")
    monkeypatch.setenv("GITHUB_WORKFLOW", "Snapshot alla chiusura")
    workflow = (ROOT / ".github/workflows/daily-snapshot.yml").read_text(encoding="utf-8")
    assert daily_catalogue_job.enabled() == ("publish_catalogue.py" not in workflow)
