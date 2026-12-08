// Research tab, v4 section: the herd method on hourly gold and silver, the daily models and the wallet hunt. Numbers as published in research/v4.json.
import { pct, num, esc } from "./fmt.js";

const R2 = x => x == null ? "–" : (x > 0 ? "+" : x < 0 ? "−" : "") + num(Math.abs(x), 2);
const P = x => x == null ? "–" : num(x, 3);
const yes = b => b ? `<td class="acc">yes</td>` : `<td>no</td>`;
const RULES = { a_mean_ci_above_zero: "(a) 95% interval of mean R above zero", b_holm_p_below_005: "(b) beats random entries, Holm p below 0.05",
  c_beats_trend_only: "(c) beats the trend-only meter", d_both_halves_positive: "(d) positive in both halves", e_at_least_30_trades: "(e) at least 30 trades" };
const INPUTS = { count_all: "head count, whole list", count_verified: "head count, verified", count_persistent: "head count, persistent", size_capped: "capped dollars",
  fresh_entries: "fresh entries", trend_24h: "24 hour trend", funding: "funding", oi_flow: "open interest flow" };

function signals(rows) {
  return `<div class="table-wrap"><table class="data lab"><tr><th>Signal</th><th class="num">Trades</th><th class="num">Win rate</th><th class="num">Mean R</th><th class="num">95% CI</th><th class="num">Random entries</th><th class="num">p</th><th class="num">Holm p</th><th class="num">1st half</th><th class="num">2nd half</th></tr>` +
    rows.map(r => `<tr><td>${esc(r.id)} ${esc(r.name)}</td><td class="num">${num(r.trades, 0)}</td><td class="num">${pct(r.win_rate, 0, false)}</td><td class="num">${R2(r.mean_R)}</td>
    <td class="num">${R2(r.ci[0])} to ${R2(r.ci[1])}</td><td class="num">${R2(r.random_mean_R)}</td><td class="num">${P(r.p)}</td><td class="num">${P(r.holm_p)}</td>
    <td class="num">${R2(r.first_half)} <span class="muted">(${r.n_first})</span></td><td class="num">${R2(r.second_half)} <span class="muted">(${r.n_second})</span></td></tr>`).join("") + `</table></div>`;
}

function daily(rows) {
  return `<div class="table-wrap"><table class="data lab"><tr><th>Model</th><th>Metal</th><th>Span</th><th class="num">Net return</th><th class="num">Sharpe</th><th class="num">Buy &amp; hold</th><th class="num">Best baseline Sharpe</th><th class="num">Trades</th><th>Verdict</th></tr>` +
    rows.map(r => `<tr><td>${esc(r.model)}</td><td>${esc(r.metal)}</td><td>${esc(r.span)}</td><td class="num">${pct(r.ret, 1)}</td><td class="num">${num(r.sharpe, 2)}</td><td class="num">${pct(r.hold_ret, 1)}</td>
    <td class="num">${num(r.best_base_sharpe, 2)} <span class="muted">(${esc(String(r.best_base).replace(/_/g, " "))})</span></td><td class="num">${num(r.trades, 0)}</td><td>${esc(r.verdict)}</td></tr>`).join("") + `</table></div>`;
}

export function v4Html(V) {
  const w = V.wallets, rule = V.pass_rule, b = V.best_honest;
  const m2 = V.daily.filter(r => r.model.startsWith("M2"));
  return `
  <article class="lab-plate wide">
    <p class="lab-label">${esc(V.label)}</p>
    <h2 class="lab-h">${esc(V.headline)}</h2>
    <p class="lab-lede">${esc(V.summary)}</p>
    <p class="note">Rules, data and the pass bar were committed before any result: <a href="${esc(V.prereg_url)}">v4 PREREGISTRATION.md</a> (commit <code>${esc(V.prereg_commit)}</code>). Costs per side: gold ${pct(V.test.costs.gold, 2, false)}, silver ${pct(V.test.costs.silver, 3, false)}, plus actual hourly funding. Entry at the next bar's open; a bar that touches both stop and target counts as the stop. Over the test, buy-and-hold lost ${pct(V.buy_hold.gold / 100, 1)} in gold and ${pct(V.buy_hold.silver / 100, 1)} in silver.</p>
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">Herd signals on hourly bars, 1 Apr to 17 Nov 2026</h2>
    <p class="psub">R is the trade's result in units of its risk (entry to stop). "Random entries" is the mean R of the same number of random hours and sides with the same plan, 10,000 draws; p is the share of draws that did at least as well.</p>
    ${signals(V.signals)}
    <h3 class="ptitle sub">Pass rule for the meter (S1), all five needed</h3>
    <div class="table-wrap"><table class="data compact lab"><tr><th>Condition</th><th>Met</th></tr>${Object.entries(RULES).map(([k, t]) => `<tr><td>${t}</td>${yes(rule[k])}</tr>`).join("")}</table></div>
    <p class="note">Best honest variant: ${esc(b.name)}, ${num(b.trades, 0)} trades, mean ${R2(b.mean_R)} R (95% CI ${R2(b.ci_low)} to ${R2(b.ci_high)}), Holm p ${P(b.holm_p)}. Not a pass.</p>
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">Sensitivity and ablation (descriptive only)</h2>
    <p class="psub">Neither table can claim a pass; they show whether the meter result hangs on one setting or one input.</p>
    <div class="row two lab-row">
      <div class="table-wrap"><table class="data compact lab"><tr><th>Entry threshold</th><th class="num">Trades</th><th class="num">Mean R</th></tr>${Object.entries(V.sensitivity).map(([k, v]) => `<tr><td>±${num(+k, 0)}</td><td class="num">${v.trades}</td><td class="num">${R2(v.mean_R)}</td></tr>`).join("")}</table></div>
      <div class="table-wrap"><table class="data compact lab"><tr><th>Meter without</th><th class="num">Trades</th><th class="num">Mean R</th></tr>${Object.entries(V.ablation).map(([k, v]) => `<tr><td>${esc(INPUTS[k] || k)}</td><td class="num">${v.trades}</td><td class="num">${R2(v.mean_R)}</td></tr>`).join("")}</table></div>
    </div>
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">Daily models with more data</h2>
    <p class="psub">M1 adds the 10-year real yield, the broad dollar, VIX, copper and the gold/silver ratio to the v3 model, 2016 to 2026. M2 uses the herd inputs on the short Hyperliquid sample and, as locked, carries no claim. In that falling market a plain short did as well or better: ${m2.map(r => `${esc(r.metal)} ${pct(r.ret, 1)} for the model against ${pct(r.always_short_ret, 1)} for always short`).join("; ")}.</p>
    ${daily(V.daily)}
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">Wallet hunt</h2>
    <p class="psub">Every gold and silver fill for a year (Hydromancer Reservoir), refreshed with the public API to today, screened with the rules above. Machine flags remove; money made adds.</p>
    <ul class="lab-stats">
      <li><span>${num(w.wallets_with_gold_or_silver_fills_in_year, 0)}</span>wallets traded metals in the year</li>
      <li><span>${num(w.machine_flagged_last_60d, 0)}</span>machine-flagged, last 60 days</li>
      <li><span>${num(w.herd_list, 0)}</span>in the herd list</li>
      <li><span>${num(w.verified, 0)}</span>verified</li>
      <li><span>${num(w.persistent, 0)}</span>persistent</li>
      <li><span>${num(w.herd_added_vs_v3, 0)}</span>new against v3</li>
      <li><span>${num(w.v3_cohort_removed_by_v4_machine_rules, 0)}</span>v3 wallets newly removed</li>
    </ul>
    <div class="table-wrap"><table class="data compact lab"><tr><th>Week</th><th class="num">Good</th><th class="num">Verified</th><th class="num">Persistent</th><th class="num">Machine</th></tr>
    ${V.tiers_weekly.filter((_, i, a) => i % 4 === 0 || i === a.length - 1).map(t => `<tr><td>${esc(t.date)}</td><td class="num">${t.good}</td><td class="num">${t.verified}</td><td class="num">${t.persistent}</td><td class="num">${t.machine}</td></tr>`).join("")}</table></div>
    <p class="note">The open interest rebuilt from fills matches the Ironflow series (correlation ${num(V.oi_check["xyz:GOLD"].level_corr, 3)} for gold and ${num(V.oi_check["xyz:SILVER"].level_corr, 3)} for silver over ${num(V.oi_check["xyz:GOLD"].hours, 0)} hours), so the fill archive is complete enough to rebuild positions.</p>
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">v4 data sources</h2>
    <ul class="lab-notes">
      <li>Hydromancer Reservoir <code>fills_perp</code> (Hugging Face, CC BY 4.0): every fill with wallet address in <code>xyz:GOLD</code>, <code>xyz:SILVER</code> and the delisted HIP-3 metal markets, 18 Nov 2025 to 17 Nov 2026.</li>
      <li>Hyperliquid info API: candles, hourly funding and contexts for <code>xyz</code> gold, silver, copper, platinum, palladium, <code>PAXG</code> and the delisted venues; wallet fills and accounts after 17 Nov.</li>
      <li>Ironflow <code>hyperliquid-open-interest</code> (Hugging Face, CC BY-NC 4.0): used only to check the rebuilt open interest.</li>
      <li>Yahoo Finance daily: COMEX gold, silver, copper, the dollar index, 10-year yield, TIP, VIX, GLD, SLV, GDX. FRED: 10-year real yield, broad dollar, breakeven.</li>
    </ul>
  </article>
  <h2 class="lab-h v3-head">v3 research, kept as published</h2>`;
}
