"""v4 walk-forward test of the herd method on hourly gold and silver bars (rules: research/v4/PREREGISTRATION.md).

  python -m research.v4.herd_backtest
Writes research/v4/results/herd.json and equity_*.csv. Paper / untested, not financial advice."""
from __future__ import annotations
import datetime as dt, json, math
from pathlib import Path
import duckdb, numpy as np, pandas as pd

from app import herd as H
from research.v4 import wallets as W

HERE = Path(__file__).resolve().parent
DATA, RES = HERE / "data", HERE / "results"
RES.mkdir(exist_ok=True)
DER = W.DER
TEST_START, TEST_END = pd.Timestamp("2026-04-01", tz="UTC"), pd.Timestamp("2026-11-17 23:00", tz="UTC")
SPLIT = pd.Timestamp("2026-08-01", tz="UTC")
COST = {"gold": 0.0009 + 0.0002, "silver": 0.00009 + 0.0002}
FUND_FILE = {"gold": "hl_xyz_GOLD_funding.csv", "silver": "hl_xyz_SILVER_funding.csv"}
MAXLEV = 25.0
RNG_DRAWS, SEED = 10_000, 7


# ------------------------------------------------------------------ data
def utc_con():
    c = duckdb.connect()
    c.execute("set TimeZone='UTC'")
    return c


def load_bars(metal: str) -> pd.DataFrame:
    coin = "xyz:GOLD" if metal == "gold" else "xyz:SILVER"
    df = utc_con().execute(f"select h, o, hi, lo, c, usd, n, d_oi_long, taker_buy_usd, taker_sell_usd from read_parquet('{DER}/bars_*.parquet') where coin='{coin}' order by h").df()
    df["h"] = pd.to_datetime(df.h, utc=True)
    df = df.set_index("h")
    idx = pd.date_range(df.index[0], TEST_END, freq="h", tz="UTC")
    df = df.reindex(idx)
    df["c"] = df.c.ffill()
    for k in ("o", "hi", "lo"):
        df[k] = df[k].fillna(df.c.shift(1).fillna(df.c))
    df["o"] = df.o.where(df.n.notna(), df.c.shift(1).fillna(df.c))
    df["hi"] = np.where(df.n.isna(), df.o, df.hi)
    df["lo"] = np.where(df.n.isna(), df.o, df.lo)
    df["c"] = np.where(df.n.isna(), df.o, df.c)
    df["d_oi_long"] = df.d_oi_long.fillna(0.0)
    df["oi"] = df.d_oi_long.cumsum()
    f = pd.read_csv(DATA / FUND_FILE[metal], parse_dates=["time"])
    f["h"] = f.time.dt.floor("h")
    df["funding"] = f.groupby("h").fundingRate.last().reindex(df.index).fillna(0.0)
    return df


def atr_series(hi: np.ndarray, lo: np.ndarray, cl: np.ndarray, n: int = 14) -> np.ndarray:
    """Same recursion as app/herd_live._atr_1h: mean of the first n true ranges, then Wilder smoothing. Value at i uses bars up to and including i."""
    tr = np.full(len(cl), np.nan)
    tr[1:] = np.maximum.reduce([hi[1:] - lo[1:], np.abs(hi[1:] - cl[:-1]), np.abs(lo[1:] - cl[:-1])])
    out = np.full(len(cl), np.nan)
    if len(cl) <= n:
        return out
    a = tr[1:n + 1].mean()
    out[n] = a
    for i in range(n + 1, len(cl)):
        a = (a * (n - 1) + tr[i]) / n
        out[i] = a
    return out


def np_side_stats(pos: np.ndarray, mask: np.ndarray) -> dict:
    """Vector twin of herd.side_stats for one hour: pos in dollars per wallet, mask of members."""
    x = pos[mask]
    held = x[np.abs(x) >= H.DUST]
    longs, shorts = held[held > 0], -held[held < 0]
    return {"long": int(len(longs)), "short": int(len(shorts)), "long_usd_capped": float(np.minimum(longs, H.SIZE_CAP).sum()), "short_usd_capped": float(np.minimum(shorts, H.SIZE_CAP).sum())}


def build_state(metal: str):
    """Hourly meter inputs from tiers, positions and entries. Returns (bars, DataFrame of inputs and stats)."""
    bars = load_bars(metal)
    tiers = pd.read_parquet(DER / "tiers_weekly.parquet")
    tiers["date"] = pd.to_datetime(tiers.date, utc=True)
    pos = pd.read_parquet(DER / "pos_hourly.parquet")
    pos = pos[pos.metal == metal]
    pos["h"] = pd.to_datetime(pos.h, utc=True)
    wallets = sorted(tiers.address.unique())
    wid = {a: i for i, a in enumerate(wallets)}
    T, Wn = len(bars), len(wallets)
    # position in units at the end of each hour: first_start + net in the hour, carried forward
    units = np.full((T, Wn), np.nan, dtype=np.float64)
    hidx = pd.Series(np.arange(T), index=bars.index)
    pos = pos[pos.address.isin(wid) & pos.h.isin(hidx.index)]
    rows = hidx.reindex(pos.h).to_numpy()
    cols = pos.address.map(wid).to_numpy()
    units[rows.astype(int), cols] = (pos.first_start + pos.net).to_numpy()
    units = pd.DataFrame(units).ffill().fillna(0.0).to_numpy()
    usd = units * bars.c.to_numpy()[:, None]
    # tier masks per week
    wk = sorted(tiers.date.unique())
    masks = {}
    for d in wk:
        t = tiers[tiers.date == d]
        m_all = np.zeros(Wn, bool); m_v = np.zeros(Wn, bool); m_p = np.zeros(Wn, bool)
        ii = t.address.map(wid).to_numpy()
        m_all[ii] = True
        m_v[ii[t.verified.to_numpy()]] = True
        m_p[ii[t.persistent.to_numpy()]] = True
        masks[d] = (m_all, m_v, m_p)
    ent = pd.read_parquet(DER / "entries.parquet")
    ent = ent[ent.metal == metal]
    ent["h"] = pd.to_datetime(ent.timestamp, utc=True).dt.floor("h")
    ent = ent[ent.address.isin(wid)]
    ent["w"] = ent.address.map(wid)
    ent_by_h = {h: g for h, g in ent.groupby("h")}
    wk_arr = np.array(wk, dtype="datetime64[ns]")
    ret24 = bars.c.pct_change(24).to_numpy()
    atr = atr_series(bars.hi.to_numpy(), bars.lo.to_numpy(), bars.c.to_numpy())
    f24 = bars.funding.rolling(24, min_periods=12).mean().to_numpy() * 24 * 365
    oi = bars.oi.to_numpy()
    out = []
    for i, ts in enumerate(bars.index):
        k = np.searchsorted(wk_arr, np.datetime64(ts.tz_convert(None)), side="right") - 1
        if k < 0 or ts < pd.Timestamp("2026-03-02", tz="UTC"):
            out.append(None); continue
        m_all, m_v, m_p = masks[wk[k]]
        st = {"all": np_side_stats(usd[i], m_all), "verified": np_side_stats(usd[i], m_v), "persistent": np_side_stats(usd[i], m_p)}
        for s in st.values():
            s["voters"] = s["long"] + s["short"]
            s["p_long"] = s["long"] / s["voters"] if s["voters"] else None
        g = ent_by_h.get(ts)
        fresh = []
        if g is not None:
            gg = g[m_all[g.w.to_numpy()]]
            fresh = [{"side": s, "address": a} for s, a in zip(gg.side, gg.address)]
        oi_ch = (oi[i] / oi[i - 24] - 1.0) if i >= 24 and oi[i - 24] > 0 else None
        inp = H.meter_inputs(st, fresh, ret24[i] if not np.isnan(ret24[i]) else None, (atr[i] / bars.c.iloc[i]) if not np.isnan(atr[i]) else None,
                             f24[i] if not np.isnan(f24[i]) else None, oi_ch)
        trend_only = inp["trend_24h"]
        fresh_sides = {"LONG": len({e['address'] for e in fresh if e['side'] == 'LONG'}), "SHORT": len({e['address'] for e in fresh if e['side'] == 'SHORT'})}
        ec = None
        if fresh_sides["LONG"] >= 2 and fresh_sides["SHORT"] == 0:
            ec = "LONG"
        elif fresh_sides["SHORT"] >= 2 and fresh_sides["LONG"] == 0:
            ec = "SHORT"
        out.append({"t": ts, "score": H.score(inp), "trend_score": None if trend_only is None else round(100 * trend_only, 1),
                    "persist_side": H.herd_side(st["persistent"]), "entry_copy": ec, "n_all": st["all"]["voters"], "n_ver": st["verified"]["voters"],
                    "n_per": st["persistent"]["voters"], "n_inputs": sum(v is not None for v in inp.values()), **{f"in_{k}": v for k, v in inp.items()}})
    df = pd.DataFrame([o for o in out if o is not None]).set_index("t")
    return bars, df


# ------------------------------------------------------------------ engine
def events_from_label(scores: pd.Series, enter: float = H.BUY, exit_: float = H.EXIT_BAND) -> list[tuple[int, str]]:
    """(bar index, side) at each change of the debounced label to BUY or SELL."""
    st, ev = None, []
    for i, (t, s) in enumerate(scores.items()):
        st = H.label_step(st, None if pd.isna(s) else float(s), int(t.timestamp() * 1000), enter=enter, exit_=exit_)
        if st["changed"] and st["label"] in ("BUY", "SELL"):
            ev.append((i, "LONG" if st["label"] == "BUY" else "SHORT"))
    return ev


def events_from_side(side: pd.Series) -> list[tuple[int, str]]:
    sc = side.map({"LONG": 100.0, "SHORT": -100.0}).fillna(0.0)
    return events_from_label(sc)


def events_from_flag(flag: pd.Series) -> list[tuple[int, str]]:
    return [(i, s) for i, s in enumerate(flag) if isinstance(s, str)]


def run_trades(metal: str, bars: pd.DataFrame, index: pd.DatetimeIndex, events: list[tuple[int, str]], bar_pos: dict) -> pd.DataFrame:
    """Sequential engine: one position per metal, 4h cooldown after a close, entry at the open of the next bar."""
    o, hi, lo, cl = (bars[k].to_numpy() for k in ("o", "hi", "lo", "c"))
    atr = atr_series(hi, lo, cl)
    fund = bars.funding.to_numpy()
    rows, free_at = [], -1
    for i, side in events:
        j = bar_pos[index[i]]
        k = j + 1                                    # entry bar
        if k >= len(bars) - 1 or j < free_at or np.isnan(atr[j]):
            continue
        entry = o[k]
        sf = H.stop_fraction(atr[j], cl[j], MAXLEV)
        seg = slice(k, min(len(bars), k + H.TIME_STOP_H + 1))
        d = 1 if side == "LONG" else -1
        r = H.grade_plan(side, entry, sf, list(zip(hi[seg], lo[seg], cl[seg])), COST[metal], list(fund[seg]))
        end = k + max(0, r["bars"] - 1)
        free_at = end + 1 + H.COOLDOWN_H
        rows.append({"metal": metal, "t_signal": index[i], "t_entry": bars.index[k], "side": side, "entry": entry, "stop_pct": 100 * sf, "R": r["R"],
                     "gross_R": r["gross_R"], "exit": r["exit"], "tp1": r["tp1"], "hours": r["bars"], "ret_pct": r["R"] * 100 * sf})
    return pd.DataFrame(rows)


def summarize(tr: pd.DataFrame) -> dict:
    if tr.empty:
        return {"trades": 0}
    rng = np.random.default_rng(SEED)
    x = tr.R.to_numpy()
    bs = rng.choice(x, (10_000, len(x))).mean(1)
    return {"trades": int(len(tr)), "win_rate": round(float((x > 0).mean()), 3), "mean_R": round(float(x.mean()), 4), "total_R": round(float(x.sum()), 2),
            "ci_low": round(float(np.percentile(bs, 2.5)), 4), "ci_high": round(float(np.percentile(bs, 97.5)), 4), "tp1_share": round(float(tr.tp1.mean()), 3),
            "median_hours": float(tr.hours.median()), "sum_ret_pct": round(float(tr.ret_pct.sum()), 2)}


def random_baseline(metal: str, bars: pd.DataFrame, n: int, long_share: float, test_idx: np.ndarray, rng) -> np.ndarray:
    """Mean R of `n` random entries (independent trades), 10,000 draws."""
    o, hi, lo, cl = (bars[k].to_numpy() for k in ("o", "hi", "lo", "c"))
    atr = atr_series(hi, lo, cl)
    fund = bars.funding.to_numpy()
    valid = test_idx[(test_idx + 2 + H.TIME_STOP_H < len(bars)) & ~np.isnan(atr[test_idx])]
    # precompute R for every (hour, side)
    cache = {}
    for side in ("LONG", "SHORT"):
        arr = np.full(len(bars), np.nan)
        for j in valid:
            k = j + 1
            sf = H.stop_fraction(atr[j], cl[j], MAXLEV)
            seg = slice(k, k + H.TIME_STOP_H + 1)
            arr[j] = H.grade_plan(side, o[k], sf, list(zip(hi[seg], lo[seg], cl[seg])), COST[metal], list(fund[seg]))["R"]
        cache[side] = arr
    means = np.empty(RNG_DRAWS)
    for b in range(RNG_DRAWS):
        js = rng.choice(valid, n)
        sd = rng.random(n) < long_share
        means[b] = np.where(sd, cache["LONG"][js], cache["SHORT"][js]).mean()
    return means


def buy_hold(metal: str, bars: pd.DataFrame) -> dict:
    b = bars.loc[TEST_START:TEST_END]
    entry, exitp = b.o.iloc[0], b.c.iloc[-1]
    fund = b.funding.sum()
    ret = exitp / entry - 1 - 2 * COST[metal] - fund
    return {"return_pct": round(100 * ret, 2), "start": float(entry), "end": float(exitp)}


def main():
    res = {"generated_utc": pd.Timestamp.utcnow().isoformat(), "label": H.LABEL, "test": [str(TEST_START), str(TEST_END)], "metals": {}}
    all_tr = {s: [] for s in ("S1", "S2", "S3", "S4", "TREND")}
    rng = np.random.default_rng(SEED)
    states = {}
    for metal in ("gold", "silver"):
        bars, st = build_state(metal)
        states[metal] = (bars, st)
        st.to_parquet(RES / f"state_{metal}.parquet")
        test = st.loc[TEST_START:TEST_END]
        bpos = {t: i for i, t in enumerate(bars.index)}
        s1 = events_from_label(test.score)
        ev = {"S1": s1, "S4": [(i, "SHORT" if s == "LONG" else "LONG") for i, s in s1], "S2": events_from_side(test.persist_side), "S3": events_from_flag(test.entry_copy),
              "TREND": events_from_label(test.trend_score)}
        for k, e in ev.items():
            tr = run_trades(metal, bars, test.index, e, bpos)
            all_tr[k].append(tr)
        res["metals"][metal] = {"buy_hold": buy_hold(metal, bars), "inputs_coverage": {c: round(float(test[c].notna().mean()), 3) for c in test.columns if c.startswith("in_")},
                                "meter": {"label_counts": {"raw_buy": int((test.score >= 30).sum()), "raw_sell": int((test.score <= -30).sum()), "hours": int(len(test))},
                                          "raw_label_flips": int(sum(1 for a, b in zip(test.score.map(H.raw_label), test.score.map(H.raw_label).shift(-1)) if a != b)),
                                          "stable_label_changes": int(len(events_from_label(test.score)))},
                                "voters_median": {"all": float(test.n_all.median()), "verified": float(test.n_ver.median()), "persistent": float(test.n_per.median())}}
    res["signals"] = {}
    pooled = {}
    for k, parts in all_tr.items():
        tr = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
        tr.to_csv(RES / f"trades_{k}.csv", index=False)
        pooled[k] = tr
        h1 = tr[tr.t_entry < SPLIT]
        h2 = tr[tr.t_entry >= SPLIT]
        res["signals"][k] = {"all": summarize(tr), "gold": summarize(tr[tr.metal == "gold"]) if len(tr) else {"trades": 0}, "silver": summarize(tr[tr.metal == "silver"]) if len(tr) else {"trades": 0},
                             "first_half": summarize(h1), "second_half": summarize(h2)}
    # random-entry p-values, per metal then pooled by averaging draws weighted by trade count
    test_idx = {m: np.array([i for i, t in enumerate(states[m][0].index) if TEST_START <= t <= TEST_END]) for m in ("gold", "silver")}
    for k in ("S1", "S2", "S3", "S4", "TREND"):
        tr = pooled[k]
        if tr.empty:
            res["signals"][k]["random_p"] = None
            continue
        draws, n_tot = np.zeros(RNG_DRAWS), 0
        for metal in ("gold", "silver"):
            t = tr[tr.metal == metal]
            if t.empty:
                continue
            ls = float((t.side == "LONG").mean())
            d = random_baseline(metal, states[metal][0], len(t), ls, test_idx[metal], rng)
            draws += d * len(t)
            n_tot += len(t)
        draws /= n_tot
        obs = tr.R.mean()
        res["signals"][k]["random_mean_R"] = round(float(draws.mean()), 4)
        res["signals"][k]["random_p"] = round(float((np.sum(draws >= obs) + 1) / (RNG_DRAWS + 1)), 4)
    # Holm over S1-S4
    ps = sorted([(res["signals"][k]["random_p"], k) for k in ("S1", "S2", "S3", "S4") if res["signals"][k].get("random_p") is not None])
    m = len(ps)
    run = 0.0
    for r, (p, k) in enumerate(ps):
        adj = min(1.0, max(run, (m - r) * p))
        run = adj
        res["signals"][k]["holm_p"] = round(adj, 4)
    # pass rule for S1
    s1 = res["signals"]["S1"]
    cond = {"a_mean_ci_above_zero": bool(s1["all"].get("trades", 0) and s1["all"]["ci_low"] > 0), "b_holm_p_below_005": bool(s1.get("holm_p", 1) < 0.05),
            "c_beats_trend_only": bool(s1["all"].get("trades", 0) and res["signals"]["TREND"]["all"].get("trades", 0) and s1["all"]["mean_R"] > res["signals"]["TREND"]["all"]["mean_R"]),
            "d_both_halves_positive": bool(s1["first_half"].get("mean_R", -1) > 0 and s1["second_half"].get("mean_R", -1) > 0),
            "e_at_least_30_trades": bool(s1["all"].get("trades", 0) >= 30)}
    res["s1_pass_rule"] = {**cond, "beats_the_baselines": all(cond.values())}
    best = max(("S1", "S2", "S3", "S4"), key=lambda k: res["signals"][k]["all"].get("mean_R", -9) if res["signals"][k]["all"].get("trades", 0) else -9)
    res["best_honest_variant"] = {"name": best, **res["signals"][best]["all"], "holm_p": res["signals"][best].get("holm_p")}
    # descriptive sensitivity
    sens = {}
    for thr in (25.0, 30.0, 35.0):
        parts = []
        for metal in ("gold", "silver"):
            bars, st = states[metal]
            test = st.loc[TEST_START:TEST_END]
            bpos = {t: i for i, t in enumerate(bars.index)}
            parts.append(run_trades(metal, bars, test.index, events_from_label(test.score, enter=thr), bpos))
        sens[str(thr)] = summarize(pd.concat(parts, ignore_index=True))
    res["sensitivity_descriptive"] = sens
    # ablation (descriptive): drop one input at a time from the S1 score
    abl = {}
    for drop in H.INPUTS:
        parts = []
        for metal in ("gold", "silver"):
            bars, st = states[metal]
            test = st.loc[TEST_START:TEST_END]
            cols = [f"in_{k}" for k in H.INPUTS if k != drop]
            sc = test[cols].apply(lambda r: H.score({c[3:]: (None if pd.isna(v) else v) for c, v in r.items()}) if r.notna().sum() >= H.MIN_INPUTS else None, axis=1)
            bpos = {t: i for i, t in enumerate(bars.index)}
            parts.append(run_trades(metal, bars, test.index, events_from_label(sc), bpos))
        abl[drop] = summarize(pd.concat(parts, ignore_index=True))
    res["ablation_descriptive"] = abl
    (RES / "herd.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({"signals": {k: {"all": v["all"], "random_p": v.get("random_p"), "holm_p": v.get("holm_p")} for k, v in res["signals"].items()}, "pass": res["s1_pass_rule"]}, indent=1, default=str))


if __name__ == "__main__":
    main()
