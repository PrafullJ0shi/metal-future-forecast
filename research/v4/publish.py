"""Assemble site/research/v4.json from the result files. Nothing is recomputed; this only gathers numbers and writes the plain-language verdict.

  python -m research.v4.publish"""
from __future__ import annotations
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RES, DATA = HERE / "results", HERE / "data"
PREREG_COMMIT = "ae0d93e"

SIGNALS = [
    ("S1", "Herd meter (primary)", "Enter when the debounced meter turns BUY or SELL; trade plan as above."),
    ("S2", "Persistent herd", "Enter with the persistent herd when 70% or more of 3+ persistent wallets are on one side."),
    ("S3", "Entry-copy", "Enter with 2+ tiered wallets that opened the same side inside 60 minutes, nobody on the other side."),
    ("S4", "Fade the meter", "The opposite side of every S1 call."),
    ("TREND", "Trend-only meter", "The same meter with only the 24 hour trend input (baseline)."),
]


def main():
    h = json.loads((RES / "herd.json").read_text())
    dm = json.loads((RES / "daily_models.json").read_text())
    wc = json.loads((RES / "wallet_counts.json").read_text())
    oi = json.loads((RES / "oi_check.json").read_text())
    tiers = json.loads((DATA / "tiers_summary.json").read_text())
    src = json.loads((DATA / "sources.json").read_text())
    sig = []
    for k, name, desc in SIGNALS:
        s = h["signals"][k]
        a = s["all"]
        sig.append({"id": k, "name": name, "desc": desc, "trades": a.get("trades", 0), "win_rate": a.get("win_rate"), "mean_R": a.get("mean_R"), "ci": [a.get("ci_low"), a.get("ci_high")],
                    "total_R": a.get("total_R"), "tp1_share": a.get("tp1_share"), "random_mean_R": s.get("random_mean_R"), "p": s.get("random_p"), "holm_p": s.get("holm_p"),
                    "first_half": s["first_half"].get("mean_R"), "second_half": s["second_half"].get("mean_R"), "n_first": s["first_half"].get("trades"), "n_second": s["second_half"].get("trades"),
                    "gold": [s["gold"].get("trades"), s["gold"].get("mean_R")], "silver": [s["silver"].get("trades"), s["silver"].get("mean_R")]})
    rule = h["s1_pass_rule"]
    s1, s2 = h["signals"]["S1"], h["signals"]["S2"]
    beats = rule["beats_the_baselines"]
    headline = "The herd meter did not beat the baselines." if not beats else "The herd meter beat the baselines."
    summary = (f"Preregistered walk-forward on hourly gold and silver, 1 Apr to 17 Nov 2026, with costs and funding. The meter (S1) made {s1['all']['trades']} trades and averaged "
               f"{s1['all']['mean_R']:+.2f} R per trade against {s1.get('random_mean_R'):+.2f} R for random entries (p {s1['random_p']:.2f}, Holm {s1['holm_p']:.2f}). "
               f"The closest variant was the persistent herd (S2): {s2['all']['mean_R']:+.2f} R over {s2['all']['trades']} trades against {s2.get('random_mean_R'):+.2f} R for random entries; "
               f"its raw p of {s2['random_p']:.3f} is {s2['holm_p']:.2f} after the correction for four signals, and its first half lost. That is a lead, not a result.")
    daily = []
    for v, vname in (("v3_features", "v3 features"), ("v3_plus_outside_context", "v3 plus outside context")):
        for m in ("gold", "silver"):
            x = dm["M1"]["variants"][v][m]
            st, b = x["strategy"], x["baselines"]
            best = max((n for n in b if n != "flat"), key=lambda n: b[n]["sharpe"])
            daily.append({"model": "M1 " + vname, "metal": m, "span": f"{st['from'][:4]} to {st['to'][:4]}", "ret": st["total_return"], "sharpe": st["sharpe"], "hold_ret": b["buy_and_hold"]["total_return"],
                          "best_base": best, "best_base_sharpe": b[best]["sharpe"], "trades": st["trades"], "verdict": st["verdict"]})
    for m in ("gold", "silver"):
        x = dm["M2"][m]
        st, b = x["strategy"], x["baselines"]
        daily.append({"model": "M2 herd inputs", "metal": m, "span": "Jun to Nov 2026", "ret": st["total_return"], "sharpe": st["sharpe"], "hold_ret": b["buy_and_hold"]["total_return"],
                      "best_base": "always short", "best_base_sharpe": b["always_short"]["sharpe"], "trades": st["trades"], "verdict": st["verdict"],
                      "always_short_ret": b["always_short"]["total_return"], "net_exposure": st.get("net_exposure")})
    m1 = {v: {m: dm["M1"]["variants"][v][m]["strategy"]["verdict"] for m in ("gold", "silver")} for v in dm["M1"]["variants"]}
    out = {
        "label": "Paper / untested, not financial advice; read-only public data", "headline": headline, "summary": summary,
        "prereg_url": "https://github.com/PrafullJ0shi/metal-future-forecast/blob/main/research/v4/PREREGISTRATION.md", "prereg_commit": PREREG_COMMIT,
        "test": {"from": "2026-04-01", "to": "2026-11-17", "hours": h["metals"]["gold"]["meter"]["label_counts"]["hours"], "costs": {"gold": 0.0011, "silver": 0.00029}},
        "buy_hold": {m: h["metals"][m]["buy_hold"]["return_pct"] for m in ("gold", "silver")},
        "signals": sig, "pass_rule": rule,
        "best_honest": h["best_honest_variant"],
        "sensitivity": h["sensitivity_descriptive"], "ablation": h["ablation_descriptive"],
        "meter": {m: h["metals"][m]["meter"] for m in ("gold", "silver")}, "voters_median": {m: h["metals"][m]["voters_median"] for m in ("gold", "silver")},
        "coverage": {m: h["metals"][m]["inputs_coverage"] for m in ("gold", "silver")},
        "daily": daily, "m1_verdicts": m1, "m2_auc": dm["M2"].get("auc"), "m2_base_rate_up": dm["M2"].get("base_rate_up"), "m2_rows": dm["M2"].get("rows_scored"),
        "wallets": wc, "tiers_weekly": [{k: r[k] for k in ("date", "good", "verified", "persistent", "machine")} for r in tiers],
        "oi_check": oi, "sources_fetched_utc": src.get("fetched_utc"),
    }
    (ROOT / "site" / "research" / "v4.json").write_text(json.dumps(out, indent=1))
    print(headline); print(summary)


if __name__ == "__main__":
    main()
