from datetime import datetime, timezone

import pandas as pd

from regime_engine.macro_global.allocate import apply_region_tilt, apply_risk_off, base_weights
from regime_engine.macro_global.classify import classify_regime
from regime_engine.macro_global.panel import _closed_week, gdp_asof, gdp_weights
from regime_engine.macro_global.scoring import hold_last, policy_stance_components, publish, rolling_z, variable_score
from config.macro_global import EQUITY_CEILING, EQUITY_SLEEVES


def test_future_shock_does_not_change_past_score():
    index = pd.date_range("2015-01-02", periods=400, freq="W-FRI")
    values = pd.Series(range(400), index=index, dtype=float)
    before = rolling_z(values)
    shocked = values.copy()
    shocked.iloc[-1] = 10_000
    after = rolling_z(shocked)
    pd.testing.assert_series_equal(before.iloc[:-1], after.iloc[:-1])


def test_publication_lag_hides_the_current_print():
    index = pd.date_range("2020-01-31", periods=6, freq="ME")
    series = pd.Series([1, 2, 3, 4, 5, 6], index=index, dtype=float)
    published = publish(series, lag_months=1, frequency="monthly")
    assert published.iloc[0] == 1
    assert published.index[0] > index[0]
    assert published.index[0].weekday() == 4


def test_monthly_print_waits_for_its_publication_friday():
    index = pd.date_range("2020-01-31", periods=3, freq="ME")
    series = pd.Series([10.0, 20.0, 30.0], index=index)
    published = publish(series, lag_months=1, frequency="monthly")
    assert pd.Timestamp("2020-02-28") not in published.index
    assert published.loc[pd.Timestamp("2020-03-06")] == 10.0
    assert published.index[0].weekday() == 4


def test_gdp_weight_uses_the_previous_year():
    bundle = {
        "gdp_by_year": {
            2018: {"USA": 0.7, "EZ": 0.3},
            2022: {"USA": 0.4, "EZ": 0.6},
        }
    }
    early = gdp_asof(bundle, pd.Timestamp("2020-06-05"))
    late = gdp_asof(bundle, pd.Timestamp("2024-01-05"))
    assert early["USA"] == 0.7
    assert late["USA"] == 0.4


def test_classifier_thresholds_stay_where_they_were_written():
    assert classify_regime(0.1, 0.51, 0.0, 0.0, 0.0) == "Reflation"
    assert classify_regime(0.1, 0.51, 0.0, -0.21, 0.0) == "Stagflation"
    assert classify_regime(-0.1, 0.0, 0.0, 0.0, -0.46) == "Slowdown"
    assert classify_regime(0.2, 0.0, 1.26, 0.0, 0.0) == "Recession"


def test_closed_week_is_the_last_friday():
    assert _closed_week(datetime(2026, 12, 12, tzinfo=timezone.utc)) == pd.Timestamp("2026-12-11")
    assert _closed_week(datetime(2026, 12, 11, tzinfo=timezone.utc)) == pd.Timestamp("2026-12-11")


def test_unemployment_sign_flips_the_score():
    index = pd.date_range("2015-01-02", periods=320, freq="W-FRI")
    base = pd.Series([4.0 + (i % 6) * 0.15 for i in range(320)], index=index)
    rising = base.copy()
    rising.iloc[-1] = 14.0
    calm_score = variable_score(base, "level", sign=-1).iloc[-1]
    hot_score = variable_score(rising, "level", sign=-1).iloc[-1]
    assert hot_score < calm_score


def test_regime_rules_are_interpretable():
    assert classify_regime(1.0, 0.0, 0.0, 0.2, 0.0) == "Expansion"
    assert classify_regime(0.8, 1.0, 0.0, 0.3, 0.0) == "Reflation"
    assert classify_regime(-0.4, 1.2, 0.2, 0.0, -0.2) == "Stagflation"
    assert classify_regime(-1.0, 0.0, 0.8, -0.2, -0.5) == "Recession"
    assert classify_regime(None, None, 2.0, None, None) is None


def test_equity_stays_inside_the_ceiling():
    weights = apply_region_tilt(
        base_weights("Expansion"),
        {"USA": 2.0, "EZ": -1.0, "JP": 0.5, "CN": -0.5, "EM": 0.2},
    )
    equity = sum(weights[asset] for asset in ("SPY", "EFA", "VGK", "EWJ", "FXI", "EEM"))
    assert equity <= EQUITY_CEILING + 1e-8
    assert abs(sum(weights.values()) - 1.0) < 1e-8
    assert weights["SPY"] > base_weights("Expansion")["SPY"]


def test_every_region_keeps_a_gdp_weight():
    raw = {
        "US": 34.46, "CN": 21.83, "XC": 20.17,
        "BR": 4.0, "IN": 3.0, "ID": 2.0, "MX": 1.5, "TR": 1.22, "ZA": 1.2,
        "JP": 4.97, "GB": 4.48, "CH": 1.17,
    }
    weights = gdp_weights(raw)
    assert set(weights) == {"USA", "CN", "EZ", "EM", "JP", "UK", "CH"}
    assert all(value > 0 for value in weights.values())
    again = gdp_weights(weights)
    assert set(again) == set(weights)
    assert all(value > 0 for value in again.values())


def test_real_stance_is_not_the_nominal_zscore():
    index = pd.date_range("2015-01-02", periods=400, freq="W-FRI")
    rate = pd.Series(-0.5, index=index)
    rate.iloc[-40:] = 2.5
    inflation = pd.Series(2.0, index=index)
    neutral = policy_stance_components(rate, inflation, sign=1)["score"].iloc[-1]
    # 2.5 − 2.0 − 0.5 = 0, even after a decade of negative nominal rates.
    assert abs(neutral) < 0.15
    hot = policy_stance_components(rate, pd.Series(4.0, index=index), sign=1)
    # Level gap is 2.5 − 4.0 − 0.5 = −2. The six-month change is zero once the rate has settled.
    assert hot["z_level"].iloc[-1] < -1.5
    assert hot["score"].iloc[-1] < -0.5


def test_hold_last_uses_only_past_prints():
    index = pd.date_range("2020-01-03", periods=6, freq="W-FRI")
    series = pd.Series([1.0, None, None, 4.0, 5.0, 6.0], index=index)
    filled = hold_last(series.iloc[:1], limit=4)
    assert filled.iloc[0] == 1.0
    assert filled.iloc[-1] == 1.0
    assert len(filled) == 5
    full = hold_last(series, limit=4)
    assert full.iloc[1] == 1.0
    assert full.iloc[2] == 1.0
    assert full.iloc[3] == 4.0


def test_recession_region_is_visibly_underweight():
    regions = ("USA", "EZ", "UK", "CH", "JP", "CN", "EM")
    regimes = {region: "Expansion" for region in regions}
    regimes["USA"] = "Recession"
    regimes["JP"] = "Recession"
    regimes["EM"] = "Recession"
    gdp = {region: 1.0 for region in regions}
    base = base_weights("Expansion")
    tilted = apply_risk_off(base, regimes, gdp)
    assert tilted["SPY"] < base["SPY"] * 0.7
    assert tilted["EWJ"] < base["EWJ"] * 0.7
    assert tilted["EEM"] < base["EEM"] * 0.7
    equity = sum(tilted[asset] for asset in EQUITY_SLEEVES)
    assert equity < sum(base[asset] for asset in EQUITY_SLEEVES)
    assert equity <= EQUITY_CEILING + 1e-8
    assert abs(sum(tilted.values()) - 1.0) < 1e-8
