"""Figures for the v3 study: equity curves vs baselines and the verdict table (PNG, research/edge/figures/)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from lib import OUT

FIG = Path(__file__).resolve().parent / "figures"
BG, INK, MUTED, ACC, RULE = "#1E140D", "#EEF1F4", "#A9B0B7", "#F5B700", "#4A3A2C"
plt.rcParams.update({"figure.facecolor": BG, "axes.facecolor": BG, "axes.edgecolor": RULE, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK, "font.size": 10, "axes.grid": True,
                     "grid.color": RULE, "grid.linewidth": 0.5})


def equity():
    c = pd.read_csv(OUT / "equity_weekly.csv", parse_dates=["date"], index_col="date")
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), sharey=False)
    for ax, m in zip(axes, ["gold", "silver"]):
        ax.plot(c.index, c[f"hold_{m}"], color=MUTED, lw=1.2, label="Buy and hold")
        ax.plot(c.index, c[f"mom_{m}"], color=MUTED, lw=1, ls="--", label="20-day momentum")
        ax.plot(c.index, c[f"E3_{m}"], color=INK, lw=1, ls=":", label="E3 dollar / real yield")
        ax.plot(c.index, c[f"E5_{m}"], color=ACC, lw=2, label="E5 Chronos + LightGBM")
        ax.set_yscale("log")
        ax.set_title(f"{'Gold (GC=F)' if m == 'gold' else 'Silver (SI=F)'}: growth of 1, after costs, 2016 to Dec 2026", loc="left", fontsize=11)
        ax.legend(frameon=False, fontsize=9, labelcolor=INK)
    fig.text(0.01, 0.01, "Paper / untested, not financial advice; read-only public data (Yahoo Finance). Walk-forward, next-open entry, fee + slippage per side.", color=MUTED, fontsize=8)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(FIG / "equity_vs_baselines.png", dpi=110)


def table():
    R = json.loads((OUT / "research.json").read_text()) if (OUT / "research.json").exists() else None
    rows = R["edges"]
    cols = ["Edge", "Market", "Net return", "Sharpe", "Buy & hold", "Best baseline Sharpe", "Sharpe gap CI", "Verdict"]
    cell = [[r["edge"], r["market"], f"{r['ret']*100:+.1f}%", f"{r['sharpe']:.2f}", f"{r['hold_ret']*100:+.1f}%",
             f"{r['best_base_sharpe']:.2f} ({r['best_base']})", f"{r['ci'][0]:.2f} to {r['ci'][1]:.2f}" if r["ci"][0] is not None else "-",
             "beats" if r["beats"] else "does not beat"] for r in rows]
    fig = plt.figure(figsize=(15, 0.34 * (len(rows) + 1) + 1.0))
    ax = fig.add_axes([0.01, 0.06, 0.98, 0.80])
    ax.axis("off")
    t = ax.table(cellText=cell, colLabels=cols, cellLoc="left", colLoc="left", bbox=[0, 0, 1, 1],
                 colWidths=[0.27, 0.15, 0.08, 0.06, 0.08, 0.13, 0.11, 0.09])
    t.auto_set_font_size(False); t.set_fontsize(9)
    for (i, j), c in t.get_celld().items():
        c.set_edgecolor(RULE); c.set_facecolor(BG); c.get_text().set_color(ACC if (i == 0) else INK)
    fig.text(0.01, 0.93, "Every edge against buy-and-hold, flat and 20-day momentum, after costs (test period)", color=INK, fontsize=12)
    fig.text(0.01, 0.015, "Paper / untested, not financial advice; read-only public data. Sharpe gap CI: 95% block bootstrap of edge Sharpe minus buy-and-hold Sharpe.", color=INK, fontsize=8)
    fig.savefig(FIG / "verdict_table.png", dpi=110)


if __name__ == "__main__":
    FIG.mkdir(exist_ok=True)
    equity()
    if (OUT / "research.json").exists():
        table()
    print("ok")
