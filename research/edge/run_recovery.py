"""Run the recovery rules on E5 (Yahoo hourly, 730 days) and on E5 / momentum / herd-filtered signals (Hyperliquid hourly)."""
from __future__ import annotations

import json
import sys

import pandas as pd

from lib import COST, OUT, hl, hl_frame, yahoo_hourly
from recovery import simulate

S = pd.read_pickle(OUT / "_signals.pkl")
res = {"rules": "risk $25, stop 1.5 ATR, half off at +1 ATR then stop to entry, rest +3 ATR, flat by night (04:00-17:00 UTC)"}
for name, metal in [("GCF", "gold"), ("SIF", "silver")]:
    h1 = yahoo_hourly(name)
    daily = S["Y"][metal]
    res[f"yahoo_{metal}_E5"] = simulate(h1, daily, S["AI"][metal], COST[metal])
    res[f"yahoo_{metal}_E5_no_half"] = simulate(h1, daily, S["AI"][metal], COST[metal], half=False)
    mom = __import__("numpy").sign(daily["close"].pct_change(20)).fillna(0)
    res[f"yahoo_{metal}_momentum"] = simulate(h1, daily, mom, COST[metal])
H = hl()["coins"]
for coin, metal in [("xyz:GOLD", "gold"), ("xyz:SILVER", "silver")]:
    h1 = hl_frame(H[coin]["1h"]).iloc[:-1]
    x = S["HL"][metal]
    res[f"hl_{metal}_E5"] = simulate(h1, x["df"], x["ai"], COST[metal])
    res[f"hl_{metal}_momentum"] = simulate(h1, x["df"], x["mom"], COST[metal])
(OUT / "recovery.json").write_text(json.dumps(res, indent=1))
print(json.dumps(res, indent=1))
