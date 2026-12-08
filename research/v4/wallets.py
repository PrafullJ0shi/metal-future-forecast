"""v4 wallet screen: machine / bot / market-maker removal, good, verified and persistent tiers, point in time.

Rules are fixed in research/v4/PREREGISTRATION.md. Reads the tables written by build_panel.py.
  python -m research.v4.wallets tiers  <YYYY-MM-DD> ...      tiers at those dates (Mondays, 00:00 UTC)
"""
from __future__ import annotations
import datetime as dt, json, sys
from pathlib import Path
import duckdb, numpy as np, pandas as pd

DER = Path("/workspace/mff-v4/derived")
WINDOW_D, PERSIST_D = 60, 28
MAX_FPD, MAKER, BUY_BAND, SUB_SHARE, SLEEP_H, QUIET, GAP_CV, SIZE_REP = 100.0, 0.70, (0.40, 0.60), 0.50, 4, 0.02, 0.9, 0.35
MIN_FILLS_HUMAN, MIN_GAPS = 40, 30
CHURN_VOL, CHURN_EDGE = 1_000_000.0, 1e-4
MIN_BUCKETS, MIN_DAYS, ONE_HIT, MIN_VOL = 5, 3, 0.50, 100_000.0
VERIFIED_PNL, VERIFIED_GREEN = 10_000.0, 0.50
HH = [f"h{h:02d}" for h in range(24)]

_con = None


def con():
    global _con
    if _con is None:
        _con = duckdb.connect()
        _con.execute("pragma threads=6; pragma memory_limit='4GB'; set TimeZone='UTC'")
    return _con


def _glob(prefix: str) -> str:
    return str(DER / f"{prefix}_*.parquet")


def window_table(p: dt.date, days: int = WINDOW_D) -> pd.DataFrame:
    lo = p - dt.timedelta(days)
    hs = ",".join(f"sum({h}) {h}" for h in HH)
    q = f"""select address, count(*) cal_days, min(d) first_d, max(d) last_d, sum(n) n, sum(n_maker) n_maker, sum(n_buy) n_buy, sum(vol) vol, sum(net) net,
                   sum((n_close>0)::int) pnl_days, sum((n_close>0 and net>0)::int) green_days, sum(n_close) n_close,
                   {hs}, sum(gap_n) gap_n, sum(gap_sum) gap_sum, sum(gap_sq) gap_sq, sum(sub_n) sub_n
            from read_parquet('{_glob('wd')}', union_by_name=true) where d >= date '{lo}' and d < date '{p}' group by 1"""
    return con().execute(q).df()


def hour_table(p: dt.date, days: int = WINDOW_D) -> pd.DataFrame:
    lo = p - dt.timedelta(days)
    q = f"""select address, sum((net>0)::int) pos_hours, count(*) buckets, sum(greatest(net,0)) gross, max(net) best
            from read_parquet('{_glob('wh')}', union_by_name=true) where h >= timestamp '{lo}' and h < timestamp '{p}' group by 1"""
    return con().execute(q).df()


def size_repeat(p: dt.date, addrs: list[str], days: int = WINDOW_D) -> pd.Series:
    lo = p - dt.timedelta(days)
    c = con()
    c.register("cand", pd.DataFrame({"address": addrs}))
    q2 = f"""select address, max(c) mx, sum(c) tot from (
              select s.address, coin, size, sum(cnt) c from read_parquet('{_glob('sz')}', union_by_name=true) s join cand using (address)
              where d >= date '{lo}' and d < date '{p}' group by 1,2,3) group by 1"""
    d2 = c.execute(q2).df()
    return (d2.set_index("address")["mx"] / d2.set_index("address")["tot"])


def screen(p: dt.date, days: int = WINDOW_D) -> pd.DataFrame:
    """One row per wallet with fills in the window: machine reason (or None), good, verified, and the numbers behind them."""
    w = window_table(p, days)
    if w.empty:
        return w
    span = ((pd.to_datetime(w.last_d) - pd.to_datetime(w.first_d)).dt.days + 1).clip(lower=1)
    w["fpd"] = w.n / span
    w["maker"] = w.n_maker / w.n
    w["buy"] = w.n_buy / w.n
    h = w[HH].to_numpy(dtype=float)
    share = h / np.maximum(h.sum(1, keepdims=True), 1)
    quiet = (share < QUIET).astype(int)
    q2 = np.concatenate([quiet, quiet], axis=1)
    best = np.zeros(len(w), int)
    run = np.zeros(len(w), int)
    for k in range(48):
        run = np.where(q2[:, k] == 1, run + 1, 0)
        best = np.maximum(best, np.minimum(run, 24))
    w["sleep_h"] = best
    mean = w.gap_sum / w.gap_n.replace(0, np.nan)
    var = w.gap_sq / w.gap_n.replace(0, np.nan) - mean ** 2
    w["gap_cv"] = np.sqrt(var.clip(lower=0)) / mean
    w["sub_share"] = w.sub_n / w.gap_n.replace(0, np.nan)
    w["edge"] = w.net / w.vol.replace(0, np.nan)
    ht = hour_table(p, days).set_index("address")
    w = w.join(ht, on="address")
    w["one_hit"] = (w.best / w.gross.replace(0, np.nan)) >= ONE_HIT
    # cheap rules first so the size-repeat pass only touches plausible humans
    reason = pd.Series([None] * len(w), index=w.index, dtype=object)

    def mark(mask, text):
        m = mask & reason.isna()
        reason[m] = text

    mark(w.fpd > MAX_FPD, "fill rate > 100/day")
    enough = w.n >= MIN_FILLS_HUMAN
    mark(enough & (w.maker > MAKER) & (w.buy >= BUY_BAND[0]) & (w.buy <= BUY_BAND[1]), "two-sided quoting")
    mark(enough & (w.sub_share > SUB_SHARE), "sub-second fills")
    mark(enough & (w.sleep_h < SLEEP_H), "no sleep gap")
    mark(enough & (w.gap_n >= MIN_GAPS) & (w.gap_cv < GAP_CV), "metronome timing")
    mark((w.vol >= CHURN_VOL) & (w.edge < CHURN_EDGE), "near-zero edge churn")
    live = w.address[reason.isna() & enough & (w.net > 0)].tolist()
    if live:
        sr = size_repeat(p, live, days)
        w["size_rep"] = w.address.map(sr)
        mark(enough & (w.size_rep > SIZE_REP), "API-like sizes")
    else:
        w["size_rep"] = np.nan
    w["machine"] = reason
    ok = w.machine.isna() & (w.net > 0) & (w.buckets.fillna(0) >= MIN_BUCKETS) & (w.pnl_days >= MIN_DAYS) & (~w.one_hit.fillna(False)) & (w.vol >= MIN_VOL)
    w["good"] = ok
    w["verified"] = ok & (w.net >= VERIFIED_PNL) & ((w.green_days / w.pnl_days.replace(0, np.nan)) >= VERIFIED_GREEN)
    return w


def persistent(p: dt.date, now_screen: pd.DataFrame | None = None) -> pd.DataFrame:
    """Wallets good at P-28d whose net realised PnL since is above zero (3+ closing fills) and that are still not machine-flagged at P."""
    p0 = p - dt.timedelta(PERSIST_D)
    prev = screen(p0)
    pick = set(prev.address[prev.good])
    q = f"""select address, sum(net) net_since, sum(n_close) close_since from read_parquet('{_glob('wd')}', union_by_name=true)
            where d >= date '{p0}' and d < date '{p}' group by 1"""
    since = con().execute(q).df().set_index("address")
    now = now_screen if now_screen is not None else screen(p)
    still = set(now.address[now.machine.isna()])
    keep = [a for a in pick if a in since.index and since.loc[a, "net_since"] > 0 and since.loc[a, "close_since"] >= 3 and a in still]
    out = since.loc[keep].copy()
    out["picked_at"] = str(p0)
    return out.reset_index()


def tiers_at(p: dt.date) -> dict:
    s = screen(p)
    per = persistent(p, s)
    good = set(s.address[s.good])
    ver = set(s.address[s.verified])
    pers = set(per.address) & good
    return {"date": str(p), "good": good, "verified": ver, "persistent": pers, "screened": len(s),
            "machine": int(s.machine.notna().sum()), "machine_reasons": s.machine.value_counts().to_dict(), "table": s, "persist_table": per}


def mondays(a: dt.date, b: dt.date):
    d = a + dt.timedelta((7 - a.weekday()) % 7)
    while d <= b:
        yield d
        d += dt.timedelta(7)


if __name__ == "__main__":
    for d in sys.argv[2:]:
        t = tiers_at(dt.date.fromisoformat(d))
        print(d, {k: (len(v) if isinstance(v, set) else v) for k, v in t.items() if k not in ("table", "persist_table")})
