"""Write the v3 tables into README.md between <!-- v3:NAME --> markers, from site/research/research.json."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R = json.loads((ROOT / "site/research/research.json").read_text())


def pc(x, d=1):
    return "–" if x is None else f"{x * 100:+.{d}f}%"


def f2(x):
    return "–" if x is None else f"{x:.2f}"


def edges():
    out = ["| Edge | Market | Test span | Net return | Sharpe | Buy & hold | Best baseline Sharpe | Sharpe gap vs hold, 95% CI | Verdict |",
           "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |"]
    for r in R["edges"]:
        ci = f"{r['ci'][0]:.2f} to {r['ci'][1]:.2f}" if r["ci"][0] is not None else "–"
        out.append(f"| {r['edge']} | {r['market']} | {r['span']} | {pc(r['ret'])} | {f2(r['sharpe'])} | {pc(r['hold_ret'])} | "
                   f"{f2(r['best_base_sharpe'])} ({r['best_base']}) | {ci} | {'**beats**' if r['beats'] else 'does not beat'} |")
    return "\n".join(out)


def herd():
    out = ["| Metal | Rule | Net return | Sharpe | Trades |", "| :--- | :--- | ---: | ---: | ---: |"]
    for h in R["herd"]:
        out.append(f"| {h['metal']} | {h['name']} | {pc(h['ret'])} | {f2(h['sharpe'])} | {h['trades'] if h['trades'] is not None else '–'} |")
    return "\n".join(out)


def recovery():
    out = ["| Signal | Bars | Trades | Win rate | Expectancy (R) | 95% CI (R) | Total R | Max DD |",
           "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in R["recovery"]:
        out.append(f"| {r['name']} | {r['bars']}, {r['span']} | {r['trades']} | {r['win_rate']*100:.0f}% | {r['expectancy_R']:+.3f} | "
                   f"{r['ci'][0]:+.3f} to {r['ci'][1]:+.3f} | {r['total_R']:+.1f} | {pc(r['max_dd'])} |")
    return "\n".join(out)


def wallets():
    c = R["wallets"]["counts"]
    out = [f"- Screened **{c['pool_screened']:,}** wallets (live cohort, herd-verified humans, leaderboard $10k+ with a green month); "
           f"**{c['metal_active_with_fills']}** metal-active wallets had their latest fills read.",
           f"- **Removed {c['live_removed']}** of the live {c['live_cohort']} ({c['live_removed_metal_voters']} of them had held gold or silver). "
           f"Backtest cohort: {c['backtest_removed']} removed, {c['backtest_removed_metal_voters']} of them past metal voters.",
           f"- **Added {c['added']}** verified human traders with a realised gold/silver profit over 90 days.",
           f"- Kept but flagged as unverified (not machine-like, just not proven): {c['kept_unverified_flagged']}. Kept and verified: {c['kept_verified']}.", "",
           "| Removal reason (live cohort) | Wallets |", "| :--- | ---: |"]
    out += [f"| {k} | {v} |" for k, v in c["live_removed_by_reason"].items()]
    out += ["", "| Metal | Window | Signal, old list | Signal, cleaned list | Sharpe old / clean | Voters old / clean | Buy & hold | Always short |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for r in R["before_after"]:
        o, n = r["old"], r["clean"]
        out.append(f"| {r['metal']} | {r['window']} | {pc(o['ret'])} | {pc(n['ret'])} | {f2(o['sharpe'])} / {f2(n['sharpe'])} | "
                   f"{o['voters']:.0f} / {n['voters']:.0f} | {pc(r['hold'])} | {pc(r['short'])} |")
    return "\n".join(out)


def ai():
    a = R["ai"]
    return a["text"]


BLOCKS = {"edges": edges, "herd": herd, "recovery": recovery, "wallets": wallets, "ai": ai,
          "headline": lambda: f"**{R['headline']}** {R['summary']}"}
s = (ROOT / "README.md").read_text()
for k, fn in BLOCKS.items():
    s = re.sub(rf"(<!-- v3:{k} -->)(.*?)(<!-- /v3:{k} -->)", lambda m: f"{m.group(1)}\n{fn()}\n{m.group(3)}", s, flags=re.S)
(ROOT / "README.md").write_text(s)
print("ok")
