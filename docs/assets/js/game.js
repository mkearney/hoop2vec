// A game's own page: score, win probability chart, biggest swings, box score, and every play.

import { $, $$, esc, isNum, fmt, pct, ord, slugify, art, timeFmt, clamp, onLeave } from "./util.js";
import { app, IS_PRO, PRO } from "./league.js";
import { logo, tcPair } from "./colors.js";
import { showTip, hideTip } from "./tooltip.js";
import { get, BY_ESPN, teams, LAB_ICON, labHref } from "./data.js";
import { playerHref } from "./player.js";
import { LIVE_ON, FEED, REG, QLEN, OTLEN, GAME_S, HALVES, isOT, LIVE, liveModel, feedNick, isFT,
  isOther, pregameFor, readGame } from "./live.js";

// ---------------------------------------------------------------- page pieces
const dpct = (d) => (!isNum(d) ? "" : Math.abs(d) < 0.005 ? "0%" : `${d > 0 ? "+" : "−"}${Math.round(Math.abs(d) * 100)}%`);
const otName = (q) => (q === REG + 1 ? "OT" : `${q - REG}OT`);
const qName = (q) => (isOT(q) ? otName(q) : HALVES ? `${q}H` : ord(q));
const qLong = (q) => (isOT(q) ? (q === REG + 1 ? "Overtime" : otName(q)) : `${ord(q)} ${HALVES ? "half" : "quarter"}`);
const qOf = (q) => (isOT(q) ? (q === REG + 1 ? "overtime" : otName(q)) : `${ord(q)}${HALVES ? " half" : ""}`);   // "the 1st", "the 1st half"
const sideCls = (G, id) => (id === G.home.id ? "h" : "a");
function statusLine(G) {
  const st = G.status, t = st.type || {};
  if (G.state === "pre") return `Tip-off ${new Date(G.date).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}, ${timeFmt(G.date)}`;
  if (G.state === "post") return isOT(G.q) ? "Final, overtime" : "Final";
  if (/HALFTIME/.test(t.name || "")) return "Halftime";
  if (/END_PERIOD/.test(t.name || "")) return `End of the ${qOf(G.q)}`;
  return `${qLong(G.q)} · ${esc(st.displayClock || "")}`;
}
const BALL = `<svg class="poss" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="5.5"/><path d="M.5 6h11M6 .5v11M2.1 2.1q2.6 3.9 0 7.8M9.9 2.1q-2.6 3.9 0 7.8"/></svg>`;
function heroSide(G, t) {
  const name = t.site ? `<a href="#/team/${slugify(t.site.team)}">${esc(t.nick)}</a>` : esc(t.nick);
  const ball = G.state === "in" && G.poss === t.id && !/HALFTIME|END_PERIOD/.test((G.status.type || {}).name || "") ? `<span class="sr">has the ball</span>${BALL}` : "";
  const won = G.final && ((t.side === "home" && G.final.hs > G.final.as) || (t.side === "away" && G.final.as > G.final.hs));
  return `<div class="lg-side ${t.side}${G.final && !won ? " lost" : ""}">
      ${logo(t, "lg")}<div class="lg-name"><span class="nm">${name}${ball}</span>
        <span class="small faint">${esc(t.record || "")}</span></div>
      <b class="lg-score num" data-side="${t.side}">${G.state === "pre" ? "" : t.score}</b></div>`;
}
// after the game: who won, what the forecast said, and the winner's lowest point along the way
function finalLine(G, pre) {
  const { hs, as } = G.final;
  const w = hs > as ? G.home : G.away, of = (p) => (w === G.home ? p : 1 - p);
  const low = G.points.filter((p) => !p.end).reduce((m, p) => (!m || of(p.wp) < of(m.wp) ? p : m), null);
  const bits = [`${esc(w.nick)} win.`];
  if (isNum(pre)) bits.push(`Before tip-off, the model gave them ${pct(of(pre))}.`);
  if (low && of(low.wp) < 0.5) bits.push(`Their lowest point was ${pct(of(low.wp))}, ${qName(low.q)} ${esc(low.play ? low.play.clk : "")}.`);
  return `<div class="lg-wp"><p class="small muted lg-wp-note">${bits.join(" ")}</p></div>`;
}
function heroHTML(G) {
  const pre = G.pg ? G.pg.p_home : null;
  const wpH = isNum(G.wp) ? G.wp : G.state === "pre" ? pre : null;
  const since = isNum(pre) && isNum(G.wp) && G.state !== "pre" && !G.final ? G.wp - pre : null;
  const wpLine = G.final ? (LIVE ? finalLine(G, pre) : "") : isNum(wpH) ? `<div class="lg-wp">
        <div class="lg-wp-nums"><span class="a"><b class="num">${pct(1 - wpH)}</b> ${esc(G.away.abbr)}</span><span class="lg-wp-k">${G.state === "pre" ? "Pregame win probability" : "Win probability"}</span><span class="h">${esc(G.home.abbr)} <b class="num">${pct(wpH)}</b></span></div>
        <div class="prob lg-bar" role="img" aria-label="${esc(`${G.away.nick} ${pct(1 - wpH)}, ${G.home.nick} ${pct(wpH)}`)}"><i style="width:${(1 - wpH) * 100}%"></i><i style="width:${wpH * 100}%"></i></div>
        ${G.state === "pre" ? "" : `<p class="small faint lg-wp-note">${isNum(pre) ? `Before tip-off: ${esc(pre >= 0.5 ? G.home.nick : G.away.nick)} ${pct(Math.max(pre, 1 - pre))}.` : ""}${isNum(since) && Math.abs(since) >= 0.005 ? ` Since then, ${esc(since > 0 ? G.home.nick : G.away.nick)} ${dpct(Math.abs(since))}.` : ""}</p>`}
      </div>` : "";
  return `
      ${heroSide(G, G.away)}
      <div class="lg-mid">
        <span class="lg-clock">${statusLine(G)}</span>
        ${G.state === "pre" && G.venue ? `<span class="small faint">${esc(G.venue)}</span>` : ""}
        ${G.state !== "pre" && G.home.lines.length ? lineScore(G) : ""}
      </div>
      ${heroSide(G, G.home)}
      ${wpLine}`;
}
function lineScore(G) {
  const n = Math.max(G.home.lines.length, G.away.lines.length, REG);
  const hd = Array.from({ length: n }, (_, k) => `<th>${k < REG ? k + 1 : otName(k + 1)}</th>`).join("");
  const row = (t) => `<tr><th scope="row">${esc(t.abbr)}</th>${Array.from({ length: n }, (_, k) => `<td>${esc(t.lines[k] ?? "")}</td>`).join("")}<td class="tot">${t.score}</td></tr>`;
  return `<table class="lg-lines" aria-label="Score by ${HALVES ? "half" : "quarter"}"><thead><tr><th></th>${hd}<th class="tot">T</th></tr></thead><tbody>${row(G.away)}${row(G.home)}</tbody></table>`;
}

// the win probability chart: the visitors' chance on top and the home team's below, the same order as the score,
// the whole game across
function wpChart(el, G) {
  const pts = G.points;
  if (pts.length < 2) { el.innerHTML = `<p class="faint small lg-empty">${G.state === "pre" ? "The chart starts at tip-off." : "Waiting for the first plays."}</p>`; return; }
  const nOT = Math.max(0, G.q - REG, ...pts.map((p) => (p.t > GAME_S ? Math.ceil((p.t - GAME_S) / OTLEN) : 0)));
  const T = GAME_S + nOT * OTLEN;
  const W = Math.round(clamp(el.clientWidth || 720, 280, 1100)), H = W < 520 ? 210 : 260, P = { l: 40, r: 10, t: 14, b: 26 };
  const x = (t) => P.l + (clamp(t, 0, T) / T) * (W - P.l - P.r);
  const y = (w) => P.t + w * (H - P.t - P.b);   // w is the home team's chance, so the home side is the lower half
  const y50 = y(0.5);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.wp).toFixed(1)}`).join("");
  const area = `${line}L${x(pts[pts.length - 1].t).toFixed(1)},${y50}L${x(pts[0].t).toFixed(1)},${y50}Z`;
  const qs = [...Array(REG - 1).keys()].map((k) => (k + 1) * QLEN).concat([...Array(nOT).keys()].map((k) => GAME_S + k * OTLEN));
  const qLab = [...Array(REG).keys()].map((k) => `<text x="${x(k * QLEN + QLEN / 2)}" y="${H - 7}" text-anchor="middle">${qLong(k + 1).replace(" quarter", "")}</text>`).join("")
    + [...Array(nOT).keys()].map((k) => `<text x="${x(GAME_S + (k + 0.5) * OTLEN)}" y="${H - 7}" text-anchor="middle">${k ? `${k + 1}OT` : "OT"}</text>`).join("");
  const grid = [0.25, 0.75].map((w) => `<line class="grid-line" x1="${P.l}" x2="${W - P.r}" y1="${y(w)}" y2="${y(w)}"/><text x="${P.l - 7}" y="${y(w) + 4}" text-anchor="end" class="${w > 0.5 ? "th" : "ta"}">75%</text>`).join("")
    + `<line class="mid-line" x1="${P.l}" x2="${W - P.r}" y1="${y50}" y2="${y50}"/><text x="${P.l - 7}" y="${y50 + 4}" text-anchor="end">50%</text>`
    + qs.map((t) => `<line class="q-line" x1="${x(t)}" x2="${x(t)}" y1="${P.t}" y2="${H - P.b}"/>`).join("");
  const lastP = pts[pts.length - 1];
  const nowM = G.state === "in" ? `<circle class="now-ring" cx="${x(lastP.t)}" cy="${y(lastP.wp)}" r="9"/><circle class="now-pt" cx="${x(lastP.t)}" cy="${y(lastP.wp)}" r="4.2"/>` : "";
  const lab = (t, top) => `<g class="wp-team ${t === G.home ? "h" : "a"}"><text x="${P.l + 8}" y="${top ? P.t + 15 : H - P.b - 8}">${esc(t.nick)}</text></g>`;
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="wp-svg" role="img" aria-label="${esc(`Win probability through the game. ${G.home.nick} ${pct(lastP.wp)}, ${G.away.nick} ${pct(1 - lastP.wp)}${G.final ? " at the end" : " now"}.`)}">
      <defs><clipPath id="wp-top"><rect x="0" y="0" width="${W}" height="${y50}"/></clipPath><clipPath id="wp-bot"><rect x="0" y="${y50}" width="${W}" height="${H - y50}"/></clipPath></defs>
      ${grid}${qLab}
      <path d="${area}" class="wp-area a" clip-path="url(#wp-top)"/><path d="${area}" class="wp-area h" clip-path="url(#wp-bot)"/>
      <path d="${line}" class="wp-line a" clip-path="url(#wp-top)"/><path d="${line}" class="wp-line h" clip-path="url(#wp-bot)"/>
      ${lab(G.away, true)}${lab(G.home, false)}${nowM}
      <line class="hover-line" x1="0" x2="0" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      <circle class="hover-pt" r="4.5" style="display:none"/>
      <rect class="wp-hit" x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent"/></svg>`;
  const svg = $("svg", el), hit = $(".wp-hit", el), hl = $(".hover-line", el), hp = $(".hover-pt", el);
  const move = (e) => {
    const b = svg.getBoundingClientRect(), t = ((((e.clientX - b.left) / b.width) * W - P.l) / (W - P.l - P.r)) * T;
    let best = pts[0];
    for (const p of pts) if (p.t <= t) best = p;     // the latest state at that point in the game
    hl.setAttribute("x1", x(best.t)); hl.setAttribute("x2", x(best.t)); hl.style.display = "";
    hp.setAttribute("cx", x(best.t)); hp.setAttribute("cy", y(best.wp)); hp.setAttribute("class", `hover-pt ${best.wp >= 0.5 ? "h" : "a"}`); hp.style.display = "";
    const pl = best.play;
    const when = best.end ? "Final" : best.now ? `${qName(best.q)} ${esc(G.status.displayClock || "")}` : best.start && !pl ? `Start of the ${qOf(best.q)}` : `${qName(best.q)} ${esc(pl ? pl.clk : "")}`;
    showTip(`<div class="wp-tip"><div class="wp-tip-h"><b>${when}</b><span class="faint">${esc(G.away.abbr)} ${best.as}, ${esc(G.home.abbr)} ${best.hs}</span></div>
        <div class="wp-tip-p"><span class="${best.wp >= 0.5 ? "h" : "a"}">${esc(best.wp >= 0.5 ? G.home.nick : G.away.nick)} ${pct(Math.max(best.wp, 1 - best.wp))}</span></div>
        ${pl && !best.end && !best.now ? `<div class="wp-tip-t">${esc(pl.text.slice(0, 180))}</div>` : ""}</div>`, e);
  };
  const out = () => { hl.style.display = hp.style.display = "none"; hideTip(); };
  hit.addEventListener("pointermove", move);
  hit.addEventListener("pointerdown", (e) => { move(e); });
  hit.addEventListener("pointerleave", out);
  hit.addEventListener("pointercancel", out);
}

// The biggest swings: single moments and runs, whichever moved win probability the most, none overlapping, so a run
// counts once instead of as three separate threes. A run is up to four minutes of game clock in which the team it
// helped scored at least twice, outscored the other team, and lost no more than 10 points of win probability on any
// one moment (late in a close game every basket is its own swing). Its change is the sum of its moments' changes, so
// not the jumps at period breaks.
const SWING_S = 240, SWING_BACK = 0.1;
function swingsOf(G, n = 5) {
  const pts = G.points.filter((x) => !x.end && !x.now);
  const cum = [];
  pts.forEach((x, k) => { cum[k] = (k ? cum[k - 1] : 0) + (k ? x.dwp || 0 : 0); });
  const scores = (x, side) => (side > 0 ? x.hs - x.plays[0].hs0 : x.as - x.plays[0].as0) > 0;   // that side scored here
  const taken = [], out = [];
  while (out.length < n) {
    let best = null;
    for (let i = 0; i < pts.length; i++) {
      let hi = 0, lo = 0, hn = 0, an = 0;   // the worst moment each way so far, and each side's scoring moments
      for (let j = i + 1; j < pts.length && pts[j].t - pts[i].t <= SWING_S; j++) {
        const x = pts[j];
        if (x.plays.length) { hi = Math.max(hi, x.dwp || 0); lo = Math.min(lo, x.dwp || 0); hn += scores(x, 1); an += scores(x, -1); }
        if (!x.plays.length || taken.some(([a, b]) => i < b && j > a)) continue;
        const d = cum[j] - cum[i], net = (x.hs - pts[i].hs) - (x.as - pts[i].as);
        if (j > i + 1 && (Math.sign(net) !== Math.sign(d) || (d > 0 ? hn < 2 || lo < -SWING_BACK : an < 2 || hi > SWING_BACK))) continue;
        if (!best || Math.abs(d) > Math.abs(best.d)) best = { i, j, d };
      }
    }
    if (!best || Math.abs(best.d) < 0.005) break;
    while (best.j > best.i + 1 && !pts[best.i + 1].dwp) best.i++;   // start at the first moment that moved anything
    taken.push([best.i, best.j]);
    out.push({ ...best, from: pts[best.i], moments: pts.slice(best.i + 1, best.j + 1) });
  }
  return out;
}
const nameIn = (text) => (/^(.+?) (?:makes|misses) /.exec(text) || [])[1] || "";
// one moment's plays in a line: the shot and its free throw read as one play
function momentText(x) {
  const real = x.plays.filter((p) => !isOther(p));
  const fts = real.filter(isFT), shot = real.find((p) => p.scoring && !isFT(p));
  if (!shot && !fts.length) return real.slice(-3).map((p) => p.text).join(". ") || (x.play || {}).text || "";   // a stop: the miss and the rebound
  if (!fts.length || (!shot && fts.length === 1)) return (shot || fts[0]).text;
  const made = fts.filter((p) => p.scoring).length;
  if (shot && fts.length === 1) return `${shot.text}, ${made ? "and the free throw" : "but misses the free throw"}`;
  const who = nameIn(fts[0].text);
  const ftT = made === 0 ? `misses ${fts.length === 2 ? "both" : `all ${fts.length}`} free throws` : `makes ${made} of ${fts.length} free throws`;
  return shot ? `${shot.text}, then ${who === nameIn(shot.text) ? "" : `${who} `}${ftT}` : `${who} ${ftT}`;
}
function swingsHTML(G) {
  const top = swingsOf(G).sort((a, b) => a.i - b.i);   // picked by size, shown in game order
  if (!top.length) return `<p class="faint small">Nothing yet.</p>`;
  const names = {};
  for (const blk of G.box.players || []) for (const a of ((blk.statistics || [])[0] || {}).athletes || []) if (a.athlete) names[String(a.athlete.id)] = a.athlete.shortName || a.athlete.displayName;
  const pts = (p) => (p.hs1 - p.hs0) + (p.as1 - p.as0);
  return `<ol class="swings">${top.map(({ d, from, moments }) => {
    const t = d > 0 ? G.home : G.away, o = t === G.home ? G.away : G.home, x = moments[moments.length - 1], first = moments[0];
    const run = moments.length > 1, clk = (m) => `${qName(m.q)} ${esc(m.play.clk)}`;
    let when = clk(x), text = esc(momentText(x));
    if (run) {
      const by = (side) => (side === G.home ? x.hs - from.hs : x.as - from.as);
      const who = new Map();
      for (const m of moments) for (const p of m.plays) if (pts(p) > 0 && p.team === t.id) { const k = names[p.pid] || nameIn(p.text); if (k) who.set(k, (who.get(k) || 0) + pts(p)); }
      when = `${clk(first)} to ${first.q === x.q ? esc(x.play.clk) : clk(x)}`;
      text = `<span class="sw-n">${esc(t.abbr)} ${by(t)}-${by(o)} run</span>: ${[...who].sort((a, b) => b[1] - a[1]).map(([k, v]) => `<span class="sw-n">${esc(k)} ${v}</span>`).join(", ")}`;
    }
    return `<li><span class="sw-amt ${sideCls(G, t.id)}">${dpct(Math.abs(d)).replace("+", "")}<span class="sw-who">${esc(t.abbr)}</span></span>
        <span class="sw-body"><span class="small faint">${when} · ${esc(G.away.abbr)} ${x.as}, ${esc(G.home.abbr)} ${x.hs}</span><span class="sw-text">${text}</span></span></li>`;
  }).join("")}</ol>`;
}

// team numbers and the players' lines, from the feed's box score
function boxTeams(G) {
  const out = {};
  for (const t of G.box.teams || []) {
    const s = {};
    for (const x of t.statistics || []) s[x.name] = x.displayValue;
    out[String((t.team || {}).id)] = s;
  }
  return out;
}
function numbersHTML(G) {
  const B = boxTeams(G), a = B[G.away.id], h = B[G.home.id];
  if (!a || !h) return `<p class="faint small">Nothing yet.</p>`;
  const ma = (s) => { const m = /^(\d+)-(\d+)$/.exec(s || ""); return m ? [+m[1], +m[2]] : null; };
  const shoot = (k) => (s) => { const v = ma(s[k]); return v ? { txt: `${v[0]}-${v[1]}`, sub: v[1] ? `${Math.round((100 * v[0]) / v[1])}%` : "", v: v[1] ? v[0] / v[1] : null } : null; };
  const n = (k) => (s) => (isNum(parseFloat(s[k])) ? { txt: s[k], v: parseFloat(s[k]) } : null);
  const rows = [
    ["Field goals", shoot("fieldGoalsMade-fieldGoalsAttempted"), "Made and attempted, and the share that went in."],
    ["Threes", shoot("threePointFieldGoalsMade-threePointFieldGoalsAttempted"), "Three-pointers made and attempted."],
    ["Free throws", shoot("freeThrowsMade-freeThrowsAttempted"), "Free throws made and attempted."],
    ["Rebounds", n("totalRebounds"), "All rebounds."],
    ["Offensive rebounds", n("offensiveRebounds"), "Rebounds of the team's own misses, which give it another shot."],
    ["Assists", n("assists"), "Passes that led straight to a basket."],
    ["Turnovers", n("totalTurnovers"), "Possessions lost without a shot. Fewer is better."],
    ["Steals", n("steals"), "Turnovers forced by taking the ball."],
    ["Blocks", n("blocks"), "Shots blocked."],
    ["Points in the paint", n("pointsInPaint"), "Points scored close to the basket."],
    ["Fast break points", n("fastBreakPoints"), "Points scored in transition, before the defense sets up."],
    ["Largest lead", n("largestLead"), "The biggest lead the team had."],
  ];
  const lower = new Set(["Turnovers"]);
  return `<table class="lg-num"><thead><tr><th class="l" scope="col"><span class="sr">Stat</span></th><th scope="col">${logo(G.away)}<span class="sr">${esc(G.away.nick)}</span></th><th scope="col">${logo(G.home)}<span class="sr">${esc(G.home.nick)}</span></th></tr></thead><tbody>
      ${rows.map(([k, f, tipT]) => {
      const va = f(a), vh = f(h);
      const b = !va || !vh || !isNum(va.v) || !isNum(vh.v) || va.v === vh.v ? "" : (lower.has(k) ? va.v < vh.v : va.v > vh.v) ? "a" : "h";
      const cell = (v) => (v ? `${esc(v.txt)}${v.sub ? ` <span class="faint small">${v.sub}</span>` : ""}` : "–");
      return `<tr><th class="l" scope="row" title="${esc(tipT)}">${k}</th><td class="${b === "a" ? "lead a" : ""}">${cell(va)}</td><td class="${b === "h" ? "lead h" : ""}">${cell(vh)}</td></tr>`;
    }).join("")}
      </tbody></table>`;
}
function playersHTML(G) {
  const rows = [];
  for (const blk of G.box.players || []) {
    const tid = String((blk.team || {}).id), s0 = (blk.statistics || [])[0];
    if (!s0 || !G.T[tid]) continue;
    for (const a of s0.athletes || []) {
      if (!a.stats || !a.stats.length || a.didNotPlay) continue;
      const v = Object.fromEntries(s0.keys.map((k, i) => [k, a.stats[i]]));
      const ath = a.athlete || {};
      rows.push({ team: tid, pid: ath.id, name: ath.shortName || ath.displayName || "", full: ath.displayName || "", min: +v.minutes || 0, pts: +v.points || 0,
        reb: +v.rebounds || 0, ast: +v.assists || 0, pm: v.plusMinus });
    }
  }
  const ps = rows.filter((p) => p.min > 0).sort((a, b) => b.pts - a.pts || b.min - a.min);
  if (!ps.length) return `<p class="faint small">Nothing yet.</p>`;
  const link = (p) => { const t = G.T[p.team].site; return t && p.pid ? `<a href="${playerHref(t.team, p.pid)}" title="${esc(p.full)}">${esc(p.name)}</a>` : esc(p.name); };
  const pm = (v) => { const x = parseFloat(v); return isNum(x) ? `<span class="${x > 0 ? "pos" : x < 0 ? "neg" : ""}">${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x)}</span>` : "–"; };
  const hasPM = ps.some((p) => isNum(parseFloat(p.pm)));   // college box scores don't have plus-minus
  const row = (p) => `<tr><td class="l"><span class="teamcell">${logo(G.T[p.team])}<span class="nm"><b>${link(p)}</b></span></span></td><td class="num hide-xs">${p.min}</td><td class="num"><b>${p.pts}</b></td><td class="num">${p.reb}</td><td class="num">${p.ast}</td>${hasPM ? `<td class="num">${pm(p.pm)}</td>` : ""}</tr>`;
  return `<table class="lg-pl"><thead><tr><th class="l" scope="col">Player</th><th scope="col" class="hide-xs" title="Minutes played.">Min</th><th scope="col" title="Points.">Pts</th><th scope="col" title="Rebounds.">Reb</th><th scope="col" title="Assists.">Ast</th>${hasPM ? `<th scope="col" title="Plus-minus: the team's points minus the other team's while the player was on the floor.">+/−</th>` : ""}</tr></thead>
      <tbody>${ps.slice(0, 10).map(row).join("")}</tbody></table>
      <p class="note">The game's top 10 scorers.</p>`;
}

// every play, newest first, by period
function playsHTML(G, open) {
  const byQ = new Map();
  for (const p of G.plays) { if (p.q >= 1 && !/Substitution/.test(p.typ)) { if (!byQ.has(p.q)) byQ.set(p.q, []); byQ.get(p.q).push(p); } }
  const curQ = G.state === "in" ? G.q : null;
  const out = [];
  for (const q of [...byQ.keys()].sort((a, b) => b - a)) {
    const ps = byQ.get(q), lastP = ps[ps.length - 1];
    const startPt = G.points.find((x) => x.q === q), endPts = G.points.filter((x) => x.q === q);
    const endPt = endPts[endPts.length - 1];
    let dw = startPt && endPt && startPt !== endPt ? endPt.wp - startPt.wp : null;
    const who = isNum(dw) ? (dw >= 0 ? G.home : G.away) : null;
    const pa = lastP.as1 - (ps[0].as0 ?? 0), ph = lastP.hs1 - (ps[0].hs0 ?? 0);
    const rows = ps.slice().reverse().map((p) => {
      const t = G.T[p.team];
      if (isOther(p)) return `<li class="pl other"><span class="pl-when mono">${esc(p.clk)}</span>${t ? logo(t) : `<span class="logo"></span>`}<span class="pl-text">${esc(p.text || p.typ)}</span></li>`;
      const dwT = isNum(p.dwp) && t ? (t.side === "home" ? p.dwp : -p.dwp) : null;   // the change for the play's team
      const big = isNum(p.dwp) && Math.abs(p.dwp) >= 0.05;   // tinted with the color of the team it helped
      return `<li class="pl${p.hs1 !== p.hs0 || p.as1 !== p.as0 ? " scoring" : ""}${big ? ` big ${p.dwp > 0 ? "h" : "a"}` : ""}">
          <span class="pl-when mono">${esc(p.clk)}</span>${t ? logo(t) : `<span class="logo"></span>`}
          <span class="pl-text">${esc(p.text || p.typ)}</span>
          <span class="pl-sc num">${p.as1}–${p.hs1}</span>
          <span class="pl-wp num ${isNum(dwT) ? (dwT > 0.004 ? "up" : dwT < -0.004 ? "dn" : "") : ""}" title="Change in ${esc(t ? t.nick : "the team")}'s win probability">${isNum(dwT) ? dpct(dwT) : ""}</span></li>`;
    }).join("");
    const isCur = q === curQ;
    const isOpen = open.has(q) || (isCur && !open.has(-q));
    out.push(`<details class="per${isCur ? " cur" : ""}" data-q="${q}"${isOpen ? " open" : ""}>
        <summary><span class="dr-main"><b>${qLong(q)}${isCur ? " · in progress" : ""}</b><span class="small faint">${esc(G.away.abbr)} ${pa}, ${esc(G.home.abbr)} ${ph} in the period · ${esc(G.away.abbr)} ${lastP.as1}, ${esc(G.home.abbr)} ${lastP.hs1} after it</span></span>
          ${who && Math.abs(dw) >= 0.005 ? `<span class="dr-wp num" title="Change in win probability over the period">${esc(who.abbr)} ${dpct(Math.abs(dw))}</span>` : "<span></span>"}<span class="chev" aria-hidden="true"></span></summary>
        <ol class="pls">${rows}</ol></details>`);
  }
  return out.join("") || `<p class="faint small" style="padding:14px 18px">No plays yet.</p>`;
}

function pregameHTML(G) {
  const g = G.pg;
  if (!g) return "";
  const h = G.home, a = G.away, fav = g.p_home >= 0.5 ? h : a;
  const sc = isNum(g.pts_home) ? `, ${esc(a.abbr)} ${Math.round(g.pts_away)}, ${esc(h.abbr)} ${Math.round(g.pts_home)}` : "";
  const lab = g.team_a && g.team_b ? `<a class="lab-a small" href="${labHref(g.team_a, g.team_b, g.loc)}">${LAB_ICON}Matchup Lab →</a>` : "";
  return `<div class="card lg-pre"><h2>Before tip-off</h2>
      <p style="margin:0">${esc(fav.nick)} by ${fmt(Math.abs(g.pre), 1)}${sc}. ${esc(fav.nick)} ${pct(Math.max(g.p_home, 1 - g.p_home))} to win.</p>
      <div class="g-foot" style="margin-top:10px"><span class="small faint">The game model's forecast, made before tip-off.</span>${lab}</div></div>`;
}

// ---------------------------------------------------------------- the page
const POLL = { in: 20000, pre: 60000 };
async function viewGame(id) {
  if (!LIVE_ON) { location.hash = "#/games"; return; }
  const [games] = await Promise.all([get("games.json", true), liveModel(), teams()]);
  let G = null, pg = null, timer = 0, ticker = 0, fails = 0, lastOk = 0, alive = true, ro = null;
  const open = new Set();   // periods the reader opened (-q: the period in progress, closed by the reader)
  const fetchGame = async () => {
    const r = await fetch(`${FEED}/summary?event=${encodeURIComponent(id)}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  };
  app.innerHTML = `<div class="loading">${art("mark")}<span>Loading the game…</span></div>`;
  const draw = (js) => {
    const prev = G;
    if (!pg) {
      const comp = (js.header && js.header.competitions || [])[0] || {}, side = (k) => ((comp.competitors || []).find((c) => c.homeAway === k) || {}).team || {};
      const siteName = (t) => (BY_ESPN[String(t.id)] || {}).team || feedNick(t);
      pg = pregameFor(games, id, siteName(side("away")), siteName(side("home")), comp.date, side("home").id);
    }
    G = readGame(js, pg);
    const title = `${G.away.abbr} ${G.state === "pre" ? "at" : `${G.away.score}, ${G.home.abbr} ${G.home.score}`}${G.state === "pre" ? ` ${G.home.abbr}` : ""}`;
    document.title = `${G.state === "in" ? "● " : ""}${title} · ${G.state === "post" ? "Final" : G.state === "in" ? `${qName(G.q)} ${G.status.displayClock || ""}` : IS_PRO ? PRO : "Preview"} · hoop2vec`;
    if (!prev) {
      app.innerHTML = `<div class="lg-page" data-tc="${esc(tcPair(G.away, G.home, G.neutral ? "" : "2"))}">
          <div class="lg-top"><a class="back" href="#/games">← Games</a><span class="lg-state" id="lg-state"></span></div>
          <section class="card lg-hero" id="lg-hero" aria-label="Score"></section>
          <div class="sr" aria-live="polite" id="lg-say"></div>
          <div class="lg-grid">
            <div class="lg-main">
              <div class="card lg-chart-card" ${LIVE ? "" : "hidden"}><div class="section-head"><h2>Win probability</h2><span class="small faint">After every play · <a href="#/method?card=wp">how it works</a></span></div><div class="chart" id="lg-chart"></div></div>
              <div class="card flush lg-plays lg-ingame"><div class="section-head lg-pad"><h2>Play-by-play</h2><span class="small faint lg-legend"><span>Score: visitors first</span><span>%: change in that team's win chance</span></span></div><div id="lg-plays"></div></div>
            </div>
            <aside class="lg-side-col">
              <div class="card lg-ingame" data-live="1"><h2>Biggest swings</h2><div id="lg-swings"></div></div>
              <div class="card lg-ingame"><h2>By the numbers</h2><div id="lg-nums"></div></div>
              <div class="card lg-ingame"><h2>Players</h2><div id="lg-players"></div></div>
              <div id="lg-pre"></div>
            </aside>
          </div></div>`;
      $("#lg-plays").addEventListener("toggle", (e) => {
        const d = e.target.closest && e.target.closest("details.per"); if (!d) return;
        const q = +d.dataset.q, cur = d.classList.contains("cur");
        if (cur) { if (d.open) open.delete(-q); else open.add(-q); } else if (d.open) open.add(q); else open.delete(q);
      }, true);
    }
    $$(".lg-ingame").forEach((el) => { el.hidden = G.state === "pre" || (el.dataset.live && !LIVE); });
    const was = $$("#lg-hero .lg-bar i").map((i) => i.style.width);
    $("#lg-hero").innerHTML = heroHTML(G);
    const bar = $$("#lg-hero .lg-bar i");     // the bar moves from where it was
    if (was.length === 2 && bar.length === 2) {
      const now = bar.map((i) => i.style.width);
      bar.forEach((i, k) => { i.style.width = was[k]; });
      requestAnimationFrame(() => requestAnimationFrame(() => bar.forEach((i, k) => { i.style.width = now[k]; })));
    }
    $("#lg-hero").classList.toggle("is-live", G.state === "in");
    if (prev) for (const t of ["home", "away"]) if (prev[t].score !== G[t].score) { const el = $(`.lg-score[data-side="${t}"]`); if (el) el.classList.add("bump"); }
    if (LIVE) { wpChart($("#lg-chart"), G); $("#lg-swings").innerHTML = swingsHTML(G); }
    if (LIVE && !prev && window.ResizeObserver) {   // redraw the chart when its width changes (rotation, window resize)
      let w0 = $("#lg-chart").clientWidth, rt = 0;
      ro = new ResizeObserver(() => { const w = $("#lg-chart") && $("#lg-chart").clientWidth; if (w && Math.abs(w - w0) > 8) { w0 = w; clearTimeout(rt); rt = setTimeout(() => G && wpChart($("#lg-chart"), G), 120); } });
      ro.observe($("#lg-chart"));
    }
    $("#lg-nums").innerHTML = numbersHTML(G);
    $("#lg-players").innerHTML = playersHTML(G);
    $("#lg-plays").innerHTML = playsHTML(G, open);
    $("#lg-pre").innerHTML = pregameHTML(G);
    if (prev && (prev.home.score !== G.home.score || prev.away.score !== G.away.score || prev.state !== G.state)) {
      $("#lg-say").textContent = `${G.away.nick} ${G.away.score}, ${G.home.nick} ${G.home.score}. ${statusLine(G).replace(/<[^>]+>/g, "")}.`;
    }
    lastOk = Date.now(); fails = 0; stamp();
  };
  const stamp = () => {
    const el = $("#lg-state"); if (!el || !G) return;
    if (G.state === "post") { el.innerHTML = `<span class="pill final-pill">Final</span>`; return; }
    const ago = Math.round((Date.now() - lastOk) / 1000);
    el.innerHTML = `${G.state === "in" ? `<span class="live-pill"><i></i>Live</span>` : `<span class="pill">Not started</span>`}<span class="small faint">${fails ? "Reconnecting…" : `Updated ${ago < 5 ? "just now" : ago < 60 ? `${ago}s ago` : `${Math.round(ago / 60)} min ago`}`}</span>`;
  };
  const schedule = () => {
    clearTimeout(timer);
    if (!alive || !G || G.state === "post" || document.hidden) return;
    timer = setTimeout(tick, (POLL[G.state] || 60000) * (fails ? Math.min(2 ** fails, 6) : 1));
  };
  const tick = async () => {
    try { draw(await fetchGame()); } catch (e) { fails++; stamp(); }
    schedule();
  };
  const onVis = () => { if (!document.hidden && G && G.state !== "post" && Date.now() - lastOk > 10000) tick(); else schedule(); };
  try {
    draw(await fetchGame());
  } catch (e) {
    app.innerHTML = `<div class="lg-top"><a class="back" href="#/games">← Games</a></div><div class="card">Couldn't load this game (${esc(e.message)}). <a href="#/games">Back to Games</a></div>`;
    return;
  }
  document.addEventListener("visibilitychange", onVis);
  ticker = setInterval(stamp, 5000);
  schedule();
  onLeave(() => { alive = false; if (ro) ro.disconnect(); clearTimeout(timer); clearInterval(ticker); document.removeEventListener("visibilitychange", onVis); });
}

export { qName, qOf, BALL, viewGame };
