"""v4 daily models (rules: research/v4/PREREGISTRATION.md).

  M1  v3 LightGBM with and without the new outside-context features, yearly walk-forward 2016-2026 on GC=F and SI=F (long history).
  M2  Hyperliquid short sample, monthly walk-forward from 1 Jun 2026 with the herd inputs. Descriptive only.
Paper / untested, not financial advice."""
from __future__ import annotations
import json, sys
from pathlib import Path
import lightgbm as lgb
import numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "edge"))
from lib import atr14, block_boot_sharpe_diff, metrics, run_positions, verdict  # noqa: E402

DATA, RES = HERE / "data", HERE / "results"
COST = {"gold": 0.0011, "silver": 0.00029}
LGBM = dict(n_estimators=300, learning_rate=0.03, num_leaves=15, min_child_samples=50, subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=7, verbose=-1)
TEST_START = "2016-01-01"


def y(name):
    d = pd.read_csv(DATA / f"y_{name}_1d.csv", parse_dates=["date"], index_col="date")
    d.index = d.index.tz_localize(None) if d.index.tz is not None else d.index
    return d[["open", "high", "low", "close"]].dropna().astype(float)


def fred(sid):
    d = pd.read_csv(DATA / f"fred_{sid}.csv", index_col=0, parse_dates=True)
    return pd.to_numeric(d.iloc[:, 0], errors="coerce").dropna()


def mom(df, n=20):
    return np.sign(df["close"].pct_change(n)).replace(0, np.nan).ffill().fillna(0)


def baselines(df, cost, per_year, start, funding=None, n_mom=20):
    out, nets = {}, {}
    for name, pos in [("buy_and_hold", pd.Series(1.0, index=df.index)), ("flat", pd.Series(0.0, index=df.index)), (f"momentum_{n_mom}d", mom(df, n_mom))]:
        r = run_positions(df.loc[start:] if name == "buy_and_hold" else df, pos, cost, funding).loc[start:]
        out[name] = metrics(r["net"], per_year, r["pos"])
        nets[name] = r["net"]
    out["flat"]["sharpe"] = 0.0
    return out, nets


def judge(df, pos, cost, per_year, start, funding=None, base=None, n_mom=20):
    r = run_positions(df, pos, cost, funding).loc[start:]
    bm, bn = base or baselines(df, cost, per_year, start, funding, n_mom)
    m = metrics(r["net"], per_year, r["pos"])
    ci = block_boot_sharpe_diff(r["net"], bn["buy_and_hold"], per_year)
    m["sharpe_diff_vs_hold_ci95"] = ci
    m["verdict"] = verdict(m, bm, ci)
    return {"strategy": m, "baselines": bm}


def sig(p):
    return pd.Series(np.where(p >= 0.55, 1.0, np.where(p <= 0.45, -1.0, 0.0)), index=p.index)


def m1() -> dict:
    GC, SI = y("GCF"), y("SIF")
    idx = GC.index.intersection(SI.index)
    GC, SI = GC.loc[idx], SI.loc[idx]
    Y = {"gold": GC, "silver": SI}
    DXY = y("DXY")["close"].reindex(idx, method="ffill")
    TIP = y("TIP")["close"].reindex(idx, method="ffill")
    z20 = lambda x: x.pct_change(20) / x.pct_change(20).rolling(250, min_periods=120).std()  # noqa: E731
    macro = -z20(DXY) + z20(TIP)
    ratio = np.log(GC.close / SI.close)
    ratio_z = (ratio - ratio.rolling(250).mean()) / ratio.rolling(250).std()
    # new outside context, each value shifted one session so it is known before the decision bar
    real = fred("DFII10").reindex(idx, method="ffill").shift(1)
    usd = fred("DTWEXBGS").reindex(idx, method="ffill").shift(1)
    vix = y("VIX")["close"].reindex(idx, method="ffill")
    cu = y("HGF")["close"].reindex(idx, method="ffill")
    new = pd.DataFrame({"real_chg5": real.diff(5), "usd_chg5": usd.pct_change(5), "vix": vix, "vix_chg5": vix.pct_change(5), "cu_ret20": cu.pct_change(20)}, index=idx)
    CH = pd.read_parquet(HERE.parent / "edge" / "results" / "chronos_features.parquet")
    CHF = ["chr_med1", "chr_med5", "chr_spread5", "chr_pup5"]
    base = ["ret_1", "ret_3", "ret_5", "ret_10", "ret_20", "atr_pct", "c_sma20", "c_sma50", "c_sma200", "rsi14", "pos20", "ratio_z", "macro", *CHF, "metal_id"]
    plus = base + list(new.columns)
    panel = []
    for i, (metal, df) in enumerate(Y.items()):
        c = df.close
        f = pd.DataFrame(index=df.index)
        for n in (1, 3, 5, 10, 20):
            f[f"ret_{n}"] = c.pct_change(n)
        f["atr_pct"] = atr14(df) / c
        for n in (20, 50, 200):
            f[f"c_sma{n}"] = c / c.rolling(n, min_periods=n).mean() - 1
        d = c.diff()
        f["rsi14"] = 100 - 100 / (1 + d.clip(lower=0).rolling(14).mean() / (-d.clip(upper=0)).rolling(14).mean().replace(0, np.nan))
        hi, lo = df.high.rolling(20).max(), df.low.rolling(20).min()
        f["pos20"] = (c - lo) / (hi - lo)
        f["ratio_z"], f["macro"], f["metal_id"] = ratio_z, macro, i
        f = f.join(new)
        f["y"] = (c.shift(-5) > c).astype(float).where(c.shift(-5).notna())
        ch = CH[(CH.src == "yahoo") & (CH.metal == metal)].set_index("date")[CHF]
        f = f.join(ch)
        f["metal"] = metal
        panel.append(f.reset_index(names="date"))
    P = pd.concat(panel, ignore_index=True).dropna(subset=["c_sma200", "chr_med5", "real_chg5"]).sort_values("date").reset_index(drop=True)
    out = {"rows": int(len(P)), "last_row": str(P.date.max().date()), "variants": {}}
    for name, feats in (("v3_features", base), ("v3_plus_outside_context", plus)):
        P[name] = np.nan
        for yr in range(2016, 2027):
            s, e = pd.Timestamp(f"{yr}-01-01"), pd.Timestamp(f"{yr + 1}-01-01")
            tr = P[(P.date + pd.Timedelta(days=7) < s) & P.y.notna()]
            te = (P.date >= s) & (P.date < e)
            if te.sum() == 0:
                continue
            m = lgb.LGBMClassifier(**LGBM).fit(tr[feats], tr.y.astype(int))
            P.loc[te, name] = m.predict_proba(P.loc[te, feats])[:, 1]
        q = P[P[name].notna() & P.y.notna()]
        v = {"auc": round(float(roc_auc_score(q.y, q[name])), 4), "hit": round(float(((q[name] >= 0.5) == (q.y == 1)).mean()), 4), "rows": int(len(q)),
             "base_rate_up": round(float(q.y.mean()), 4)}
        for metal, df in Y.items():
            qq = P[P.metal == metal].set_index("date")
            pos = sig(qq[name]).where(qq[name].notna(), 0.0).reindex(df.index).fillna(0.0)
            v[metal] = judge(df, pos, COST[metal], 252, TEST_START)
        out["variants"][name] = v
    if hasattr(lgb, "LGBMClassifier"):
        m = lgb.LGBMClassifier(**LGBM).fit(P[P.y.notna()][plus], P[P.y.notna()].y.astype(int))
        imp = pd.Series(m.booster_.feature_importance("gain"), index=plus)
        out["feature_gain_share"] = (imp / imp.sum()).round(4).sort_values(ascending=False).to_dict()
    return out


def m2() -> dict:
    """Hyperliquid daily rows with herd inputs; monthly expanding walk-forward from 1 Jun 2026. Descriptive."""
    feats_in = ["in_count_all", "in_count_verified", "in_count_persistent", "in_size_capped", "in_fresh_entries", "in_trend_24h", "in_funding", "in_oi_flow", "score", "n_all", "n_per"]
    rows, daily = [], {}
    for i, metal in enumerate(("gold", "silver")):
        st = pd.read_parquet(RES / f"state_{metal}.parquet")
        st.index = pd.to_datetime(st.index, utc=True)
        # hourly bars for daily OHLC
        from research.v4.herd_backtest import load_bars
        b = load_bars(metal)
        d = b.resample("1D").agg({"o": "first", "hi": "max", "lo": "min", "c": "last", "funding": "sum"})
        d.index = d.index.tz_convert(None)
        df = d.rename(columns={"o": "open", "hi": "high", "lo": "low", "c": "close"})
        at23 = st[st.index.hour == 23].copy()
        at23.index = at23.index.tz_convert(None).normalize()
        f = at23[feats_in].copy()
        f["metal_id"] = i
        f["ret_1"] = df.close.pct_change()
        f["ret_5"] = df.close.pct_change(5)
        f["atr_pct"] = atr14(df) / df.close
        f["y"] = (df.close.shift(-1) > df.close).astype(float).where(df.close.shift(-1).notna())
        f["metal"] = metal
        rows.append(f.reset_index(names="date"))
        daily[metal] = df
    P = pd.concat(rows, ignore_index=True).sort_values("date").reset_index(drop=True)
    feats = feats_in + ["metal_id", "ret_1", "ret_5", "atr_pct"]
    params = dict(LGBM, n_estimators=200, num_leaves=7, min_child_samples=20)
    P["p_up"] = np.nan
    for m0 in pd.date_range("2026-06-01", "2026-11-01", freq="MS"):
        m1_ = m0 + pd.offsets.MonthBegin(1)
        tr = P[(P.date + pd.Timedelta(days=2) < m0) & P.y.notna()]
        te = (P.date >= m0) & (P.date < m1_)
        if te.sum() == 0 or len(tr) < 60:
            continue
        mod = lgb.LGBMClassifier(**params).fit(tr[feats], tr.y.astype(int))
        P.loc[te, "p_up"] = mod.predict_proba(P.loc[te, feats])[:, 1]
    out = {"note": "short sample, descriptive only; no 'beats' claim", "test_from": "2026-06-01", "rows_scored": int(P.p_up.notna().sum())}
    q = P[P.p_up.notna() & P.y.notna()]
    if len(q) > 30 and q.y.nunique() > 1:
        out["auc"] = round(float(roc_auc_score(q.y, q.p_up)), 4)
        out["hit"] = round(float(((q.p_up >= 0.5) == (q.y == 1)).mean()), 4)
        out["base_rate_up"] = round(float(q.y.mean()), 4)
    for metal, df in daily.items():
        qq = P[P.metal == metal].set_index("date")
        pos = sig(qq.p_up).where(qq.p_up.notna(), 0.0).reindex(df.index).fillna(0.0)
        j = judge(df, pos, COST[metal], 365, "2026-06-01", df.funding.shift(-1), None, 5)
        # The window was a falling market, so a plain short is the fair yardstick. Added after the first run and shown beside the locked baselines.
        sh = run_positions(df, pd.Series(-1.0, index=df.index), COST[metal], df.funding.shift(-1)).loc["2026-06-01":]
        j["baselines"]["always_short"] = metrics(sh["net"], 365, sh["pos"])
        pp = pos.loc["2026-06-01":]
        j["strategy"]["net_exposure"] = round(float(pp.mean()), 3)
        j["strategy"]["short_days_share"] = round(float((pp < 0).mean()), 3)
        j["strategy"]["verdict"] = "descriptive only (the locked rules allow no claim on this sample)"
        out[metal] = j
    return out


if __name__ == "__main__":
    which = sys.argv[1:] or ["m1", "m2"]
    res = {"label": "paper / untested, not financial advice"}
    if "m1" in which:
        res["M1"] = m1()
    if "m2" in which:
        res["M2"] = m2()
    RES.mkdir(exist_ok=True)
    (RES / "daily_models.json").write_text(json.dumps(res, indent=1, default=str))
    for k, v in res.items():
        if k == "M1":
            for n, x in v["variants"].items():
                for metal in ("gold", "silver"):
                    print(k, n, metal, x[metal]["strategy"]["verdict"], x[metal]["strategy"]["total_return"], x[metal]["strategy"]["sharpe"])
