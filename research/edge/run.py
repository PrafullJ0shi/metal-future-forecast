"""v3 edge study: E1-E5 against buy-and-hold, flat and 20-day momentum, after costs.
Rules and parameters are the ones in research/PREREGISTRATION.md; nothing here is tuned."""
from __future__ import annotations

import json

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from lib import (COST, OUT, TEST_START, atr14, block_boot_sharpe_diff, hl, hl_frame, metrics, run_positions,
                 verdict, yahoo_daily, yahoo_hourly)

PY_Y, PY_HL = 252, 365
LGBM = dict(n_estimators=300, learning_rate=0.03, num_leaves=15, min_child_samples=50, subsample=0.8,
            subsample_freq=1, colsample_bytree=0.8, random_state=7, verbose=-1)
R = {"meta": {"costs_per_side": COST, "test_start": TEST_START,
              "label": "paper / untested, not financial advice; read-only public data"}}
CURVES = {}


def mom(df):
    return np.sign(df["close"].pct_change(20)).replace(0, np.nan).ffill().fillna(0)


def baselines(df, cost, per_year, start, funding=None):
    out, nets = {}, {}
    for name, pos in [("buy_and_hold", pd.Series(1.0, index=df.index)), ("flat", pd.Series(0.0, index=df.index)),
                      ("momentum_20d", mom(df))]:
        r = run_positions(df.loc[start:] if name == "buy_and_hold" else df, pos, cost, funding)
        r = r.loc[start:]
        out[name] = metrics(r["net"], per_year, r["pos"])
        nets[name] = r["net"]
    out["flat"]["sharpe"] = 0.0
    return out, nets


def judge(name, df, pos, cost, per_year, start, funding=None, base=None):
    r = run_positions(df, pos, cost, funding).loc[start:]
    if base is None:
        base = baselines(df, cost, per_year, start, funding)
    bm, bn = base
    CURVES.setdefault(f"hold_{name.split('_', 1)[1]}", (1 + bn["buy_and_hold"]).cumprod())
    CURVES.setdefault(f"mom_{name.split('_', 1)[1]}", (1 + bn["momentum_20d"]).cumprod())
    m = metrics(r["net"], per_year, r["pos"])
    ci = block_boot_sharpe_diff(r["net"], bn["buy_and_hold"], per_year)
    m["sharpe_diff_vs_hold_ci95"] = ci
    m["verdict"] = verdict(m, bm, ci)
    CURVES[name] = (1 + r["net"]).cumprod()
    return {"strategy": m, "baselines": bm}


# ---------------------------------------------------------------- Yahoo daily frame
GC, SI = yahoo_daily("GCF"), yahoo_daily("SIF")
idx = GC.index.intersection(SI.index)
GC, SI = GC.loc[idx], SI.loc[idx]
DXY = yahoo_daily("DX-YNYB")["close"].reindex(idx, method="ffill")
TIP = yahoo_daily("TIP")["close"].reindex(idx, method="ffill")
Y = {"gold": GC, "silver": SI}


def z20(x):
    r20 = x.pct_change(20)
    return r20 / r20.rolling(250, min_periods=120).std()


macro = (-z20(DXY) + z20(TIP))
ratio = np.log(GC["close"] / SI["close"])
ratio_z = (ratio - ratio.rolling(250).mean()) / ratio.rolling(250).std()


# ---------------------------------------------------------------- E1 ratio mean-reversion (pair)
def ratio_rule(z):
    s, cur = [], 0.0
    for v in z.values:
        if np.isnan(v):
            cur = 0.0
        elif v >= 2:
            cur = 1.0                      # long silver / short gold
        elif v <= -2:
            cur = -1.0
        elif abs(v) <= 0.5:
            cur = 0.0
        s.append(cur)
    return pd.Series(s, index=z.index)


def pair_run(pos):
    a = run_positions(SI, pos, COST["silver"])
    b = run_positions(GC, -pos, COST["gold"])
    return pd.DataFrame({"pos": a["pos"], "net": a["net"] + b["net"]})


pe1 = ratio_rule(ratio_z)
pair_mom = np.sign(np.log(SI["close"] / GC["close"]).diff(20)).fillna(0)
rows = {"strategy": pair_run(pe1), "buy_and_hold": pair_run(pd.Series(1.0, index=idx).where(idx >= TEST_START, 0.0)),
        "flat": pair_run(pd.Series(0.0, index=idx)), "momentum_20d": pair_run(pair_mom)}
e1 = {}
for k, r in rows.items():
    r = r.loc[TEST_START:]
    e1[k] = metrics(r["net"], PY_Y, r["pos"])
e1["flat"]["sharpe"] = 0.0
ci = block_boot_sharpe_diff(rows["strategy"].loc[TEST_START:, "net"], rows["buy_and_hold"].loc[TEST_START:, "net"], PY_Y)
e1["strategy"]["sharpe_diff_vs_hold_ci95"] = ci
e1["strategy"]["verdict"] = verdict(e1["strategy"], {k: e1[k] for k in ("buy_and_hold", "flat", "momentum_20d")}, ci)
dev = rows["strategy"].loc[:"2015-12-31"]
e1["development_2001_2015"] = metrics(dev["net"], PY_Y, dev["pos"])
R["E1_ratio_mean_reversion"] = {"instrument": "long SI=F / short GC=F pair (1x each)", **e1}
CURVES["E1_pair"] = (1 + rows["strategy"].loc[TEST_START:, "net"]).cumprod()

# ---------------------------------------------------------------- E3 dollar / real-yield proxy
R["E3_dollar_real_yield"] = {}
for metal, df in Y.items():
    pos = pd.Series(np.where(macro > 0.5, 1.0, np.where(macro < -0.5, -1.0, 0.0)), index=idx)
    R["E3_dollar_real_yield"][metal] = judge(f"E3_{metal}", df, pos, COST[metal], PY_Y, TEST_START)

# ---------------------------------------------------------------- E5 Chronos + walk-forward LightGBM
CH = pd.read_parquet(OUT / "chronos_features.parquet")


def features(df, metal_id, rz, mac):
    c = df["close"]
    f = pd.DataFrame(index=df.index)
    for n in (1, 3, 5, 10, 20):
        f[f"ret_{n}"] = c.pct_change(n)
    f["atr_pct"] = atr14(df) / c
    for n in (20, 50, 200):
        f[f"c_sma{n}"] = c / c.rolling(n, min_periods=n).mean() - 1
    d = c.diff()
    f["rsi14"] = 100 - 100 / (1 + d.clip(lower=0).rolling(14).mean() / (-d.clip(upper=0)).rolling(14).mean().replace(0, np.nan))
    hi, lo = df["high"].rolling(20).max(), df["low"].rolling(20).min()
    f["pos20"] = (c - lo) / (hi - lo)
    f["ratio_z"] = rz
    f["macro"] = mac
    f["metal_id"] = metal_id
    f["y"] = (c.shift(-5) > c).astype(float).where(c.shift(-5).notna())
    return f


FEATS = ["ret_1", "ret_3", "ret_5", "ret_10", "ret_20", "atr_pct", "c_sma20", "c_sma50", "c_sma200", "rsi14", "pos20",
         "ratio_z", "macro", "chr_med1", "chr_med5", "chr_spread5", "chr_pup5", "metal_id"]
CHF = ["chr_med1", "chr_med5", "chr_spread5", "chr_pup5"]
panel = []
for i, (metal, df) in enumerate(Y.items()):
    f = features(df, i, ratio_z, macro)
    ch = CH[(CH.src == "yahoo") & (CH.metal == metal)].set_index("date")[CHF]
    f = f.join(ch)
    f["metal"] = metal
    panel.append(f.reset_index(names="date"))
P = pd.concat(panel, ignore_index=True).dropna(subset=["c_sma200", "chr_med5"]).sort_values("date").reset_index(drop=True)
P["p_up"] = np.nan
folds = []
for yr in range(2016, 2027):
    s, e = pd.Timestamp(f"{yr}-01-01"), pd.Timestamp(f"{yr + 1}-01-01")
    tr = P[(P["date"] + pd.Timedelta(days=7) < s) & P["y"].notna()]          # 5 trading days ~ 7 calendar days embargo
    te = (P["date"] >= s) & (P["date"] < e)
    if te.sum() == 0:
        continue
    m = lgb.LGBMClassifier(**LGBM).fit(tr[FEATS], tr["y"].astype(int))
    P.loc[te, "p_up"] = m.predict_proba(P.loc[te, FEATS])[:, 1]
    folds.append({"test_year": yr, "train_rows": int(len(tr)), "train_end": str(tr["date"].max().date()), "test_rows": int(te.sum())})
FINAL = lgb.LGBMClassifier(**LGBM).fit(P[P["y"].notna()][FEATS], P[P["y"].notna()]["y"].astype(int))
q = P[P["p_up"].notna() & P["y"].notna()]
R["E5_ai_forecast"] = {"folds": folds, "classification_test": {
    "rows": int(len(q)), "auc_lgbm": round(float(roc_auc_score(q["y"], q["p_up"])), 4),
    "hit_lgbm": round(float(((q["p_up"] >= 0.5) == (q["y"] == 1)).mean()), 4),
    "auc_chronos": round(float(roc_auc_score(q["y"], q["chr_pup5"])), 4),
    "hit_chronos": round(float(((q["chr_med5"] > 0) == (q["y"] == 1)).mean()), 4),
    "base_rate_up": round(float(q["y"].mean()), 4)}}


def ai_signal(p_up, med5):
    return pd.Series(np.where((p_up >= 0.55) & (med5 > 0), 1.0, np.where((p_up <= 0.45) & (med5 < 0), -1.0, 0.0)), index=p_up.index)


AI = {}
for metal, df in Y.items():
    q = P[P.metal == metal].set_index("date")
    sig = ai_signal(q["p_up"], q["chr_med5"]).reindex(df.index).fillna(0)
    AI[metal] = sig
    R["E5_ai_forecast"][metal] = judge(f"E5_{metal}", df, sig, COST[metal], PY_Y, TEST_START)
    lg = pd.Series(np.where(q["p_up"] >= 0.5, 1.0, -1.0), index=q.index).where(q["p_up"].notna(), 0).reindex(df.index).fillna(0)
    R["E5_ai_forecast"][metal]["ablation_lgbm_only"] = judge(f"E5L_{metal}", df, lg, COST[metal], PY_Y, TEST_START)["strategy"]
    cs = pd.Series(np.sign(q["chr_med5"]), index=q.index).reindex(df.index).fillna(0)
    R["E5_ai_forecast"][metal]["ablation_chronos_only"] = judge(f"E5C_{metal}", df, cs, COST[metal], PY_Y, TEST_START)["strategy"]

# ---------------------------------------------------------------- Hyperliquid daily: E2 funding carry (+ HL view of E5)
HLD = hl()
HL = {}
gs = hl_frame(HLD["coins"]["xyz:GOLD"]["1d"]).iloc[:-1]["close"]
ss = hl_frame(HLD["coins"]["xyz:SILVER"]["1d"]).iloc[:-1]["close"]
gs.index = gs.index.tz_localize(None); ss.index = ss.index.tz_localize(None)
rz_hl = np.log(gs / ss)
rz_hl = (rz_hl - rz_hl.rolling(250, min_periods=60).mean()) / rz_hl.rolling(250, min_periods=60).std()
for coin, metal in [("xyz:GOLD", "gold"), ("xyz:SILVER", "silver")]:
    d = hl_frame(HLD["coins"][coin]["1d"]).iloc[:-1]
    d.index = d.index.tz_localize(None)
    fu = pd.DataFrame(HLD["coins"][coin]["funding"], columns=["t", "r"])
    fu.index = pd.to_datetime(fu["t"], unit="ms")
    hourly = fu["r"].resample("1h").last().fillna(0)
    day_sum = hourly.resample("1D").sum()                     # funding paid during each UTC day
    ann = hourly.resample("1D").mean() * 24 * 365            # mean hourly rate over that day, known at its close
    pos = pd.Series(np.where(ann > 0.10, -1.0, np.where(ann < -0.10, 1.0, 0.0)), index=ann.index).reindex(d.index).fillna(0)
    held_f = day_sum.shift(-1).reindex(d.index).fillna(0)     # pos[t] is held during day t+1
    start = str(d.index[25].date())
    base = baselines(d, COST[metal], PY_HL, start, held_f)
    R.setdefault("E2_funding_carry", {})[metal] = judge(f"E2_{metal}", d, pos, COST[metal], PY_HL, start, held_f, base)
    R["E2_funding_carry"][metal]["share_of_days_trading"] = round(float((pos.loc[start:] != 0).mean()), 3)
    R["E2_funding_carry"][metal]["mean_funding_annualised"] = round(float(ann.loc[start:].mean()), 4)
    R["E2_funding_carry"][metal]["note"] = "short sample (about one year); funding charged"

    mac = macro.reindex(d.index, method="ffill").shift(1)    # Yahoo value from the prior session only
    f = features(d, 0 if metal == "gold" else 1, rz_hl.reindex(d.index), mac)
    ch = CH[(CH.src == "hl") & (CH.metal == metal)].set_index("date")[CHF]
    f = f.join(ch)
    ok = f["chr_med5"].notna() & f["ret_20"].notna()
    pu = pd.Series(np.nan, index=f.index)
    pu[ok] = FINAL.predict_proba(f.loc[ok, FEATS])[:, 1]      # c_sma200 is NaN early; LightGBM routes NaN
    sig = ai_signal(pu, f["chr_med5"]).fillna(0)
    HL[metal] = {"df": d, "funding": held_f, "start": start, "ai": sig, "p_up": pu, "mom": mom(d)}
    R.setdefault("E5_ai_forecast_hl", {})[metal] = judge(f"E5HL_{metal}", d, sig, COST[metal], PY_HL, start, held_f, base)
    R["E5_ai_forecast_hl"][metal]["note"] = "model fitted on Yahoo history only; applied to Hyperliquid closes; short sample"

# ---------------------------------------------------------------- E4 session effect (hourly)
SESS = {"asia": (0, 7), "london": (7, 13), "new_york": (13, 21), "late": (21, 24)}


def session_of(h):
    for k, (a, b) in SESS.items():
        if a <= h < b:
            return k


def session_test(h1: pd.DataFrame, cost: float, per_year: int):
    h1 = h1.copy()
    h1["ret"] = h1["open"].shift(-1) / h1["open"] - 1      # held from this open to the next open
    h1["sess"] = [session_of(t.hour) for t in h1.index]
    h1["month"] = h1.index.tz_localize(None).to_period("M")
    pos = pd.Series(0.0, index=h1.index)
    table = []
    for mth in sorted(h1["month"].unique()):
        past = h1[h1["month"] < mth]
        if past.index.normalize().nunique() < 60:
            continue
        cur = h1["month"] == mth
        for s in SESS:
            r = past.loc[past["sess"] == s, "ret"].dropna()
            daily = r.groupby(r.index.normalize()).sum()
            t = daily.mean() / (daily.std() / np.sqrt(len(daily))) if len(daily) > 5 and daily.std() > 0 else 0
            side = 1.0 if t >= 1 else (-1.0 if t <= -1 else 0.0)
            pos[cur & (h1["sess"] == s)] = side
            table.append({"month": str(mth), "session": s, "t": round(float(t), 2), "side": side})
    first = h1.index[(h1["month"].astype(str) >= table[0]["month"]).values][0]
    turn = (pos - pos.shift(1).fillna(0)).abs()
    net = (pos * h1["ret"] - cost * turn).loc[first:].dropna()
    hold = h1["ret"].loc[first:].dropna().copy()
    hold.iloc[0] -= cost

    def day(x):
        return (1 + x).groupby(x.index.normalize()).prod() - 1
    sn, hn = day(net), day(hold)
    m = metrics(sn, per_year, None)
    m["exposure_hours"] = round(float((pos.loc[first:] != 0).mean()), 3)
    m["gross_total_return_before_costs"] = round(float((1 + (pos * h1["ret"]).loc[first:].dropna()).prod() - 1), 4)
    m["position_changes"] = int((turn.loc[first:] > 0).sum())
    bh = metrics(hn, per_year)
    ci = block_boot_sharpe_diff(sn, hn, per_year)
    m["sharpe_diff_vs_hold_ci95"] = ci
    ok = m["sharpe"] > max(bh["sharpe"], 0) and m["total_return"] > bh["total_return"] and ci[0] is not None and ci[0] > 0
    m["verdict"] = "beats baselines" if ok else "does not beat baselines"
    last = [r for r in table if r["month"] == table[-1]["month"]]
    gross_session = {s: round(float(h1.loc[h1["sess"] == s, "ret"].mean() * 1e4), 3) for s in SESS}
    return {"strategy": m, "baselines": {"buy_and_hold": bh, "flat": {"total_return": 0.0, "sharpe": 0.0}},
            "last_month_sides": last, "mean_hourly_return_bp_by_session_full_span": gross_session}, sn


R["E4_session"] = {}
for name, metal in [("GCF", "gold"), ("SIF", "silver")]:
    R["E4_session"][f"yahoo_{metal}"], sn = session_test(yahoo_hourly(name), COST[metal], PY_Y)
for coin, metal in [("xyz:GOLD", "gold"), ("xyz:SILVER", "silver")]:
    R["E4_session"][f"hl_{metal}"], _ = session_test(hl_frame(HLD["coins"][coin]["1h"]).iloc[:-1], COST[metal], PY_HL)
    R["E4_session"][f"hl_{metal}"]["note"] = "short sample; funding not charged on hourly session trades"

# ---------------------------------------------------------------- save
OUT.mkdir(exist_ok=True)
pd.to_pickle({"AI": AI, "HL": HL, "Y": Y}, OUT / "_signals.pkl")
cur = pd.DataFrame({k: v for k, v in CURVES.items() if k in ("E1_pair", "E3_gold", "E3_silver", "E5_gold", "E5_silver",
                                                              "hold_gold", "hold_silver", "mom_gold", "mom_silver", "E5C_gold", "E5C_silver")})
cur.resample("W").last().round(4).to_csv(OUT / "equity_weekly.csv")
(OUT / "results.json").write_text(json.dumps(R, indent=1, default=str))
for k, v in R.items():
    if k == "meta":
        continue
    if "strategy" in v:
        print(k, v["strategy"]["verdict"], v["strategy"]["total_return"], v["strategy"]["sharpe"])
    for m, x in v.items():
        if isinstance(x, dict) and "strategy" in x:
            print(k, m, x["strategy"]["verdict"], x["strategy"]["total_return"], x["strategy"]["sharpe"])
