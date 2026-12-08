# Preregistration: v4 (herd method for metals, more data, more wallets)

Written and committed **before** any v4 strategy result was computed. Nothing below changes after results are seen;
any later change is logged at the bottom with a date and a reason.

Locked: 8 Dec 2026, evening IST. Paper / untested, not financial advice; read-only public data. Hyperliquid is only read, never traded.

## Questions

1. Does the herd method from `herd-of-top-traders` (verified / good tiers, persistent-herd share with the 70% rule, entry-copy
   detection, an eight-input meter with hysteresis, an automatic trade plan) produce trades in `xyz:GOLD` and `xyz:SILVER` that
   beat random entries, a trend-only meter and buy-and-hold **after costs**, out of sample?
2. Does adding free outside context (real yield, dollar, VIX, copper, gold/silver ratio) to the v3 LightGBM model beat the baselines?
3. How many real, profitable, non-market-maker gold and silver traders can be found from a full year of fills, and how does that
   change the cohort the site reads?

## Data (every source disclosed)

| ID | Source | What | Span |
| :--- | :--- | :--- | :--- |
| F1 | Hydromancer Reservoir (Hugging Face, CC BY 4.0) `fills_perp` | every fill with wallet address in `xyz:GOLD`, `xyz:SILVER`, and the delisted HIP-3 metal markets `flx`, `km`, `cash`, `hyna`, `io`, `vntl`, `mkts` | 18 Nov 2025 to 17 Nov 2026 |
| H1 | Hyperliquid public info API | candles (1d, 4h, 1h), hourly funding, asset contexts for `xyz:*`, `PAXG` and the delisted venues; clearinghouse state per wallet | listing to 8 Dec 2026 |
| O1 | Ironflow `hyperliquid-open-interest` (Hugging Face, CC BY-NC 4.0, hourly, to 31 Jul 2026) | open interest for `xyz:GOLD`, `xyz:SILVER` (from 29 Apr 2026) and `PAXG` | used to check the open interest rebuilt from F1 |
| Y1 | Yahoo Finance | `GC=F`, `SI=F`, `HG=F`, `DX-Y.NYB`, `^TNX`, `TIP`, `^VIX`, `GLD`, `SLV`, `GDX` daily | 2000 to 8 Dec 2026 |
| R1 | FRED (St. Louis Fed, no key) | `DFII10` 10-year real yield, `DTWEXBGS` broad dollar index, `T10YIE` 10-year breakeven | daily |
| W1 | `herd-of-top-traders` fastscan table (read only) | machine-flag reasons per wallet, used only to **remove** wallets from the live list | snapshot 8 Dec 2026 |

Open interest history for Hyperliquid metals is not published as an API series. It is rebuilt from F1 as the sum of all long
positions (sum of `max(position,0)` after each fill) and checked against O1 where both exist. The check is reported.
Hourly bars are built from F1 prices (every trade), so the bar a signal acts on is the venue's own price.

## Sample and timing

- Warm-up: 22 Dec 2025 (gold listing) to 31 Mar 2026. **Test period: 1 Apr 2026 00:00 UTC to 17 Nov 2026 23:00 UTC**, hourly bars
  (about 5,700 hours, 7.5 months). It is one regime (gold fell about 15% from its start of the sample). Every number from it is "short sample".
- A reading at hour `t` uses only data through the close of bar `t`. A trade enters at the **open of bar t+1**.
- Wallet tiers are re-assigned every **Monday 00:00 UTC** from fills before that moment only (walk-forward). No parameter is fitted on the test period.

## Costs (every strategy)

Per side: taker fee + 2 bp slippage. Gold 0.09% + 0.02% = **11 bp**; silver 0.009% + 0.02% = **2.9 bp**. Charged on the whole position going in and
on the whole position coming out (take-profit legs are charged as taker too: the conservative case). Funding: the actual hourly rate from H1, charged
every bar the position is open (positive rate: longs pay). Unit notional; results in R (R = distance from entry to stop) and in percent of price.

## Wallet rules (applied at each Monday refresh P, window W = the 60 days before P, on every metal fill across all venues in F1)

**Machine / bot / market-maker (any one removes a wallet from every tier):**
1. more than 100 fills per day on average over W;
2. two-sided quoting: maker share above 0.70 with buy share between 0.40 and 0.60 (needs 40 fills);
3. sub-second pattern: more than 50% of within-day gaps between distinct fill times under 1 second;
4. no sleep gap: fewer than 4 "quiet" hours of the day (an hour holding under 2% of the fills; needs 40 fills);
5. metronome timing: coefficient of variation of within-day gaps under 0.9 (needs 30 gaps);
6. API-like sizes: more than 35% of fills with the identical (coin, size);
7. churn: metal volume of at least $1M with net realised edge under 1 bp per dollar traded.

Gap statistics are summed from per-day statistics (gaps that cross midnight are dropped); this is an approximation of the herd test and is stated as such.

**Good:** passes all seven rules above and: net realised PnL (realised minus fees) over W is positive; at least 5 hourly buckets with closing PnL;
at least 3 active days; best single hour under 50% of gross profit; metal volume in W of at least $100,000 (an equity proxy, because account
equity is not point-in-time in the archive).

**Verified:** good, and net PnL over W of at least $10,000, and at least half of the active days green. Live only: not flagged as machine by W1
and equity of at least $10,000 (checked with `clearinghouseState`; this live-only part cannot be tested in the backtest and is reported as such).

**Persistent:** a wallet that was good or verified at P minus 28 days (screen on the 60 days before that) **and** has net realised PnL above zero
over the 28 days since, with at least 3 closing fills in that stretch, **and** is still not machine-flagged at P. This is the herd project's
"kept making money after it was picked" idea at a 28-day horizon.

Wallet counts (found, kept, added, removed against the v3 cohort of 508) are reported as plain counts. The cohort is not picked by looking at test-period returns.

## The meter (fixed; ported from `herd-of-top-traders`, code in `app/herd.py`)

Eight inputs, each scaled to [-1, +1] (positive = long), equal weights, score = 100 x mean of the inputs that have data (needs 4 of 8):

| Input | Definition |
| :--- | :--- |
| `count_all` | 2 x (longs / holders) - 1 over good + verified wallets; needs 3 holders |
| `count_verified` | the same over verified wallets |
| `count_persistent` | the same over persistent wallets |
| `size_capped` | (long dollars - short dollars) / (long + short), each wallet capped at $500,000; needs $50,000 gross |
| `fresh_entries` | (long entries - short entries) / entries among good, verified or persistent wallets that went from flat (under $100) to a position inside the last 60 minutes; needs 2 entries |
| `trend_24h` | clip(z / 2) where z = 24h return / (ATR14(1h) as a fraction of price x sqrt(24)) |
| `funding` | -clip(annualised mean funding of the last 24h / 30%): high funding points short (a contrarian guess, fixed in advance) |
| `oi_flow` | clip(24h change of open interest / 10%) x sign of the 24h return: price and open interest rising together point with the move |

Label: BUY at score >= +30, SELL at <= -30. **Hysteresis:** the score must stay beyond +/-30 on the same side for 60 minutes of consecutive reads before the
label changes, and a BUY or SELL returns to NEUTRAL only when the score is back inside +/-15.

Persistent herd: at least 3 persistent holders and at least 70% on one side. Entry-copy: two or more distinct good / verified / persistent wallets opened the same
side inside the window (60 minutes; in the hourly test, the same hourly bar) and none opened the other side.

## Trade plan (the same engine live and in tests)

Entry at the next open. Stop = 3 x ATR14(1h), capped at 60% of the liquidation distance at 10x (1/10 - 1/(2 x max leverage), max leverage 25).
TP1 at 2R: close half, move the stop to entry. TP2 at 4R. Time stop 48 hours. A bar that touches both a stop and a target counts the stop first. After a trade
closes, no new trade on that metal for 4 hours. One position per metal.

## Signals tested (the family, counted once, all fixed here)

- **S1 Herd meter plan (primary).** Enter on a label change to BUY or SELL, with the plan above.
- **S2 Persistent herd.** Enter when the persistent herd side (70% rule) holds for two consecutive hourly reads.
- **S3 Entry-copy.** Enter when entry-copy fires.
- **S4 Fade of S1.** The same entries, opposite direction (declared in advance as the mirror).

## Baselines

1. **Random entries.** Same engine and costs, the same number of trades per metal as the signal under test, entry hours drawn uniformly from the test period,
   the same long share. 10,000 draws; one-sided p = share of draws whose mean R is at least the signal's.
2. **Trend-only meter.** The same label machinery with the score replaced by `100 x trend_24h`; the same plan, costs and cooldown.
3. **Buy-and-hold** from the first test open (one entry cost, funding charged), and **flat**.

## "Beats the baselines" (all must hold, for S1 on gold and silver pooled)

(a) mean net R per trade above 0 with a 95% bootstrap interval (10,000 resamples of trades, seed 7) whose lower end is above 0;
(b) random-entry p, **Holm-adjusted across S1-S4**, below 0.05;
(c) mean net R above the trend-only meter's;
(d) mean net R above 0 in **both** halves of the test (1 Apr to 31 Jul, 1 Aug to 17 Nov);
(e) at least 30 trades.

Anything less is reported as "does not beat". Results are also shown per metal. The best of S1-S4 by mean net R is shown as the best honest variant with its adjusted p;
no variant is added after seeing results. A threshold sensitivity table (+/-25, +/-30, +/-35) is **descriptive only** and cannot be used to claim a pass.

## Daily models

- **M1 Outside context, long history.** The v3 LightGBM (parameters unchanged: 300 trees, learning rate 0.03, 15 leaves, 50 rows per leaf, subsample 0.8, colsample 0.8, seed 7),
  walk-forward with yearly test blocks from 2016-01-01 on `GC=F` and `SI=F` pooled, 5-day embargo, label close[t+5] > close[t]. Features = the v3 set **plus** FRED 10-year
  real-yield change, broad dollar change, VIX level and change, copper (`HG=F`) 20-day return, and the gold/silver ratio z-score. Signal: long if P(up) >= 0.55, short if <= 0.45, else flat;
  daily, costs as above. "Beats the baselines" = the v3 definition: net Sharpe above the best baseline and net total return above buy-and-hold and the 95% stationary block-bootstrap interval of the Sharpe difference vs buy-and-hold
  above zero (block 20 days, 2,000 resamples, seed 7). Baselines: buy-and-hold, flat, 20-day momentum.
  The v3 model without the new features is re-run in the same pipeline so the comparison is like for like.
- **M2 Hyperliquid short sample, descriptive.** LightGBM on daily Hyperliquid rows (herd inputs at 00:00 UTC, funding, rebuilt open interest, trend, macro), monthly expanding refits from 1 Jun 2026.
  With about 170 test days per metal this is reported **descriptively only** and cannot carry a "beats" claim.

Chronos-Bolt from v3 is not re-run: its v3 result (no edge after costs) stands and is carried forward as is.

## What is not claimed

No result here is a forecast or advice. A pass would still be one regime and 7.5 months. A fail is reported as plainly as a pass.

## Changes after locking

All four were made on 8 Dec 2026 (IST). None of them changes a rule, a threshold or a baseline that was locked above.

1. **Hour and day buckets in UTC.** The first build of the derived tables ran in the box's local time zone, so hourly bars sat on half-hour boundaries. This was found while checking the rebuilt open interest, before any signal was run. All tables were rebuilt with UTC.
2. **Open interest check.** Reported in `research/v4/results/oi_check.json`. The rebuilt long-side sum times two equals the Ironflow series (correlation 1.000 on levels and on 24 hour changes, 29 Apr to 31 Jul 2026).
3. **M2 gets a plain-short yardstick.** After the first M2 run the window turned out to be a falling market, so an "always short" baseline was added beside the three locked baselines, and M2's verdict text was set to "descriptive only", as locked. This only makes M2 harder to flatter.
4. **Live list.** The live wallet list refreshes the last archive window with fills from the public API for wallets that were good on 18 Nov or four weeks before (and the v3 cohort), then applies the same rules. Wallets that first became good after 18 Nov and were not in that set are not found until the next archive refresh. The live-only checks (account value of at least $10,000 and no machine flag in the herd fastscan table) can only remove wallets.
