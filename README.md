<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/banner-light.svg">
    <img src="docs/banner-dark.svg" alt="Metal Future Forecast: molten gold and chrome lettering inside a sci-fi HUD frame, with lava drips running off the letters." width="100%">
  </picture>
</p>

<h1 align="center">Metal Future Forecast: a Hyperliquid gold and silver positioning signal from the top traders</h1>
<p align="center">Reads how the 500 most profitable Hyperliquid wallets are positioned in the gold and silver perpetuals (<code>xyz:GOLD</code>, <code>xyz:SILVER</code>) and turns it into one LONG, SHORT or NEUTRAL reading per metal, with a 95% interval, flows and a backtest. Public data only, Python and a static site.</p>

<p align="center">
  <a href="https://prafullj0shi.github.io/metal-future-forecast/"><img alt="Live site" src="https://img.shields.io/badge/live-site-F5B700?style=for-the-badge&labelColor=140D08"></a>
  <a href="#markets"><img alt="Markets: xyz:GOLD and xyz:SILVER" src="https://img.shields.io/badge/markets-xyz%3AGOLD%20%C2%B7%20xyz%3ASILVER-C0C6CC?style=for-the-badge&labelColor=140D08"></a>
  <a href="research/PREREGISTRATION.md"><img alt="v3 research: preregistered, no edge after costs" src="https://img.shields.io/badge/v3%20research-preregistered%20%C2%B7%20no%20edge%20after%20costs-C0C6CC?style=for-the-badge&labelColor=140D08"></a>
  <a href="#wallet-audit"><img alt="Wallet audit: market makers and bots removed" src="https://img.shields.io/badge/wallets-MM%20%26%20bots%20removed-C0C6CC?style=for-the-badge&labelColor=140D08"></a>
  <a href="LICENSE"><img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-C8901A?style=for-the-badge&labelColor=140D08"></a>
</p>

<p align="center">
  <a href="https://prafullj0shi.github.io/metal-future-forecast/"><b>Open the live site</b></a> ·
  <a href="#how-the-call-gets-made">Formula</a> ·
  <a href="#backtest">Backtest</a> ·
  <a href="#research-v3">Research v3</a> ·
  <a href="#pipeline">Pipeline</a> ·
  <a href="docs/ROADMAP.md">v2 roadmap</a>
</p>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/divider-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/divider-light.svg">
  <img src="docs/divider-dark.svg" alt="" width="100%">
</picture>

<p align="center">
  <img src="docs/screenshot-desktop.png" alt="The site's Signal tab: the dripping molten wordmark, the gold and silver blob mascots and both verdicts with their intervals." width="100%">
</p>

## What it is

A sibling of [hyperliquid-btc-signal](https://github.com/PrafullJ0shi/hyperliquid-btc-signal) pointed at metals. Same cohort, same weights, same thresholds, same pipeline. The only change is the market: instead of BTC, it reads every cohort wallet's position in Hyperliquid's gold and silver perpetuals and turns them into one call per metal.

- **Signal.** Gold and silver side by side: LONG, SHORT or NEUTRAL, the weighted P(long), a 95% bootstrap interval, the biggest bags, recent position changes, a degen meter and the market tape (mark, funding, open interest, EMAs, regime).
- **Herd (v4).** A second reading next to the crowd: 38 screened gold and silver traders (7 verified, 14 persistent), a meter from -100 to +100 that only flips after holding for an hour, the persistent herd's side, fresh entry-copy, and a trade plan (entry, stop, two targets) for every BUY or SELL, graded on a public scorecard.
- **Flows.** Who opened, added, closed or trimmed in the last 1h to 1w, the top 500 against the ngmi 500 (the month's biggest losers), a whale tape, and liquidations seen in tracked fills.
- **Backtest.** The same call rebuilt from each wallet's position history back to the listing of both markets, with baselines, regimes, a threshold grid and an honest verdict.
- **Research (v4 and v3).** The herd method tested walk-forward on a full year of every gold and silver fill, plus daily models with outside context. Short answer again: nothing beat the baselines after costs.
- **Research (v3).** Preregistered tests of four edge ideas and a Chronos-Bolt + LightGBM forecast on 26 years of gold and silver futures, his recovery rules in `backtesting.py`, and the wallet audit. Short answer: nothing beat the baselines after costs.

The voice on the site is cheeky (gold is cooking, silver got rekt, touch grass). The numbers are not: every chart and table keeps plain labels.

> [!WARNING]
> Not financial advice. This reads public positions; it does not predict prices. Bag holders are not role models.

## Markets

Found by walking `perpDexs`, then `metaAndAssetCtxs` for every dex, on 25 Nov 2026.

| Metal | Market used | Venue | Taker fee | Notes |
| :--- | :--- | :--- | ---: | :--- |
| Gold | `xyz:GOLD` | trade[XYZ] HIP-3 dex `xyz` | 0.09% | Live, 25x max leverage. Not in growth mode. |
| Silver | `xyz:SILVER` | trade[XYZ] HIP-3 dex `xyz` | 0.009% | Live, 25x max leverage, growth-mode fees. |
| Gold (reference) | `PAXG` | validator perp dex | standard | Tokenised gold. Shown as a basis check only; it never votes. |

Hyperliquid's validator dex has no gold or silver perpetual, and the GOLD and SILVER markets on the other builder dexes (flx, vntl, hyna, km, cash, mkts) are delisted. HIP-3 dexes keep a separate margin account, so each wallet's equity is its validator-dex account value plus its `xyz` account value.

<a id="how-the-call-gets-made"></a>
## How the call gets made

1. **Cohort.** Pull the public leaderboard, keep wallets with equity of at least USD 10k, positive month PnL and turnover of at most 100x, drop every wallet the [wallet audit](#wallet-audit) flagged as a market maker, bot or hedger, re-rank the best 700 on `portfolio.perpMonth`, keep the top 500, then add the audit's verified gold/silver traders (same equity floor and green month).
2. **Positions.** Read each wallet's `clearinghouseState` on the validator dex and on `xyz`; note its signed `xyz:GOLD` and `xyz:SILVER` size.
3. **Weights.** Each holder of a metal gets

$$
w_i = \ln\bigl(1 + \max(0,\ \mathrm{PnL}^{\text{month}}_i)\bigr)\cdot \min\Bigl(1,\ \frac{E_i}{100\,000}\Bigr)\cdot \min\Bigl(3,\ \frac{|\text{notional}_i|}{E_i}\Bigr)
$$

4. **Reading.** Per metal,

$$
P(\text{long}) = \frac{\sum_{i \in \text{long}} w_i}{\sum_i w_i}
$$

with a 5,000-draw bootstrap (seed 42) for the 95% interval and a Beta(1+L, 1+S) interval alongside.

5. **Call.** LONG at P(long) of 0.60 or more, SHORT at 0.40 or less, otherwise NEUTRAL. The thresholds come from the BTC project and were not tuned on metals.

**Liquidations.** Hyperliquid has no public, market-wide liquidation feed. The Flows tab shows only liquidations that appear in the fills of tracked wallets, and the open-interest change is labelled as a proxy.

<a id="pipeline"></a>
## Pipeline

```mermaid
%%{init: {"theme": "base", "themeVariables": {"background": "#140D08", "primaryColor": "#2A1C12", "primaryTextColor": "#EEF1F4", "primaryBorderColor": "#F5B700", "lineColor": "#C0C6CC", "secondaryColor": "#1E140D", "tertiaryColor": "#1E140D", "fontFamily": "Nunito, sans-serif"}}}%%
flowchart LR
    LB[("Leaderboard<br/>stats-data")]:::src --> C["Cohort<br/>top 500 by month PnL"]
    C --> CH["clearinghouseState<br/>validator + xyz"]
    API[("Hyperliquid<br/>info API")]:::src --> CH
    API --> MK["Market tape<br/>candles, funding, OI"]
    CH --> SG["P(long) per metal<br/>bootstrap + verdict"]:::gold
    CH --> FL["Flows<br/>snapshot diffs, whales"]:::silver
    MK --> SG
    SG --> J[["signal.json<br/>history_*.json"]]
    FL --> J
    J --> P{{"GitHub Pages<br/>slime + lava UI"}}:::gold
    API -. userFunding history .-> BT["Backtest<br/>research/backtest"]:::silver
    BT --> P
    classDef src fill:#1E140D,stroke:#8A9299,color:#C0C6CC
    classDef gold fill:#C8901A,stroke:#050302,color:#140D08
    classDef silver fill:#C0C6CC,stroke:#050302,color:#140D08
```

A sweep takes a few minutes inside the public limit of 1,200 request weight per minute. The scheduled workflow runs it at :11 and :41 past every hour and commits the snapshot.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/divider-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/divider-light.svg">
  <img src="docs/divider-dark.svg" alt="" width="100%">
</picture>

<a id="backtest"></a>
## Backtest

<!-- BT -->
The live call, rebuilt day by day from every cohort wallet's `xyz:GOLD` and `xyz:SILVER` positions since the markets listed (via `userFunding`; fills only reach back a few days for busy wallets). Fees and funding included; the last 30 days are in-sample because the cohort was ranked on them.

| Metal | Window | Metal move | Signal | Buy and hold | Always short | Sharpe-like | Max DD | Hit rate |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gold | Since listing, before ranking month (daily, out-of-sample) | -10.1% | **+2.7%** | -16.3% | +10.3% | 0.25 | -19.4% | 50% |
| Gold | Since listing (daily bars) | -20.4% | **+15.6%** | -26.3% | +24.2% | 0.71 | -19.4% | 51% |
| Gold | Hourly max (all 1h candles) | -23.8% | **+18.3%** | -27.2% | +33.0% | 1.56 | -18.2% | 50% |
| Gold | Last 90 days (hourly) | -23.1% | **+34.8%** | -24.5% | +30.5% | 5.43 | -6.4% | 51% |
| Gold | Last 30 days (hourly, in-sample) | -12.3% | **+13.9%** | -12.9% | +13.9% | 5.99 | -6.4% | 51% |
| Silver | Since listing, before ranking month (daily, out-of-sample) | -31.9% | **+0.2%** | -37.5% | +4.9% | 0.32 | -38.5% | 44% |
| Silver | Since listing (daily bars) | -48.3% | **+2.1%** | -52.8% | +35.6% | 0.34 | -38.5% | 44% |
| Silver | Hourly max (all 1h candles) | -46.0% | **+3.3%** | -48.8% | +72.9% | 0.34 | -24.9% | 49% |
| Silver | Last 90 days (hourly) | -41.1% | **+9.8%** | -42.2% | +65.6% | 1.54 | -10.4% | 49% |
| Silver | Last 30 days (hourly, in-sample) | -25.7% | **+1.9%** | -26.3% | +32.7% | 0.92 | -10.2% | 44% |

**Holding horizons** (hourly bars, 1 May to now, fees and funding in; full table for every window in the write-up):

| Metal | Horizon | Trades | Hit rate | Avg net per trade | Always-short avg net | Total return | Max DD |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gold | 1h | 3851 | 50% | **-17.5 bp** | -17.4 bp | -99.9% | -99.9% |
| Gold | 4h | 962 | 52% | **-15.9 bp** | -15.5 bp | -78.6% | -79.3% |
| Gold | 12h | 320 | 55% | **-11.4 bp** | -10.8 bp | -31.4% | -39.7% |
| Gold | 1d | 159 | 57% | **-6.4 bp** | -4.1 bp | -10.5% | -24.9% |
| Gold | 3d | 53 | 53% | **+2.0 bp** | +21.2 bp | +0.4% | -20.5% |
| Gold | 1w | 21 | 57% | **+68.4 bp** | +73.1 bp | +14.2% | -14.9% |
| Silver | 1h | 3621 | 49% | **-1.6 bp** | -0.6 bp | -46.1% | -51.5% |
| Silver | 4h | 905 | 50% | **-0.9 bp** | +3.2 bp | -11.9% | -30.7% |
| Silver | 12h | 301 | 52% | **+0.6 bp** | +13.0 bp | -2.6% | -26.6% |
| Silver | 1d | 150 | 48% | **+4.2 bp** | +26.8 bp | +2.4% | -25.7% |
| Silver | 3d | 50 | 48% | **+33.9 bp** | +78.5 bp | +12.9% | -23.1% |
| Silver | 1w | 20 | 50% | **+31.4 bp** | +179.6 bp | +3.0% | -24.9% |

![Average net return per trade by holding horizon](research/backtest/figures/horizons.png)

Gold, hourly bars: average net per trade is negative at 1h, 4h, 12h, 1d; positive at 3d, 1w; Gold, daily bars: average net per trade is negative at 1d, 3d; positive at 1w. Silver, hourly bars: average net per trade is negative at 1h, 4h; positive at 12h, 1d, 3d, 1w; Silver, daily bars: average net per trade is negative at no horizon; positive at 1d, 3d, 1w.

**Honest take.** **Gold, out-of-sample (23 Dec 2025 to 27 Oct 2026):** the signal made +2.7% (Sharpe-like 0.25, max drawdown -19.4%) while gold moved -10.1%. Buy and hold made -16.3%, always short +10.3%. Against the better baseline (always short) that is -7.6%: no edge over simply picking a side. **Silver, out-of-sample (28 Dec 2025 to 27 Oct 2026):** the signal made +0.2% (Sharpe-like 0.32, max drawdown -38.5%) while silver moved -31.9%. Buy and hold made -37.5%, always short +4.9%. Against the better baseline (always short) that is -4.7%: no edge over simply picking a side. Full write-up with regimes, long-only and short-only legs, the threshold grid and every bias: [research/backtest](research/backtest/README.md). Wagmi only if it holds up forward.

<p align="center"><img src="research/backtest/figures/equity_gold.png" alt="Gold: equity curves of the signal, buy and hold, always short, long-only, short-only and fade since listing" width="49%"> <img src="research/backtest/figures/equity_silver.png" alt="Silver: equity curves of the signal and baselines since listing" width="49%"></p>
<!-- /BT -->

<a id="research-v3"></a>
## Research v4: the herd method on a full year of metal fills

Paper / untested, not financial advice; read-only public data. Rules were committed first in [`research/v4/PREREGISTRATION.md`](research/v4/PREREGISTRATION.md) (commit `ae0d93e`); changes after locking are listed at its end.

**Data.** Every gold and silver fill with wallet address from the Hydromancer Reservoir archive (Hugging Face, CC BY 4.0), 18 Nov 2025 to 17 Nov 2026: `xyz:GOLD`, `xyz:SILVER` and the delisted HIP-3 metal markets (`flx`, `km`, `cash`, `hyna`, `vntl`). Hyperliquid candles and hourly funding for the xyz metals (gold, silver, copper, platinum, palladium), `PAXG` and the delisted venues. Yahoo daily COMEX gold, silver and copper, dollar index, 10-year yield, TIP, VIX, GLD, SLV, GDX; FRED real yield, broad dollar and breakeven. Open interest is rebuilt from the fills; it matches the Ironflow series (CC BY-NC 4.0) with correlation 1.000 over 2,236 hours.

**Wallets.** 152,660 wallets traded gold or silver in the year. Each Monday, the 60 days before are screened: more than 100 fills a day, two-sided quoting, sub-second fills, no sleep gap, metronome timing, API-like sizes or near-zero-edge churn removes a wallet. Good = made money over 5+ hourly buckets on 3+ days without one lucky hour, $100k+ volume. Verified = good with $10k+ realised and half the days green. Persistent = good four weeks earlier and still in profit. Today (8 Dec 2026): 31,935 screened, 1,510 machine-flagged, 132 good by the rules, 38 left after the live checks (account of $10k+ including spot stablecoins, no machine flag in the herd fastscan table): 7 verified, 14 persistent. 33 of the 38 are new against the v3 list; 14 wallets of the v3 crowd were newly flagged as machines and are now dropped; 14 herd wallets on the leaderboard join the crowd list. The list is in `data/herd_wallets.json` and `research/v4/data/wallets_v4.csv`.

**Herd signals, hourly, 1 Apr to 17 Nov 2026, costs and funding included.** Entry at the next bar's open; stop 3 hourly ATRs capped by liquidation at 10x; half off at 2R with the stop moved to entry; rest at 4R; 48 hour time stop.

| Signal | Trades | Mean R | 95% CI | Random entries | p | Holm p | 1st / 2nd half |
| :--- | ---: | ---: | :--- | ---: | ---: | ---: | :--- |
| S1 herd meter (primary) | 94 | -0.24 | -0.47 to +0.01 | -0.28 | 0.39 | 0.77 | -0.14 / -0.37 |
| S2 persistent herd | 78 | +0.03 | -0.27 to +0.32 | -0.26 | 0.026 | 0.11 | -0.13 / +0.24 |
| S3 entry-copy | 250 | -0.20 | -0.35 to -0.03 | -0.27 | 0.18 | 0.55 | +0.01 / -0.42 |
| S4 fade the meter | 95 | -0.07 | -0.33 to +0.19 | -0.07 | 0.49 | 0.77 | -0.36 / +0.28 |
| Trend-only meter (baseline) | 187 | -0.12 | -0.32 to +0.09 | -0.21 | 0.18 | – | +0.10 / -0.34 |

Buy-and-hold over the test: gold -22.7%, silver -41.6%. The meter failed four of the five pass conditions (only "30+ trades" held). The best honest variant is the persistent herd (S2): slightly positive and better than random entries before correction, but not after it (Holm p 0.11), with a losing first half. It is a lead to watch on the live scorecard, not an edge.

**Daily models.** M1 (v3 LightGBM plus real yield, dollar, VIX, copper and the gold/silver ratio, 2016 to 2026) lost money in both metals with and without the new features (gold -80% / -58%, silver -77% / -82%) and does not beat buy-and-hold. M2 (herd inputs, Jun to Nov 2026) made +21% in gold and +43% in silver, but it was mostly short in a falling market and a plain always-short did +18% and +52%; as locked, it carries no claim.

Rerun: `python research/v4/fetch_market.py`, `research/v4/fetch_fills.py`, `research/v4/build_panel.py`, then `python -m research.v4.build_tiers`, `research.v4.herd_backtest`, `research.v4.daily_models`, `research.v4.live_wallets`, `research.v4.screen_file`, `research.v4.publish`.

## Research v3: preregistered edges, AI forecast, recovery rules

> Paper / untested, not financial advice; read-only public data.

<!-- v3:headline -->
**No edge beat the baselines after costs.** 13 preregistered tests across four edge ideas and an AI forecast, on 26 years of Yahoo futures history and about a year of Hyperliquid data. None cleared the pass bar. Gold and silver mostly went up over the test span, and buy-and-hold was the number to beat.
<!-- /v3:headline -->

Everything below was fixed in [research/PREREGISTRATION.md](research/PREREGISTRATION.md) and committed (`85947be`) before any result was computed. Costs per side are the Hyperliquid taker fee plus 2 bp slippage (gold 11 bp, silver 2.9 bp). An edge **beats the baselines** only if its net Sharpe is above buy-and-hold, flat and 20-day momentum, its return is above buy-and-hold, and the 95% block-bootstrap interval of its Sharpe gap over buy-and-hold sits above zero.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/research-pipeline-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/research-pipeline-light.svg">
  <img src="docs/research-pipeline-light.svg" alt="How every edge was tested: public data, preregistered rules, walk-forward signals, fees and slippage, then a verdict against buy-and-hold, flat and momentum." width="100%">
</picture>

**Edges against the baselines (test period, after costs)**

<!-- v3:edges -->
| Edge | Market | Test span | Net return | Sharpe | Buy & hold | Best baseline Sharpe | Sharpe gap vs hold, 95% CI | Verdict |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| E1 Gold/silver ratio mean-reversion | SI=F / GC=F pair | 2016-01-04 to 2026-12-03 | -24.1% | -0.01 | -0.6% | 0.14 (hold) | -0.94 to 0.57 | does not beat |
| E2 Funding carry | xyz:GOLD (Hyperliquid) | 2026-01-16 to 2026-12-04 | -6.5% | -0.26 | -23.2% | 1.07 (momentum) | -2.65 to 3.51 | does not beat |
| E2 Funding carry | xyz:SILVER (Hyperliquid) | 2026-01-20 to 2026-12-04 | +44.0% | 1.02 | -55.2% | 0.35 (momentum) | -1.06 to 4.70 | does not beat |
| E3 Dollar / real-yield proxy | GC=F | 2016-01-04 to 2026-12-03 | -17.6% | -0.04 | +249.1% | 0.75 (hold) | -1.64 to 0.01 | does not beat |
| E3 Dollar / real-yield proxy | SI=F | 2016-01-04 to 2026-12-03 | +21.6% | 0.21 | +230.9% | 0.50 (hold) | -1.11 to 0.46 | does not beat |
| E4 Session effect | GC=F hourly | 2024-10-01 to 2026-12-04 | -64.7% | -1.99 | +43.2% | 0.70 (hold) | -4.59 to -1.48 | does not beat |
| E4 Session effect | SI=F hourly | 2024-10-01 to 2026-12-04 | -46.5% | -0.50 | +47.1% | 0.56 (hold) | -2.31 to -0.24 | does not beat |
| E4 Session effect | xyz:GOLD hourly | 2026-08-01 to 2026-12-06 | -8.9% | -2.02 | -6.6% | 0.00 (flat) | -8.25 to 5.49 | does not beat |
| E4 Session effect | xyz:SILVER hourly | 2026-08-01 to 2026-12-06 | -4.0% | -0.13 | -20.1% | 0.00 (flat) | -6.12 to 7.36 | does not beat |
| E5 Chronos-Bolt + LightGBM | GC=F | 2016-01-04 to 2026-12-03 | -6.3% | 0.01 | +249.1% | 0.75 (hold) | -1.30 to -0.18 | does not beat |
| E5 Chronos-Bolt + LightGBM | SI=F | 2016-01-04 to 2026-12-03 | -32.2% | -0.08 | +230.9% | 0.50 (hold) | -1.22 to 0.03 | does not beat |
| E5 on Hyperliquid closes | xyz:GOLD | 2026-01-16 to 2026-12-04 | -9.4% | -0.68 | -23.2% | 1.07 (momentum) | -2.25 to 2.52 | does not beat |
| E5 on Hyperliquid closes | xyz:SILVER | 2026-01-20 to 2026-12-04 | -4.0% | -0.09 | -55.2% | 0.35 (momentum) | -1.27 to 3.02 | does not beat |
<!-- /v3:edges -->

E1 ratio z-score of ln(gold/silver) over 250 days, trade at |z| >= 2, exit at 0.5. E2 short when the day's funding runs above +10% a year, long below -10%. E3 score = -z(DXY 20-day) + z(TIP 20-day). E4 trade a session only when its past t-stat clears 1, re-decided monthly from prior data. E5 zero-shot `amazon/chronos-bolt-small` plus a LightGBM trained walk-forward (yearly blocks, 5-day embargo); trade only when both agree.

**Does the AI forecast know anything?** <!-- v3:ai -->
Out of sample (2016 to 2026, gold and silver pooled), the five-day direction call is close to a coin flip: LightGBM AUC 0.512, Chronos AUC 0.503. Saying 'up' every time would have been right 54.7% of the time, more often than either model.
<!-- /v3:ai -->

**Smart-money lean as a filter (Hyperliquid, short sample, descriptive)**

<!-- v3:herd -->
| Metal | Rule | Net return | Sharpe | Trades |
| :--- | :--- | ---: | ---: | ---: |
| Gold | AI signal, no filter | -9.4% | -0.69 | 70 |
| Gold | AI signal + herd filter, old list | +4.3% | 0.55 | 24 |
| Gold | AI signal + herd filter, cleaned list | +2.2% | 0.38 | 14 |
| Gold | Momentum, no filter | +37.0% | 1.33 | 30 |
| Gold | Momentum + herd filter, old list | +14.1% | 1.15 | 29 |
| Gold | Momentum + herd filter, cleaned list | +22.0% | 1.29 | 37 |
| Gold | Herd lean alone, old list | +14.4% | 0.70 | 37 |
| Gold | Herd lean alone, cleaned list | -3.1% | 0.03 | 12 |
| Gold | Buy and hold | -27.9% | -1.06 | 1 |
| Silver | AI signal, no filter | -4.0% | -0.09 | 45 |
| Silver | AI signal + herd filter, old list | +16.4% | 1.53 | 16 |
| Silver | AI signal + herd filter, cleaned list | -5.7% | -0.37 | 16 |
| Silver | Momentum, no filter | +12.8% | 0.56 | 26 |
| Silver | Momentum + herd filter, old list | -3.4% | 0.14 | 34 |
| Silver | Momentum + herd filter, cleaned list | +50.9% | 1.21 | 43 |
| Silver | Herd lean alone, old list | -4.3% | 0.22 | 26 |
| Silver | Herd lean alone, cleaned list | +40.1% | 0.91 | 25 |
| Silver | Buy and hold | -59.6% | -1.18 | 1 |
<!-- /v3:herd -->

**His recovery rules** (risk $25, stop 1.5 ATR, half off at +1 ATR then stop to entry, rest to +3 ATR, flat by night 04:00 to 17:00 UTC, `backtesting.py`)

<!-- v3:recovery -->
| Signal | Bars | Trades | Win rate | Expectancy (R) | 95% CI (R) | Total R | Max DD |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gold: E5 AI signal | Yahoo 1h, 2024-07-16 to 2026-12-04 | 262 | 46% | -0.053 | -0.098 to -0.008 | -13.8 | -37.2% |
| Gold: E5, no half-off (full size to +3 ATR) | Yahoo 1h, 2024-07-16 to 2026-12-04 | 262 | 46% | -0.051 | -0.097 to -0.007 | -13.4 | -36.3% |
| Gold: 20-day momentum | Yahoo 1h, 2024-07-16 to 2026-12-04 | 425 | 39% | -0.093 | -0.126 to -0.060 | -39.7 | -99.2% |
| Silver: E5 AI signal | Yahoo 1h, 2024-07-16 to 2026-12-04 | 252 | 52% | -0.010 | -0.072 to +0.053 | -2.4 | -22.2% |
| Silver: E5, no half-off (full size to +3 ATR) | Yahoo 1h, 2024-07-16 to 2026-12-04 | 252 | 51% | -0.001 | -0.067 to +0.066 | -0.3 | -19.1% |
| Silver: 20-day momentum | Yahoo 1h, 2024-07-16 to 2026-12-04 | 593 | 50% | -0.007 | -0.044 to +0.031 | -4.1 | -39.9% |
| Gold: E5 AI signal | Hyperliquid 1h, 2026-05-11 to 2026-12-06 | 78 | 30% | -0.109 | -0.189 to -0.029 | -8.5 | -21.4% |
| Gold: 20-day momentum | Hyperliquid 1h, 2026-05-11 to 2026-12-06 | 209 | 36% | -0.063 | -0.117 to -0.017 | -13.2 | -34.8% |
| Silver: E5 AI signal | Hyperliquid 1h, 2026-05-11 to 2026-12-06 | 29 | 55% | +0.001 | -0.146 to +0.147 | +0.0 | -4.9% |
| Silver: 20-day momentum | Hyperliquid 1h, 2026-05-11 to 2026-12-06 | 209 | 47% | +0.011 | -0.035 to +0.055 | +2.2 | -12.5% |
<!-- /v3:recovery -->

<a id="wallet-audit"></a>
### Wallet audit: market makers and bots out, real metal traders in

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/wallet-audit-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/wallet-audit-light.svg">
  <img src="docs/wallet-audit-light.svg" alt="How the wallet list was cleaned: a pool of wallets narrowed to metal-active ones, machines removed, verified profitable metal traders added." width="100%">
</picture>

Rules (fixed before the audit ran). **Remove** if the herd-of-top-traders screen calls the wallet a market maker, bot or hedger; or its own latest fills show more than 100 fills a day, two-sided quoting (maker share above 70% with buys and sells balanced), more than half of fills under a second apart, no 4-hour quiet stretch, metronome timing or API-like repeated sizes; or its gold/silver trading churns more than 30x equity at under 1 bp of edge. **Add** only verified humans (herd `real_human` / `probable`, or passing the human test on their own fills) with a realised gold/silver profit over 90 days, at least 5 hours with closed PnL on 3 days, no single hour above half the profit, $10k+ equity and a green month. The live sweep reads [`data/wallet_screen.json`](data/wallet_screen.json); the full old-vs-new list with a reason per wallet is [`research/wallets/WALLET_LIST.md`](research/wallets/WALLET_LIST.md) (raw: [`audit.json`](research/wallets/audit.json)) and on the Research tab.

<!-- v3:wallets -->
- Screened **6,121** wallets (live cohort, herd-verified humans, leaderboard $10k+ with a green month); **443** metal-active wallets had their latest fills read.
- **Removed 160** of the live 500 (114 of them had held gold or silver). Backtest cohort: 170 removed, 142 of them past metal voters.
- **Added 9** verified human traders with a realised gold/silver profit over 90 days.
- Kept but flagged as unverified (not machine-like, just not proven): 297. Kept and verified: 43.

| Removal reason (live cohort) | Wallets |
| :--- | ---: |
| fill rate > 100/day | 40 |
| two-sided quoting | 24 |
| herd screen: low_human_prob | 22 |
| herd screen: fill rate | 18 |
| sub-second fills | 12 |
| herd screen: hedger | 11 |
| no sleep gap | 10 |
| API-like sizes | 5 |
| herd screen: market_maker | 4 |
| herd screen: scheduled_bot | 4 |
| herd screen: mm_two_sided | 4 |
| herd screen: no sleep gap | 3 |
| herd screen: bot_sizes | 1 |
| herd screen: mm_tiny_edge | 1 |
| herd screen: API-like sizes | 1 |

| Metal | Window | Signal, old list | Signal, cleaned list | Sharpe old / clean | Voters old / clean | Buy & hold | Always short |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gold | since listing (2025-12-23 to 2026-11-25) | +15.6% | -6.4% | 0.71 / -0.09 | 21 / 7 | -26.3% | +24.2% |
| Gold | before 7 Sep 2026 (clean for added wallets) (2025-12-23 to 2026-09-07) | -7.5% | -25.1% | -0.25 / -1.18 | 17 / 6 | -6.7% | -0.7% |
| Silver | since listing (2025-12-28 to 2026-11-25) | +2.1% | +83.3% | 0.34 / 1.33 | 17 / 4 | -52.8% | +35.6% |
| Silver | before 7 Sep 2026 (clean for added wallets) (2025-12-28 to 2026-09-07) | -4.4% | +50.1% | 0.25 / 1.16 | 16 / 3 | -22.5% | -13.7% |
<!-- /v3:wallets -->

Reproduce: `python research/edge/fetch.py && python research/edge/chronos_feats.py && python research/edge/run.py && python research/edge/run_recovery.py`, then `python research/wallets/collect.py && python research/wallets/audit.py && python research/wallets/compare.py && python research/edge/e6.py && python research/publish.py`. Extra packages: `research/requirements.txt`.

## Alerts, pair check and crowd check (v2)

The Signal tab has three extra panels. None of them changes a verdict.

- **Pair check** compares how the top wallets lean on gold and silver and shows the gold/silver price ratio.
- **Crowd check** says how concentrated each metal's vote is and how many wallets would have to close to flip the call.
- **Flip alerts** are opt-in and need no server or secret. The sweep writes `site/feed/gold.xml`, `silver.xml`, `all.xml` (Atom) and `site/data/alerts.json`. Add a feed to any reader, or switch on browser pings on the page (they poll every five minutes while the page is open). A flip only pings when the 95% interval no longer crosses 0.50.

```bash
python -m app.enrich --site-dir site   # add the v2 readings to an existing signal.json, offline
python -m pytest                       # includes the node test for the browser logic
```

## Run it locally

On Windows (PowerShell), with Python 3.11 or newer:

```powershell
git clone https://github.com/PrafullJ0shi/metal-future-forecast
cd metal-future-forecast
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest
python -m app                      # one sweep: writes data/ and site/data/
python -m pytest -q
python -m http.server -d site 8000 # then open http://localhost:8000
```

On macOS or Linux:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m app                     # one sweep: writes data/ and site/data/
python -m pytest
python -m http.server -d site 8000
```

Tests: `python -m pytest -q` on 1 Dec 2026 gave 108 passed, 1 failed (`tests/test_alerts.py::test_enrich_apply_adds_crowding_tilt_and_alert_summary`, which expects a gold flip alert that the current snapshot does not contain).

Rebuild the backtest (about an hour of polite API calls, then seconds of maths):

```bash
pip install matplotlib
python research/backtest/scripts/fetch.py            # market history + today's cohort accounts
python research/backtest/scripts/fetch_positions.py  # each wallet's metal position history
python research/backtest/scripts/prepare.py          # compact inputs (committed)
python research/backtest/scripts/analyze.py          # CSVs, summary.json, site/backtest/backtest.json
python research/backtest/scripts/plot.py             # figures
```

### Scheduling

The sweep workflow lives at [`docs/github-workflow-sweep.yml`](docs/github-workflow-sweep.yml). To switch it on, copy it to `.github/workflows/sweep.yml` (the GitHub web editor works), then set **Settings → Pages → Source** to **GitHub Actions**. Until then the site is served from the `gh-pages` branch and refreshed by hand.

## Layout

```text
app/            sweep: cohort, positions, signal, flows, market tape
site/           static site (no build step): index.html, styles.css, js/, fonts/
data/           latest snapshot, history and cohort (mirrored in site/data/)
research/       backtest scripts, inputs, CSVs, figures and write-up
docs/           README art, roadmap, workflow file
tests/          pytest suite
```

## Limits

- The cohort is ranked on the last month, so a winner today can be a bag holder tomorrow.
- The metal books are small next to BTC: a handful of wallets can swing a call. The interval says how much; read it.
- Positions are a snapshot every 30 minutes. Anything opened and closed in between is invisible.
- Out of sample, neither metal's signal beat simply staying short: gold -7.6% and silver -4.7% against always short (see [Backtest](#backtest)). There is no shown edge.
- The live site on the `gh-pages` branch is refreshed by hand, so it can lag the snapshots committed to `main`.
- The backtest applies today's cohort, PnL and equity to the past (survivorship), and older positions exist only as daily figures. See the [write-up](research/backtest/README.md).

## Roadmap

v2 is planned in [docs/ROADMAP.md](docs/ROADMAP.md): a forward test from stored live snapshots, a gold-silver tilt view, more markets, a fill archive and alerts.

## Credits and licence

Code under the [MIT licence](LICENSE). Fonts are self-hosted: [Luckiest Guy](https://fonts.google.com/specimen/Luckiest+Guy) by Astigmatic (Apache License 2.0, see [`site/fonts/LuckiestGuy-LICENSE.txt`](site/fonts/LuckiestGuy-LICENSE.txt)) and [Nunito](https://fonts.google.com/specimen/Nunito) by Vernon Adams and contributors (SIL Open Font License 1.1, see [`site/fonts/OFL.txt`](site/fonts/OFL.txt)). Market data from the public Hyperliquid API. Design notes in [DESIGN.md](DESIGN.md), history in [CHANGELOG.md](CHANGELOG.md), house rules in [CONTRIBUTING.md](CONTRIBUTING.md). This project was built with AI-assisted coding; every figure comes from a script or data file in this repository.

<p align="center"><sub>Not financial advice. The reading describes public positions; it does not predict prices.</sub></p>
