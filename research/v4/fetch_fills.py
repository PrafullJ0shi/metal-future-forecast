"""Pull every gold and silver perp fill (with wallet address) from the Hydromancer Reservoir archive (CC BY 4.0).
Reads only the rows for the metal coins, one parquet file per venue per day, saved as slim float parquet.
Usage: python fetch_fills.py START END [workers]   (dates inclusive, YYYY-MM-DD)"""
from __future__ import annotations
import sys, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pyarrow as pa, pyarrow.parquet as pq
from huggingface_hub import HfFileSystem

OUT = Path(__file__).resolve().parent / "fills"
REPO = "datasets/Hydromancer/hyperliquid-reservoir/fills_perp"
COINS = {"xyz": ["xyz:GOLD", "xyz:SILVER"], "flx": ["flx:GOLD", "flx:SILVER"], "km": ["km:GOLD", "km:SILVER"],
         "cash": ["cash:GOLD", "cash:SILVER"], "hyna": ["hyna:GOLD", "hyna:SILVER"], "io": ["io:GOLD"],
         "vntl": ["vntl:GOLDJM", "vntl:SILVERJM"], "mkts": ["mkts:GOLD", "mkts:SILVER"]}
COLS = ["coin", "price", "size", "side", "timestamp", "direction", "realized_pnl", "fee", "address", "crossed",
        "start_position", "is_liquidation", "twap_id"]
FLOATS = ["price", "size", "realized_pnl", "fee", "start_position"]


def one(task):
    dex, day = task
    dst = OUT / dex / f"{day}.parquet"
    if dst.exists():
        return task, "have"
    dst.parent.mkdir(parents=True, exist_ok=True)
    fs = HfFileSystem()
    p = f"{REPO}/{dex}/fills_perp_{dex}_{day}.parquet"
    for attempt in range(5):
        try:
            if not fs.exists(p):
                dst.with_suffix(".none").write_text("")
                return task, "none"
            tb = pq.read_table(fs.open(p, "rb", block_size=16 * 1024 * 1024), columns=COLS, filters=[("coin", "in", COINS[dex])])
            for c in FLOATS:
                tb = tb.set_column(tb.schema.get_field_index(c), c, tb[c].cast(pa.float64()))
            pq.write_table(tb, str(dst) + ".tmp", compression="zstd")
            Path(str(dst) + ".tmp").rename(dst)
            return task, tb.num_rows
        except Exception as e:  # noqa: BLE001
            time.sleep(3 * (attempt + 1)); err = repr(e)
    return task, "ERR " + err


def main():
    a, b = (dt.date.fromisoformat(x) for x in sys.argv[1:3])
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 4
    days = [(a + dt.timedelta(d)).isoformat() for d in range((b - a).days + 1)]
    tasks = [("xyz", d) for d in days] + [(dx, d) for dx in COINS if dx != "xyz" for d in days]
    # flx, km, vntl stop in June 2026 and io, mkts never had metal fills: skip them after 30 Jun
    tasks = [t for t in tasks if (t[1] <= '2026-06-30' or t[0] in ('xyz', 'cash', 'hyna'))]
    tasks = [t for t in tasks if not (OUT / t[0] / f"{t[1]}.parquet").exists() and not (OUT / t[0] / f"{t[1]}.none").exists()]
    print(len(tasks), "files to fetch", flush=True)
    t0 = time.time(); n = 0
    with ThreadPoolExecutor(workers) as ex:
        for task, r in ex.map(one, tasks):
            n += 1
            if n % 20 == 0 or (isinstance(r, str) and r.startswith("ERR")):
                print(n, task, r, f"{time.time() - t0:.0f}s", flush=True)
    print("done", f"{time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
