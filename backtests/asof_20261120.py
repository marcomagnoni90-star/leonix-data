#!/usr/bin/env python3
"""Reading on 20 Nov 2026 from revised data with a publication lag, same rules as the 31 Oct reading.

Daily and weekly series use the last print on or before 20 Nov. Monthly
series keep the publication lag: an October print with a one-month lag
enters the November bucket, a two-month lag does not.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from regime_engine.macro_global.catalog import SPECS, YAHOO_EQUITY
from regime_engine.macro_global.fetch import CACHE, fetch_world_bank_gdp
from regime_engine.macro_global.panel import assemble, gdp_weights, inflation_percent, load_raw, series_components
from config.macro_global import PRICE_CAP
from regime_engine.macro_global.scoring import rolling_z

ASOF = pd.Timestamp("2026-11-20")
OCT = pd.Timestamp("2026-10-31")
NOV = pd.Timestamp("2026-11-30")
ARTIFACTS = Path("/opt/cursor/artifacts")
BLEND = 0.15


def _last_on_or_before(dates: pd.Series, asof: pd.Timestamp, month: pd.Timestamp) -> pd.Timestamp | None:
    parsed = pd.to_datetime(dates, errors="coerce")
    mask = (parsed <= asof) & (parsed.dt.to_period("M") == month.to_period("M"))
    if not mask.any():
        return None
    return pd.Timestamp(parsed[mask].max())


def observation_day(series_id: str, reference: pd.Timestamp) -> pd.Timestamp | None:
    """Calendar day of the print inside ``reference`` month, on or before 20 Nov."""
    if series_id in {"USA_S2", "USA_SLOPE", "USA_INV"}:
        frame = pd.read_csv(CACHE / "h15_treasuries.csv", header=None)
        return _last_on_or_before(frame.iloc[6:, 0], ASOF, reference)
    if series_id == "USA_BE":
        nominal = pd.read_csv(CACHE / "treasury_nominal_2026.csv")
        return _last_on_or_before(nominal["Date"], ASOF, reference)
    if series_id == "USA_WALCL":
        frame = pd.read_csv(CACHE / "h41_assets.csv", header=None)
        return _last_on_or_before(frame.iloc[6:, 0], ASOF, reference)
    if series_id == "USA_NFCI":
        frame = pd.read_csv(CACHE / "nfci.csv")
        return _last_on_or_before(frame.iloc[:, 0], ASOF, reference)
    if series_id == "EZ_DFR":
        frame = pd.read_csv(CACHE / "ecb_dfr.csv")
        return _last_on_or_before(frame["TIME_PERIOD"], ASOF, reference)
    if series_id == "EZ_CISS":
        frame = pd.read_csv(CACHE / "ecb_ciss_cin.csv")
        return _last_on_or_before(frame["TIME_PERIOD"], ASOF, reference)
    if series_id in YAHOO_EQUITY.values() or series_id.endswith("_MOM") or series_id.endswith("_DD"):
        return _last_on_or_before(pd.Series([reference]), ASOF, reference)
    return pd.Timestamp(reference)


def components_for(bundle: dict) -> dict[str, pd.DataFrame]:
    out = {}
    raw = bundle["fred"]
    inflation = inflation_percent(bundle)
    for spec in SPECS:
        series = raw.get(spec.series_id)
        if series is None:
            continue
        frame = series_components(spec, series, inflation.get(spec.region))
        out[spec.series_id] = frame
    for region, price in bundle["yahoo"].items():
        monthly = price.resample("ME").last().dropna()
        monthly.index = monthly.index.to_period("M").to_timestamp("M")
        momentum = monthly.pct_change(12)
        peak = monthly.rolling(12, min_periods=6).max()
        drawdown = monthly / peak - 1.0
        mom = pd.DataFrame({
            "level": momentum,
            "z_level": rolling_z(momentum),
            "z_change": rolling_z(momentum.diff(6)),
            "score": pd.concat([rolling_z(momentum), rolling_z(momentum.diff(6))], axis=1).mean(axis=1, skipna=True),
            "raw": momentum,
        })
        # The market score in the model is only the 12-month z, not the average with its change.
        mom["score"] = rolling_z(momentum)
        mom["z_change"] = pd.NA
        dd = pd.DataFrame({
            "level": drawdown,
            "z_level": rolling_z(drawdown),
            "z_change": pd.NA,
            "score": -rolling_z(drawdown),
            "raw": drawdown,
        })
        out[f"{region}_MOM"] = mom
        out[f"{region}_DD"] = dd
    return out


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    bundle = load_raw(refresh=False)
    gdp = gdp_weights(fetch_world_bank_gdp())
    bundle["gdp"] = gdp
    panel = assemble(bundle, through=NOV)
    parts = components_for(bundle)
    spec_by_id = {spec.series_id: spec for spec in SPECS}

    rows = []
    for target in (OCT, NOV):
        # Which variables are present, by region and pillar.
        groups: dict[tuple[str, str], list[str]] = {}
        for series_id, frame in parts.items():
            if target not in frame.index or pd.isna(frame.at[target, "score"]):
                continue
            if series_id.endswith("_MOM"):
                region, pillar = series_id[: -len("_MOM")], "growth"
                name, source = f"Momentum 12 mesi {YAHOO_EQUITY.get(region, region)}", "Yahoo, solo backtest interno"
            elif series_id.endswith("_DD"):
                region, pillar = series_id[: -len("_DD")], "stress"
                name, source = f"Drawdown 12 mesi {YAHOO_EQUITY.get(region, region)}", "Yahoo, solo backtest interno"
            else:
                spec = spec_by_id[series_id]
                region, pillar, name, source = spec.region, spec.pillar, spec.name, spec.source
            groups.setdefault((region, pillar), []).append(series_id)
            reference = (target.to_period("M")).to_timestamp("M")
            if series_id in spec_by_id:
                reference = (target.to_period("M") - spec_by_id[series_id].lag_months).to_timestamp("M")
            obs = observation_day(series_id, reference)
            if series_id.endswith("_MOM") or series_id.endswith("_DD"):
                obs = ASOF if target == NOV else pd.Timestamp("2026-10-30")
            rows.append({
                "asof": "2026-11-20" if target == NOV else "2026-10-31",
                "region": region,
                "pillar": pillar,
                "series_id": series_id,
                "name": name,
                "source": source,
                "obs_date": None if obs is None else pd.Timestamp(obs).date().isoformat(),
                "transform": spec_by_id[series_id].transform if series_id in spec_by_id else ("mom12" if series_id.endswith("_MOM") else "drawdown12"),
                "raw_value": None if pd.isna(frame.at[target, "raw"]) else float(frame.at[target, "raw"]),
                "value": None if pd.isna(frame.at[target, "level"]) else float(frame.at[target, "level"]),
                "z_level": None if pd.isna(frame.at[target, "z_level"]) else float(frame.at[target, "z_level"]),
                "z_change": None if pd.isna(frame.at[target, "z_change"]) else float(frame.at[target, "z_change"]),
                "score": float(frame.at[target, "score"]),
            })

    table = pd.DataFrame(rows)
    # Contributions. Equal weight inside the pillar. Then GDP mix. Then 85/15
    # where the panel uses it (growth, inflation, liquidity, stress). Policy is
    # the GDP mix only: there is no global policy block.
    blended = {"growth", "inflation", "liquidity", "stress"}
    contrib_rows = []
    for asof, group in table.groupby("asof"):
        target = NOV if asof == "2026-11-20" else OCT
        for (region, pillar), block in group.groupby(["region", "pillar"]):
            is_price = block["series_id"].str.endswith("_MOM") | block["series_id"].str.endswith("_DD")
            n_price = int(is_price.sum())
            n_macro = int((~is_price).sum())
            n = n_price + n_macro
            equal_price = n_price / n if n else 0.0
            capped = n_macro > 0 and equal_price > PRICE_CAP
            only_price = n_macro == 0 and n_price > 0
            for _, item in block.iterrows():
                price_var = str(item["series_id"]).endswith("_MOM") or str(item["series_id"]).endswith("_DD")
                if only_price:
                    weight = PRICE_CAP / n_price
                elif capped and price_var:
                    weight = PRICE_CAP / n_price
                elif capped:
                    weight = (1.0 - PRICE_CAP) / n_macro
                else:
                    weight = 1.0 / n
                contrib_pillar = item["score"] * weight
                present_regions = []
                for other_region, weight in gdp.items():
                    if ((group.region == other_region) & (group.pillar == pillar)).any():
                        present_regions.append((other_region, weight))
                weight_sum = sum(weight for _, weight in present_regions)
                region_weight = dict(present_regions).get(region, 0.0)
                gdp_share = region_weight / weight_sum if weight_sum else 0.0
                has_global = ((group.region == "GLOBAL") & (group.pillar == pillar)).any()
                if region == "GLOBAL":
                    blend = BLEND if pillar in blended and has_global and weight_sum else (1.0 if not weight_sum else BLEND)
                    if pillar not in blended:
                        blend = 0.0
                    if not weight_sum:
                        blend = 1.0
                    contrib_global = contrib_pillar * blend
                else:
                    if pillar in blended and has_global:
                        blend = 1.0 - BLEND
                    elif pillar in blended and not has_global:
                        blend = 1.0
                    else:
                        blend = 1.0 if pillar == "policy" else 0.0
                    contrib_global = contrib_pillar * gdp_share * blend
                contrib_rows.append({
                    **item.to_dict(),
                    "n_in_pillar": n,
                    "contrib_pillar": contrib_pillar,
                    "gdp_share": None if region == "GLOBAL" else gdp_share,
                    "blend": blend,
                    "contrib_global": contrib_global,
                })
    full = pd.DataFrame(contrib_rows)
    full.to_csv(ARTIFACTS / "macro_global_contributi_20261120.csv", index=False)

    # Reconciliation against the panel.
    check = {}
    for label, stamp in (("2026-10-31", OCT), ("2026-11-20", NOV)):
        part = full[full["asof"] == label]
        check[label] = {
            "panel_policy": float(panel.at[stamp, "policy"]),
            "sum_policy": float(part.loc[part.pillar == "policy", "contrib_global"].sum()),
            "panel_growth": float(panel.at[stamp, "growth"]),
            "sum_growth": float(part.loc[part.pillar == "growth", "contrib_global"].sum()),
            "panel_inflation": None if pd.isna(panel.at[stamp, "inflation"]) else float(panel.at[stamp, "inflation"]),
            "sum_inflation": float(part.loc[part.pillar == "inflation", "contrib_global"].sum()),
            "panel_liquidity": None if pd.isna(panel.at[stamp, "liquidity"]) else float(panel.at[stamp, "liquidity"]),
            "sum_liquidity": float(part.loc[part.pillar == "liquidity", "contrib_global"].sum()),
            "panel_stress": None if pd.isna(panel.at[stamp, "stress"]) else float(panel.at[stamp, "stress"]),
            "sum_stress": float(part.loc[part.pillar == "stress", "contrib_global"].sum()),
        }
    summary = {
        "gdp_used": gdp,
        "check": check,
        "october": _snapshot(panel, OCT),
        "november": _snapshot(panel, NOV),
    }
    (ARTIFACTS / "macro_global_asof_20261120.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    nov = full[full["asof"] == "2026-11-20"]
    top = nov.reindex(nov["contrib_global"].abs().sort_values(ascending=False).index)
    top.head(15).to_csv(ARTIFACTS / "macro_global_top15_20261120.csv", index=False)
    print(json.dumps(check, indent=2))
    print("OCT", summary["october"]["regime"], summary["october"]["pillars"])
    print("NOV", summary["november"]["regime"], summary["november"]["pillars"])
    for region in ("USA", "EZ", "UK", "CH", "JP", "CN", "EM"):
        print(region, summary["october"]["regions"][region]["regime"], "->", summary["november"]["regions"][region]["regime"])
        print("  oct", summary["october"]["regions"][region])
        print("  nov", summary["november"]["regions"][region])
    print("WEIGHTS", summary["november"]["weights"])


def _snapshot(panel: pd.DataFrame, stamp: pd.Timestamp) -> dict:
    row = panel.loc[stamp]
    regions = {}
    for region in ("USA", "EZ", "UK", "CH", "JP", "CN", "EM"):
        regions[region] = {
            "regime": None if pd.isna(row.get(f"regime_{region}")) else str(row.get(f"regime_{region}")),
            "health": _num(row.get(f"health_{region}")),
            "growth": _num(row.get(f"{region}_growth")),
            "inflation": _num(row.get(f"{region}_inflation")),
            "policy": _num(row.get(f"{region}_policy")),
            "liquidity": _num(row.get(f"{region}_liquidity")),
            "stress": _num(row.get(f"{region}_stress")),
        }
    from config.macro_global import ALLOCATION
    tickers = set()
    for book in ALLOCATION.values():
        tickers.update(book)
    weights = {asset: float(row[asset]) for asset in tickers if asset in row.index and pd.notna(row[asset])}
    return {
        "regime": None if pd.isna(row["regime"]) else str(row["regime"]),
        "pillars": {
            "growth": _num(row["growth"]),
            "inflation": _num(row["inflation"]),
            "policy": _num(row["policy"]),
            "liquidity": _num(row["liquidity"]),
            "stress": _num(row["stress"]),
            "impulse": _num(row["impulse"]),
        },
        "regions": regions,
        "weights": weights,
    }


def _num(value):
    if value is None or pd.isna(value):
        return None
    return float(value)


if __name__ == "__main__":
    main()
