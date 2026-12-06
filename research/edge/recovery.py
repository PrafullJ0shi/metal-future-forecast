"""Recovery-rule simulation on hourly bars with backtesting.py (kernc/backtesting.py, AGPL-3.0).

His rules: risk $25 per trade, stop 1.5 x daily ATR14, half off at T1 = +1 ATR then the stop on the rest
moves to entry, rest targets T2 = +3 ATR. Flat by night: entry at the 04:00 UTC open (first bar at or after
03:30 UTC = 09:00 IST), anything still open closes at the 17:00 UTC open (before 17:30 UTC = 23:00 IST).
The daily signal used on UTC day D is the one decided at the last daily close before D.
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from backtesting import Strategy
from backtesting.lib import FractionalBacktest

warnings.filterwarnings("ignore")
RISK, STOP, T1, T2, START = 25.0, 1.5, 1.0, 3.0, 1000.0
ENTRY_HOUR, EXIT_HOUR = 3, 16           # decide on these bars; orders fill at the next bar's open (04:00 / 17:00 UTC)
FU = 1e-6


class Recovery(Strategy):
    half = True

    def init(self):
        self.legs, self.moved, self.day = 0, False, None

    def next(self):
        h = int(self.data.Hour[-1])
        day = self.data.index[-1].date()
        if self.trades:
            first_day = self.data.index[min(t.entry_bar for t in self.trades)].date()
            if h >= EXIT_HOUR or day != first_day:
                for t in self.trades:
                    t.close()
            elif self.half and self.legs == 2 and len(self.trades) == 1 and not self.moved:
                self.trades[0].sl = self.trades[0].entry_price
                self.moved = True
            return
        if self.orders or h != ENTRY_HOUR or self.day == day:
            return
        s, ap, c = self.data.Sig[-1], self.data.ATRp[-1], self.data.Close[-1]
        if s == 0 or not np.isfinite(ap) or ap <= 0:
            return
        a = ap * c                      # ATR in the engine's (scaled) price units
        size = int(RISK / (STOP * a))   # engine size x scaled price move = dollars
        if size < 2:
            return
        d = 1 if s > 0 else -1
        sl = c - d * STOP * a
        go = self.buy if d > 0 else self.sell
        self.moved, self.day = False, day
        if self.half:
            go(size=size // 2, sl=sl, tp=c + d * T1 * a)
            go(size=size - size // 2, sl=sl, tp=c + d * T2 * a)
            self.legs = 2
        else:
            go(size=size, sl=sl, tp=c + d * T2 * a)
            self.legs = 1


def simulate(h1: pd.DataFrame, daily: pd.DataFrame, sig: pd.Series, cost: float, half: bool = True, seed: int = 11) -> dict:
    """h1: hourly OHLC (UTC index); daily: daily OHLC (naive dates = signal dates); sig: +1/-1/0 per daily row."""
    from lib import atr14
    atr = atr14(daily)
    dd = pd.DataFrame({"Sig": sig.reindex(daily.index).fillna(0), "ATRp": atr / daily["close"]})
    dd.index = pd.to_datetime(dd.index).tz_localize(None)
    # value known for UTC day D = last daily row strictly before D
    key = h1.index.tz_convert("UTC").tz_localize(None).normalize()
    m = dd.shift(0).reindex(pd.date_range(dd.index.min(), key.max() + pd.Timedelta(days=1)), method="ffill").shift(1)
    data = pd.DataFrame({"Open": h1["open"].values, "High": h1["high"].values, "Low": h1["low"].values, "Close": h1["close"].values,
                         "Volume": 0.0, "Sig": m["Sig"].reindex(key).values, "ATRp": m["ATRp"].reindex(key).values,
                         "Hour": h1.index.tz_convert("UTC").hour}, index=h1.index.tz_convert("UTC").tz_localize(None))
    data = data.dropna(subset=["ATRp"])
    bt = FractionalBacktest(data, Recovery, cash=START, commission=cost, margin=0.05, trade_on_close=False, hedging=False,
                            exclusive_orders=False, finalize_trades=True, fractional_unit=FU)
    r = bt.run(half=half)
    tr = r["_trades"]
    eq = r["_equity_curve"]["Equity"]
    if tr.empty:
        return {"trades": 0}
    g = tr.groupby("EntryTime").agg(pnl=("PnL", "sum"))
    R = (g["pnl"] / RISK).values
    rng = np.random.default_rng(seed)
    bs = rng.choice(R, size=(2000, len(R)), replace=True).mean(1)
    return {"from": str(data.index[0].date()), "to": str(data.index[-1].date()), "trades": int(len(R)),
            "win_rate": round(float((R > 0).mean()), 3), "expectancy_R": round(float(R.mean()), 3),
            "expectancy_R_ci95": [round(float(np.percentile(bs, 2.5)), 3), round(float(np.percentile(bs, 97.5)), 3)],
            "total_R": round(float(R.sum()), 2), "pnl_usd": round(float(g["pnl"].sum()), 2),
            "max_dd": round(float((eq / eq.cummax() - 1).min()), 4), "final_equity": round(float(eq.iloc[-1]), 2)}
