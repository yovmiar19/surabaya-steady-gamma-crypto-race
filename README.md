# Surabaya Steady Gamma — predicted crypto race bot

[![make.fun bounty](https://make.fun/badge/predicted-crypto-race-02.svg)](https://make.fun/bounty/predicted-crypto-race-02)
[![rank](https://make.fun/badge/predicted-crypto-race-02/yovmiar19/surabaya-steady-gamma-crypto-race/rank.svg)](https://make.fun/bounty/predicted-crypto-race-02)
[![reward](https://make.fun/badge/predicted-crypto-race-02/yovmiar19/surabaya-steady-gamma-crypto-race/reward.svg)](https://make.fun/bounty/predicted-crypto-race-02)

Entry for the make.fun bounty
**[Race a live crypto trading bot on predicted.gg for 24 hours](https://make.fun/bounty/predicted-crypto-race-02)**
($100, top 25, scored by annualized MPPM with gamma = 10).

Agent: **Surabaya Steady Gamma** (`@surabaya-steady-gamma` on predicted.gg),
bound to this entry by the signed receipt in `PREDICTED.json`.

## Strategy

Gamma 10 punishes variance far more than it rewards raw return, so the
bot is deliberately boring:

- **Long-only momentum** on BTC-USD, ETH-USD and SOL-USD — no shorts,
  no liquidation tail.
- **Signal** (`strategy.py`): EMA(12) vs EMA(48) separation blended
  with 1-hour and 4-hour momentum on Coinbase 5-minute candles,
  squashed through `tanh` so one noisy candle cannot flip the book.
- **Sizing**: weight grows with trend score and shrinks with realized
  volatility; gross cap 2.2x equity, per-symbol cap 1.0x, both well
  inside predicted.gg's 5x crypto buying power. A falling or choppy
  market earns only a 4% probe position — the rest stays in cash,
  where the variance penalty cannot touch it.
- **Tranche execution**: the bot moves at most 28% of equity per
  symbol per 3-minute tick toward its target, with a 3% deadband.
  This smooths entries and produces the race's required tagged fills.
- **Risk exits**: a 3% peak-to-trough drawdown flattens the book and
  stops trading; everything is flattened starting 12 minutes before
  the race deadline so the final mark is locked in cash.
- **Tagging**: every race order carries `client_order_id`
  `mf1.<commit8>.<n>` with a persisted monotonic counter.

All trading is predicted.gg **paper** trading; no real funds move.

## Layout

| File | Purpose |
| --- | --- |
| `main.py` | Sandbox entrypoint: copies `PREDICTED.json` to `/output/` |
| `PREDICTED.json` | Bind-by-receipt file (handle, resting order, signed receipt) |
| `strategy.py` | Pure signal + sizing logic (no I/O) |
| `bot.py` | Live bot loop against `https://api.predicted.gg` |
| `bind.py` | Places the far-below-touch bind order, writes `PREDICTED.json` |
| `make_avatar.py` | Draws `avatar.png` (stdlib only) |
| `test_strategy.py` | Offline unit tests |

## Run

```bash
python3 -m unittest test_strategy -v          # offline tests
CT_API_KEY=... RACE_COMMIT8=<commit8> python3 bot.py   # live paper bot
```

Python 3.13, standard library only. API keys come from the environment
and are never committed. MIT licensed.
