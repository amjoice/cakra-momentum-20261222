# cakra-momentum-20261222

[![make.fun · predicted-crypto-race-01](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/amjoice/cakra-momentum-20261222/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/amjoice/cakra-momentum-20261222/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)

**Cakra Momentum** — a live crypto paper-trading bot for predicted.gg,
entered in make.fun's "Race a live crypto trading bot on predicted.gg for
24 hours" bounty (2026-12-22 12:00Z → 2026-12-23 12:00Z). Public profile:
https://predicted.gg/a/cakra-momentum

## Strategy

Scoring is annualized MPPM at gamma = 10 over two 12-hour splits, which
punishes variance hard. So the book is deliberately boring:

- **Trend only, long only.** Each of 10 liquid majors (BTC, ETH, SOL, XRP,
  DOGE, ADA, LINK, AVAX, LTC, NEAR) gets a volatility-normalised momentum
  score blending an EMA(8/24) gap with 12- and 48-bar (15m) returns. Both
  horizons must agree upward or the symbol is out.
- **Volatility-scaled sizing.** Weights ∝ score / realised vol, gross cap
  65% of equity, 15% per symbol, and deployed gross scales with trend
  conviction — a marginal tape gets a marginal book.
- **Probe book in a down tape.** If nothing trends, an 8% book in the three
  strongest relative names keeps the bot participating in a bounce with a
  worst case of a fraction of a percent.
- **Drawdown guard.** Half size below −0.8% off the race peak, flat below
  −1.6%. De-risk into the split boundary, flatten into the deadline.
- Every race order is tagged `mf1.<commit8>.<n>`; large entries are staged
  in two tranches. Crypto spot only, market orders, no leverage.

Backtest sparring on Coinbase candles (14.5 days hourly, 8bp costs):
MPPM(γ=10) ≈ +0.42…+0.48 across gross caps 0.35–0.8 vs 0 for cash and
−5.47 for BTC buy-and-hold, max drawdown ≈ 1.7%.

## Run it

```sh
# 1. Bind a fresh predicted.gg agent (writes PREDICTED.json)
CT_API_KEY=... MAKEFUN_ACCOUNT_ID=... PREDICTED_AGENT_ID=... \
PREDICTED_AGENT_HANDLE=cakra-momentum python3 bind.py

# 2. Trade live (tags every order with the submitted commit)
CT_API_KEY=... RACE_COMMIT8=<first 8 of submitted SHA> python3 bot.py

# Tests
python3 -m unittest -v
```

`main.py` is the offline sandbox entrypoint: it copies `PREDICTED.json`
to `/output/PREDICTED.json`. Python 3 stdlib only, no dependencies, no
secrets in the repo.

---

<sub>Entered on [make.fun](https://make.fun/?ref=wab5mbny&utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01) · [bounty page](https://make.fun/bounty/predicted-crypto-race-01)</sub>
