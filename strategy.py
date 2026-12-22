"""Cakra Momentum strategy core (pure functions, stdlib only).

Scoring context: annualized MPPM at gamma=10 over two 12-hour splits.
That punishes variance across splits hard, so the book is long-only,
volatility-scaled, capped in gross exposure, and only holds symbols whose
trend agrees across two horizons. Cash is a position: when nothing trends,
the bot holds almost nothing and keeps the par floor intact.
"""
from __future__ import annotations

import math


def ema(values, span):
    if not values:
        return 0.0
    k = 2.0 / (span + 1.0)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1.0 - k)
    return out


def realized_vol(closes, lookback=48):
    """Per-bar log-return stdev over the trailing window."""
    window = closes[-(lookback + 1):]
    if len(window) < 8:
        return 0.01
    rets = [math.log(window[i] / window[i - 1]) for i in range(1, len(window))
            if window[i] > 0 and window[i - 1] > 0]
    if len(rets) < 4:
        return 0.01
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / max(1, len(rets) - 1)
    return max(math.sqrt(var), 1e-5)


def momentum_score(closes):
    """Trend strength in [-1, 1]-ish units; <=0 means stay out.

    Blends a fast/slow EMA gap (trend direction) with 12-bar and 48-bar
    returns (persistence), each normalised by trailing volatility so a
    quiet 1% drift in BTC counts like a loud 1% drift in DOGE.
    """
    if len(closes) < 60:
        return 0.0
    price = closes[-1]
    vol = realized_vol(closes)
    fast, slow = ema(closes[-48:], 8), ema(closes[-48:], 24)
    gap = (fast - slow) / slow if slow > 0 else 0.0
    ret12 = price / closes[-13] - 1.0
    ret48 = price / closes[-49] - 1.0
    # z-scores against per-bar vol scaled to the horizon
    z_gap = gap / (vol * 4.0)
    z12 = ret12 / (vol * math.sqrt(12))
    z48 = ret48 / (vol * math.sqrt(48))
    score = 0.45 * z_gap + 0.30 * z12 + 0.25 * z48
    # Both horizons must agree upward; a bounce inside a downtrend is a trap.
    if ret48 <= 0 or gap <= 0:
        score = min(score, 0.0)
    return score


def target_weights(scores, vols, gross_cap=0.55, per_symbol_cap=0.22,
                   min_score=0.15):
    """Volatility-scaled long-only weights summing to at most gross_cap.

    Weight is proportional to score / vol (risk parity tilted by trend),
    then iteratively capped per symbol with the excess redistributed.
    Gross actually deployed scales with how strong the best trend is:
    a marginal tape gets a marginal book.
    """
    active = {s: sc for s, sc in scores.items() if sc > min_score}
    if not active:
        return {}
    raw = {s: sc / max(vols.get(s, 0.01), 1e-5) for s, sc in active.items()}
    best = max(active.values())
    conviction = min(1.0, 0.45 + 0.55 * best)  # best~0.15 -> 0.53, best>=1 -> 1
    gross = gross_cap * conviction
    weights = {s: 0.0 for s in raw}
    remaining = gross
    pool = dict(raw)
    while pool and remaining > 1e-9:
        total = sum(pool.values())
        capped = []
        for s, r in pool.items():
            w = remaining * r / total
            if w >= per_symbol_cap:
                weights[s] = per_symbol_cap
                remaining -= per_symbol_cap
                capped.append(s)
        if not capped:
            for s, r in pool.items():
                weights[s] = remaining * r / total
            break
        for s in capped:
            del pool[s]
    return {s: w for s, w in weights.items() if w > 0.003}


def drawdown_guard(equity, peak, soft=0.008, hard=0.016):
    """Exposure multiplier from equity drawdown off the race peak.

    Full size above -0.8%, half size to -1.6%, flat beyond. MPPM(gamma=10)
    makes a deep split far more expensive than the upside it might recover.
    """
    if peak <= 0:
        return 1.0
    dd = 1.0 - equity / peak
    if dd >= hard:
        return 0.0
    if dd >= soft:
        return 0.5
    return 1.0
