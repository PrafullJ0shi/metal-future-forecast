"""Generate the v3 research schematics in light and dark variants (repo palette, one accent, 4px grid,
straight same-axis connectors, no arrow labels):
  docs/research-pipeline-{light,dark}.svg   how every edge was tested
  docs/wallet-audit-{light,dark}.svg        how the wallet list was cleaned (counts from data/wallet_screen.json)
The dark pipeline is copied to site/research/ for the Research tab. Run: python3 scripts/make_research_diagrams.py"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from xml.sax.saxutils import escape as e

ROOT = Path(__file__).resolve().parents[1]
THEMES = {
    "light": {"paper": "#FBF7EE", "ink": "#1E140D", "muted": "#6B5E50", "rule": "#CDBFA8", "acc": "#A8740A"},
    "dark": {"paper": "#1E140D", "ink": "#EEF1F4", "muted": "#A9B0B7", "rule": "#4A3A2C", "acc": "#F5B700"},
}
SANS = "Nunito, system-ui, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, monospace"


def box(T, x, y, w, h, tag, name, sub, focal=False):
    s = T["acc"] if focal else T["rule"]
    out = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{T["paper"]}" stroke="{s}" stroke-width="{2 if focal else 1}"/>'
    out += f'<text x="{x + 12}" y="{y + 20}" font-family="{MONO}" font-size="10" letter-spacing="0.08em" fill="{T["acc"] if focal else T["muted"]}">{e(tag)}</text>'
    out += f'<text x="{x + 12}" y="{y + 40}" font-family="{SANS}" font-size="14" font-weight="700" fill="{T["ink"]}">{e(name)}</text>'
    for i, line in enumerate(sub):
        out += f'<text x="{x + 12}" y="{y + 60 + 16 * i}" font-family="{MONO}" font-size="10" fill="{T["muted"]}">{e(line)}</text>'
    return out


def arrow(T, x1, x2, y):
    c = T["muted"]
    return f'<line x1="{x1}" y1="{y}" x2="{x2 - 7}" y2="{y}" stroke="{c}" stroke-width="1.25"/><path d="M{x2 - 8} {y - 4} L{x2} {y} L{x2 - 8} {y + 4} Z" fill="{c}"/>'


def svg(T, w, h, sid, title, desc, kicker, head, body, foot):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="{sid}-title {sid}-desc">'
            f'<title id="{sid}-title">{e(title)}</title><desc id="{sid}-desc">{e(desc)}</desc>'
            f'<rect width="{w}" height="{h}" fill="{T["paper"]}"/>'
            f'<text x="32" y="36" font-family="{MONO}" font-size="11" letter-spacing="0.12em" fill="{T["muted"]}">{e(kicker)}</text>'
            f'<text x="32" y="64" font-family="{SANS}" font-size="22" font-weight="800" fill="{T["ink"]}">{e(head)}</text>'
            f'{body}<text x="32" y="{h - 24}" font-family="{SANS}" font-size="12" fill="{T["muted"]}">{e(foot)}</text></svg>\n')


def row(T, steps, focal, y=96, bw=168, bh=108, gap=28, x0=32):
    body = ""
    for i, (tag, name, sub) in enumerate(steps):
        x = x0 + i * (bw + gap)
        body += box(T, x, y, bw, bh, tag, name, sub, i in focal)
        if i < len(steps) - 1:
            body += arrow(T, x + bw, x + bw + gap, y + bh // 2)
    return body, x0 * 2 + len(steps) * bw + (len(steps) - 1) * gap


def main():
    sc = json.loads((ROOT / "data/wallet_screen.json").read_text())
    c = sc["counts"]
    pipe = [("1  DATA", "Public sources", ["Yahoo GC=F SI=F DXY TIP", "Hyperliquid candles,", "funding, positions"]),
            ("2  LOCK", "Preregister", ["rules, costs, pass bar", "committed before any", "result was computed"]),
            ("3  SIGNALS", "Walk-forward", ["ratio, carry, macro,", "sessions, Chronos +", "LightGBM, herd filter"]),
            ("4  COSTS", "Fees + slippage", ["gold 11 bp, silver", "2.9 bp per side;", "funding on Hyperliquid"]),
            ("5  VERDICT", "Against baselines", ["hold, flat, momentum;", "Sharpe gap needs a", "bootstrap CI above 0"])]
    audit = [("POOL", f"{c['pool_screened']:,} wallets", ["live cohort + verified", "humans + leaderboard", "(equity >= $10k)"]),
             ("METAL-ACTIVE", f"{c['metal_active_with_fills']:,} with fills", ["held gold or silver", "now or in the backtest;", "latest 2,000 fills read"]),
             ("REMOVE", f"{c['live_removed']} from live list", ["herd screen, fill rate,", "two-sided quoting,", "sub-second, churn"]),
             ("ADD", f"{c['added']} metal traders", ["verified human, +ve", "realised metal PnL 90d,", "not one-hit"]),
             ("LIVE", "Cleaned cohort", ["sweep drops the removed", "and adds the verified", "every 30 minutes"])]
    for mode, T in THEMES.items():
        b, W = row(T, pipe, {1, 4})
        (ROOT / f"docs/research-pipeline-{mode}.svg").write_text(svg(
            T, W, 260, f"pipeline-{mode}", "How every edge was tested",
            "Public data feeds preregistered rules, signals are built walk-forward, costs are charged, and each result is judged against buy-and-hold, flat and momentum.",
            "V3 RESEARCH", "How every edge was tested", b, "Paper / untested, not financial advice; read-only public data."))
        b, W = row(T, audit, {2, 3})
        (ROOT / f"docs/wallet-audit-{mode}.svg").write_text(svg(
            T, W, 260, f"audit-{mode}", "How the wallet list was cleaned",
            "A pool of wallets is narrowed to metal-active ones, market makers and bots are removed, verified profitable metal traders are added, and the live sweep uses the cleaned list.",
            "WALLET AUDIT", "Market makers out, real metal traders in", b, "Rules fixed in research/PREREGISTRATION.md before the audit ran."))
    (ROOT / "site/research").mkdir(exist_ok=True)
    shutil.copy(ROOT / "docs/research-pipeline-dark.svg", ROOT / "site/research/pipeline-dark.svg")
    print("ok")


if __name__ == "__main__":
    main()
