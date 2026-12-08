"""v4 market data: Hyperliquid candles and funding for the metal perps (incl. HIP-3 venues that listed metals),
hourly open interest from the Ironflow archive, and free outside context (Yahoo Finance, FRED).
Public data only, read-only. Writes small CSVs to research/v4/data/."""
from __future__ import annotations
import io, json, sys, time
from pathlib import Path
import numpy as np, pandas as pd, requests

HERE = Path(__file__).resolve().parent
OUT = HERE / "data"; OUT.mkdir(exist_ok=True)
INFO = "https://api.hyperliquid.xyz/info"
NOW = int(time.time() * 1000)
S = requests.Session(); S.headers["User-Agent"] = "metal-future-forecast/4 (+https://github.com/PrafullJ0shi/metal-future-forecast)"


def info(body, tries=6):
    for k in range(tries):
        r = S.post(INFO, json=body, timeout=60)
        if r.status_code == 200:
            return r.json()
        time.sleep(2 * (k + 1))
    r.raise_for_status()


def candles(coin, iv, start=0):
    d = info({"type": "candleSnapshot", "req": {"coin": coin, "interval": iv, "startTime": start, "endTime": NOW}})
    if not d:
        return pd.DataFrame()
    df = pd.DataFrame(d)
    df["time"] = pd.to_datetime(df["t"], unit="ms", utc=True)
    for c in "ohlcv":
        df[c] = df[c].astype(float)
    return df[["time", "o", "h", "l", "c", "v", "n"]].rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume", "n": "trades"})


def funding(coin, start):
    rows, t = [], start
    while True:
        d = info({"type": "fundingHistory", "coin": coin, "startTime": t})
        if not d:
            break
        rows += d
        nt = int(d[-1]["time"]) + 1
        if len(d) < 500 or nt >= NOW:
            break
        t = nt
        time.sleep(0.3)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["time"] = pd.to_datetime(df["time"], unit="ms", utc=True)
    df["fundingRate"] = df["fundingRate"].astype(float)
    return df[["time", "fundingRate"]].drop_duplicates("time")


def hl():
    coins = {"xyz:GOLD": "xyz_GOLD", "xyz:SILVER": "xyz_SILVER", "PAXG": "PAXG", "xyz:COPPER": "xyz_COPPER", "xyz:PLATINUM": "xyz_PLATINUM",
             "xyz:PALLADIUM": "xyz_PALLADIUM", "flx:GOLD": "flx_GOLD", "flx:SILVER": "flx_SILVER", "km:GOLD": "km_GOLD", "km:SILVER": "km_SILVER",
             "cash:GOLD": "cash_GOLD", "cash:SILVER": "cash_SILVER"}
    meta = {}
    for coin, tag in coins.items():
        for iv in ("1d", "4h", "1h"):
            if iv == "1h" and coin not in ("xyz:GOLD", "xyz:SILVER", "PAXG"):
                continue
            df = candles(coin, iv)
            if len(df):
                df.to_csv(OUT / f"hl_{tag}_{iv}.csv", index=False)
                meta[f"{coin}/{iv}"] = [len(df), str(df.time.iloc[0]), str(df.time.iloc[-1])]
        if coin in ("xyz:GOLD", "xyz:SILVER", "PAXG", "flx:GOLD", "flx:SILVER", "km:GOLD", "km:SILVER", "cash:GOLD", "cash:SILVER"):
            f = funding(coin, 0)
            if len(f):
                f.to_csv(OUT / f"hl_{tag}_funding.csv", index=False)
                meta[f"{coin}/funding"] = [len(f), str(f.time.iloc[0]), str(f.time.iloc[-1])]
        print(coin, {k: v for k, v in meta.items() if k.startswith(coin)}, flush=True)
    return meta


def oi():
    from huggingface_hub import hf_hub_download
    frames = []
    for ym in [f"{y}-{m:02d}" for y, m in [(2025, i) for i in range(3, 13)] + [(2026, i) for i in range(1, 8)]]:
        try:
            p = hf_hub_download("ironflow/hyperliquid-open-interest", f"data/{ym}.parquet", repo_type="dataset")
            df = pd.read_parquet(p)
            df = df[df["coin"].isin(["xyz:GOLD", "xyz:SILVER", "PAXG"])]
            frames.append(df[["timestamp", "coin", "open_interest", "mark_price"]])
            print("oi", ym, len(df), flush=True)
        except Exception as e:  # noqa: BLE001
            print("oi skip", ym, repr(e)[:80])
    if frames:
        d = pd.concat(frames)
        d.to_csv(OUT / "oi_hourly_ironflow.csv", index=False)
        return {c: [int(len(g)), str(g.timestamp.min()), str(g.timestamp.max())] for c, g in d.groupby("coin")}
    return {}


def outside():
    import yfinance as yf
    meta = {}
    tick = {"GC=F": "GCF", "SI=F": "SIF", "HG=F": "HGF", "DX-Y.NYB": "DXY", "^TNX": "TNX", "TIP": "TIP", "^VIX": "VIX", "GLD": "GLD", "SLV": "SLV", "GDX": "GDX"}
    for t, tag in tick.items():
        df = yf.download(t, start="2000-01-01", interval="1d", auto_adjust=False, progress=False, multi_level_index=False)
        df = df.reset_index().rename(columns=str.lower)
        df.to_csv(OUT / f"y_{tag}_1d.csv", index=False)
        meta[t] = [len(df), str(df["date"].iloc[0])[:10], str(df["date"].iloc[-1])[:10]]
    for t, tag in (("GC=F", "GCF"), ("SI=F", "SIF")):
        df = yf.download(t, period="730d", interval="1h", auto_adjust=False, progress=False, multi_level_index=False).reset_index()
        df.columns = [str(c).lower() for c in df.columns]
        df.to_csv(OUT / f"y_{tag}_1h.csv", index=False)
        meta[t + "/1h"] = [len(df), str(df.iloc[0, 0]), str(df.iloc[-1, 0])]
    for sid, tag in (("DFII10", "real10"), ("DTWEXBGS", "usd_broad"), ("T10YIE", "breakeven10")):
        try:
            r = S.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", timeout=60)
            r.raise_for_status()
            df = pd.read_csv(io.StringIO(r.text))
            df.to_csv(OUT / f"fred_{sid}.csv", index=False)
            meta[sid] = [len(df), str(df.iloc[0, 0]), str(df.iloc[-1, 0])]
        except Exception as e:  # noqa: BLE001
            meta[sid] = f"failed {e!r}"[:100]
    return meta


if __name__ == "__main__":
    what = sys.argv[1:] or ["hl", "oi", "outside"]
    res = {}
    for w in what:
        res[w] = {"hl": hl, "oi": oi, "outside": outside}[w]()
    (OUT / "sources.json").write_text(json.dumps({"fetched_utc": pd.Timestamp.utcnow().isoformat(), **res}, indent=1, default=str))
    print(json.dumps(res, indent=1, default=str)[:3000])
