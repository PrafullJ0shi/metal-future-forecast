"""Assemble site/research/research.json from the v3 result files. Copies numbers; computes nothing new."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "research/edge/results"
W = ROOT / "research/wallets"
R = json.loads((E / "results.json").read_text())
REC = json.loads((E / "recovery.json").read_text())
E6 = json.loads((E / "e6.json").read_text())
SC = json.loads((ROOT / "data/wallet_screen.json").read_text())
AU = json.loads((W / "audit.json").read_text())
BA = json.loads((W / "before_after.json").read_text())
PREREG = "85947befab3f7d547c822f6389d7b98fe1cec1c9"
NICE = {"buy_and_hold": "hold", "flat": "flat", "momentum_20d": "momentum"}


def row(edge, market, x, base=None):
    s, b = x["strategy"], base or x["baselines"]
    bb = max(b, key=lambda k: b[k].get("sharpe", 0))
    return {"edge": edge, "market": market, "span": f"{s['from']} to {s['to']}", "ret": s["total_return"], "sharpe": s["sharpe"],
            "dd": s["max_dd"], "trades": s.get("trades", s.get("position_changes")), "hold_ret": b["buy_and_hold"]["total_return"],
            "best_base_sharpe": b[bb]["sharpe"], "best_base": NICE.get(bb, bb), "ci": s["sharpe_diff_vs_hold_ci95"],
            "beats": s["verdict"] == "beats baselines"}


e1 = R["E1_ratio_mean_reversion"]
edges = [row("E1 Gold/silver ratio mean-reversion", "SI=F / GC=F pair", {"strategy": e1["strategy"]},
             {k: e1[k] for k in ("buy_and_hold", "flat", "momentum_20d")})]
for m in ("gold", "silver"):
    edges.append(row("E2 Funding carry", f"xyz:{m.upper()} (Hyperliquid)", R["E2_funding_carry"][m]))
for m in ("gold", "silver"):
    edges.append(row("E3 Dollar / real-yield proxy", "GC=F" if m == "gold" else "SI=F", R["E3_dollar_real_yield"][m]))
for k, lab in (("yahoo_gold", "GC=F hourly"), ("yahoo_silver", "SI=F hourly"), ("hl_gold", "xyz:GOLD hourly"), ("hl_silver", "xyz:SILVER hourly")):
    edges.append(row("E4 Session effect", lab, R["E4_session"][k]))
for m in ("gold", "silver"):
    edges.append(row("E5 Chronos-Bolt + LightGBM", "GC=F" if m == "gold" else "SI=F", R["E5_ai_forecast"][m]))
for m in ("gold", "silver"):
    edges.append(row("E5 on Hyperliquid closes", f"xyz:{m.upper()}", R["E5_ai_forecast_hl"][m]))
n_beat = sum(e["beats"] for e in edges)

ct = R["E5_ai_forecast"]["classification_test"]
ab = {m: (R["E5_ai_forecast"][m]["ablation_lgbm_only"], R["E5_ai_forecast"][m]["ablation_chronos_only"]) for m in ("gold", "silver")}
rec_rows = []
NAMES = {"E5": "E5 AI signal", "E5_no_half": "E5, no half-off (full size to +3 ATR)", "momentum": "20-day momentum"}
for k, v in REC.items():
    if k == "rules" or not v.get("trades"):
        continue
    src, metal, *rest = k.split("_")
    rec_rows.append({"name": f"{metal.title()}: {NAMES['_'.join(rest)]}", "bars": "Yahoo 1h" if src == "yahoo" else "Hyperliquid 1h",
                     "span": f"{v['from']} to {v['to']}", "trades": v["trades"], "win_rate": v["win_rate"], "expectancy_R": v["expectancy_R"],
                     "ci": v["expectancy_R_ci95"], "total_R": v["total_R"], "max_dd": v["max_dd"]})

herd = []
for m in ("gold", "silver"):
    x = E6[m]
    for k, lab in (("ai_unfiltered", "AI signal, no filter"), ("ai_filtered_old", "AI signal + herd filter, old list"),
                   ("ai_filtered_clean", "AI signal + herd filter, cleaned list"), ("momentum_unfiltered", "Momentum, no filter"),
                   ("momentum_filtered_old", "Momentum + herd filter, old list"), ("momentum_filtered_clean", "Momentum + herd filter, cleaned list"),
                   ("herd_alone_old", "Herd lean alone, old list"), ("herd_alone_clean", "Herd lean alone, cleaned list"), ("buy_and_hold_unfiltered", "Buy and hold")):
        v = x[k]
        herd.append({"metal": m.title(), "name": lab, "ret": v["total_return"], "sharpe": v["sharpe"], "trades": v.get("trades"), "span": f"{v['from']} to {v['to']}"})

ba_rows = []
for m in ("gold", "silver"):
    for wname in BA["old"][m]:
        if wname == "p_daily":
            continue
        o, c = BA["old"][m][wname], BA["clean"][m][wname]
        ba_rows.append({"metal": m.title(), "window": f"{wname} ({o['from'][:10]} to {o['to'][:10]})", "old": o, "clean": c, "hold": o["hold"], "short": o["short"]})

rows = {r["address"]: r for r in AU["rows"]}
removed = [{"address": a, "name": rows[a]["name"], "reason": r, "voted": rows[a]["metal_voter_history"] or any(rows[a]["holds_now"].values())}
           for a, r in SC["exclude"].items() if rows[a]["in_live_cohort"]]
removed.sort(key=lambda r: (not r["voted"], r["reason"]))
added = [{"address": r["address"], "name": r["name"], "fastscan": r["fastscan"], "pnl": r["realised_metal_pnl_90d"],
          "buckets": r["closed_buckets"], "days": r["active_days"]} for r in SC["include"]]
c = SC["counts"]
out = {
    "label": "Paper / untested, not financial advice; read-only public data",
    "headline": ("No edge beat the baselines after costs." if n_beat == 0 else f"{n_beat} of {len(edges)} edge tests beat the baselines after costs."),
    "summary": (f"{len(edges)} preregistered tests across four edge ideas and an AI forecast, on 26 years of Yahoo futures history and about a year of Hyperliquid data. "
                f"{'None' if n_beat == 0 else n_beat} cleared the pass bar. Gold and silver mostly went up over the test span, and buy-and-hold was the number to beat."),
    "prereg_url": "https://github.com/PrafullJ0shi/metal-future-forecast/blob/main/research/PREREGISTRATION.md",
    "prereg_commit": PREREG[:7], "costs": R["meta"]["costs_per_side"],
    "pipeline_alt": "How every edge was tested: public data, preregistered rules, walk-forward signals, fees and slippage, then a verdict against buy-and-hold, flat and momentum.",
    "edges": edges,
    "edge_notes": [
        f"E1 ratio: also lost in the development years 2001 to 2015 ({e1['development_2001_2015']['total_return']*100:+.1f}%), so this is not a test-period accident.",
        f"E2 funding carry on silver made {R['E2_funding_carry']['silver']['strategy']['total_return']*100:+.1f}% while silver fell {R['E2_funding_carry']['silver']['baselines']['buy_and_hold']['total_return']*100:+.1f}%, but on about {R['E2_funding_carry']['silver']['strategy']['bars']} days the Sharpe-gap interval still crosses zero. Worth a forward test, not a claim.",
        f"E4 sessions: before costs gold made {R['E4_session']['yahoo_gold']['strategy']['gross_total_return_before_costs']*100:+.1f}%; {R['E4_session']['yahoo_gold']['strategy']['position_changes']:,} position changes at 11 bp each turned that into {R['E4_session']['yahoo_gold']['strategy']['total_return']*100:+.1f}%. Costs, not direction, kill it.",
        f"E5 ablations, gold: LightGBM alone {ab['gold'][0]['total_return']*100:+.1f}%, Chronos alone {ab['gold'][1]['total_return']*100:+.1f}% (Sharpe {ab['gold'][1]['sharpe']:.2f}, still below buy-and-hold). Silver: {ab['silver'][0]['total_return']*100:+.1f}% and {ab['silver'][1]['total_return']*100:+.1f}%.",
        "Yahoo GC=F / SI=F are continuous front-month futures with unadjusted roll jumps; funding is not modelled on them.",
    ],
    "ai": {"rows": ct["rows"], "auc_lgbm": ct["auc_lgbm"], "hit_lgbm": ct["hit_lgbm"], "auc_chronos": ct["auc_chronos"], "hit_chronos": ct["hit_chronos"],
           "base_rate_up": ct["base_rate_up"],
           "text": (f"Out of sample (2016 to 2026, gold and silver pooled), the five-day direction call is close to a coin flip: LightGBM AUC {ct['auc_lgbm']:.3f}, "
                    f"Chronos AUC {ct['auc_chronos']:.3f}. Saying 'up' every time would have been right {ct['base_rate_up']*100:.1f}% of the time, more often than either model.")},
    "herd": herd,
    "herd_text": E6["note"] + ". The filter keeps a trade only when the cohort's P(long) agrees (0.60 / 0.40).",
    "recovery_rules": REC["rules"] + ". Costs per side as above. $1,000 start per metal.",
    "recovery": rec_rows,
    "wallets": {"counts": c, "removed": removed, "added": added,
                "text": ("Every wallet the live signal reads, plus the verified humans from the herd-of-top-traders screen and every leaderboard wallet with $10k+ and a green month, "
                         "was checked. Machines are removed (herd screen verdicts, more than 100 fills a day, two-sided quoting, sub-second fills, metronome timing, churn with no edge). "
                         "Wallets that are simply unverified stay in and are flagged. New wallets come in only if a human test passes and their own gold/silver fills show a realised profit over 90 days.")},
    "before_after": ba_rows,
    "before_after_text": (f"The original backtest (cohort of 25 Nov 2026, daily bars to 25 Nov) rerun with the {BA['removed_from_backtest_cohort']} audited-out wallets removed and "
                          f"{BA['added_with_history']} added traders' histories read from userFunding. {BA['note']}"),
    "sources": ["Yahoo Finance via yfinance: GC=F, SI=F (daily from Aug 2000, hourly for 730 days), DX-Y.NYB, ^TNX, TIP.",
                "Hyperliquid public info API: candleSnapshot, fundingHistory, clearinghouseState, userFills, userFunding for xyz:GOLD, xyz:SILVER and PAXG.",
                "Hyperliquid public leaderboard (stats-data.hyperliquid.xyz).",
                "herd-of-top-traders fastscan verdicts (real_human, probable, reject reasons), read-only snapshot of 6 Dec 2026.",
                "amazon/chronos-bolt-small (Apache-2.0) run locally; LightGBM; backtesting.py (AGPL-3.0) for the recovery rules.",
                "Nothing gated or paid was used."],
}
(ROOT / "site/research").mkdir(exist_ok=True)
(ROOT / "site/research/research.json").write_text(json.dumps(out, indent=1))
(E / "research.json").write_text(json.dumps(out, indent=1))
print(out["headline"], len(edges), "edges;", len(removed), "removed;", len(added), "added")
