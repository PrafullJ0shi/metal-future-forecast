// Research tab (v3): preregistered edge tests, AI forecast, recovery rules, wallet audit.
// Plain lab plates: one accent colour, numbers as published in research/research.json. Nothing computed here.
import { pct, num, esc, short } from "./fmt.js";
import { v4Html } from "./research4.js";

const p = (x, d = 1) => pct(x, d);
const n2 = x => num(x, 2);
const ci = c => (c && c[0] != null) ? `${num(c[0], 2)} to ${num(c[1], 2)}` : "–";
const addr = (a, name) => `<a class="addr" href="https://app.hyperliquid.xyz/explorer/address/${esc(a)}" rel="noopener">${esc(name || short(a))}</a>`;

function edgeTable(rows) {
  return `<div class="table-wrap"><table class="data lab"><tr><th>Edge</th><th>Market</th><th>Test span</th><th class="num">Net return</th><th class="num">Sharpe</th><th class="num">Max DD</th><th class="num">Trades</th><th class="num">Buy &amp; hold</th><th class="num">Best base Sharpe</th><th class="num">Sharpe gap CI</th><th>Verdict</th></tr>` +
    rows.map(r => `<tr><td>${esc(r.edge)}</td><td>${esc(r.market)}</td><td>${esc(String(r.span).replace(/ to /g, " → ").replace(/(\d{4}-\d\d)-\d\d/g, "$1"))}</td>
      <td class="num">${p(r.ret)}</td><td class="num">${n2(r.sharpe)}</td><td class="num">${p(r.dd)}</td><td class="num">${num(r.trades, 0)}</td>
      <td class="num">${p(r.hold_ret)}</td><td class="num">${n2(r.best_base_sharpe)} <span class="muted">(${esc(r.best_base)})</span></td>
      <td class="num">${ci(r.ci)}</td><td class="${r.beats ? "acc" : ""}">${r.beats ? "beats baselines" : "does not beat"}</td></tr>`).join("") + `</table></div>`;
}

function recoveryTable(rows) {
  return `<div class="table-wrap"><table class="data lab"><tr><th>Signal</th><th>Bars</th><th>Span</th><th class="num">Trades</th><th class="num">Win rate</th><th class="num">Expectancy (R)</th><th class="num">95% CI (R)</th><th class="num">Total R</th><th class="num">Max DD</th></tr>` +
    rows.map(r => `<tr><td>${esc(r.name)}</td><td>${esc(r.bars)}</td><td>${esc(String(r.span).replace(/ to /g, " → ").replace(/(\d{4}-\d\d)-\d\d/g, "$1"))}</td><td class="num">${num(r.trades, 0)}</td><td class="num">${pct(r.win_rate, 0, false)}</td>
      <td class="num">${num(r.expectancy_R, 3)}</td><td class="num">${ci(r.ci)}</td><td class="num">${num(r.total_R, 1)}</td><td class="num">${p(r.max_dd)}</td></tr>`).join("") + `</table></div>`;
}

function beforeAfter(rows) {
  return `<div class="table-wrap"><table class="data lab"><tr><th>Metal</th><th>Window</th><th class="num">Signal, old list</th><th class="num">Signal, cleaned list</th><th class="num">Sharpe old / clean</th><th class="num">Voters old / clean</th><th class="num">Buy &amp; hold</th><th class="num">Always short</th></tr>` +
    rows.map(r => `<tr><td>${esc(r.metal)}</td><td>${esc(r.window)}</td><td class="num">${p(r.old.ret)}</td><td class="num">${p(r.clean.ret)}</td>
      <td class="num">${n2(r.old.sharpe)} / ${n2(r.clean.sharpe)}</td><td class="num">${num(r.old.voters, 0)} / ${num(r.clean.voters, 0)}</td>
      <td class="num">${p(r.hold)}</td><td class="num">${p(r.short)}</td></tr>`).join("") + `</table></div>`;
}

function walletLists(w) {
  const rem = w.removed.map(r => `<tr><td>${addr(r.address, r.name)}</td><td>${esc(r.reason)}</td><td>${r.voted ? "yes" : "no"}</td></tr>`).join("");
  const add = w.added.map(r => `<tr><td>${addr(r.address, r.name)}</td><td>${esc(r.fastscan || "own-fills human test")}</td><td class="num">$${num(r.pnl, 0)}</td><td class="num">${num(r.buckets, 0)}</td><td class="num">${num(r.days, 0)}</td></tr>`).join("");
  return `<div class="row two lab-row">
    <div><h3 class="ptitle sub">Removed (${w.removed.length})</h3><div class="table-wrap scrolly"><table class="data compact lab"><tr><th>Wallet</th><th>Why</th><th>Ever voted on metals</th></tr>${rem || `<tr><td colspan="3">None</td></tr>`}</table></div></div>
    <div><h3 class="ptitle sub">Added (${w.added.length})</h3><div class="table-wrap scrolly"><table class="data compact lab"><tr><th>Wallet</th><th>Verified by</th><th class="num">Metal PnL, 90d</th><th class="num">Hours with PnL</th><th class="num">Active days</th></tr>${add || `<tr><td colspan="5">None passed every rule</td></tr>`}</table></div></div>
  </div>`;
}

export async function initResearch() {
  const root = document.getElementById("research-body");
  let R;
  try {
    const r = await fetch("research/research.json", { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    R = await r.json();
  } catch {
    root.innerHTML = `<p class="note">The research file did not load. It lives at <code>research/research.json</code> in the repo.</p>`;
    return;
  }
  const c = R.wallets.counts;
  let V4 = "";
  try { const r4 = await fetch("research/v4.json", { cache: "no-store" }); if (r4.ok) V4 = v4Html(await r4.json()); } catch (e) { console.error(e); }
  root.innerHTML = V4 + `
  <article class="lab-plate wide">
    <p class="lab-label">${esc(R.label)}</p>
    <h2 class="lab-h">${esc(R.headline)}</h2>
    <p class="lab-lede">${esc(R.summary)}</p>
    <p class="note">Rules, data and pass bar were committed before any result was computed: <a href="${esc(R.prereg_url)}">PREREGISTRATION.md</a> (commit <code>${esc(R.prereg_commit)}</code>). Costs per side: gold ${pct(R.costs.gold, 2, false)}, silver ${pct(R.costs.silver, 3, false)} (Hyperliquid taker fee + 2 bp slippage). "Beats" needs a higher net Sharpe than every baseline, a higher return than buy-and-hold, and a block-bootstrap interval for the Sharpe gap that sits above zero.</p>
    <figure class="lab-fig"><img src="research/pipeline-dark.svg" alt="${esc(R.pipeline_alt)}" width="1000" height="260" loading="lazy"></figure>
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">1 &middot; Edge candidates against buy-and-hold, flat and 20-day momentum</h2>
    <p class="psub">Daily signal at the close, entry at the next open. Yahoo rows: test span 2016 to Dec 2026, walk-forward. Hyperliquid rows: about one year, funding charged, short sample.</p>
    ${edgeTable(R.edges)}
    <ul class="lab-notes">${R.edge_notes.map(t => `<li>${esc(t)}</li>`).join("")}</ul>
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">2 &middot; Does the AI forecast know anything?</h2>
    <p class="psub">${esc(R.ai.text)}</p>
    <div class="table-wrap"><table class="data lab"><tr><th>Test rows</th><th class="num">LightGBM AUC</th><th class="num">LightGBM hit rate</th><th class="num">Chronos AUC</th><th class="num">Chronos hit rate</th><th class="num">Share of up weeks</th></tr>
      <tr><td>${num(R.ai.rows, 0)}</td><td class="num">${num(R.ai.auc_lgbm, 3)}</td><td class="num">${pct(R.ai.hit_lgbm, 1, false)}</td><td class="num">${num(R.ai.auc_chronos, 3)}</td><td class="num">${pct(R.ai.hit_chronos, 1, false)}</td><td class="num">${pct(R.ai.base_rate_up, 1, false)}</td></tr></table></div>
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">2b &middot; The smart-money lean as a filter</h2>
    <p class="psub">${esc(R.herd_text)}</p>
    <div class="table-wrap"><table class="data lab"><tr><th>Metal</th><th>Rule</th><th>Span</th><th class="num">Net return</th><th class="num">Sharpe</th><th class="num">Trades</th></tr>
    ${R.herd.map(h => `<tr><td>${esc(h.metal)}</td><td>${esc(h.name)}</td><td>${esc(h.span)}</td><td class="num">${p(h.ret)}</td><td class="num">${n2(h.sharpe)}</td><td class="num">${h.trades == null ? "–" : num(h.trades, 0)}</td></tr>`).join("")}</table></div>
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">3 &middot; His recovery rules on hourly bars</h2>
    <p class="psub">${esc(R.recovery_rules)}</p>
    ${recoveryTable(R.recovery)}
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">4 &middot; Wallet audit: market makers and bots out, verified metal traders in</h2>
    <p class="psub">${esc(R.wallets.text)}</p>
    <ul class="lab-stats">
      <li><span>${num(c.pool_screened, 0)}</span>wallets screened</li>
      <li><span>${num(c.live_removed, 0)}</span>removed from the live ${num(c.live_cohort, 0)}</li>
      <li><span>${num(c.live_removed_metal_voters, 0)}</span>of those had held gold or silver</li>
      <li><span>${num(c.added, 0)}</span>verified metal traders added</li>
    </ul>
    <div class="table-wrap"><table class="data compact lab"><tr><th>Removal reason</th><th class="num">Wallets</th></tr>${Object.entries(c.live_removed_by_reason).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="num">${v}</td></tr>`).join("")}</table></div>
    <h3 class="ptitle sub">Signal backtest before and after the clean-up</h3>
    <p class="psub">${esc(R.before_after_text)}</p>
    ${beforeAfter(R.before_after)}
    ${walletLists(R.wallets)}
  </article>
  <article class="lab-plate wide">
    <h2 class="lab-h2">Data sources</h2>
    <ul class="lab-notes">${R.sources.map(t => `<li>${esc(t)}</li>`).join("")}</ul>
  </article>`;
}
