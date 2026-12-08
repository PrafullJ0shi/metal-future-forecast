"""Live herd reading for gold and silver: tiers, persistent share, entry-copy, the meter with hysteresis, trade plans, scorecard.

Runs inside the sweep after the crowd reading. All maths is in app/herd.py (shared with the walk-forward tests).
It must never stop a snapshot from publishing: the caller wraps it in try/except. Paper / untested, not financial advice.
"""

from __future__ import annotations

import json
import logging
import statistics
from typing import Any, Optional

from . import config
from . import herd as H
from .hl_client import account_value, extract_position

log = logging.getLogger("herd")
HOUR = 3_600_000
KEEP_ENTRIES_MS = 6 * HOUR
HISTORY_POINTS = 600           # about 25 days of hourly reads
CALLS_KEPT = 60


def load_wallets() -> dict[str, dict[str, bool]]:
    """address -> {'verified': bool, 'good': bool, 'persistent': bool}. Empty when the list has not been built."""
    try:
        d = json.loads(config.HERD_WALLETS_JSON.read_text())
    except (OSError, ValueError):
        return {}
    out = {}
    for w in d.get("wallets", []):
        out[w["a"].lower()] = {"verified": "v" in w.get("t", ""), "good": True, "persistent": "p" in w.get("t", "")}
    return out


def wallets_meta() -> dict[str, Any]:
    try:
        d = json.loads(config.HERD_WALLETS_JSON.read_text())
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if k != "wallets"}


def load_state() -> dict[str, Any]:
    try:
        return json.loads(config.HERD_STATE_JSON.read_text())
    except (OSError, ValueError):
        return {}


def write_state(state: dict[str, Any]) -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.HERD_STATE_JSON.write_text(json.dumps(state, separators=(",", ":")))


def _atr_1h(candles_1h: list[dict[str, Any]], now_ms: int, n: int = 14) -> Optional[float]:
    rows = sorted(((int(c["t"]), float(c["h"]), float(c["l"]), float(c["c"])) for c in candles_1h), key=lambda r: r[0])
    rows = [r for r in rows if r[0] + HOUR <= now_ms]       # closed bars only
    if len(rows) < n + 1:
        return None
    trs = []
    for i in range(1, len(rows)):
        _, h, lo, _ = rows[i]
        pc = rows[i - 1][3]
        trs.append(max(h - lo, abs(h - pc), abs(lo - pc)))
    atr = statistics.fmean(trs[:n])
    for tr in trs[n:]:
        atr = (atr * (n - 1) + tr) / n
    return atr


def _ret_24h(candles_1h: list[dict[str, Any]], mark: float, now_ms: int) -> Optional[float]:
    base = None
    for c in sorted(candles_1h, key=lambda c: int(c["t"])):
        if int(c["t"]) <= now_ms - 24 * HOUR:
            base = float(c["c"])
    return (mark / base - 1.0) if base and mark else None


def _oi_change_24h(history: list[dict[str, Any]], oi_now: Optional[float], now_ms: int) -> Optional[float]:
    if not oi_now or not history:
        return None
    from .tracking import ts_ms
    best = None
    for row in history:
        t = ts_ms(row.get("ts_utc"))
        if t is None or not row.get("oi"):
            continue
        if abs(t - (now_ms - 24 * HOUR)) <= 3 * HOUR and (best is None or abs(t - (now_ms - 24 * HOUR)) < best[0]):
            best = (abs(t - (now_ms - 24 * HOUR)), float(row["oi"]))
    return (oi_now / best[1] - 1.0) if best and best[1] > 0 else None


async def _poll_missing(client, addrs: list[str], dex: str) -> dict[str, dict[str, Any]]:
    import asyncio
    sem = asyncio.Semaphore(config.MAX_CONCURRENCY)

    async def one(a: str):
        async with sem:
            try:
                st = await client.clearinghouse_state(a, dex=dex)
            except Exception as exc:  # noqa: BLE001
                log.warning("herd clearinghouseState failed for %s: %s", a, exc)
                return a, None
        return a, {m: extract_position(st, spec["coin"]) | {"equity_dex": account_value(st)} for m, spec in config.METALS.items()}

    return {a: r for a, r in await asyncio.gather(*(one(a) for a in addrs)) if r is not None}


async def _entry_time(client, addr: str, coin: str, since_ms: int, now_ms: int) -> int:
    """Time of the fill that opened the position, or now when the fills call fails."""
    try:
        fills = await client.user_fills_by_time(addr, since_ms)
    except Exception:  # noqa: BLE001
        return now_ms
    opens = [int(f["time"]) for f in fills if f.get("coin") == coin and str(f.get("dir", "")).startswith("Open")
             and abs(float(f.get("startPosition") or 0)) * float(f.get("px") or 0) < H.DUST]
    return min(opens) if opens else now_ms


def _grade_open_calls(calls: list[dict[str, Any]], candles_15m: dict[str, list], now_ms: int) -> None:
    for c in calls:
        if c.get("status") != "open":
            continue
        rows = sorted(((int(x["t"]), float(x["h"]), float(x["l"]), float(x["c"])) for x in candles_15m.get(c["metal"], [])), key=lambda r: r[0])
        rows = [r for r in rows if r[0] >= c["t_ms"] and r[0] + 900_000 <= now_ms]
        if not rows:
            continue
        cost = config.METALS[c["metal"]]["taker_fee"] + 0.0002
        g = H.grade_plan(c["side"], c["entry"], c["stop_pct"] / 100.0, [(h, lo, cl) for _, h, lo, cl in rows], cost, bars_per_hour=4)
        c["tp1_hit"] = bool(g["tp1"])
        if g["complete"]:
            c.update(status="closed", R=g["R"], exit=g["exit"], closed_ms=rows[min(g["bars"], len(rows)) - 1][0] + 900_000)
        else:
            c["open_R"] = g["R"]


async def run_herd(client, *, accounts: list[dict[str, Any]], ctxs: dict[str, Any], markets: dict[str, dict[str, Any]],
                   summaries: dict[str, dict[str, Any]], histories: dict[str, list], now_ms: int) -> Optional[dict[str, Any]]:
    wallets = load_wallets()
    if not wallets:
        log.info("No herd wallet list yet; skipping the herd reading.")
        return None
    state = load_state()
    prev_pos = state.get("pos") or {}                      # metal -> address -> signed dollars
    first_run = not prev_pos
    have = {a["address"]: a for a in accounts}
    todo = [a for a in wallets if a not in have]
    polled = await _poll_missing(client, todo, "xyz")
    log.info("Herd: %s wallets listed, %s read in the crowd pass, %s read now", len(wallets), len(wallets) - len(todo), len(polled))

    cur_pos: dict[str, dict[str, float]] = {m: {} for m in config.METALS}
    detail: dict[str, dict[str, dict[str, Any]]] = {m: {} for m in config.METALS}
    for a in wallets:
        src = None
        if a in have and not have[a].get("poll_error"):
            src = {m: have[a]["positions"].get(m) or {} for m in config.METALS}
        elif a in polled:
            src = polled[a]
        if src is None:
            continue
        for m in config.METALS:
            p = src[m]
            mark = summaries[m].get("mark") or 0.0
            cur_pos[m][a] = float(p.get("szi") or 0.0) * mark
            if p.get("szi"):
                detail[m][a] = {"entry": p.get("entry"), "lev": p.get("leverage"), "liq": p.get("liquidation_px"), "upnl": p.get("unrealized_pnl")}

    tier_sets = {
        "all": set(wallets),
        "verified": {a for a, t in wallets.items() if t["verified"]},
        "persistent": {a for a, t in wallets.items() if t["persistent"]},
    }
    entries = [e for e in (state.get("entries") or []) if now_ms - e["t_ms"] <= KEEP_ENTRIES_MS]
    seen = {(e["address"], e["metal"], e["t_ms"]) for e in entries}
    prev_ms = int(state.get("pos_ms") or (now_ms - HOUR))
    out: dict[str, Any] = {"label": H.LABEL, "built_ms": now_ms, "wallets": {"listed": len(wallets), "read": sum(len(v) for v in cur_pos.values()) // max(1, len(config.METALS)),
                           "verified": len(tier_sets["verified"]), "persistent": len(tier_sets["persistent"]), **wallets_meta()}, "metals": {}}
    calls = state.get("calls") or []
    new_state: dict[str, Any] = {"pos": {m: {a: round(v, 2) for a, v in cur_pos[m].items()} for m in cur_pos}, "pos_ms": now_ms,
                                 "label": state.get("label") or {}, "history": state.get("history") or {}, "calls": calls}
    candles_15m = {m: markets[m].get("candles_15m") or [] for m in config.METALS}

    for m, spec in config.METALS.items():
        mk = markets[m]
        sm = summaries[m]
        mark = sm.get("mark")
        pos = cur_pos[m]
        if not first_run:
            for e in H.detect_entries(prev_pos.get(m) or {}, pos, tier_sets["all"]):
                t = await _entry_time(client, e["address"], spec["coin"], prev_ms - 5 * 60_000, now_ms)
                key = (e["address"], m, t)
                if key not in seen:
                    entries.append({"address": e["address"], "metal": m, "side": e["side"], "usd": e["usd"], "t_ms": t})
                    seen.add(key)
        me = [e for e in entries if e["metal"] == m]
        fresh = [e for e in me if now_ms - e["t_ms"] <= H.ENTRY_WINDOW_MS]
        stats = {k: H.side_stats(pos, v) for k, v in tier_sets.items()}
        atr = _atr_1h(mk.get("candles_1h") or [], now_ms)
        ret24 = _ret_24h(mk.get("candles_1h") or [], mark or 0.0, now_ms)
        fa = (sm.get("funding_24h_avg") * 24 * 365) if sm.get("funding_24h_avg") is not None else sm.get("funding_annualised")
        inputs = H.meter_inputs(stats, fresh, ret24, (atr / mark) if (atr and mark) else None, fa, _oi_change_24h(histories.get(m) or [], sm.get("open_interest"), now_ms))
        sc = H.score(inputs)
        lab = H.label_step((new_state["label"] or {}).get(m), sc, now_ms)
        new_state["label"][m] = {k: v for k, v in lab.items() if k != "changed"}
        if lab["changed"] and lab["label"] in ("BUY", "SELL") and atr and mark:
            plan = H.make_plan(lab["label"], mark, atr, float(spec_max_lev(ctxs, spec)), digits=3 if mark < 100 else 2)
            if plan:
                calls.append({"metal": m, "side": plan["side"], "t_ms": now_ms, "entry": plan["entry"], "stop": plan["stop"], "tp1": plan["tp1"], "tp2": plan["tp2"],
                              "stop_pct": plan["stop_pct"], "score": sc, "status": "open"})
        hist = new_state["history"].setdefault(m, [])
        hist.append([now_ms, sc, lab["label"], mark])
        del hist[:-HISTORY_POINTS]
        ec = H.entry_copy(me, now_ms, latest_ms=2 * HOUR)
        persistent_side = H.herd_side(stats["persistent"])
        open_call = next((c for c in reversed(calls) if c["metal"] == m and c["status"] == "open"), None)
        out["metals"][m] = {
            "metal": m, "coin": spec["coin"], "mark": mark, "score": sc, "label": lab["label"], "raw_label": H.raw_label(sc),
            "since_ms": (new_state["label"][m] or {}).get("since_ms"), "pending": lab.get("pending"), "pending_since_ms": lab.get("pending_since_ms"),
            "inputs": {k: (None if v is None else round(v, 3)) for k, v in inputs.items()},
            "tiers": stats, "persistent_side": persistent_side,
            "entry_copy": {"side": ec["side"], "n": ec["n"], "entries": [{"side": e["side"], "usd": e["usd"], "t_ms": e["t_ms"], "who": e["address"][:6] + "…" + e["address"][-4:]} for e in ec["entries"]][:6]},
            "fresh_entries": [{"side": e["side"], "usd": e["usd"], "t_ms": e["t_ms"], "who": e["address"][:6] + "…" + e["address"][-4:]} for e in sorted(fresh, key=lambda e: -e["t_ms"])][:8],
            "atr_1h": atr, "ret_24h": ret24,
            "plan": open_call if lab["label"] in ("BUY", "SELL") else None,
            "history": new_state["history"][m][-240:],
        }
    # grade first so a call logged this sweep stays open until its first bar closes
    _grade_open_calls(calls, candles_15m, now_ms)
    del calls[:-CALLS_KEPT]
    for m in config.METALS:
        out["metals"][m]["plan"] = next((c for c in reversed(calls) if c["metal"] == m and c["status"] == "open"), None) if out["metals"][m]["label"] in ("BUY", "SELL") else None
    closed = [c for c in calls if c["status"] == "closed"]
    out["scorecard"] = {"calls": len(calls), "closed": len(closed), "open": sum(1 for c in calls if c["status"] == "open"),
                        "mean_R": round(statistics.fmean(c["R"] for c in closed), 3) if closed else None,
                        "recent": [c for c in reversed(calls)][:12], "note": "Every BUY or SELL label is logged with its plan and graded on 15-minute candles. Paper / untested."}
    new_state["entries"] = entries
    write_state(new_state)
    return out


def spec_max_lev(ctxs: dict[str, Any], spec: dict[str, Any]) -> float:
    try:
        from .hl_client import ctx_from_ctxs
        return float((ctx_from_ctxs(ctxs.get(spec["dex"] or ""), spec["coin"]) or {}).get("maxLeverage") or 25.0)
    except Exception:  # noqa: BLE001
        return 25.0
