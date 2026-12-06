"""Wallet audit: drop market makers, bots, hedgers and wash traders from the cohort; add verified human
traders who are profitable on realised gold/silver PnL. Rules are fixed in research/PREREGISTRATION.md.

Reads raw/ from collect.py, writes data/wallet_screen.json (used by the live sweep) and
research/wallets/audit.json / audit.md (the old-vs-new list with a reason per wallet).
"""
from __future__ import annotations

import json, sys, time
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from app import config  # noqa: E402

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
METAL = ("xyz:GOLD", "xyz:SILVER")
DAY, HOUR = 86_400_000, 3_600_000

# Same thresholds as herd-of-top-traders app/quality.py (HERD_VERSION 2), copied so this repo stands alone.
FASTSCAN_MACHINE = {"market_maker", "fill rate", "no sleep gap", "regular timing", "API-like sizes", "hedger", "wash",
                    "mm_two_sided", "mm_fill_rate", "mm_tiny_edge", "scheduled_bot", "bot_sizes", "low_human_prob"}
HUMAN_MIN_FILLS, MAX_FPD, MIN_SLEEP_H, QUIET, MIN_GAP_CV, MAX_SIZE_REPEAT = 40, 100.0, 4, 0.02, 0.9, 0.35
TWO_SIDED_MAKER, TWO_SIDED_BUY = 0.70, (0.40, 0.60)
SUBSECOND_SHARE = 0.50
CHURN_TURNOVER, CHURN_BPS, METAL_MIN_FILLS = 30.0, 1.0, 20
NETZERO_FILLS, NETZERO_BAL = 200, 0.05
ADD_WINDOW_D, ADD_MIN_BUCKETS, ADD_MIN_DAYS, ADD_ONE_HIT, ADD_MIN_EQ, ADD_MAX = 90, 5, 3, 0.50, 10_000.0, 100


def human(fills):
    t = np.array(sorted(int(f["time"]) for f in fills))
    n = len(t)
    out = {"n": n}
    if n < HUMAN_MIN_FILLS:
        return out
    span_d = max((t[-1] - t[0]) / DAY, 1.0)
    out["fills_per_day"] = n / span_d
    out["span_days"] = round((t[-1] - t[0]) / DAY, 2)
    hist = np.bincount(((t // HOUR) % 24).astype(int), minlength=24).astype(float)
    p = hist / hist.sum()
    quiet = (p < QUIET).astype(int)
    best = run = 0
    for k in range(48):
        run = run + 1 if quiet[k % 24] else 0
        best = max(best, min(run, 24))
    out["sleep_run_h"] = int(best)
    ut = np.unique(t // 1000)
    gaps = np.diff(ut).astype(float)
    out["gap_cv"] = float(gaps.std() / gaps.mean()) if len(gaps) >= 30 and gaps.mean() > 0 else None
    keys = Counter(f"{f['coin']}|{f['sz']}" for f in fills)
    out["size_repeat"] = max(keys.values()) / n
    ms = np.unique(t)
    g = np.diff(ms)
    out["subsecond_share"] = float((g < 1000).mean()) if len(g) else 0.0
    out["maker_share"] = float(np.mean([not f.get("crossed", True) for f in fills]))
    out["buy_share"] = float(np.mean([f.get("side") == "B" for f in fills]))
    return out


def machine_reason(h):
    """First bot / market-maker trait on the wallet's own fills, or None."""
    if h.get("n", 0) < HUMAN_MIN_FILLS:
        return None
    if h["fills_per_day"] > MAX_FPD:
        return "fill rate > 100/day"
    if h["maker_share"] > TWO_SIDED_MAKER and TWO_SIDED_BUY[0] <= h["buy_share"] <= TWO_SIDED_BUY[1]:
        return "two-sided quoting"
    if h["subsecond_share"] > SUBSECOND_SHARE:
        return "sub-second fills"
    if h["sleep_run_h"] < MIN_SLEEP_H:
        return "no sleep gap"
    if h.get("gap_cv") is not None and h["gap_cv"] < MIN_GAP_CV:
        return "metronome timing"
    if h["size_repeat"] > MAX_SIZE_REPEAT:
        return "API-like sizes"
    return None


def metal_stats(fills, now_ms, equity):
    lo = now_ms - ADD_WINDOW_D * DAY
    mf = [f for f in fills if f["coin"] in METAL]
    w = [f for f in mf if int(f["time"]) >= lo]
    out = {"metal_fills": len(mf), "metal_fills_90d": len(w)}
    if not mf:
        return out
    vol = sum(float(f["px"]) * float(f["sz"]) for f in w)
    buys = sum(float(f["px"]) * float(f["sz"]) for f in w if f["side"] == "B")
    net = [(int(f["time"]), float(f.get("closedPnl") or 0) - float(f.get("fee") or 0)) for f in w]
    realised = sum(v for _, v in net)
    hb = Counter()
    days = set()
    for f in w:
        c = float(f.get("closedPnl") or 0)
        if c != 0:
            hb[int(f["time"]) // HOUR] += c - float(f.get("fee") or 0)
            days.add(int(f["time"]) // DAY)
    gp = sum(v for v in hb.values() if v > 0)
    t_all = sorted(int(f["time"]) for f in fills)
    out.update({"metal_volume_90d": round(vol, 2), "realised_metal_pnl_90d": round(realised, 2),
                "closed_buckets": len(hb), "active_days": len(days),
                "best_hour_share": (max(hb.values()) / gp) if gp > 0 else None,
                "buy_volume_share": (buys / vol) if vol else None,
                "edge_bps": (realised / vol * 1e4) if vol else None,
                "metal_turnover": (vol / equity) if equity else None,
                "window_from_ms": max(lo, t_all[0]) if t_all else lo,
                "window_truncated": bool(t_all and t_all[0] > lo and len(fills) >= 2000)})
    return out


def metal_reason(m):
    if m.get("metal_fills_90d", 0) < METAL_MIN_FILLS:
        return None
    if (m.get("metal_turnover") or 0) > CHURN_TURNOVER and (m.get("edge_bps") is not None and m["edge_bps"] < CHURN_BPS):
        return "metal churn, near-zero edge"
    b = m.get("buy_volume_share")
    if m["metal_fills_90d"] > NETZERO_FILLS and b is not None and abs(b - 0.5) <= NETZERO_BAL / 2:
        return "near-zero net metal exposure"
    return None


def main():
    P = json.loads((RAW / "pool.json").read_text())
    pool, fs, lb = P["pool"], P["fastscan"], P["leaderboard"]
    states = json.loads((RAW / "xyz_states.json").read_text())
    act_p = RAW / "active.json"
    act = json.loads(act_p.read_text()) if act_p.exists() else {"active": [p.stem for p in (RAW / "fills").glob("*.json")]}
    cohort = json.loads(config.COHORT_JSON.read_text())
    paths = json.loads((ROOT / "research/backtest/data/inputs/wallet_paths.json").read_text())
    bt_wallets = {w["address"]: w for w in json.loads((ROOT / "research/backtest/data/inputs/wallets.json").read_text())["wallets"]}
    cset = [t["address"].lower() for t in cohort["traders"]]
    # audit the backtest cohort as well as the live one, so the before/after backtest uses the same rules
    audit_set = sorted(set(cset) | set(bt_wallets))
    rows = {}
    for a in sorted(set(audit_set) | set(act["active"])):
        f = fs.get(a, {})
        reasons = [r for r in (f.get("hreason"), f.get("nreason")) if r in FASTSCAN_MACHINE]
        fp = RAW / "fills" / f"{a}.json"
        h, m = {}, {}
        if fp.exists():
            d = json.loads(fp.read_text())
            fills = d["fills"]
            h = human(fills)
            eq = (lb.get(a) or {}).get("equity") or (states.get(a) or {}).get("equity_xyz") or 0
            m = metal_stats(fills, d["fetched_ms"], eq)
        r = (f"herd screen: {reasons[0]}" if reasons else None) or machine_reason(h) or metal_reason(m)
        holds = {k: (states.get(a) or {}).get(k) or 0 for k in ("gold", "silver")}
        rows[a] = {"address": a, "name": (lb.get(a) or {}).get("name"), "fastscan": f.get("status"),
                   "fastscan_reason": f.get("hreason") or f.get("nreason"), "remove_reason": r,
                   "in_live_cohort": a in cset, "in_backtest_cohort": a in bt_wallets,
                   "metal_voter_history": bool(paths.get(a) and any(paths[a]["days"][k] for k in ("gold", "silver"))),
                   "holds_now": holds, "equity": (lb.get(a) or {}).get("equity"), "month_pnl": (lb.get(a) or {}).get("month_pnl"),
                   "fills_checked": bool(h), "human": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in h.items()},
                   "metal": {k: (round(v, 4) if isinstance(v, float) else v) for k, v in m.items()}}
    removed = {a: r["remove_reason"] for a, r in rows.items() if (r["in_live_cohort"] or r["in_backtest_cohort"]) and r["remove_reason"]}
    adds = []
    for a, r in rows.items():
        if r["in_live_cohort"] or r["remove_reason"] or not r["fills_checked"]:
            continue
        m, h = r["metal"], r["human"]
        verified = r["fastscan"] in ("real_human", "probable") or (h.get("n", 0) >= HUMAN_MIN_FILLS and machine_reason(h) is None)
        ok = (verified and (m.get("realised_metal_pnl_90d") or 0) > 0 and m.get("closed_buckets", 0) >= ADD_MIN_BUCKETS
              and m.get("active_days", 0) >= ADD_MIN_DAYS and m.get("best_hour_share") is not None and m["best_hour_share"] < ADD_ONE_HIT
              and (r["equity"] or 0) >= ADD_MIN_EQ and (r["month_pnl"] or 0) > 0)
        if ok:
            adds.append(r)
    adds.sort(key=lambda r: -r["metal"]["realised_metal_pnl_90d"])
    adds = adds[:ADD_MAX]
    now = int(time.time() * 1000)
    live_removed = {a: removed[a] for a in cset if a in removed}
    counts = {
        "pool_screened": len(pool), "metal_active_with_fills": sum(1 for r in rows.values() if r["fills_checked"]),
        "live_cohort": len(cset), "live_removed": len(live_removed),
        "live_removed_by_reason": dict(Counter(live_removed.values()).most_common()),
        "live_removed_metal_voters": sum(1 for a in live_removed if rows[a]["metal_voter_history"] or any(rows[a]["holds_now"].values())),
        "backtest_cohort": len(bt_wallets), "backtest_removed": sum(1 for a in bt_wallets if a in removed),
        "backtest_removed_metal_voters": sum(1 for a in bt_wallets if a in removed and rows[a]["metal_voter_history"]),
        "added": len(adds),
        "kept_unverified_flagged": sum(1 for a in cset if a not in removed and fs.get(a, {}).get("status") not in ("real_human", "probable")),
        "kept_verified": sum(1 for a in cset if a not in removed and fs.get(a, {}).get("status") in ("real_human", "probable")),
    }
    screen = {"generated_ms": now, "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now / 1000)),
              "label": "paper / untested, not financial advice; read-only public data",
              "rules": "research/PREREGISTRATION.md (Wallet audit)", "counts": counts,
              "exclude": dict(sorted(removed.items())),
              "include": [{"address": r["address"], "name": r["name"], "fastscan": r["fastscan"],
                           "realised_metal_pnl_90d": r["metal"]["realised_metal_pnl_90d"], "closed_buckets": r["metal"]["closed_buckets"],
                           "active_days": r["metal"]["active_days"], "edge_bps": r["metal"].get("edge_bps"),
                           "window_truncated": r["metal"].get("window_truncated"), "equity": r["equity"], "month_pnl": r["month_pnl"]} for r in adds]}
    (config.DATA_DIR / "wallet_screen.json").write_text(json.dumps(screen, indent=1))
    (HERE / "audit.json").write_text(json.dumps({"counts": counts, "rows": list(rows.values())}, separators=(",", ":")))
    print(json.dumps(counts, indent=1))


if __name__ == "__main__":
    main()
