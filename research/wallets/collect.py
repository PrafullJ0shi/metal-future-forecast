"""Collect the raw inputs for the wallet audit (read-only public Hyperliquid info API).

Stage 1  pool = live 500-wallet cohort  U  herd-of-top-traders verified humans (fastscan real_human
         + probable)  U  leaderboard wallets with equity >= $10k and a positive month.
         For each: clearinghouseState on the xyz builder dex (metal positions, xyz equity).
Stage 2  metal-active wallets (partial fills at one timestamp aggregated) (an open xyz:GOLD / xyz:SILVER position now, or a metal position in the
         backtest's position history) -> userFills (latest 2,000 fills, all coins) for the
         metal fills and the bot / market-maker traits.

Writes raw/ (gitignored). Throttled to WEIGHT_PER_MIN so it shares the IP budget politely.
"""
from __future__ import annotations

import asyncio, json, logging, os, sqlite3, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app import config  # noqa: E402
config.WEIGHT_REFILL_PER_MINUTE = int(os.environ.get("WEIGHT_PER_MIN", "500"))
config.WEIGHT_CAPACITY = 200
from app.hl_client import HyperliquidClient, account_value, extract_position  # noqa: E402

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
FASTSCAN = Path(os.environ.get("FASTSCAN_DB", "/workspace/herd-of-top-traders/data/universe/fastscan.sqlite"))
log = logging.getLogger("collect")


def window(r, k):
    for n, v in r["windowPerformances"]:
        if n == k:
            return v
    return {}


def build_pool(lb_rows):
    cohort = json.loads(config.COHORT_JSON.read_text())
    pool = {}
    for t in cohort["traders"]:
        pool[t["address"].lower()] = {"src": ["cohort"], "cohort_rank": None}
    for i, t in enumerate(cohort["traders"]):
        pool[t["address"].lower()]["cohort_rank"] = i + 1
    fs = {}
    if FASTSCAN.exists():
        c = sqlite3.connect(f"file:{FASTSCAN}?mode=ro", uri=True, timeout=60)
        for a, st, hr, nr, eq, pnl30 in c.execute("select address,status,hreason,nreason,equity,pnl30d from wallets "
                                                   "where status in ('real_human','probable')"):
            pool.setdefault(a.lower(), {"src": []})["src"].append("verified")
        addrs = list(pool)
        for k in range(0, len(addrs), 900):
            chunk = addrs[k:k + 900]
            q = ",".join("?" * len(chunk))
            for a, st, hr, nr in c.execute(f"select address,status,hreason,nreason from wallets where address in ({q})", chunk):
                fs[a.lower()] = {"status": st, "hreason": hr, "nreason": nr}
    lb = {}
    for r in lb_rows:
        a = str(r.get("ethAddress") or "").lower()
        m = window(r, "month")
        eq, pnl, vlm = float(r["accountValue"]), float(m.get("pnl") or 0), float(m.get("vlm") or 0)
        lb[a] = {"equity": eq, "month_pnl": pnl, "month_vlm": vlm, "name": r.get("displayName")}
        if eq >= 10_000 and pnl > 0:
            pool.setdefault(a, {"src": []})["src"].append("leaderboard")
    return pool, fs, lb


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    RAW.mkdir(exist_ok=True)
    async with HyperliquidClient() as client:
        lb_rows, _ = await client.fetch_leaderboard()
        pool, fs, lb = build_pool(lb_rows)
        log.info("pool %s wallets", len(pool))
        (RAW / "pool.json").write_text(json.dumps({"pool": pool, "fastscan": fs, "leaderboard": lb}))
        states_p = RAW / "xyz_states.json"
        states = json.loads(states_p.read_text()) if states_p.exists() else {}
        sem = asyncio.Semaphore(6)
        todo = [a for a in pool if a not in states]
        done = 0

        async def one(a):
            nonlocal done
            async with sem:
                try:
                    s = await client.clearinghouse_state(a, dex="xyz")
                    states[a] = {"equity_xyz": account_value(s),
                                 "gold": extract_position(s, "xyz:GOLD").get("szi") or 0.0,
                                 "silver": extract_position(s, "xyz:SILVER").get("szi") or 0.0,
                                 "n_xyz_positions": len(s.get("assetPositions") or [])}
                except Exception as e:  # noqa: BLE001
                    states[a] = {"error": str(e)[:200]}
            done += 1
            if done % 250 == 0:
                log.info("xyz states %s/%s", done, len(todo))
                states_p.write_text(json.dumps(states))

        await asyncio.gather(*(one(a) for a in todo))
        states_p.write_text(json.dumps(states))

        paths = json.loads((ROOT / "research/backtest/data/inputs/wallet_paths.json").read_text())
        hist_voters = {a for a, p in paths.items() if any(p["days"][m] for m in ("gold", "silver"))}
        openm = {a for a, s in states.items() if s.get("gold") or s.get("silver")}
        coh = {a for a, v in pool.items() if "cohort" in v["src"]}
        verified = {a for a in pool if (fs.get(a) or {}).get("status") in ("real_human", "probable")}
        # cohort voters first, then backtest voters, then verified humans holding metals, then the rest
        active = sorted(openm | hist_voters, key=lambda a: (a not in coh, a not in hist_voters, a not in verified, a))
        log.info("metal-active %s (open now %s, historical voters %s)", len(active),
                 sum(1 for s in states.values() if s.get("gold") or s.get("silver")), len(hist_voters))
        fdir = RAW / "fills"
        fdir.mkdir(exist_ok=True)
        todo = [a for a in active if not (fdir / f"{a}.json").exists()]
        done = 0

        async def fills(a):
            nonlocal done
            async with sem:
                try:
                    rows = await client._info_items({"type": "userFills", "user": a, "aggregateByTime": True},
                                                    config.WEIGHT_FILLS, 20)
                    (fdir / f"{a}.json").write_text(json.dumps({"fetched_ms": int(time.time() * 1000), "fills": rows}))
                except Exception as e:  # noqa: BLE001
                    log.warning("fills %s: %s", a, e)
            done += 1
            if done % 25 == 0:
                log.info("fills %s/%s", done, len(todo))

        await asyncio.gather(*(fills(a) for a in todo))
        (RAW / "active.json").write_text(json.dumps({"active": active, "hist_voters": sorted(hist_voters)}))
    log.info("done")


if __name__ == "__main__":
    asyncio.run(main())
