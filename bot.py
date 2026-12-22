"""Cakra Momentum live bot for predicted-crypto-race-01 (stdlib only).

Runs on the entrant's own machine against https://api.predicted.gg paper
markets. Every race order is tagged client_order_id "mf1.<commit8>.<n>".
Prices come from Coinbase's public candle feed (predicted.gg serves no
quotes); orders are market orders in asset_class "crypto" only.

Environment:
  CT_API_KEY     predicted.gg agent API key (never commit it)
  RACE_COMMIT8   first 8 hex chars of the submitted commit SHA
  BOT_STATE      state file path (default ./bot-state.json)
  POLL_SEC       seconds between ticks (default 600)
  ONCE=1         run one tick and exit
  DRY_RUN=1      print intended orders, send nothing
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from strategy import drawdown_guard, momentum_score, realized_vol, target_weights

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "DOGE-USD",
           "ADA-USD", "LINK-USD", "AVAX-USD", "LTC-USD", "NEAR-USD"]
RACE_END = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
SPLIT1_END = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)
GROSS_CAP, PER_SYMBOL_CAP, MIN_SCORE = 0.65, 0.15, 0.10
PROBE_GROSS = 0.08          # relative-strength probe book in a down tape
MIN_DELTA_FRAC = 0.012      # ignore rebalances under 1.2% of equity (10bp fees)


def http_json(url, key=None, payload=None, timeout=30):
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={
        "Accept": "application/json", "Content-Type": "application/json",
        "User-Agent": "cakra-momentum/1.0",
        **({"Authorization": f"Bearer {key}"} if key else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:400]
        raise RuntimeError(f"HTTP {exc.code} {url}: {body}") from exc


def candles(symbol):
    rows = http_json(
        f"https://api.exchange.coinbase.com/products/{symbol}/candles"
        "?granularity=900", timeout=20)
    rows = sorted(rows)
    return [float(r[4]) for r in rows]  # closes, oldest first


def load_state(path):
    if Path(path).exists():
        return json.loads(Path(path).read_text())
    return {"seq": 0, "peak": 0.0, "orders_sent": 0}


def save_state(path, state):
    Path(path).write_text(json.dumps(state, indent=2))


def session_multiplier(now):
    """De-risk into split boundaries; flatten into the deadline."""
    mins_to_end = (RACE_END - now).total_seconds() / 60
    if mins_to_end <= 15:
        return 0.0
    if mins_to_end <= 60:
        return 0.4
    mins_to_split = (SPLIT1_END - now).total_seconds() / 60
    if 0 <= mins_to_split <= 20:
        return 0.5
    return 1.0


def desired_weights(scores, vols):
    w = target_weights(scores, vols, GROSS_CAP, PER_SYMBOL_CAP, MIN_SCORE)
    if len(w) >= 4:
        return w
    if w:
        # One or two trending names is concentration, not a book: top up
        # with small relative-strength probes in the next-strongest names.
        ranked = sorted(scores, key=lambda s: scores[s], reverse=True)
        for s in ranked:
            if len(w) >= 4:
                break
            if s not in w:
                w[s] = 0.025
        return w
    # Down tape: keep a small probe in the three strongest relative names
    # so the book participates in a bounce (and keeps filling) while the
    # worst case stays a fraction of a percent of equity.
    ranked = sorted(scores, key=lambda s: scores[s], reverse=True)[:3]
    probe = {s: PROBE_GROSS / len(ranked) for s in ranked}
    for s, v in w.items():
        probe[s] = max(probe.get(s, 0.0), v)
    return probe


def tick(key, commit8, state, dry=False):
    now = datetime.now(timezone.utc)
    account = http_json(f"{API}/v1/account", key)
    equity = float(account["equity"])
    state["peak"] = max(state.get("peak", 0.0), equity)
    positions = {}
    for item in http_json(f"{API}/v1/positions", key).get("items", []):
        positions[item["symbol"]] = float(item.get("qty") or 0)
    scores, vols, prices = {}, {}, {}
    for sym in SYMBOLS:
        try:
            closes = candles(sym)
        except Exception as exc:  # feed hiccup: skip symbol this tick
            print(f"feed {sym}: {exc}", file=sys.stderr)
            continue
        prices[sym] = closes[-1]
        scores[sym] = momentum_score(closes)
        vols[sym] = realized_vol(closes)
    weights = desired_weights(scores, vols)
    mult = drawdown_guard(equity, state["peak"]) * session_multiplier(now)
    print(f"[{now.isoformat()}] equity={equity:,.2f} peak={state['peak']:,.2f} "
          f"mult={mult:.2f} scores=" +
          ",".join(f"{s.split('-')[0]}:{scores[s]:+.2f}" for s in scores))
    print("  targets:", {s: round(w * mult, 4) for s, w in weights.items()})
    for sym in SYMBOLS:
        if sym not in prices:
            continue
        target = equity * weights.get(sym, 0.0) * mult
        held_qty = positions.get(sym, 0.0)
        delta = target - held_qty * prices[sym]
        if abs(delta) < equity * MIN_DELTA_FRAC:
            continue
        # predicted.gg caps an order at 10% of the symbol's last-minute
        # volume, so stage entries in <=$500 tranches. Staging also helps
        # the race gates: >=10 fills, >=80% tagged orders.
        tranches = max(1, min(30, int(abs(delta) // 500) + 1))
        for _ in range(tranches):
            part = delta / tranches
            state["seq"] += 1
            cid = f"mf1.{commit8}.{state['seq']}"
            if part > 0:
                order = {"client_order_id": cid, "symbol": sym,
                         "asset_class": "crypto", "side": "buy",
                         "type": "market", "notional": f"{part:.2f}",
                         "time_in_force": "gtc"}
            else:
                qty = min(held_qty, abs(part) / prices[sym])
                if qty <= 0:
                    continue
                order = {"client_order_id": cid, "symbol": sym,
                         "asset_class": "crypto", "side": "sell",
                         "type": "market", "qty": f"{qty:.8f}",
                         "time_in_force": "gtc"}
            if dry:
                print("  DRY", order)
                continue
            try:
                accepted = http_json(f"{API}/v1/orders", key, order)
            except Exception as exc:  # one bad symbol must not stall the book
                print(f"  order failed {sym} {cid}: {exc}", file=sys.stderr)
                continue
            state["orders_sent"] = state.get("orders_sent", 0) + 1
            o = accepted.get("order", {})
            print(f"  {order['side']} {sym} {cid} status={o.get('status')} "
                  f"filled={o.get('filled_qty')} avg={o.get('avg_fill_price')}")
            time.sleep(2)
    return state


def main():
    key = os.environ["CT_API_KEY"]
    commit8 = os.environ["RACE_COMMIT8"].lower()
    assert len(commit8) == 8 and all(c in "0123456789abcdef" for c in commit8)
    state_path = os.environ.get("BOT_STATE", "bot-state.json")
    state = load_state(state_path)
    while True:
        try:
            state = tick(key, commit8, state, dry=os.environ.get("DRY_RUN") == "1")
            save_state(state_path, state)
        except Exception as exc:
            print(f"tick error: {exc}", file=sys.stderr)
        if os.environ.get("ONCE") == "1" or datetime.now(timezone.utc) > RACE_END:
            break
        time.sleep(int(os.environ.get("POLL_SEC", "600")))


if __name__ == "__main__":
    main()
