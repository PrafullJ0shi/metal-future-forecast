# Changelog

All notable changes. Dates are UTC.

## v4 (2026-12-08)

Paper / untested, not financial advice; read-only public data.

- **Herd tab.** The herd method from herd-of-top-traders, for metals: good / verified / persistent tiers, the persistent herd's side (70% rule, 3+ holders), entry-copy (2+ wallets on one side inside 60 minutes), an eight-input meter with hysteresis (enter at +-30 held for an hour, leave inside +-15) and an automatic plan for every BUY or SELL (stop, TP1 at 2R for half with the stop to entry, TP2 at 4R), graded on a scorecard. Written by the sweep into `signal.json` and `data/herd_state.json`.
- **More data.** A full year of every gold and silver fill with wallet address (Hydromancer Reservoir), longer HL candles and funding for every metal market including delisted HIP-3 venues, rebuilt open interest checked against Ironflow, and COMEX, dollar, VIX, copper, real-yield context.
- **More wallets.** 152,660 metal wallets screened by week; 38 on the live herd list (33 new), 14 v3 crowd wallets newly removed as machines, 14 herd traders added to the crowd list.
- **Honest test.** Preregistered walk-forward with costs: the meter does not beat random entries, the trend-only meter or buy-and-hold. Best variant (persistent herd) is not significant after correction. Daily models with outside context do not beat the baselines either.
- **Fixes.** Header no longer says "top 500"; the alert test uses a frozen snapshot; data tables stack into rows on phones instead of scrolling sideways.

## v3 (2026-12-06)

Paper / untested, not financial advice; read-only public data.

- **Research tab and preregistered study.** `research/PREREGISTRATION.md` (commit 85947be) fixed the data, costs, baselines, edges and pass bar before any result. 13 tests: gold/silver ratio mean-reversion, funding carry, dollar / real-yield proxy, session effect, and zero-shot Chronos-Bolt small plus walk-forward LightGBM; the recovery rules in `backtesting.py`; the herd lean as a filter. Result: nothing beat buy-and-hold, flat and momentum after costs.
- **Wallet audit.** 6,121 wallets screened, 160 of the live 500 removed (market makers, bots, hedgers, API-like or sub-second traders), 9 verified profitable gold/silver traders added. The sweep reads `data/wallet_screen.json`. Before/after backtest on the Research tab. Full list: `research/wallets/WALLET_LIST.md`.
- **Decluttered site.** Removed the scalp corner (untested, weakest in the herd scorecard), the "Who moved since the last sweep" plate (duplicate of the last-hour view), the long flip-alert copy and `horizon.js`. README roadmap and stale preview removed.

## v2 (unreleased branch)

- **Pair check.** Gold and silver side by side: a see-saw tipped by the gap between the two P(long) readings, both leans on one -1 to +1 scale, the gold/silver price ratio over 180 daily closes with its percentile, and a one-line read. Positioning only, never a ratio forecast.
- **Crowd check.** Per metal: how much of the vote the biggest wallets hold, the number of equal voters it is worth, how many wallets must close to change the call, and four plain soft-spot flags that make a four-step jelly meter (STURDY, SOLID, WOBBLY, JELLY). The sweep now stores each voter's side, weight and notional so this is exact.
- **Flip alerts.** Opt-in and free on a static site: an Atom feed per metal (and one for both) plus `data/alerts.json`, written by the sweep, and a browser-notification switch that polls the JSON every five minutes while the page is open. A flip only pings when the 95% interval clears 0.50; weak flips, flips into NEUTRAL and flips inside a 3-hour cooldown are logged, not pushed.
- **Long vs short and the last hour.** Per metal: a two-sided bar of wallets and of USD notional (shorts left, longs right), and a last-hour view built from a short log of who held what (`pos_log` in `data/cohort.json`): opened / added / trimmed / closed / flipped with wallet short-ids, USD size and time seen, plus a one-line summary. Aggregates reuse `flow.flow_step`, so they match the Flows tab. Resolution is the sweep interval (about 30 minutes).
- **Scalp corner cites Table 5.** After the v1 holding-horizon study landed, the scalp section loads `backtest/backtest.json` and, when a 1h row is present, quotes the main signal's 1-hour hit rate and average net (before/after costs labelled). If the file is missing, it says so and invents nothing. This is a backtest of the main signal held for one hour, not of the scalp lean.
- **Scalp corner.** A short-term lean per metal (SCALP LONG, SCALP SHORT or SIT OUT) with a confidence word and up to three plain reasons, from last-hour wallet flow, the 1h price move and funding. Labelled short-term, not advice and not the main signal; weights are not fitted and no hit rate is claimed.
- `python -m app.enrich` adds the v2 readings to an existing `signal.json` offline.
- **Docs and search (2026-12-01).** README title and summary in plain words, Windows PowerShell setup, the current test result and a limit on the hand-refreshed site; the page gets a canonical URL, Open Graph and Twitter tags, `robots.txt` and `sitemap.xml`.

## v1.0.0 (2026-11-25)

First release, ported from [hyperliquid-btc-signal](https://github.com/PrafullJ0shi/hyperliquid-btc-signal) with the same pipeline and formula.

- **Markets.** `xyz:GOLD` and `xyz:SILVER` on the trade[XYZ] HIP-3 builder dex, checked with `perpDexs` and `metaAndAssetCtxs`. Every other builder dex's GOLD/SILVER is delisted; `PAXG` is shown as a labelled reference only.
- **Signal.** Weighted P(long), 95% bootstrap interval, Beta headcount interval and LONG / SHORT / NEUTRAL verdict for each metal, side by side. Equity is the validator-dex account plus the xyz account, because builder dexes keep separate margin.
- **Flows.** Past-window flow box (1h to 1w), top versus worst-performing cohort, whale tape, liquidations seen in tracked fills, and the open-interest proxy. Whale bars scaled to USD 250k for the smaller metal books.
- **Backtest.** Signal rebuilt from every cohort wallet's metal position history since listing (userFunding), daily and hourly bars, 30d / 90d / hourly-max / since-listing windows with out-of-sample cuts, regime splits, long-only and short-only legs, threshold grid with a tune/test split, fees and funding, and a write-up in [research/backtest](research/backtest).
- **Site.** New cartoon-foundry design (see [DESIGN.md](DESIGN.md)): molten goo wordmark, blob panels, two mascots, crisp SVG charts.
- **Workflow.** Ready-to-paste cron workflow in [docs/github-workflow-sweep.yml](docs/github-workflow-sweep.yml).
