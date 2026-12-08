"""Write data/wallet_screen.json (who the crowd list drops and adds), research/v4/data/wallets_v4.csv and the counts against the v3 list.

Run after research.v4.live_wallets. Wallets that the owner asked to keep out of every public file are listed in this file only as SHA-256 hashes; their
prefixes are read from /workspace/mff-v4/private_prefixes.txt, which is not in the repo.
  python -m research.v4.screen_file"""
from __future__ import annotations
import datetime as dt, hashlib, json
from pathlib import Path
import duckdb, pandas as pd

from research.v4 import wallets as W

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PRIVATE_FILE = Path("/workspace/mff-v4/private_prefixes.txt")


def private_prefixes() -> tuple[str, ...]:
    return tuple(p.strip().lower() for p in PRIVATE_FILE.read_text().split() if p.strip()) if PRIVATE_FILE.exists() else ()


def main():
    priv = private_prefixes()
    is_priv = lambda a: a.lower().startswith(priv) if priv else False  # noqa: E731
    herd = json.loads((ROOT / "data" / "herd_wallets.json").read_text())
    hw = {w["a"]: w for w in herd["wallets"]}
    cohort = json.loads((ROOT / "data" / "cohort.json").read_text())
    v3 = {t["address"].lower() for t in cohort["traders"]}
    old = json.loads((ROOT / "data" / "wallet_screen.json").read_text())
    old_ex = {a.lower(): r for a, r in old.get("exclude", {}).items()}
    old_inc = {r["address"].lower() for r in old.get("include", [])}
    lbrows = json.loads((ROOT / "data" / "cache" / "leaderboard.json").read_text())["leaderboardRows"]
    lb = {}
    for r in lbrows:
        a = str(r.get("ethAddress") or "").lower()
        month = dict(r.get("windowPerformances") or []).get("month") or {}
        lb[a] = (float(r.get("accountValue") or 0), float(month.get("pnl") or 0), r.get("displayName"))
    tab = pd.read_parquet(W.DER / "screen_live.parquet")
    mach = tab[tab.machine.fillna("") != ""].set_index("address").machine.to_dict()
    # exclusions: v4 machine rules, only for wallets that could reach the crowd list (leaderboard or the v3 cohort), plus v3's own list
    ex = {a: f"v4 screen: {r}" for a, r in mach.items() if a in lb or a in v3}
    for a, r in old_ex.items():
        ex.setdefault(a, r)
    hashes = sorted({hashlib.sha256(a.encode()).hexdigest() for a in ex if is_priv(a)})
    ex_pub = {a: r for a, r in sorted(ex.items()) if not is_priv(a)}
    # additions: herd wallets (verified and persistent first) that the leaderboard filters would let in
    order = sorted((w for w in herd["wallets"] if not is_priv(w["a"]) and w["a"] in lb and lb[w["a"]][0] >= 10_000 and lb[w["a"]][1] > 0),
                   key=lambda w: (-("v" in w["t"]), -("p" in w["t"]), -w.get("pnl", 0)))
    inc = [{"address": w["a"], "name": lb[w["a"]][2], "tier": w["t"], "metal_pnl_60d": w.get("pnl"), "equity": round(lb[w["a"]][0]), "month_pnl": round(lb[w["a"]][1])} for w in order]
    now = dt.datetime.now(dt.timezone.utc)
    # counts
    con = W.con()
    found = int(con.execute(f"select count(distinct address) from read_parquet('{W.DER}/wd_*.parquet', union_by_name=true)").fetchone()[0])
    herd_set = set(hw)
    added = herd_set - v3 - old_inc
    kept = herd_set & (v3 | old_inc)
    removed_v4 = {a for a in v3 if a in mach and a not in old_ex}
    removed_v3 = {a for a in v3 if a in old_ex}
    in_tab = {a for a in v3 if a in set(tab.address)}
    counts = {"wallets_with_gold_or_silver_fills_in_year": found, "screened_in_last_60d": herd["counts"]["screened"], "machine_flagged_last_60d": herd["counts"]["machine_flagged"],
              "good_by_rules": herd["counts"]["good_by_rules"], "herd_list": len(herd_set), "verified": herd["counts"]["verified"], "persistent": herd["counts"]["persistent"],
              "dropped_live_checks": herd["counts"]["dropped_live_checks"],
              "v3_cohort": len(v3), "v3_cohort_with_metal_fills_last_60d": len(in_tab), "v3_cohort_in_herd_list": len(herd_set & v3),
              "herd_added_vs_v3": len(added), "herd_kept_from_v3": len(kept),
              "v3_cohort_removed_by_v4_machine_rules": len(removed_v4), "v3_cohort_already_excluded_in_v3": len(removed_v3),
              "crowd_include_list": len(inc), "crowd_exclude_list": len(ex_pub) + len(hashes)}
    out = {"generated_ms": int(now.timestamp() * 1000), "generated_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "label": "paper / untested; screen results, not a statement about any person",
           "rules": "research/v4/PREREGISTRATION.md", "counts": counts, "exclude": ex_pub, "exclude_sha256": hashes, "include": inc}
    (ROOT / "data" / "wallet_screen.json").write_text(json.dumps(out, indent=1))
    rows = []
    for a, w in sorted(hw.items(), key=lambda kv: (-("v" in kv[1]["t"]), -("p" in kv[1]["t"]), -kv[1].get("pnl", 0))):
        rows.append({"address": a, "tier": w["t"], "metal_pnl_60d": w.get("pnl"), "in_v3_cohort": a in v3, "new_in_v4": a in added})
    pd.DataFrame(rows).to_csv(HERE / "data" / "wallets_v4.csv", index=False)
    (HERE / "results" / "wallet_counts.json").write_text(json.dumps(counts, indent=1))
    print(json.dumps(counts, indent=1))


if __name__ == "__main__":
    main()
