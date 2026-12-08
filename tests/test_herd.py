"""The herd method (app/herd.py): lean, 70% rule, entry-copy, meter, hysteresis, plan and grading."""
import math
import random

from app import herd as H

MIN = 60_000


def test_side_stats_counts_dust_as_flat():
    pos = {"a": 500_000.0, "b": -250_000.0, "c": 50.0, "d": 0.0}
    s = H.side_stats(pos, {"a", "b", "c", "d", "e"})
    assert (s["long"], s["short"], s["flat"], s["tier_total"]) == (1, 1, 3, 5)
    assert s["p_long"] == 0.5 and s["net_usd"] == 250_000


def test_size_cap_applies_per_wallet():
    s = H.side_stats({"a": 5_000_000.0, "b": -100_000.0}, {"a", "b"})
    assert s["long_usd_capped"] == 500_000 and s["short_usd_capped"] == 100_000


def test_persistent_herd_needs_three_voters_and_seventy_percent():
    mk = lambda nl, ns: H.side_stats({**{f"l{i}": 1e5 for i in range(nl)}, **{f"s{i}": -1e5 for i in range(ns)}}, {f"l{i}" for i in range(nl)} | {f"s{i}" for i in range(ns)})
    assert H.herd_side(mk(2, 0)) is None            # only 2 holders
    assert H.herd_side(mk(7, 3)) == "LONG"          # exactly 70%
    assert H.herd_side(mk(3, 7)) == "SHORT"
    assert H.herd_side(mk(13, 7)) is None           # 65%
    assert H.herd_side(mk(0, 0)) is None


def test_entry_copy_needs_two_same_side_and_none_opposite():
    t0 = 1_000_000_000
    e = lambda a, s, m: {"address": a, "side": s, "t_ms": t0 + m * MIN}
    assert H.entry_copy([e("a", "LONG", 0)], t0 + 10 * MIN)["side"] is None
    assert H.entry_copy([e("a", "LONG", 0), e("b", "LONG", 30)], t0 + 40 * MIN)["side"] == "LONG"
    assert H.entry_copy([e("a", "LONG", 0), e("a", "LONG", 30)], t0 + 40 * MIN)["side"] is None     # same wallet twice
    assert H.entry_copy([e("a", "LONG", 0), e("b", "LONG", 30), e("c", "SHORT", 35)], t0 + 40 * MIN)["side"] is None
    assert H.entry_copy([e("a", "LONG", 0), e("b", "LONG", 90)], t0 + 100 * MIN)["side"] is None    # 90 minutes apart
    assert H.entry_copy([e("a", "LONG", 0), e("b", "LONG", 30)], t0 + 400 * MIN)["side"] is None    # stale


def test_detect_entries_skips_wallets_never_read():
    prev = {"a": 0.0, "b": 5_000.0}
    cur = {"a": 20_000.0, "b": 6_000.0, "c": -9_000.0}
    got = {e["address"]: e["side"] for e in H.detect_entries(prev, cur, {"a", "b", "c"})}
    assert got == {"a": "LONG"}


def test_meter_inputs_and_score():
    st = {"all": {"long": 8, "short": 2, "long_usd_capped": 800_000, "short_usd_capped": 200_000},
          "verified": {"long": 2, "short": 0, "long_usd_capped": 0, "short_usd_capped": 0},
          "persistent": {"long": 6, "short": 4, "long_usd_capped": 0, "short_usd_capped": 0}}
    fresh = [{"side": "LONG"}, {"side": "LONG"}, {"side": "SHORT"}]
    inp = H.meter_inputs(st, fresh, 0.02, 0.004, 0.30, 0.05)
    assert math.isclose(inp["count_all"], 0.6) and inp["count_verified"] is None and math.isclose(inp["count_persistent"], 0.2)
    assert math.isclose(inp["size_capped"], 0.6) and math.isclose(inp["fresh_entries"], 1 / 3)
    assert math.isclose(inp["funding"], -1.0) and math.isclose(inp["oi_flow"], 0.5)
    assert 0 < inp["trend_24h"] <= 1
    assert H.score(inp) == round(100 * sum(v for v in inp.values() if v is not None) / 7, 1)
    assert H.score({k: None for k in H.INPUTS}) is None
    assert H.score({**{k: None for k in H.INPUTS}, "count_all": 1.0, "trend_24h": 1.0}) is None       # fewer than 4 inputs


def test_hysteresis_does_not_flip_flop():
    # a score hovering around -30 flips the raw label every read; the stable label enters after 60 minutes and leaves only inside +-15
    sc = [-31, -29, -32, -28, -33, -34, -35, -36, -37, -31, -29, -20, -16, -14]
    t = [i * 15 * MIN for i in range(len(sc))]
    raw = [H.raw_label(x) for x in sc]
    st, labels = None, []
    for x, ti in zip(sc, t):
        st = H.label_step(st, x, ti)
        labels.append(st["label"])
    assert sum(a != b for a, b in zip(raw, raw[1:])) == 5
    assert labels[:8] == ["NEUTRAL"] * 8 and labels[8:13] == ["SELL"] * 5 and labels[-1] == "NEUTRAL"
    assert sum(a != b for a, b in zip(labels, labels[1:])) == 2


def test_hysteresis_none_score_holds_state():
    st = H.label_step(None, 40, 0)
    st = H.label_step(st, 40, 60 * MIN)
    assert st["label"] == "BUY" and st["changed"]
    st = H.label_step(st, None, 120 * MIN)
    assert st["label"] == "BUY" and not st["changed"]


def test_plan_levels_and_stop_cap():
    p = H.make_plan("BUY", 3800.0, 12.0, 25.0)
    r = 3800 * p["stop_pct"] / 100
    assert p["side"] == "LONG" and abs((p["entry"] - p["stop"]) - r) < 0.6
    assert abs((p["tp1"] - p["entry"]) - 2 * r) < 1 and abs((p["tp2"] - p["entry"]) - 4 * r) < 1
    wide = H.make_plan("SELL", 100.0, 5.0, 25.0)          # 3 x ATR = 15% would exceed the cap
    assert wide["stop_pct"] == round(100 * 0.6 * (0.1 - 1 / 50), 3) and wide["tp1"] < wide["entry"] < wide["stop"]
    assert H.make_plan("NEUTRAL", 100.0, 1.0) is None and H.make_plan("BUY", 100.0, 0.0) is None


def test_grade_plan_ladder_and_breakeven():
    # long: TP1 hit, then price falls back to entry -> half banked at +2R, rest stopped at breakeven = +1R gross
    g = H.grade_plan("LONG", 100.0, 0.01, [(102.2, 100.5, 102.0), (102.0, 99.9, 100.0)])
    assert g["tp1"] and g["exit"] == "breakeven stop" and math.isclose(g["gross_R"], 1.0)
    # straight to the stop
    g = H.grade_plan("LONG", 100.0, 0.01, [(100.2, 98.9, 99.0)])
    assert g["exit"] == "stop" and math.isclose(g["gross_R"], -1.0)
    # one bar touching stop and target counts the stop first
    g = H.grade_plan("SHORT", 100.0, 0.01, [(101.5, 97.0, 100.0)])
    assert g["exit"] == "stop"
    # TP2 after TP1: 0.5 * 2R + 0.5 * 4R = 3R
    g = H.grade_plan("SHORT", 100.0, 0.01, [(100.1, 97.9, 98.0), (98.0, 95.9, 96.0)])
    assert g["exit"] == "TP2" and math.isclose(g["gross_R"], 3.0)
    # costs and funding in R
    g = H.grade_plan("LONG", 100.0, 0.01, [(104.5, 100.0, 104.0)], cost_frac=0.001, funding_per_bar=[0.0001])
    assert math.isclose(g["R"], 3.0 - 0.2 - 0.01, abs_tol=1e-3)
    # time stop
    bars = [(100.2, 99.8, 100.1)] * 60
    g = H.grade_plan("LONG", 100.0, 0.05, bars)
    assert g["exit"] == "time stop" and g["bars"] == 48


def test_random_votes_never_break_label_state_machine():
    rng = random.Random(1)
    st = None
    for i in range(500):
        st = H.label_step(st, rng.uniform(-80, 80), i * 15 * MIN)
        assert st["label"] in ("BUY", "SELL", "NEUTRAL")
