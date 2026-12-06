"""Shared pieces for the v3 edge study. Every rule reads data up to the decision time only."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
OUT = HERE / "results"
COST = {"gold": 0.0011, "silver": 0.00029}          # HL taker fee + 2 bp slippage, per side
DEV_END, TEST_START = "2015-12-31", "2016-01-01"
BOOT_N, BOOT_BLOCK, SEED = 2000, 20, 7


def yahoo_daily(name: str) -> pd.DataFrame:
    d = pd.read_csv(RAW / f"y_{name}_1d.csv", parse_dates=["date"], index_col="date")
    return d.dropna().astype(float)


def yahoo_hourly(name: str) -> pd.DataFrame:
    d = pd.read_csv(RAW / f"y_{name}_1h.csv", parse_dates=["time"], index_col="time")
    d.index = pd.to_datetime(d.index, utc=True)
    return d.dropna().astype(float)


def hl() -> dict:
    return json.loads((RAW / "hl.json").read_text())


def hl_frame(rows) -> pd.DataFrame:
    d = pd.DataFrame(rows, columns=["t", "open", "high", "low", "close", "volume"])
    d.index = pd.to_datetime(d["t"], unit="ms", utc=True)
    return d.drop(columns="t")


def atr14(df: pd.DataFrame) -> pd.Series:
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(14).mean()


def run_positions(df: pd.DataFrame, pos: pd.Series, cost: float, funding: pd.Series | None = None) -> pd.DataFrame:
    """pos[t] is decided at the close of bar t, entered at the open of t+1, marked open-to-open.
    Row t+1 carries the return of holding from open t+1 to open t+2."""
    o = df["open"]
    fwd = o.shift(-2) / o.shift(-1) - 1                  # return earned by pos[t]
    p = pos.reindex(df.index).fillna(0.0)
    turn = (p - p.shift(1).fillna(0.0)).abs()
    net = p * fwd - cost * turn
    if funding is not None:                               # funding paid over the held bar (aligned to t)
        net = net - p * funding.reindex(df.index).fillna(0.0)
    out = pd.DataFrame({"pos": p, "gross": p * fwd, "turn": turn, "net": net}).iloc[:-2]
    out.index = df.index[1:-1]                            # stamp each row at its entry bar
    return out


def metrics(net: pd.Series, per_year: int, pos: pd.Series | None = None) -> dict:
    net = net.dropna()
    if len(net) < 2:
        return {}
    eq = (1 + net).cumprod()
    yrs = len(net) / per_year
    tot = float(eq.iloc[-1] - 1)
    sd = float(net.std())
    out = {"from": str(net.index[0].date()), "to": str(net.index[-1].date()), "bars": int(len(net)),
           "total_return": round(tot, 4), "cagr": round(float(eq.iloc[-1] ** (1 / yrs) - 1) if eq.iloc[-1] > 0 else -1.0, 4),
           "sharpe": round(float(net.mean() / sd * np.sqrt(per_year)) if sd > 0 else 0.0, 3),
           "max_dd": round(float((eq / eq.cummax() - 1).min()), 4)}
    if pos is not None:
        p = pos.reindex(net.index).fillna(0)
        out["exposure"] = round(float((p != 0).mean()), 3)
        out["trades"] = int(((p - p.shift(1).fillna(0)) != 0).sum())
    return out


def block_boot_sharpe_diff(a: pd.Series, b: pd.Series, per_year: int, n=BOOT_N, block=BOOT_BLOCK, seed=SEED) -> list:
    """95% stationary-block bootstrap interval for Sharpe(a) - Sharpe(b) on aligned daily returns."""
    x = pd.concat([a, b], axis=1).dropna().values
    T = len(x)
    if T < 3 * block:
        return [None, None]
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        idx = np.empty(T, dtype=int)
        i = 0
        while i < T:
            s = rng.integers(0, T)
            L = min(rng.geometric(1 / block), T - i)
            idx[i:i + L] = (s + np.arange(L)) % T
            i += L
        y = x[idx]
        sd = y.std(0)
        sh = np.where(sd > 0, y.mean(0) / np.where(sd > 0, sd, 1) * np.sqrt(per_year), 0)
        out.append(sh[0] - sh[1])
    return [round(float(np.percentile(out, 2.5)), 3), round(float(np.percentile(out, 97.5)), 3)]


def verdict(strat: dict, base: dict, ci: list) -> str:
    best = max(v["sharpe"] for v in base.values())
    ok = strat["sharpe"] > best and strat["total_return"] > base["buy_and_hold"]["total_return"] and ci[0] is not None and ci[0] > 0
    return "beats baselines" if ok else "does not beat baselines"
