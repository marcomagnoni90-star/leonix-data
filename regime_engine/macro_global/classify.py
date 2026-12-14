"""Map pillar scores to a named regime.

The rules are applied in order. They were written before the backtest and
are not coefficients fitted on returns. Growth and inflation are the axes.
Liquidity and stress only move a borderline state.
"""

from __future__ import annotations

REGIME_LABELS = {
    "Expansion": "Espansione",
    "Reflation": "Reflazione",
    "Recovery": "Ripresa",
    "Slowdown": "Rallentamento",
    "Stagflation": "Stagflazione",
    "Recession": "Recessione/Risk-off",
}

# Numeric cuts written before the backtest. Do not retune them on returns.
THRESHOLDS = {
    "stress_recession": 1.25,
    "growth_recession": -0.8,
    "stress_with_growth": 0.3,
    "stagflation_growth": 0.0,
    "stagflation_inflation": 0.6,
    "recovery_impulse": 0.45,
    "recovery_growth": 0.45,
    "recovery_inflation": 0.9,
    "recovery_stress": 1.0,
    "slowdown_impulse": -0.45,
    "slowdown_growth": -0.7,
    "reflation_inflation": 0.5,
    "reflation_liquidity": -0.2,
}


def classify_regime(
    growth: float | None,
    inflation: float | None,
    stress: float | None,
    liquidity: float | None,
    impulse: float | None,
    thresholds: dict | None = None,
) -> str | None:
    """Return a regime code, or None when growth and inflation are both missing."""
    if growth is None and inflation is None:
        return None
    cut = THRESHOLDS if thresholds is None else {**THRESHOLDS, **thresholds}
    g = 0.0 if growth is None else float(growth)
    i = 0.0 if inflation is None else float(inflation)
    s = 0.0 if stress is None else float(stress)
    liq = 0.0 if liquidity is None else float(liquidity)
    imp = 0.0 if impulse is None else float(impulse)

    if s > cut["stress_recession"] or (g < cut["growth_recession"] and s > cut["stress_with_growth"]):
        return "Recession"
    if g < cut["stagflation_growth"] and i > cut["stagflation_inflation"]:
        return "Stagflation"
    if (
        imp > cut["recovery_impulse"]
        and g < cut["recovery_growth"]
        and i < cut["recovery_inflation"]
        and s < cut["recovery_stress"]
    ):
        return "Recovery"
    if imp < cut["slowdown_impulse"] and g > cut["slowdown_growth"]:
        return "Slowdown"
    if g > 0.0 and i > cut["reflation_inflation"]:
        return "Reflation" if liq >= cut["reflation_liquidity"] else "Stagflation"
    if g > 0.0:
        return "Expansion"
    return "Slowdown"


def regime_text(code: str | None) -> str:
    if code is None:
        return "Lettura non disponibile: mancano crescita e inflazione."
    label = REGIME_LABELS.get(code, code)
    return (
        f"Regime globale {label}. È la posizione sui pilastri di crescita e inflazione, "
        "con liquidità e stress che spostano solo i casi vicini alla soglia. "
        "Non è una previsione e non è una raccomandazione."
    )
