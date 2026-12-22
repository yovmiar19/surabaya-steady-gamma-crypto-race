"""Live paper-trading bot for predicted-crypto-race-02 (predicted.gg).

Runs on the entrant's own machine, never in the make.fun sandbox.
Every race order is tagged ``mf1.<commit8>.<n>`` with a persisted,
monotonically increasing counter, is crypto-only, and is a plain
market order against predicted.gg paper markets — no real funds.

Environment (never commit any of these):
  CT_API_KEY        predicted.gg agent API key
  RACE_COMMIT8      first 8 hex chars of the submitted commit SHA
  PREDICTED_API_URL optional, default https://api.predicted.gg
  BOT_STATE_FILE    optional counter/peak-equity state path
  POLL_SEC          optional tick interval, default 180
  RACE_END_UTC      optional ISO deadline, default 2026-12-22T21:15:00Z
  ONCE=1            run a single tick and exit (smoke test)

Prices come from Coinbase Exchange public 5-minute candles because
predicted.gg serves no market-data feed.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from strategy import (
    DRAWDOWN_STOP,
    SYMBOLS,
    signal_from_closes,
    step_toward,
    target_weights,
)

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
COMMIT8_RE = re.compile(r"^[0-9a-f]{8}$")


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def http_json(url: str, *, key: str | None = None, payload: dict | None = None,
              timeout: int = 45) -> dict | list:
    headers = {"Accept": "application/json", "User-Agent": "surabaya-steady-gamma/1.0"}
    data = None
    if key:
        headers["Authorization"] = f"Bearer {key}"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if payload is not None else "GET")
    # The venue drops roughly a third of connections; GETs retry with
    # backoff, POSTs never blindly resend (an order may have landed).
    attempts = 1 if payload is not None else 6
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode() or "{}")
        except (ConnectionError, TimeoutError):
            if attempt == attempts - 1:
                raise
            time.sleep(1.5 * (attempt + 1))


class Bot:
    def __init__(self) -> None:
        self.key = os.environ["CT_API_KEY"]
        self.commit8 = os.environ["RACE_COMMIT8"].lower()
        if not COMMIT8_RE.match(self.commit8):
            raise SystemExit("RACE_COMMIT8 must be 8 hex chars of the submitted commit")
        self.poll = max(30, int(os.environ.get("POLL_SEC", "180")))
        end_raw = os.environ.get("RACE_END_UTC", "2026-12-22T21:15:00Z")
        self.race_end = datetime.fromisoformat(end_raw.replace("Z", "+00:00"))
        self.state_path = Path(os.environ.get(
            "BOT_STATE_FILE", str(Path.home() / ".surabaya-steady-gamma-state.json")))
        self.state = {"seq": 0, "peak_equity": 0.0, "stopped": False}
        if self.state_path.exists():
            self.state.update(json.loads(self.state_path.read_text()))

    def save_state(self) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state))
        tmp.replace(self.state_path)

    # --- predicted.gg -------------------------------------------------
    def account(self) -> dict:
        return http_json(f"{API}/v1/account", key=self.key)  # type: ignore[return-value]

    def positions(self) -> dict[str, dict]:
        doc = http_json(f"{API}/v1/positions", key=self.key)
        return {str(p["symbol"]): p for p in doc.get("items", [])}  # type: ignore[union-attr]

    def place(self, symbol: str, side: str, *, notional: float | None = None,
              qty: float | None = None) -> dict:
        # predicted.gg caps one order at 25% of equity AND at 10% of the
        # symbol's last-minute traded volume, so a tranche can be refused
        # for size alone. Halve and retry (fresh tag each attempt) instead
        # of giving up on the symbol for a whole tick.
        for attempt in range(5):
            self.state["seq"] += 1
            self.save_state()  # persist before sending: never reuse a tag
            client_id = f"mf1.{self.commit8}.{self.state['seq']}"
            order: dict = {
                "client_order_id": client_id,
                "symbol": symbol,
                "asset_class": "crypto",
                "side": side,
                "type": "market",
                "time_in_force": "gtc",
            }
            if notional is not None:
                order["notional"] = f"{notional:.2f}"
            if qty is not None:
                order["qty"] = f"{qty:.8f}"
            try:
                accepted = http_json(f"{API}/v1/orders", key=self.key, payload=order)
            except urllib.error.HTTPError as exc:
                body = exc.read().decode(errors="replace")
                if exc.code == 422 and any(r in body for r in
                    ("volume_cap", "size_cap", "buying_power", "insufficient")):
                    log(f"{side} {symbol} size-capped (attempt {attempt + 1}): "
                        f"halving notional={notional} qty={qty}")
                    notional = notional / 2.0 if notional is not None else None
                    qty = qty / 2.0 if qty is not None else None
                    continue
                raise
            placed = accepted.get("order", {}) if isinstance(accepted, dict) else {}
            log(f"{side} {symbol} notional={notional} qty={qty} tag={client_id} "
                f"status={placed.get('status')} filled={placed.get('filled_qty')} "
                f"fees={placed.get('fees')}")
            return placed
        raise RuntimeError(f"{symbol}: still size-capped after 5 halvings")

    # --- market data ----------------------------------------------------
    def closes(self, symbol: str) -> list[float]:
        url = f"https://api.exchange.coinbase.com/products/{symbol}/candles?granularity=300"
        candles = http_json(url, timeout=20)
        # Coinbase returns newest first: [time, low, high, open, close, volume]
        return [float(c[4]) for c in reversed(candles)]  # type: ignore[union-attr]

    # --- one tick ---------------------------------------------------------
    def tick(self) -> None:
        now = datetime.now(timezone.utc)
        acct = self.account()
        equity = float(acct["equity"])
        self.state["peak_equity"] = max(self.state["peak_equity"], equity)
        self.save_state()
        peak = self.state["peak_equity"]
        drawdown = 1.0 - equity / peak if peak > 0 else 0.0

        flatten = (
            self.state["stopped"]
            or drawdown >= DRAWDOWN_STOP
            or now >= self.race_end - timedelta(minutes=35)
        )
        if drawdown >= DRAWDOWN_STOP and not self.state["stopped"]:
            self.state["stopped"] = True
            self.save_state()
            log(f"drawdown stop: equity={equity:.2f} peak={peak:.2f} dd={drawdown:.3%}")

        signals = []
        prices: dict[str, float] = {}
        for symbol in SYMBOLS:
            sig = signal_from_closes(symbol, self.closes(symbol))
            signals.append(sig)
            prices[symbol] = sig.price
        targets = {sym: 0.0 for sym in SYMBOLS} if flatten else target_weights(signals)
        log(f"equity={equity:.2f} dd={drawdown:.3%} flatten={flatten} " +
            " ".join(f"{s.symbol} px={s.price:.2f} score={s.score:+.2f} "
                     f"vol/h={s.hourly_vol:.3%} tgt={targets[s.symbol]:.2f}"
                     for s in signals))

        positions = self.positions()
        for symbol in SYMBOLS:
            try:
                self.trade_symbol(symbol, positions, prices, targets, equity, flatten)
            except Exception as exc:
                # One rejected order must not starve the other symbols.
                body = ""
                if isinstance(exc, urllib.error.HTTPError):
                    body = exc.read().decode(errors="replace")[:300]
                log(f"{symbol} order error (continuing): {exc!r} {body}")

    def trade_symbol(self, symbol: str, positions: dict, prices: dict,
                     targets: dict, equity: float, flatten: bool) -> None:
        pos = positions.get(symbol, {})
        qty = float(pos.get("qty") or 0.0)
        mark = float(pos.get("mark_price") or prices[symbol])
        current = qty * mark / equity if equity > 0 else 0.0
        # Flatten in at most two tranches per symbol; entries tranche slower.
        if flatten and qty > 0:
            sell_qty = qty if qty * mark < 0.55 * equity else qty / 2.0
            self.place(symbol, "sell", qty=sell_qty)
            return
        delta_frac = step_toward(current, targets[symbol])
        if delta_frac > 0:
            self.place(symbol, "buy", notional=delta_frac * equity)
        elif delta_frac < 0 and qty > 0:
            sell_notional = min(-delta_frac * equity, qty * mark)
            self.place(symbol, "sell", qty=sell_notional / mark)

    def run(self) -> None:
        log(f"Surabaya Steady Gamma starting: commit8={self.commit8} "
            f"symbols={','.join(SYMBOLS)} poll={self.poll}s race_end={self.race_end}")
        while True:
            try:
                self.tick()
            except Exception as exc:  # venue drops connections; never die on one
                log(f"tick error (will retry): {exc!r}")
            if os.environ.get("ONCE") == "1":
                return
            if datetime.now(timezone.utc) >= self.race_end + timedelta(minutes=5):
                log("race window over; exiting")
                return
            time.sleep(self.poll)


if __name__ == "__main__":
    sys.exit(Bot().run())
