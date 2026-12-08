"""Build the live herd wallet list (data/herd_wallets.json) as of today.

The Reservoir archive ends 17 Nov 2026. Candidate wallets (good at the last archive date, or good four weeks earlier, or already in the
site's cohort and holding a metal) get their fills from 17 Nov to now from the public info API, written in the same table layout as the archive
tables, and the same screen (research/v4/wallets.py) is then run at today's date. Live-only checks: account value of at least $10,000 and no machine flag
in the herd-of-top-traders fastscan table. Read-only public data.

  python -m research.v4.live_wallets
"""
from __future__ import annotations
import asyncio, datetime as dt, json, sqlite3, sys, time
from collections import defaultdict
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app import config  # noqa: E402
from app.hl_client import HyperliquidClient, account_value  # noqa: E402
from research.v4 import wallets as W  # noqa: E402

DER = W.DER
HERE = Path(__file__).resolve().parent
FASTSCAN = Path("/workspace/herd-of-top-traders/data/universe/fastscan.sqlite")
METAL_COINS = {"xyz:GOLD", "xyz:SILVER"}
ARCHIVE_END = dt.date(2026, 11, 18)         # first day with no archive fills
MACHINE_FLAGS = {"market_maker", "fill rate", "no sleep gap", "regular timing", "API-like sizes", "hedger", "wash", "mm_two_sided", "mm_fill_rate",
                 "mm_tiny_edge", "scheduled_bot", "bot_sizes", "low_human_prob"}
PRIVATE_FILE = Path("/workspace/mff-v4/private_prefixes.txt")   # addresses the owner keeps out of every public file; not in the repo
PRIVATE_PREFIXES = tuple(p.strip().lower() for p in PRIVATE_FILE.read_text().split() if p.strip()) if PRIVATE_FILE.exists() else ()
MIN_EQUITY = 10_000.0
STABLES = {"USDC", "USDH", "USDT0", "USDE"}


async def fetch_fills(client: HyperliquidClient, addr: str, start_ms: int) -> list[dict]:
    out, t = [], start_ms
    for _ in range(4):
        page = await client.info({"type": "userFillsByTime", "user": addr, "startTime": int(t), "aggregateByTime": False}, 60)
        if not page:
            break
        out += page
        if len(page) < 2000:
            break
        t = int(page[-1]["time"]) + 1
    return [f for f in out if f.get("coin") in METAL_COINS]


def to_tables(fills_by_addr: dict[str, list[dict]]) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    wd, wh, sz = [], [], []
    for a, fs in fills_by_addr.items():
        if not fs:
            continue
        df = pd.DataFrame(fs)
        df["ms"] = df["time"].astype("int64")
        df["ts"] = pd.to_datetime(df.ms, unit="ms")
        df["d"] = df.ts.dt.date
        df["hh"] = df.ts.dt.hour
        df["net"] = df.closedPnl.astype(float) - df.fee.astype(float)
        df["px"], df["szf"] = df.px.astype(float), df.sz.astype(float)
        df["usd"] = df.px * df.szf
        for d, g in df.groupby("d"):
            ms = np.unique(g.ms.to_numpy())
            gaps = np.diff(ms).astype(float)
            h = np.bincount(g.hh.to_numpy(), minlength=24)
            row = {"address": a, "d": d, "n": len(g), "n_maker": int((~g.crossed).sum()), "n_buy": int((g.side == "B").sum()), "vol": float(g.usd.sum()),
                   "net": float(g.net.sum()), "fees": float(g.fee.astype(float).sum()), "n_close": int((g.closedPnl.astype(float) != 0).sum())}
            row.update({f"h{k:02d}": int(h[k]) for k in range(24)})
            row.update({"gap_n": len(gaps), "gap_sum": float(gaps.sum()), "gap_sq": float((gaps ** 2).sum()), "sub_n": int((gaps < 1000).sum())})
            wd.append(row)
        hh = df[df.closedPnl.astype(float) != 0].copy()
        hh["h"] = hh.ts.dt.floor("h")
        for h_, g in hh.groupby("h"):
            wh.append({"address": a, "h": h_, "net": float(g.net.sum()), "n_close": len(g)})
        for (d, c, s), g in df.groupby(["d", "coin", "sz"]):
            sz.append({"address": a, "d": d, "coin": c, "size": float(s), "cnt": len(g)})
    return pd.DataFrame(wd), pd.DataFrame(wh), pd.DataFrame(sz)


def fastscan_flags(addrs: list[str]) -> dict[str, str]:
    if not FASTSCAN.exists():
        return {}
    out = {}
    c = sqlite3.connect(f"file:{FASTSCAN}?mode=ro", uri=True, timeout=60)
    for k in range(0, len(addrs), 900):
        chunk = addrs[k:k + 900]
        q = ",".join("?" * len(chunk))
        for a, st, hr, nr in c.execute(f"select address,status,hreason,nreason from wallets where address in ({q})", chunk):
            hit = {hr, nr} & MACHINE_FLAGS
            if hit:
                out[a.lower()] = sorted(hit)[0]
    c.close()
    return out


async def main(today: dt.date | None = None):
    today = today or dt.datetime.now(dt.timezone.utc).date()
    base = W.tiers_at(ARCHIVE_END)
    prior = W.tiers_at(ARCHIVE_END - dt.timedelta(W.PERSIST_D))
    cand = set(base["good"]) | set(prior["good"])
    try:
        cohort = json.loads(config.COHORT_JSON.read_text())
        cand |= {t["address"].lower() for t in cohort.get("traders", [])} & set(base["table"].address)
    except Exception:  # noqa: BLE001
        pass
    cand = sorted(cand)
    print("candidates", len(cand), flush=True)
    start_ms = int(dt.datetime.combine(ARCHIVE_END, dt.time(), dt.timezone.utc).timestamp() * 1000)
    got, eq = {}, {}
    async with HyperliquidClient() as client:
        sem = asyncio.Semaphore(6)
        t0 = time.time()

        async def one(a):
            async with sem:
                try:
                    got[a] = await fetch_fills(client, a, start_ms)
                    if len(got) % 25 == 0:
                        print("fills", len(got), f"{time.time() - t0:.0f}s", flush=True)
                except Exception as exc:  # noqa: BLE001
                    print("fills failed", a[:8], exc)
                    got[a] = []
        if "--reuse" in sys.argv and (DER / "wd_api.parquet").exists():
            print("reusing the API fills already fetched", flush=True)
        else:
            await asyncio.gather(*(one(a) for a in cand))
            print("fills fetched", sum(len(v) for v in got.values()), f"{time.time() - t0:.0f}s", flush=True)
            wd, wh, sz = to_tables(got)
            wd.to_parquet(DER / "wd_api.parquet"); wh.to_parquet(DER / "wh_api.parquet"); sz.to_parquet(DER / "sz_api.parquet")
        t = W.tiers_at(today)
        keep = sorted(t["good"])
        flags = fastscan_flags(keep)

        async def equity(a):
            async with sem:
                try:
                    m = account_value(await client.clearinghouse_state(a))
                    x = account_value(await client.clearinghouse_state(a, dex="xyz"))
                    # unified accounts keep collateral as spot stablecoins, so those count toward equity too
                    sp = await client.info({"type": "spotClearinghouseState", "user": a}, 2)
                    st = sum(float(b.get("total") or 0) for b in (sp or {}).get("balances", []) if b.get("coin") in STABLES)
                    eq[a] = m + x + st
                except Exception:  # noqa: BLE001
                    eq[a] = None
        await asyncio.gather(*(equity(a) for a in keep))
    rows, dropped = [], defaultdict(int)
    for a in keep:
        if PRIVATE_PREFIXES and a.startswith(PRIVATE_PREFIXES):
            dropped["private"] += 1
            continue
        if a in flags:
            dropped["herd machine flag"] += 1
            continue
        if eq.get(a) is None or eq[a] < MIN_EQUITY:
            dropped["equity under $10k or unreadable"] += 1
            continue
        v = a in t["verified"]
        p = a in t["persistent"]
        rows.append({"a": a, "t": "g" + ("v" if v else "") + ("p" if p else "")})
    # "verified" live also needs the live-only checks, which the loop above already enforced for every wallet
    s = t["table"].set_index("address")
    for r in rows:
        x = s.loc[r["a"]]
        r["pnl"] = round(float(x.net))
    out = {"generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "as_of": str(today), "archive_end": str(ARCHIVE_END - dt.timedelta(1)),
           "rules": "research/v4/PREREGISTRATION.md", "label": "paper / untested, not financial advice; read-only public data",
           "counts": {"screened": t["screened"], "machine_flagged": t["machine"], "good_by_rules": len(keep), "listed": len(rows),
                      "verified": sum("v" in r["t"] for r in rows), "persistent": sum("p" in r["t"] for r in rows), "dropped_live_checks": dict(dropped)},
           "machine_reasons": t["machine_reasons"], "wallets": rows}
    (ROOT / "data" / "herd_wallets.json").write_text(json.dumps(out, separators=(",", ":")))
    t["table"].assign(machine=t["table"].machine.fillna("")).to_parquet(DER / "screen_live.parquet")
    print(json.dumps(out["counts"], indent=1))
    return out


if __name__ == "__main__":
    asyncio.run(main())
