# Preregistration: v3 research (edges, AI forecasts, cleaned wallet list)

Written and committed **before** any v3 result was computed or looked at. Nothing below changes after
results are seen; any later change is logged at the bottom with a date and a reason.

Locked: 6 Dec 2026, 11:50 IST (06:20 UTC). Paper / untested, not financial advice; read-only public data.

## Questions

1. Does any of four new edge candidates, or a zero-shot Chronos-Bolt + walk-forward LightGBM forecast,
   beat simple baselines for gold and silver **out of sample, after costs**?
2. Does the smart-money lean (the site's P(long)) help as a filter on those signals?
3. Does removing market-maker / bot / hedger wallets and adding verified, metal-profitable human traders
   change the original signal backtest?

## Data (every source disclosed; nothing gated is used)

| ID | Source | What | Span |
| :--- | :--- | :--- | :--- |
| Y1 | Yahoo Finance via `yfinance` | `GC=F`, `SI=F` daily OHLC (continuous front-month COMEX futures; roll jumps not adjusted) | 2000-08-30 to 2026-12-04 |
| Y2 | Yahoo Finance via `yfinance` | `DX-Y.NYB` (US dollar index), `^TNX` (10y nominal yield), `TIP` (TIPS ETF, real-yield proxy: TIP up = real yields down) | daily, aligned to Y1 |
| Y3 | Yahoo Finance via `yfinance` | `GC=F`, `SI=F` hourly bars (Yahoo keeps 730 days) | 2024-07 to 2026-12 |
| H1 | Hyperliquid public info API | `xyz:GOLD`, `xyz:SILVER` daily candles since listing, hourly candles (latest 5,000), hourly funding; `PAXG` the same | Dec 2025 to Dec 2026 |
| H2 | This repo's backtest inputs | daily cohort P(long) rebuilt from wallet position histories (`userFunding`) | to 25 Nov 2026 |
| W1 | herd-of-top-traders fastscan table (read-only) | per-wallet verdicts: real_human, probable, reject reasons | snapshot 6 Dec 2026 |
| W2 | Hyperliquid public info API | `clearinghouseState` (xyz dex) and `userFills` (latest 2,000 fills) per wallet | snapshot 6 Dec 2026 |

Stooq was considered as a second history source; Yahoo is used because it serves both metals and the macro
series in one place. Yahoo continuous futures carry roll gaps; this is stated as a limit, not corrected.

## Timing and costs (all strategies)

- Daily: the signal is computed at the close of day t from data up to and including day t; the position
  is entered at the **open of day t+1** and marked open-to-open.
- Cost per side = Hyperliquid taker fee + 2 bp slippage: gold 0.09% + 0.02% = **11 bp**, silver
  0.009% + 0.02% = **2.9 bp**. Charged on every change of position (a flip pays twice).
- Funding: charged hourly on Hyperliquid data (H1). Not modelled on Yahoo history (stated as a limit).
- Unit notional, no leverage, except the recovery-rule simulation (below).

## Periods

- Yahoo daily: **development 2001-01-01 to 2015-12-31** (may be inspected), **test 2016-01-01 to
  2026-12-04** (the headline). Walk-forward models never see a test row before predicting it.
- Hyperliquid: the whole span is reported; it is short (about one year) and every number from it is
  labelled "short sample".

## Baselines (every edge is compared with all three)

1. **Buy-and-hold** (long from the first test open, one entry and one exit cost).
2. **Flat** (zero return).
3. **Simple momentum**: long if the 20-day return at close t > 0, else short; same timing and costs.

**"Beats the baselines"** means, on the test period after costs: net Sharpe above the best baseline's
Sharpe **and** net total return above buy-and-hold, **and** the 95% stationary block-bootstrap interval
(block 20 days, 2,000 resamples, seed 7) of the daily Sharpe difference vs buy-and-hold is above zero.
Anything less is reported as "does not beat".

## Edge candidates (parameters fixed here; no tuning)

- **E1 Gold/silver ratio mean-reversion.** r = ln(GC/SI). z = (r − 250-day mean) / 250-day std, both
  through close t. z ≥ +2: long silver / short gold (1x each). z ≤ −2: long gold / short silver.
  Exit when |z| ≤ 0.5. Evaluated as the pair; baselines are the pair's buy-and-hold (long silver /
  short gold), flat, and 20-day momentum on the pair.
- **E2 Funding carry (Hyperliquid only).** At each UTC day close, mean hourly funding over the last 24
  hours. If its annualised value > +10%: short (receive funding); < −10%: long; otherwise flat.
  A PAXG-vs-xyz:GOLD basis variant was considered and dropped before any result: PAXG is a
  gold-backed token with its own premium, not the same underlying.
- **E3 Dollar / real-yield proxy.** score = −z20(DXY) + z20(TIP), where z20(x) = 20-day return of x
  divided by its 250-day std of 20-day returns. Long the metal if score > +0.5, short if < −0.5, else
  flat. Same rule for gold and silver.
- **E4 Session effect.** Hourly bars (Y3 and H1). Sessions in UTC: Asia 00–07, London 07–13, New York
  13–21, Late 21–24. At the start of each calendar month, for each session, the mean and t-stat of the
  session's return over **all prior months only** (needs ≥ 60 prior trading days). Long the session if
  t ≥ 1.0, short if t ≤ −1.0, else flat. Cost on every entry and exit. Baseline: buy-and-hold hourly.
- **E5 AI forecast.** Chronos-Bolt (`amazon/chronos-bolt-small`) zero-shot, context = last up to 512
  daily closes, 5-day horizon, quantiles 0.1–0.9; features: median 1-day and 5-day return, 10–90 spread,
  P(up) at day 5. LightGBM classifier (label: close[t+5] > close[t]) on: returns 1/3/5/10/20d, ATR14 %,
  close vs SMA20/50/200, RSI14, 20-day high/low position, the E1 z, the E3 score, the four Chronos
  features, metal id. Fixed params: 300 trees, learning rate 0.03, 15 leaves, min 50 rows per leaf,
  subsample 0.8, colsample 0.8, seed 7. Walk-forward: pooled gold + silver, yearly test blocks from
  2016-01-01, each model trained only on rows whose label is known before the block starts (5-day
  embargo). Signal: long if P(up) ≥ 0.55 and Chronos median 5-day > 0; short if P(up) ≤ 0.45 and Chronos
  median 5-day < 0; else flat. Held one day, re-decided daily.
- **E6 Smart-money filter.** On Hyperliquid days with a cohort P(long): take the E5 signal (Chronos +
  LightGBM, run on the Hyperliquid daily closes with the model trained on Yahoo history only) and the
  momentum baseline, and keep a trade only when the cohort agrees (P(long) ≥ 0.60 for longs, ≤ 0.40 for
  shorts). Reported for the original and the cleaned wallet list. Short sample; descriptive only.

## Recovery-rule simulation (his rules, `backtesting.py`)

Applied to E5 and E6 signals on hourly bars (Y3 for the long run, H1 for Hyperliquid):
risk **$25** per trade, units = 25 / (1.5 × ATR14 of daily bars), stop 1.5 ATR, **half off at T1 = +1
ATR, then the stop on the rest moves to entry**, rest targets T2 = +3 ATR. **Flat by night**: entry at
the first hourly bar at or after 03:30 UTC (09:00 IST); anything still open is closed at the bar ending
17:30 UTC (23:00 IST). Costs as above per side on notional. $1,000 start per metal. Reported: trades,
win rate, expectancy in R with a 95% bootstrap interval, total R, max drawdown.

## Wallet audit (rules fixed here)

**Remove** a wallet from the cohort if any of these hold:
1. herd fastscan reject reason (`hreason` or `nreason`) is one of: `market_maker`, `fill rate`,
   `no sleep gap`, `regular timing`, `API-like sizes`, `hedger`, `wash`, `mm_two_sided`, `mm_fill_rate`,
   `mm_tiny_edge`, `scheduled_bot`, `bot_sizes`, `low_human_prob`.
2. On its own latest 2,000 fills (needs ≥ 40 fills): more than 100 fills per day; or the herd human test
   fails (no 4-hour quiet stretch, gap CV < 0.9, or > 35% identical sizes); or **two-sided quoting**:
   maker share > 0.70 with buy share between 0.40 and 0.60; or **sub-second pattern**: more than 50% of
   gaps between distinct fill times under 1 second.
3. On its metal fills (needs ≥ 20): metal volume over 30 × equity with realised edge under 1 bp per $
   traded (**near-zero edge churn**), or gross metal buys and sells within 5% of each other with more than
   200 metal fills (**near-zero net exposure**).

Not verified but not machine-like (too few trades, cash flows, one-hit) are **kept and flagged**, not
removed: the brief is to remove market makers, bots and fake wallets.

**Add** a wallet (not already in the cohort) if all hold:
- herd fastscan status `real_human` or `probable`, **or** it passes rule 2 above on its own fills;
- passes every remove rule;
- realised metal PnL (closed PnL minus fees on `xyz:GOLD` / `xyz:SILVER` fills) > 0 over the **trailing
  90 days** (or the span its latest 2,000 fills cover, if shorter, disclosed per wallet);
- ≥ 5 hourly buckets with closed metal PnL and ≥ 3 active metal days;
- best single hour < 50% of gross metal profit (not one-hit);
- equity ≥ $10,000 and leaderboard month PnL > 0 (so the live weight formula gives it a vote).
At most 100 added, ranked by realised metal PnL.

The added wallets are picked with data up to 6 Dec 2026, so any backtest day after 7 Sep 2026 is
**in-sample** for them. The before/after comparison is reported on the window before 7 Sep 2026 as the
honest read, and on the whole span with that caveat.

## Changes after locking

(none yet)
