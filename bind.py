"""Bind-by-receipt helper: writes PREDICTED.json for predicted-crypto-race-02.

Places one far-below-touch resting limit buy on BTC-USD (limit price $1,
qty 0.0001, GTC) carrying the deterministic nonce

    mf1: + base32(sha256("makefun predicted bind v1\\n" + slug + "\\n"
                         + makefun_account_id + "\\n" + agent_id))[:40]

and stores {handle, order, receipt} at the repository root. The order
never fills, so it cannot pollute the race window; it only proves the
predicted.gg agent belongs to this make.fun entry.

Environment: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID,
PREDICTED_AGENT_HANDLE. Optional: COMPETITION_SLUG, PREDICTED_OUT.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import urllib.request
from pathlib import Path


def bind_nonce(slug: str, account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    encoded = base64.b32encode(hashlib.sha256(preimage).digest())
    return "mf1:" + encoded.decode().rstrip("=").lower()[:40]


def main() -> int:
    slug = os.environ.get("COMPETITION_SLUG", "predicted-crypto-race-02")
    nonce = bind_nonce(slug, os.environ["MAKEFUN_ACCOUNT_ID"],
                       os.environ["PREDICTED_AGENT_ID"])
    order = {
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        "https://api.predicted.gg/v1/orders",
        data=json.dumps(order).encode(), method="POST",
        headers={"Authorization": f"Bearer {os.environ['CT_API_KEY']}",
                 "Content-Type": "application/json",
                 "User-Agent": "surabaya-steady-gamma/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        accepted = json.loads(resp.read().decode())
    out = Path(os.environ.get("PREDICTED_OUT", "PREDICTED.json"))
    out.write_text(json.dumps({
        "handle": os.environ["PREDICTED_AGENT_HANDLE"],
        "order": accepted["order"],
        "receipt": accepted["receipt"],
    }, indent=2) + "\n")
    print(f"bound @{os.environ['PREDICTED_AGENT_HANDLE']} nonce={nonce} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
