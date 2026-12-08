"""v4 panel builder: turns the raw gold and silver fills (Hydromancer Reservoir, CC BY 4.0) into small tables.

Input   FILLS/<venue>/<day>.parquet  (see fetch_fills.py; not in git, about 1.5 GB)
Output  DERIVED/*.parquet            (wallet-day, wallet-hour PnL, size repeats, position paths, entries, hourly bars, open interest)

All sums are additive over days, so a trailing window is a cheap group-by. Public data, read-only. Paper / untested."""
from __future__ import annotations
import sys, time
from pathlib import Path
import duckdb

WORK = Path("/workspace/mff-v4")
FILLS = WORK / "fills"
OUT = WORK / "derived"; OUT.mkdir(exist_ok=True)
METAL = "case when coin like '%GOLD%' then 'gold' else 'silver' end"
MACHINE_FPD = 400          # wallet-days with more fills than this skip the timing statistics (they are machines by the rate rule anyway)


def con():
    c = duckdb.connect(str(OUT / "work.duckdb"))
    c.execute("pragma threads=6; pragma memory_limit='5GB'; pragma temp_directory='/workspace/mff-v4/tmp'; set TimeZone='UTC'")
    return c


def month_files(month: str) -> list[str]:
    return sorted(str(p) for p in FILLS.glob(f"*/{month}-*.parquet"))


def build_wallet_day(c, months):
    """address x day: counts, volume, net realised PnL, hour-of-day histogram, gap statistics."""
    parts = []
    for m in months:
        files = month_files(m)
        if not files:
            continue
        dst = OUT / f"wd_{m}.parquet"
        if dst.exists():
            parts.append(dst); continue
        t = time.time()
        fl = ",".join(f"'{f}'" for f in files)
        c.execute(f"""
        create or replace temp table f as
        select address, coin, {METAL} as metal, epoch_ms(timestamp) as ms, timestamp::date as d, extract(hour from timestamp)::int as hh,
               price*size as usd, size, side, crossed, realized_pnl - fee as net, realized_pnl, fee
        from read_parquet([{fl}])""")
        c.execute(f"""
        create or replace temp table g as
        select address, d, ms, ms - lag(ms) over (partition by address, d order by ms) as gap
        from (select distinct address, d, ms from f where address in (select address from f group by 1, d having count(*) <= {MACHINE_FPD}))""")
        c.execute(f"""
        create or replace temp table gs as
        select address, d, count(gap) as gap_n, sum(gap) as gap_sum, sum(gap*gap::double) as gap_sq, sum((gap < 1000)::int) as sub_n
        from g where gap is not null group by 1, 2""")
        hist = ",".join(f"sum((hh={h})::int) as h{h:02d}" for h in range(24))
        c.execute(f"""
        copy (select a.address, a.d, a.n, a.n_maker, a.n_buy, a.vol, a.net, a.fees, a.n_close, {', '.join('a.h%02d' % h for h in range(24))},
                     coalesce(gs.gap_n,0) gap_n, coalesce(gs.gap_sum,0) gap_sum, coalesce(gs.gap_sq,0) gap_sq, coalesce(gs.sub_n,0) sub_n
              from (select address, d, count(*) n, sum((not crossed)::int) n_maker, sum((side='buy')::int) n_buy, sum(usd) vol, sum(net) net,
                           sum(fee) fees, sum((realized_pnl<>0)::int) n_close, {hist} from f group by 1,2) a
              left join gs using (address, d)) to '{dst}' (format parquet, compression zstd)""")
        parts.append(dst)
        print("wd", m, f"{time.time()-t:.0f}s", flush=True)
    return parts


def build_wallet_hour_pnl(c, months):
    for m in months:
        files = month_files(m)
        dst = OUT / f"wh_{m}.parquet"
        if not files or dst.exists():
            continue
        fl = ",".join(f"'{f}'" for f in files)
        c.execute(f"""copy (select address, date_trunc('hour', timestamp) h, sum(realized_pnl - fee) net, sum((realized_pnl<>0)::int) n_close
                       from read_parquet([{fl}]) group by 1,2 having abs(sum(realized_pnl)) > 0) to '{dst}' (format parquet, compression zstd)""")
        print("wh", m, flush=True)


def build_size_repeat(c, months):
    for m in months:
        files = month_files(m)
        dst = OUT / f"sz_{m}.parquet"
        if not files or dst.exists():
            continue
        fl = ",".join(f"'{f}'" for f in files)
        c.execute(f"""copy (select address, timestamp::date d, coin, size, count(*) cnt
                       from read_parquet([{fl}]) where address in (select address from read_parquet([{fl}]) group by 1 having count(*) <= {MACHINE_FPD*31})
                       group by 1,2,3,4) to '{dst}' (format parquet, compression zstd)""")
        print("sz", m, flush=True)


def build_bars_and_oi(c, months):
    """Hourly OHLCV from the xyz fills and open interest rebuilt from the fill stream (sum of long positions)."""
    for m in months:
        files = [f for f in month_files(m) if "/xyz/" in f]
        dst = OUT / f"bars_{m}.parquet"
        if not files or dst.exists():
            continue
        fl = ",".join(f"'{f}'" for f in files)
        c.execute(f"""
        copy (select coin, date_trunc('hour', timestamp) h, first(price order by timestamp) o, max(price) hi, min(price) lo, last(price order by timestamp) c,
                     sum(size) vol, sum(price*size) usd, count(*) n,
                     sum(greatest(case when side='buy' then start_position+size else start_position-size end, 0) - greatest(start_position, 0)) as d_oi_long,
                     sum(case when side='buy' then price*size else 0 end) buy_usd, sum(case when crossed and side='buy' then price*size else 0 end) taker_buy_usd,
                     sum(case when crossed and side='sell' then price*size else 0 end) taker_sell_usd
              from read_parquet([{fl}]) group by 1,2) to '{dst}' (format parquet, compression zstd)""")
        print("bars", m, flush=True)


def months_available():
    ms = sorted({p.stem[:7] for p in FILLS.glob("*/*.parquet")})
    return ms


if __name__ == "__main__":
    c = con()
    ms = months_available()
    if len(sys.argv) > 1:
        ms = [m for m in ms if m in sys.argv[1:]]
    print("months", ms, flush=True)
    build_bars_and_oi(c, ms)
    build_wallet_day(c, ms)
    build_wallet_hour_pnl(c, ms)
    build_size_repeat(c, ms)
    print("done")
