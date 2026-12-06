"""E6: the smart-money lean as a filter on the AI signal and on momentum (Hyperliquid daily, short sample).
P(long) for day D comes from each wallet's position over day D-1, so a signal decided at the close of day t
is filtered with P(long) of day t+1. Old list and cleaned list are both reported."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from lib import COST, OUT, metrics, run_positions

BA = json.loads((Path(__file__).resolve().parents[1] / "wallets/before_after.json").read_text())
S = pd.read_pickle(OUT / "_signals.pkl")
res = {"note": "Hyperliquid daily, Dec 2025 to 25 Nov 2026; funding charged; short sample, descriptive only"}
for metal in ("gold", "silver"):
    x = S["HL"][metal]
    d, fund = x["df"], x["funding"]
    end = pd.Timestamp("2026-11-24")
    out = {}
    for lst in ("old", "clean"):
        p = pd.Series({pd.Timestamp(k): v for k, v in BA[lst][metal]["p_daily"].items()}).astype(float)
        p_next = p.shift(-1).reindex(d.index)              # P(long) of day t+1, known at the close of day t
        herd = pd.Series(0.0, index=d.index).mask(p_next >= 0.60, 1.0).mask(p_next <= 0.40, -1.0)
        for name, sig in (("ai", x["ai"]), ("momentum", x["mom"])):
            f = sig.where(sig == herd, 0.0)
            r = run_positions(d, f, COST[metal], fund).loc[x["start"]:end]
            out[f"{name}_filtered_{lst}"] = metrics(r["net"], 365, r["pos"])
        r = run_positions(d, herd, COST[metal], fund).loc[x["start"]:end]
        out[f"herd_alone_{lst}"] = metrics(r["net"], 365, r["pos"])
    for name, sig in (("ai", x["ai"]), ("momentum", x["mom"]), ("buy_and_hold", pd.Series(1.0, index=d.index))):
        r = run_positions(d, sig, COST[metal], fund).loc[x["start"]:end]
        out[f"{name}_unfiltered"] = metrics(r["net"], 365, r["pos"])
    res[metal] = out
(OUT / "e6.json").write_text(json.dumps(res, indent=1))
for m in ("gold", "silver"):
    for k, v in res[m].items():
        print(m, k, v.get("total_return"), v.get("sharpe"), v.get("trades"))
