"""Download every input for the v3 edge study into research/edge/raw/ (gitignored).

Yahoo Finance (public, via yfinance): GC=F, SI=F daily + hourly, DX-Y.NYB, ^TNX, TIP daily.
Hyperliquid public info API: xyz:GOLD, xyz:SILVER, PAXG candles (1d since listing, 1h latest 5,000)
and hourly funding. Nothing gated is used.
"""
from __future__ import annotations

import json, time, urllib.request
from pathlib import Path

import pandas as pd
import yfinance as yf

RAW = Path(__file__).resolve().parent / "raw"
INFO = "https://api.hyperliquid.xyz/info"
DAY, H = 86_400_000, 3_600_000


def post(body):
    for k in range(6):
        try:
            r = urllib.request.Request(INFO, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            return json.load(urllib.request.urlopen(r, timeout=60))
        except Exception:  # noqa: BLE001
            time.sleep(2 * (k + 1))
    raise RuntimeError(body)


def yahoo():
    for t in ["GC=F", "SI=F", "DX-Y.NYB", "^TNX", "TIP"]:
        d = yf.download(t, period="max", interval="1d", progress=False, auto_adjust=False)
        d.columns = [c[0].lower() for c in d.columns]
        d.index.name = "date"
        d[["open", "high", "low", "close"]].to_csv(RAW / f"y_{t.replace('=', '').replace('^', '').replace('.', '')}_1d.csv")
    for t in ["GC=F", "SI=F"]:
        d = yf.download(t, period="730d", interval="1h", progress=False, auto_adjust=False)
        d.columns = [c[0].lower() for c in d.columns]
        d.index = d.index.tz_convert("UTC")
        d.index.name = "time"
        d[["open", "high", "low", "close"]].to_csv(RAW / f"y_{t.replace('=', '')}_1h.csv")


def hl():
    now = int(time.time() * 1000)
    out = {}
    for coin in ["xyz:GOLD", "xyz:SILVER", "PAXG"]:
        c = {}
        for iv, start in [("1d", now - 700 * DAY), ("1h", now - 5000 * H)]:
            rows = post({"type": "candleSnapshot", "req": {"coin": coin, "interval": iv, "startTime": start, "endTime": now}})
            c[iv] = [[int(r["t"]), float(r["o"]), float(r["h"]), float(r["l"]), float(r["c"]), float(r["v"])] for r in rows]
        fund, start = [], now - 700 * DAY
        while True:
            page = post({"type": "fundingHistory", "coin": coin, "startTime": start, "endTime": now})
            if not page:
                break
            fund += [[int(r["time"]), float(r["fundingRate"])] for r in page]
            if len(page) < 500:
                break
            start = int(page[-1]["time"]) + 1
            time.sleep(0.4)
        c["funding"] = fund
        out[coin] = c
        time.sleep(1)
    (RAW / "hl.json").write_text(json.dumps({"fetched_ms": now, "coins": out}))


if __name__ == "__main__":
    RAW.mkdir(exist_ok=True)
    yahoo()
    hl()
    print("ok")
