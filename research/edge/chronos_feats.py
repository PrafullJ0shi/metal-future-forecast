"""Zero-shot Chronos-Bolt (amazon/chronos-bolt-small) daily forecasts, one per day, closes up to that day only."""
from __future__ import annotations

import numpy as np
import pandas as pd
import torch
from chronos import BaseChronosPipeline

from lib import OUT, hl, hl_frame, yahoo_daily

CTX, H, MIN_CTX = 512, 5, 64
Q = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]


def feats(pipe, close: pd.Series, batch=256) -> pd.DataFrame:
    v = close.values.astype(np.float32)
    out = np.full((len(v), 4), np.nan)
    idx = list(range(MIN_CTX - 1, len(v)))
    lv = np.array(Q)
    for s in range(0, len(idx), batch):
        ch = idx[s:s + batch]
        q, _ = pipe.predict_quantiles([torch.tensor(v[max(0, i - CTX + 1):i + 1]) for i in ch], prediction_length=H, quantile_levels=Q)
        q = q.numpy()
        for j, i in enumerate(ch):
            px = float(v[i]); med = q[j, :, 4]; last = np.sort(q[j, -1, :])
            pup = 0.95 if px <= last[0] else (0.05 if px >= last[-1] else float(1 - np.interp(px, last, lv)))
            out[i] = [med[0] / px - 1, med[-1] / px - 1, (last[-1] - last[0]) / px, pup]
    return pd.DataFrame(out, index=close.index, columns=["chr_med1", "chr_med5", "chr_spread5", "chr_pup5"])


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    torch.manual_seed(0)
    pipe = BaseChronosPipeline.from_pretrained("amazon/chronos-bolt-small", device_map="cpu", torch_dtype=torch.float32)
    frames = []
    for name, metal in [("GCF", "gold"), ("SIF", "silver")]:
        f = feats(pipe, yahoo_daily(name)["close"]); f["metal"] = metal; f["src"] = "yahoo"; frames.append(f)
    H1 = hl()["coins"]
    for coin, metal in [("xyz:GOLD", "gold"), ("xyz:SILVER", "silver")]:
        d = hl_frame(H1[coin]["1d"]).iloc[:-1]                 # drop the in-progress UTC day
        f = feats(pipe, d["close"]); f.index = f.index.tz_localize(None); f["metal"] = metal; f["src"] = "hl"; frames.append(f)
    pd.concat(frames).reset_index(names="date").to_parquet(OUT / "chronos_features.parquet")
    print("ok")
