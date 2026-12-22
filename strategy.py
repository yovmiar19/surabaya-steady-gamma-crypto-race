"""Surabaya Steady Gamma — signal and sizing for the predicted.gg crypto race.

The race is scored by annualized MPPM(gamma=10) over two UTC day splits.
Gamma 10 punishes variance hard, so this strategy is deliberately boring:

* long-only momentum on BTC/ETH/SOL (no short squeezes, no liquidation tail),
* exposure scaled by trend strength and inverse realized volatility,
* a hard gross cap well inside the 5x crypto buying power,
* tranche execution (the bot moves only part-way to target each tick),
  which also produces the >= 10 tagged fills the race requires,
* a drawdown kill-switch and a pre-deadline flatten in the bot loop.

Pure functions only: no I/O, no secrets, fully unit-testable offline.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

SYMBOLS = ("BTC-USD", "ETH-USD", "SOL-USD")

# Risk budget (fractions of equity).
GROSS_CAP = 1.9          # max total long notional / equity (buying power ~2x)
PER_SYMBOL_CAP = 1.0     # max single-symbol notional / equity
PROBE_WEIGHT = 0.04      # tiny starter position so fills exist even if flat
DEADBAND = 0.03          # ignore rebalances smaller than 3% of equity
MAX_STEP = 0.06          # max notional change per symbol per tick (tranching;
                         # predicted.gg caps one order at 25% of equity and at
                         # 10% of last-minute volume / touch size, which in
                         # practice rejects orders much above ~$6k here)
DRAWDOWN_STOP = 0.03     # flatten everything after a 3% peak-to-trough fall


@dataclass(frozen=True)
class Signal:
    symbol: str
    price: float
    score: float        # roughly -1..+1, >0 means uptrend
    hourly_vol: float   # realized stdev of 5-minute log returns, per hour


def ema(values: list[float], span: int) -> float:
    if not values:
        raise ValueError("ema needs at least one value")
    alpha = 2.0 / (span + 1.0)
    out = values[0]
    for value in values[1:]:
        out += alpha * (value - out)
    return out


def log_returns(closes: list[float]) -> list[float]:
    return [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]


def stdev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))


def signal_from_closes(symbol: str, closes: list[float]) -> Signal:
    """Score one symbol from 5-minute closes, oldest first.

    Blends three horizons so a single noisy candle cannot flip the book:
    EMA(12) vs EMA(48) separation (1h vs 4h), 1-hour momentum and
    4-hour momentum. Each component is scaled to about [-1, 1] using
    typical crypto move sizes, then averaged with the EMA term dominant.
    """
    if len(closes) < 60:
        raise ValueError(f"{symbol}: need >= 60 closes, got {len(closes)}")
    price = closes[-1]
    fast = ema(closes[-48:], 12)
    slow = ema(closes[-96:] if len(closes) >= 96 else closes, 48)
    ema_term = math.tanh(((fast - slow) / slow) / 0.004)
    mom_1h = math.tanh((price / closes[-13] - 1.0) / 0.006)
    mom_4h = math.tanh((price / closes[-49] - 1.0) / 0.012)
    score = 0.5 * ema_term + 0.3 * mom_1h + 0.2 * mom_4h
    rets = log_returns(closes[-49:])
    hourly_vol = stdev(rets) * math.sqrt(12.0)
    return Signal(symbol=symbol, price=price, score=score, hourly_vol=hourly_vol)


def target_weights(signals: list[Signal]) -> dict[str, float]:
    """Map signals to long-only target weights (notional / equity).

    Weight grows with score and shrinks with volatility: a calm, clear
    uptrend earns near the per-symbol cap; a choppy or falling market
    earns only the probe weight, keeping most equity in cash where the
    gamma-10 variance penalty cannot touch it.
    """
    weights: dict[str, float] = {}
    for sig in signals:
        if sig.score <= 0.05:
            weights[sig.symbol] = PROBE_WEIGHT
            continue
        vol_scale = min(1.0, 0.006 / max(sig.hourly_vol, 0.0015))
        weight = PER_SYMBOL_CAP * min(1.0, sig.score) * (0.45 + 0.55 * vol_scale)
        weights[sig.symbol] = max(PROBE_WEIGHT, min(PER_SYMBOL_CAP, weight))
    gross = sum(weights.values())
    if gross > GROSS_CAP:
        scale = GROSS_CAP / gross
        weights = {sym: w * scale for sym, w in weights.items()}
    return weights


def step_toward(current: float, target: float) -> float:
    """One tranche: move at most MAX_STEP of equity toward the target.

    Returns the signed notional change as a fraction of equity, or 0.0
    inside the deadband so fees and spread are not paid for noise.
    """
    delta = target - current
    if abs(delta) < DEADBAND:
        return 0.0
    return max(-MAX_STEP, min(MAX_STEP, delta))
