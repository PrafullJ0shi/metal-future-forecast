"""Before / after the wallet audit: the original daily signal backtest rebuilt with the cleaned list.

Same market data, same rules and same span as research/backtest (to 25 Nov 2026). Old list = the
500-wallet cohort of 25 Nov 2026. Cleaned list = old minus every wallet the audit removed, plus the
verified metal traders it added (their position histories read from `userFunding` the same way).
The added wallets were picked on fills up to 6 Dec 2026, so days after 7 Sep 2026 are in-sample for them.
"""
from __future__ import annotations

import asyncio, json, os, statistics, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research/backtest/scripts"))
from app import config  # noqa: E402
config.WEIGHT_REFILL_PER_MINUTE = int(os.environ.get("WEIGHT_PER_MIN", "600"))
import analyze as A  # noqa: E402
import fetch_positions as FP  # noqa: E402
from app.hl_client import HyperliquidClient  # noqa: E402

HERE = Path(__file__).resolve().parent
DAY = 86_400_000
SEL_START = 1788739200000      # 2026-09-07T00:00Z: the added wallets' 90-day selection window starts here


async def fetch_added(adds, listing, end_ms):
    out = HERE / "raw" / "positions"
    out.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(4)
    async with HyperliquidClient() as client:
        async def one(a):
            p = out / f"{a}.json"
            if p.exists():
                return
            async with sem:
                r = await FP.funding_rows(client, a, listing, end_ms)
            p.write_text(json.dumps(r, separators=(",", ":")))
        await asyncio.gather(*(one(a) for a in adds))


def daily_path(d, listing):
    """Same reduction as research/backtest/scripts/prepare.py: the daily aggregate row if there is one,
    otherwise the mean over the sampled hours."""
    key = {m["coin"]: k for k, m in config.METALS.items()}
    per = {k: defaultdict(list) for k in config.METALS}
    for t, coin, szi, ns, *_ in d["metal_rows"]:
        k = key.get(coin)
        if k is None:
            continue
        per[k][t - t % DAY].append(("d" if ns else "h", szi))
    days = {}
    for k, dd in per.items():
        out = {}
        for day, rows in dd.items():
            daily = [r for r in rows if r[0] == "d"]
            out[day] = daily[-1][1] if daily else sum(r[1] for r in rows) / len(rows)
        days[k] = {str(day): round(v, 6) for day, v in sorted(out.items()) if v != 0}
    return {"days": days}


def backtest(wallets, paths, mk):
    voters = A.voter_weights(wallets, paths)
    out = {}
    for metal, m in config.METALS.items():
        C = mk["coins"][m["coin"]]
        fmap = {t - t % 3_600_000: r for t, r in C["funding"]}
        d_times = [r[0] for r in C["c1d"]]
        d_open = {r[0]: r[1] for r in C["c1d"]}
        P, _ = A.daily_p(voters, metal, d_times, d_open)
        dt_n = d_times[:-1]
        opens = [d_open[t] for t in d_times]
        fund = [sum(fmap.get(t + k * 3_600_000, 0.0) for k in range(1, 25)) for t in dt_n]
        ps = [P[t]["p"] for t in dt_n]
        rets = [opens[i + 1] / opens[i] - 1 for i in range(len(dt_n))]
        S = A.strat_positions(ps)
        first = next(i for i, p in enumerate(ps) if p is not None)
        res = {}
        for wname, end in (("since listing", len(dt_n)), ("before 7 Sep 2026 (clean for added wallets)", next(i for i, t in enumerate(dt_n) if t >= SEL_START))):
            sl = slice(first, end)
            st = {k: A.stats(A.run(S[k][sl], rets[sl], fund[sl], m["taker_fee"]), rets[sl], 365) for k in ("signal", "hold", "short")}
            vot = [P[t]["n_long"] + P[t]["n_short"] for t in dt_n[sl]]
            res[wname] = {"ret": st["signal"]["total_return"], "sharpe": st["signal"]["sharpe_like"], "voters": statistics.median(vot),
                          "hold": st["hold"]["total_return"], "short": st["short"]["total_return"],
                          "from": A.iso(dt_n[first]), "to": A.iso(dt_n[end - 1] + DAY)}
        res["p_daily"] = {A.iso(t)[:10]: (round(P[t]["p"], 4) if P[t]["p"] is not None else None) for t in d_times}
        out[metal] = res
    return out


def main():
    mk, wl, paths = A.load()
    screen = json.loads(config.WALLET_SCREEN_JSON.read_text())
    excl = set(screen["exclude"])
    adds = [r for r in screen["include"]]
    listing = wl["listing_ms"]
    asyncio.run(fetch_added([r["address"] for r in adds], listing, wl["fetched_ms"]))
    old_w = [w for w in wl["wallets"] if (w.get("equity") or 0) > 0]
    clean_w = [w for w in old_w if w["address"] not in excl]
    clean_p = {a: p for a, p in paths.items() if a not in excl}
    n_add_paths = 0
    for r in adds:
        f = HERE / "raw" / "positions" / f"{r['address']}.json"
        d = json.loads(f.read_text())
        if not d.get("complete"):
            continue
        clean_p[r["address"]] = daily_path(d, listing)
        clean_w.append({"address": r["address"], "month_pnl": r["month_pnl"], "equity": r["equity"]})
        n_add_paths += 1
    old = backtest(old_w, paths, mk)
    clean = backtest(clean_w, clean_p, mk)
    res = {"old_wallets": len(old_w), "clean_wallets": len(clean_w), "removed_from_backtest_cohort": len(old_w) - (len(clean_w) - n_add_paths),
           "added_with_history": n_add_paths, "old": old, "clean": clean,
           "note": "Added wallets use leaderboard month PnL and equity from 6 Dec 2026 for their weight; days after 7 Sep 2026 are in-sample for them."}
    (HERE / "before_after.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
