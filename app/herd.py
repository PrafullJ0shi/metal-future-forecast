"""The herd method, ported from herd-of-top-traders for gold and silver. Pure functions, no I/O, standard library only.

Used by the live sweep (app/herd_live.py) and by the walk-forward tests (research/v4/), so a test and the live site run the same code.
Rules are fixed in research/v4/PREREGISTRATION.md. Paper / untested, not financial advice.

  tiers         verified, good, persistent  (assigned offline from each wallet's own metal fills, see research/v4/wallets.py)
  persistent    share of persistent holders on one side; 70% or more on one side with at least 3 holders is a herd lean
  entry_copy    two or more verified / good / persistent wallets opened the same side within 60 minutes and none the other
  score         eight inputs scaled to [-1, +1], equal weights, mean x 100
  label_step    BUY / SELL at +/-30 for 60 minutes, back to NEUTRAL only inside +/-15 (hysteresis: no flip-flop)
  make_plan     entry, stop (3 x ATR(1h), capped inside the liquidation distance), TP1 at 2R (half off, stop to entry), TP2 at 4R
  grade_plan    walks the plan over candles and returns the result in R
"""

from __future__ import annotations

import math
from typing import Optional, Sequence

LABEL = "paper / untested, not financial advice"
DUST = 100.0                    # a position under this many dollars counts as flat
SIZE_CAP = 500_000.0            # one wallet's size counts for at most this much in the size input
MIN_VOTERS = 3                  # fewest holders for a count input to exist
HERD_BAR = 0.70                 # persistent herd: this share or more on one side
ENTRY_WINDOW_MS = 60 * 60 * 1000
BUY, SELL = 30.0, -30.0         # meter thresholds
EXIT_BAND = 15.0                # leave a BUY / SELL only when the score is back inside this band
CONFIRM_MS = 60 * 60 * 1000     # a score must stay beyond +/-30 on one side this long before the label changes
MIN_INPUTS = 4                  # the meter needs this many of its eight inputs
STOP_ATR = 3.0
TP1_R, TP2_R = 2.0, 4.0
TIME_STOP_H = 48
COOLDOWN_H = 4
LIQ_CAP = 0.60                  # stop never farther than this share of the liquidation distance at 10x

INPUTS = ("count_all", "count_verified", "count_persistent", "size_capped", "fresh_entries", "trend_24h", "funding", "oi_flow")


def clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


# ---------------------------------------------------------------- lean and tiers
def side_stats(pos: dict[str, float], members: set[str] | Sequence[str]) -> dict:
    """Counts for one tier. pos maps wallet -> signed dollar position in this metal. Missing or under $100 is flat."""
    members = set(members)
    held = [pos[a] for a in members if a in pos and abs(pos[a]) >= DUST]
    nl = sum(1 for x in held if x > 0)
    ns = len(held) - nl
    lo = sum(x for x in held if x > 0)
    sh = -sum(x for x in held if x < 0)
    return {
        "long": nl, "short": ns, "voters": nl + ns, "flat": len(members) - nl - ns, "tier_total": len(members),
        "p_long": (nl / (nl + ns)) if nl + ns else None,
        "long_usd": round(lo), "short_usd": round(sh), "net_usd": round(lo - sh),
        "long_usd_capped": round(sum(min(x, SIZE_CAP) for x in held if x > 0)),
        "short_usd_capped": round(sum(min(-x, SIZE_CAP) for x in held if x < 0)),
    }


def herd_side(stats: dict, bar: float = HERD_BAR, min_voters: int = MIN_VOTERS) -> Optional[str]:
    """LONG or SHORT when the persistent holders are `bar` or more on one side, else None."""
    p = stats.get("p_long")
    if stats.get("voters", 0) < min_voters or p is None:
        return None
    if p >= bar:
        return "LONG"
    if p <= 1.0 - bar:
        return "SHORT"
    return None


def detect_entries(prev: dict[str, float], cur: dict[str, float], members: set[str]) -> list[dict]:
    """Wallets that went from flat (under $100) to a position of $100 or more between two reads."""
    out = []
    for a in members:
        if a not in cur or abs(cur[a]) < DUST:
            continue
        if a in prev and abs(prev[a]) >= DUST:
            continue
        if a not in prev:      # never read before: not an entry, we do not know it was flat
            continue
        out.append({"address": a, "side": "LONG" if cur[a] > 0 else "SHORT", "usd": round(abs(cur[a]))})
    return out


def entry_copy(entries: Sequence[dict], now_ms: int, window_ms: int = ENTRY_WINDOW_MS, latest_ms: int | None = None) -> dict:
    """entries: {address, side, t_ms}. Fires when two or more distinct wallets opened the same side inside one window
    and no wallet opened the other side inside it. `latest_ms` bounds how stale the newest entry may be (default: one window)."""
    horizon = now_ms - (latest_ms if latest_ms is not None else window_ms)
    recent = [e for e in entries if e["t_ms"] >= horizon]
    if not recent:
        return {"side": None, "n": 0, "entries": []}
    best = None
    for anchor in recent:                      # slide a window ending at each recent entry
        lo = anchor["t_ms"] - window_ms
        win = [e for e in entries if lo <= e["t_ms"] <= anchor["t_ms"]]
        by_side: dict[str, set[str]] = {"LONG": set(), "SHORT": set()}
        for e in win:
            by_side[e["side"]].add(e["address"])
        for side, other in (("LONG", "SHORT"), ("SHORT", "LONG")):
            if len(by_side[side]) >= 2 and not by_side[other]:
                cand = {"side": side, "n": len(by_side[side]), "entries": [e for e in win if e["side"] == side]}
                if best is None or cand["n"] > best["n"]:
                    best = cand
    return best or {"side": None, "n": 0, "entries": []}


# ---------------------------------------------------------------- the meter
def _lean(nl: int, ns: int) -> Optional[float]:
    return (2.0 * nl / (nl + ns) - 1.0) if nl + ns >= MIN_VOTERS else None


def meter_inputs(tiers: dict[str, dict], fresh: Sequence[dict], ret_24h: Optional[float], atr_frac_1h: Optional[float],
                 funding_annualised: Optional[float], oi_change_24h: Optional[float]) -> dict[str, Optional[float]]:
    """Each input in [-1, +1] (positive points long) or None when there is no data.

    tiers: output of side_stats for 'all', 'verified', 'persistent'. fresh: entries in the last 60 minutes.
    """
    a, v, p = tiers["all"], tiers["verified"], tiers["persistent"]
    lo, sh = a["long_usd_capped"], a["short_usd_capped"]
    nf_l = sum(1 for e in fresh if e["side"] == "LONG")
    nf_s = len(fresh) - nf_l
    z = None
    if ret_24h is not None and atr_frac_1h and atr_frac_1h > 0:
        z = ret_24h / (atr_frac_1h * math.sqrt(24.0))
    return {
        "count_all": _lean(a["long"], a["short"]),
        "count_verified": _lean(v["long"], v["short"]),
        "count_persistent": _lean(p["long"], p["short"]),
        "size_capped": ((lo - sh) / (lo + sh)) if lo + sh >= 50_000 else None,
        "fresh_entries": ((nf_l - nf_s) / (nf_l + nf_s)) if nf_l + nf_s >= 2 else None,
        "trend_24h": None if z is None else clip(z / 2.0),
        # crowded longs pay funding and tend to be squeezed: high funding points short (preregistered as contrarian)
        "funding": None if funding_annualised is None else -clip(funding_annualised / 0.30),
        # price and open interest rising together = new money behind the move (points with the move)
        "oi_flow": None if (oi_change_24h is None or ret_24h is None or ret_24h == 0)
        else clip(oi_change_24h / 0.10) * (1.0 if ret_24h > 0 else -1.0),
    }


def score(inputs: dict[str, Optional[float]]) -> Optional[float]:
    used = [v for v in inputs.values() if v is not None]
    if len(used) < MIN_INPUTS:
        return None
    return round(100.0 * sum(used) / len(used), 1)


def raw_label(s: Optional[float]) -> str:
    if s is None:
        return "NEUTRAL"
    return "BUY" if s >= BUY else "SELL" if s <= SELL else "NEUTRAL"


def fresh_state() -> dict:
    return {"label": "NEUTRAL", "since_ms": None, "pending": None, "pending_since_ms": None}


def label_step(state: Optional[dict], s: Optional[float], t_ms: int, enter: float = BUY, exit_: float = EXIT_BAND,
               confirm_ms: int = CONFIRM_MS) -> dict:
    """Advance the debounced label one reading. state['changed'] is True when the stable label changed on this read.

    enter  the score stays beyond +/-30 on the same side for at least 60 minutes of consecutive reads
    leave  only when the score is back inside +/-15, not when it dips under 30
    """
    st = dict(state or fresh_state())
    st["changed"] = False
    if s is None:
        return st
    want = "BUY" if s >= enter else "SELL" if s <= -enter else None
    if st["label"] == "NEUTRAL":
        if want is None:
            st["pending"] = None
            st["pending_since_ms"] = None
        else:
            if st.get("pending") != want:
                st["pending"], st["pending_since_ms"] = want, t_ms
            if t_ms - st["pending_since_ms"] >= confirm_ms:
                st.update(label=want, since_ms=t_ms, pending=None, pending_since_ms=None, changed=True)
    else:
        inside = (st["label"] == "BUY" and s < exit_) or (st["label"] == "SELL" and s > -exit_)
        if inside:
            st.update(label="NEUTRAL", since_ms=t_ms, pending=None, pending_since_ms=None, changed=True)
    return st


# ---------------------------------------------------------------- the plan
def liq_distance(max_leverage: float, leverage: float = 10.0) -> float:
    """Adverse move that liquidates an isolated position: 1/leverage minus the maintenance margin (half of 1/max)."""
    return 1.0 / leverage - 1.0 / (2.0 * max_leverage)


def stop_fraction(atr_1h: float, mark: float, max_leverage: float = 25.0) -> float:
    return min(STOP_ATR * atr_1h / mark, LIQ_CAP * liq_distance(max_leverage))


def make_plan(label: str, mark: float, atr_1h: float, max_leverage: float = 25.0, digits: int = 2) -> Optional[dict]:
    """Entry, stop, TP1 (2R, take half, stop to entry) and TP2 (4R) for a BUY or SELL label."""
    if label not in ("BUY", "SELL") or not mark or not atr_1h or atr_1h <= 0:
        return None
    d = 1 if label == "BUY" else -1
    sd = stop_fraction(atr_1h, mark, max_leverage)
    px = lambda k: round(mark * (1 + d * k * sd), digits)  # noqa: E731
    return {
        "side": "LONG" if d > 0 else "SHORT", "entry": round(mark, digits), "stop": round(mark * (1 - d * sd), digits),
        "tp1": px(TP1_R), "tp2": px(TP2_R), "stop_pct": round(100 * sd, 3), "r_pct": round(100 * sd, 3),
        "rule": ("Entry at the mark. Stop 3 x ATR(1h), capped inside the liquidation distance. Take half at TP1 (2R), "
                 "then move the stop to entry; the rest runs to TP2 (4R). Time stop 48 hours."),
    }


def grade_plan(side: str, entry: float, stop_frac: float, bars: Sequence[Sequence[float]], cost_frac: float = 0.0,
               funding_per_bar: Sequence[float] | None = None) -> dict:
    """Walk a plan over bars [(high, low, close), ...] that start AFTER the entry. Returns {R, exit, tp1, bars, complete}.

    One bar that touches both a stop and a target counts the stop first (the pessimistic order).
    cost_frac is the per-side cost as a fraction of price (taker fee + slippage), paid on the whole position going in and going out;
    funding_per_bar is the signed hourly funding rate for each bar (positive = longs pay), charged on the open share.
    """
    d = 1 if side == "LONG" else -1
    r = stop_frac * entry
    stop, tp1, tp2 = entry - d * r, entry + d * TP1_R * r, entry + d * TP2_R * r
    open_share, banked, stage = 1.0, 0.0, 0
    fund_r = 0.0
    n = len(bars)
    exit_px, why = None, None
    for k, (hi, lo, cl) in enumerate(bars):
        if funding_per_bar is not None and k < len(funding_per_bar):
            fund_r -= d * funding_per_bar[k] * open_share * entry / r
        hit_stop = (lo <= stop) if d > 0 else (hi >= stop)
        hit1 = (hi >= tp1) if d > 0 else (lo <= tp1)
        hit2 = (hi >= tp2) if d > 0 else (lo <= tp2)
        if hit_stop:
            banked += open_share * d * (stop - entry) / r
            exit_px, why, open_share = stop, ("breakeven stop" if stage == 1 else "stop"), 0.0
            break
        if stage == 0 and hit1:
            banked += 0.5 * TP1_R
            open_share, stage, stop = 0.5, 1, entry
            if hit2:
                banked += open_share * TP2_R
                exit_px, why, open_share = tp2, "TP2", 0.0
                break
            continue
        if stage == 1 and hit2:
            banked += open_share * TP2_R
            exit_px, why, open_share = tp2, "TP2", 0.0
            break
        if k + 1 >= TIME_STOP_H:
            banked += open_share * d * (cl - entry) / r
            exit_px, why, open_share = cl, "time stop", 0.0
            break
    complete = open_share == 0.0
    if not complete and n:   # still open: mark to the last close, flagged incomplete
        banked += open_share * d * (bars[-1][2] - entry) / r
    cost_r = 2.0 * cost_frac * entry / r   # one full position in and one full position out, each at the per-side cost
    return {"R": round(banked + fund_r - cost_r, 4), "gross_R": round(banked, 4), "exit": why, "tp1": stage == 1 or why == "TP2",
            "bars": min(n, k + 1) if n else 0, "complete": complete, "exit_px": exit_px}
