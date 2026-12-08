// Herd tab: the meter, the tiers, fresh entries, the trade plan and the scorecard. Numbers come from data/signal.json "herd"; nothing is recomputed here.
import { usd, px, pct, num, cls, when, ago, esc } from "./fmt.js";
import { lineChart } from "./charts.js";
import { emptyState } from "./app.js";
import { stackTables } from "./stack.js";

const NAMES = { gold: "Gold", silver: "Silver" };
const COLOR = { gold: "#F5B700", silver: "#C0C6CC" };
const INPUT_LABELS = {
  count_all: "Head count, whole list", count_verified: "Head count, verified", count_persistent: "Head count, persistent",
  size_capped: "Dollars, each capped at $500k", fresh_entries: "Fresh entries, last 60 min", trend_24h: "24 hour trend",
  funding: "Funding (crowded side pays, so it counts against)", oi_flow: "Open interest flow",
};
const LABEL_TEXT = { BUY: "BUY", SELL: "SELL", NEUTRAL: "WAIT", WAIT: "WAIT" };
const LABEL_CLS = { BUY: "LONG", SELL: "SHORT", NEUTRAL: "NEUTRAL", WAIT: "NEUTRAL" };

function meterSvg(W, score, label, color) {
  W = Math.max(280, Math.round(W)); const H = 92, L = 16, R = W - 16, y = 34;
  const X = v => L + (v + 100) / 200 * (R - L);
  let s = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Herd meter at ${num(score, 0)} on a scale from minus 100 to plus 100">`;
  s += `<rect x="${X(-100)}" y="${y - 10}" width="${X(-30) - X(-100)}" height="20" rx="10" fill="rgba(255,107,107,.28)"/>`;
  s += `<rect x="${X(-30)}" y="${y - 10}" width="${X(30) - X(-30)}" height="20" fill="rgba(185,166,140,.25)"/>`;
  s += `<rect x="${X(30)}" y="${y - 10}" width="${X(100) - X(30)}" height="20" rx="10" fill="rgba(123,216,143,.28)"/>`;
  s += `<rect x="${X(-100)}" y="${y - 10}" width="${X(100) - X(-100)}" height="20" rx="10" fill="none" stroke="#050302" stroke-width="3"/>`;
  for (const t of [-30, -15, 15, 30]) s += `<line x1="${X(t)}" x2="${X(t)}" y1="${y - 14}" y2="${y + 14}" stroke="#B9A68C" stroke-width="1.2" stroke-dasharray="3 3"/>`;
  const cx = X(Math.max(-100, Math.min(100, score)));
  s += `<circle cx="${cx}" cy="${y}" r="11" fill="${color}" stroke="#050302" stroke-width="3"/>`;
  const t = (v, txt, a = "middle") => `<text x="${X(v)}" y="${y + 36}" text-anchor="${a}" fill="#B9A68C" font-size="11" font-family="Nunito, sans-serif">${txt}</text>`;
  s += W < 520 ? t(-100, "−100", "start") + t(-30, "sell −30") + t(0, "0") + t(30, "+30 buy") + t(100, "+100", "end")
    : t(-100, "−100", "start") + t(-30, "−30 sell") + t(-15, "−15") + t(0, "0") + t(15, "+15") + t(30, "+30 buy") + t(100, "+100", "end");
  return s + `</svg>`;
}

function inputBars(inputs) {
  return `<ul class="hbars">` + Object.entries(INPUT_LABELS).map(([k, label]) => {
    const v = inputs[k];
    if (v == null) return `<li><span class="hb-l">${esc(label)}</span><span class="hb-t"><i class="hb-none">no reading</i></span><span class="hb-v">–</span></li>`;
    const w = Math.min(50, Math.abs(v) * 50), left = v >= 0 ? 50 : 50 - w;
    return `<li><span class="hb-l">${esc(label)}</span><span class="hb-t"><i class="hb-mid"></i><i class="hb-bar ${v >= 0 ? "pos" : "neg"}" style="left:${left}%;width:${w}%"></i></span><span class="hb-v ${cls(v)}">${v > 0 ? "+" : v < 0 ? "−" : ""}${num(Math.abs(v), 2)}</span></li>`;
  }).join("") + `</ul>`;
}

function tierTable(m) {
  const rows = [["Whole list", m.tiers.all], ["Verified", m.tiers.verified], ["Persistent", m.tiers.persistent]];
  return `<div class="table-wrap"><table class="data compact"><tr><th>Tier</th><th class="num">Wallets</th><th class="num">Long</th><th class="num">Short</th><th class="num">Flat</th><th class="num">P(long)</th><th class="num">Net notional</th></tr>` +
    rows.map(([n, t]) => `<tr><td>${n}</td><td class="num">${num(t.tier_total, 0)}</td><td class="num up">${t.long}</td><td class="num down">${t.short}</td><td class="num">${t.flat}</td><td class="num">${t.p_long == null ? "–" : num(t.p_long, 2)}</td><td class="num ${cls(t.net_usd)}">${usd(t.net_usd)}</td></tr>`).join("") + `</table></div>`;
}

function planLadder(W, plan, mark, color) {
  W = Math.max(280, Math.round(W)); const H = 150, L = 12, R = W - 12;
  const lv = [["Stop", plan.stop, "var(--down)"], ["Entry", plan.entry, "#EEF1F4"], ["TP1 (2R, take half)", plan.tp1, "var(--up)"], ["TP2 (4R)", plan.tp2, "var(--up)"]];
  const vals = lv.map(x => x[1]).concat(mark || []);
  const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
  const Y = v => 14 + (1 - (v - lo) / span) * (H - 28);
  let s = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Trade plan: stop ${plan.stop}, entry ${plan.entry}, take profit one ${plan.tp1}, take profit two ${plan.tp2}">`;
  for (const [name, v, c] of lv) s += `<line x1="${L}" x2="${R}" y1="${Y(v)}" y2="${Y(v)}" stroke="${c}" stroke-width="${name === "Entry" ? 2 : 1.4}" ${name === "Entry" ? "" : 'stroke-dasharray="5 5"'}/><text x="${L + 2}" y="${Y(v) - 4}" fill="#B9A68C" font-size="11" font-family="Nunito, sans-serif">${esc(name)}</text><text x="${R}" y="${Y(v) - 4}" text-anchor="end" fill="#EEF1F4" font-size="11" font-family="Nunito, sans-serif">${px(v)}</text>`;
  if (mark) s += `<circle cx="${W / 2}" cy="${Y(mark)}" r="6" fill="${color}" stroke="#050302" stroke-width="2.5"/><text x="${W / 2 + 12}" y="${Y(mark) + 4}" fill="#EEF1F4" font-size="11" font-family="Nunito, sans-serif">now ${px(mark)}</text>`;
  return s + `</svg>`;
}

function planBlock(m, color) {
  const p = m.plan;
  if (!p) return `<p class="note">${!["BUY", "SELL"].includes(m.label) ? "No plan while the meter says WAIT. A plan is written only when the label turns BUY or SELL." : "The call is on, but no plan is open yet."}</p>`;
  const risk = Math.abs(p.entry - p.stop);
  return `<div class="chart" id="plan-${m.metal}" data-plan="1"></div>
  <ul class="stats two"><li><span class="k">Side</span><span class="v ${p.side === "LONG" ? "up" : "down"}">${esc(p.side)}</span></li>
  <li><span class="k">Stop distance</span><span class="v">${pct(p.stop_pct, 2, false)}</span><small>${px(risk)} per ounce; 3 × hourly ATR, capped by liquidation</small></li>
  <li><span class="k">Opened</span><span class="v">${when(p.t_ms)}</span></li><li><span class="k">Plan rule</span><span class="v">half off at TP1</span><small>then the stop moves to entry; 48 h time stop</small></li></ul>`;
}

function entries(m) {
  const ec = m.entry_copy;
  const head = ec.side ? `<p class="big-p"><b class="${ec.side === "LONG" ? "up" : "down"}">${esc(ec.side)}</b> entry-copy: ${ec.n} wallets opened the same side within 60 minutes and none opened the other.</p>`
    : `<p class="note">No entry-copy right now. It needs two or more wallets opening the same side inside 60 minutes with nobody opening the other.</p>`;
  const rows = (m.fresh_entries || []).map(e => `<tr><td>${when(e.t_ms)}</td><td>${esc(e.who)}</td><td><span class="tag ${e.side}">${esc(e.side)}</span></td><td class="num">${usd(e.usd)}</td></tr>`).join("");
  return head + (rows ? `<div class="table-wrap"><table class="data compact"><tr><th>Time</th><th>Wallet</th><th>Side</th><th class="num">Size</th></tr>${rows}</table></div>` : "");
}

function card(m) {
  const color = COLOR[m.metal], name = NAMES[m.metal];
  const pers = m.persistent_side;
  const pt = m.tiers.persistent;
  const pending = m.pending ? ` <span class="note">Pending ${esc(m.pending)} since ${when(m.pending_since_ms)}; it must hold for 60 minutes.</span>` : "";
  return `
  <article class="blob plate herd-card" id="herd-${m.metal}">
    <div class="herd-head"><h2 class="ptitle">${name} herd meter</h2><span class="px">${px(m.mark)}</span></div>
    <div class="verdict-row"><div class="verdict ${LABEL_CLS[m.label]}" aria-label="Herd label ${m.label}">${LABEL_TEXT[m.label]}</div>
      <div><p class="big-p"><b>${num(m.score, 0)}</b> on a scale of −100 to +100</p><p class="slang-sub">${m.since_ms ? `${LABEL_TEXT[m.label] || esc(m.label)} since ${when(m.since_ms)} (${ago(m.since_ms)}).` : ""}${pending}</p></div></div>
    <div class="gauge" data-meter="${m.metal}"></div>
    <p class="psub">${pers ? `The persistent wallets are <b class="${pers === "LONG" ? "up" : "down"}">${pers}</b>: ${pt.long} long, ${pt.short} short.` : (pt.voters < 3 ? `No persistent herd: only ${pt.voters} persistent ${pt.voters === 1 ? "wallet holds" : "wallets hold"} ${name.toLowerCase()}; it needs 3.` : `No persistent herd: ${pt.long} long and ${pt.short} short, so neither side reaches 70%.`)}</p>
    <h3 class="ptitle sub">What feeds the meter</h3>${inputBars(m.inputs)}
    <h3 class="ptitle sub">Who holds it</h3>${tierTable(m)}
    <h3 class="ptitle sub">Fresh entries</h3>${entries(m)}
    <h3 class="ptitle sub">Trade plan</h3>${planBlock(m, color)}
  </article>`;
}

function scoreTable(sc) {
  const rows = (sc.recent || []).map(c => `<tr><td>${when(c.t_ms)}</td><td>${esc(NAMES[c.metal])}</td><td><span class="tag ${c.side}">${esc(c.side)}</span></td><td class="num">${px(c.entry)}</td><td class="num">${px(c.stop)}</td><td class="num">${px(c.tp1)}</td><td class="num">${px(c.tp2)}</td><td>${esc(c.status === "open" ? "open" : c.outcome || "closed")}</td><td class="num ${cls(c.R)}">${c.R == null ? "–" : num(c.R, 2)}</td></tr>`).join("");
  return rows ? `<div class="table-wrap"><table class="data compact"><tr><th>Opened</th><th>Metal</th><th>Side</th><th class="num">Entry</th><th class="num">Stop</th><th class="num">TP1</th><th class="num">TP2</th><th>Outcome</th><th class="num">R</th></tr>${rows}</table></div>` : "";
}

let H = null;
export function drawHerd() {
  if (!H) return;
  for (const k of Object.keys(H.metals)) {
    const m = H.metals[k];
    const mel = document.querySelector(`[data-meter="${k}"]`);
    if (mel) mel.innerHTML = meterSvg(mel.clientWidth, m.score, m.label, COLOR[k]);
    const pl = document.getElementById("plan-" + k);
    if (pl && m.plan) pl.innerHTML = planLadder(pl.clientWidth - 12, m.plan, m.mark, COLOR[k]);
  }
  const hx = document.getElementById("herd-hist");
  if (hx && hx.offsetParent) lineChart(hx, {
    series: Object.keys(H.metals).map(k => ({ color: COLOR[k], width: 2, dots: true, points: (H.metals[k].history || []).map(r => [r[0], r[1]]) })),
    yDomain: [-100, 100], yTicks: [-100, -50, 0, 50, 100], thresholds: [-30, 30], yFmt: v => (v > 0 ? "+" : "") + v,
    xFmt: v => when(v, false).replace(/ \S+$/, ""), xTicks: 4, empty: "The meter history starts with the first herd sweep.",
  });
}

export function initHerd(data) {
  const root = document.getElementById("herd-body");
  H = data.herd;
  if (!H) { root.innerHTML = emptyState("The herd list is not poured yet. The next sweep fills this in."); return; }
  const w = H.wallets, sc = H.scorecard;
  root.innerHTML = `
  <article class="blob plate wide">
    <h2 class="ptitle">The herd, in one place</h2>
    <p class="psub">${esc(H.label)}. A second reading next to the crowd signal: ${num(w.listed, 0)} gold and silver traders who passed a machine screen and a profit screen, ${num(w.verified, 0)} of them verified and ${num(w.persistent, 0)} persistent. The meter blends eight inputs, flips to BUY or SELL only after holding 30 for an hour, and leaves only when it falls back inside 15.</p>
    <ul class="stats"><li><span class="k">Wallets listed</span><span class="v">${num(w.listed, 0)}</span></li><li><span class="k">Verified</span><span class="v">${num(w.verified, 0)}</span></li>
    <li><span class="k">Persistent</span><span class="v">${num(w.persistent, 0)}</span></li><li><span class="k">Poured</span><span class="v">${ago(H.built_ms)}</span></li></ul>
  </article>
  <div class="row two">${Object.keys(H.metals).map(k => card(H.metals[k])).join("")}</div>
  <article class="blob plate wide"><h2 class="ptitle">Herd meter over time</h2>
    <p class="psub">One point per sweep. Dashed lines are the ±30 entry thresholds.</p>
    <div class="chart" id="herd-hist" role="img" aria-label="Herd meter history for gold and silver"></div>
    <div class="legend"><span class="key k-gold"></span>Gold <span class="key k-silver"></span>Silver</div></article>
  <article class="blob plate wide"><h2 class="ptitle">Scorecard of logged calls</h2>
    <p class="psub">${esc(sc.note)} ${sc.closed ? `${sc.closed} closed, mean ${num(sc.mean_R, 2)} R.` : "None closed yet; the record builds from the day this tab went live."} ${sc.open} open.</p>${scoreTable(sc)}</article>`;
  stackTables(root);
  drawHerd();
}
window.addEventListener("redraw", drawHerd);
window.addEventListener("tabshown", () => requestAnimationFrame(drawHerd));
