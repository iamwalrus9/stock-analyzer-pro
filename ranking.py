"""Cross-sectional screening. Ratios use one currency per security."""
import numpy as np
import pandas as pd

from quality_engine import DEFAULT_WEIGHTS
from eligibility import assess_quality

FACTORS = list(DEFAULT_WEIGHTS)[:-1]
NON_EQUITY = r"\b(?:warrants?|rights?|units?|notes?|debentures?|bonds?|preferred)\b"


def scale(x, low, high):
    return ((x-low) * (100 / (high-low))).clip(0, 100)


def features(frame, asof, usdkrw=None):
    d = frame.replace([np.inf, -np.inf], np.nan).copy()
    expected = d.market.map({"KR": "KRW", "US": "USD"})
    currency = d.currency.eq(expected)
    nonstock = d.kind.isin(["fund", "structured"]) | (
        d.market.eq("US") & d.name.str.contains(NON_EQUITY, case=False, na=False))
    financial = d[["revenue","operating","profit"]].notna().all(axis=1) & currency
    quote = d.price.gt(0) & currency
    ev = d.ev.notna() & currency
    dates = pd.to_datetime(d.bar, unit="s", utc=True, errors="coerce")
    age = pd.Timestamp(asof) - dates
    recent = age.between(pd.Timedelta(days=-1), pd.Timedelta(days=7))
    margin = d.operating / d.revenue.where(d.revenue.gt(0))
    d["profitability"] = (scale(d.roe, 0, 20) + scale(margin, 0, .25))/2
    d["growth"] = (scale(d.sales_growth, -10, 15) + scale(d.profit_growth, -10, 20))/2
    d["strength"] = scale(d.liabilities / d.equity.where(d.equity.gt(0)), 2, 0)
    d["stability"] = scale(d.profit_growth.abs(), 100, 0)
    d["multiple"] = (d.ev / d.operating.where(d.operating.gt(0))).where(ev & financial)
    d["quote_ok"], d["fy_ok"], d["ev_ok"] = quote, financial, ev
    d["reason"] = np.select(
        [nonstock, d.halted, ~quote, ~recent, ~financial, ~ev, d.ev.le(0),
         d.operating.le(0) | d.profit.le(0) | d.revenue.le(0), ~d.equity.gt(0)],
        ["instrument","halted","quote","stale","financial","ev","nonpositive_ev","earnings","equity"],
        default="ok")
    d["fy"] = pd.to_numeric(d.fy, errors="coerce").astype("Int64")
    d.loc[d.reason.eq("ok") & ~d.fy.between(pd.Timestamp(asof).year-1,pd.Timestamp(asof).year+1).fillna(False), "reason"] = "old_fy"
    d["asof"] = pd.Timestamp(asof).date().isoformat()
    gate=assess_quality(d,usdkrw)
    return pd.concat([d[["code","asof","fy","quote_ok","fy_ok","ev_ok","reason","multiple",*FACTORS]],gate],axis=1)


def evaluate(data, weights, target):
    """Canonical values for ranking and detail, including overvalued companies."""
    if target <= 0:
        raise ValueError("Invalid multiple")
    w = pd.Series(weights, dtype=float).reindex(DEFAULT_WEIGHTS)
    if not np.isfinite(w).all() or (w < 0).any() or w[FACTORS].sum() <= 0:
        raise ValueError("Set at least one quality weight")
    d = data.loc[data.reason.eq("ok") & data.multiple.gt(0)].copy()
    d["discount"] = 100 * (1 - d.multiple / target)
    d["valuation"] = (50 + d.discount).clip(0, 100)
    for label, subset in [("quality", w[FACTORS]), ("score", w)]:
        values = d[subset.index]
        used = values.notna().mul(subset).sum(axis=1)
        d[label] = (values.mul(subset).sum(axis=1) / used).where(used >= .8 * subset.sum())
    d.loc[d.quality.isna(), "score"] = np.nan
    return d


def rank(data, weights, target, min_quality, min_discount):
    if not 0 <= min_discount <= 100 or not 0 <= min_quality <= 100:
        raise ValueError("Invalid threshold")
    d = evaluate(data, weights, target)
    mask = (d.quality.ge(min_quality) & d.discount.gt(0) &
            d.discount.ge(min_discount - 1e-9) & d.score.notna())
    result = d.loc[mask].sort_values(["score","quality","discount","code"],
                                      ascending=[False,False,False,True]).reset_index(drop=True)
    result.index += 1
    return result

