"""Weekly point-in-time tiers (every Monday 00:00 UTC) and the position / entry tables for the wallets that ever held a tier.

  python -m research.v4.build_tiers
Writes DERIVED/tiers_weekly.parquet, DERIVED/pos_hourly.parquet, DERIVED/entries.parquet and research/v4/data/tiers_summary.json."""
from __future__ import annotations
import datetime as dt, json
from pathlib import Path
import duckdb, pandas as pd

from research.v4 import wallets as W
from research.v4.build_panel import FILLS

DER = W.DER
HERE = Path(__file__).resolve().parent


def build_tiers(first=dt.date(2026, 3, 2), last=dt.date(2026, 11, 16)) -> pd.DataFrame:
    rows, summ = [], []
    for p in W.mondays(first, last):
        t = W.tiers_at(p)
        for a in t["good"]:
            rows.append((str(p), a, a in t["verified"], a in t["persistent"]))
        summ.append({"date": str(p), "screened": t["screened"], "machine": t["machine"], "good": len(t["good"]), "verified": len(t["verified"]),
                     "persistent": len(t["persistent"]), "reasons": t["machine_reasons"]})
        print(p, summ[-1]["good"], summ[-1]["verified"], summ[-1]["persistent"], "machine", summ[-1]["machine"], flush=True)
    df = pd.DataFrame(rows, columns=["date", "address", "verified", "persistent"])
    df.to_parquet(DER / "tiers_weekly.parquet")
    (HERE / "data" / "tiers_summary.json").write_text(json.dumps(summ, indent=1))
    return df


def build_positions(tiers: pd.DataFrame) -> None:
    c = duckdb.connect()
    c.execute("pragma threads=6; pragma memory_limit='5GB'; set TimeZone='UTC'")
    c.register("u", pd.DataFrame({"address": sorted(tiers.address.unique())}))
    files = ",".join(f"'{p}'" for p in sorted(str(p) for p in (FILLS / "xyz").glob("*.parquet")))
    c.execute(f"""
      create temp view fx as select address, case when coin like '%GOLD%' then 'gold' else 'silver' end metal, timestamp, price, size, side, start_position,
             case when side='buy' then size else -size end signed
      from read_parquet([{files}]) where address in (select address from u)""")
    c.execute(f"""copy (select address, metal, date_trunc('hour', timestamp) h, arg_min(start_position, timestamp) first_start, sum(signed) net, count(*) n
                         from fx group by 1,2,3) to '{DER}/pos_hourly.parquet' (format parquet, compression zstd)""")
    c.execute(f"""copy (select address, metal, timestamp, case when side='buy' then 'LONG' else 'SHORT' end side, price*abs(start_position+signed) usd
                         from fx where abs(start_position)*price < 100 and abs(start_position+signed)*price >= 100) to '{DER}/entries.parquet' (format parquet, compression zstd)""")
    print("positions and entries written", flush=True)


if __name__ == "__main__":
    t = build_tiers()
    build_positions(t)
