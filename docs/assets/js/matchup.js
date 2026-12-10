// The Matchups page: any two teams, anywhere.

import { $, esc, isNum, fmt, sgn, pct, ord, slugify, art, pctRank, Phi } from "./util.js";
import { app, LEAGUE, IS_PRO, BLOCKS } from "./league.js";
import { logo, tcPair } from "./colors.js";
import { combo } from "./controls.js";
import { teams, availChip, STYLE, style, identities, arch } from "./data.js";
import { MODEL, VEC, loadModel, predict } from "./model.js";

// ================================================================ MATCHUPS

async function viewMatchup(_, params) {
  await loadModel();
  const T = await teams();
  await style();
  const ids = await identities();
  const names = Object.keys(VEC.teams).filter((n) => T[n]).sort((a, b) => T[a].rank - T[b].rank);
  const st = { a: params.get("a") && T[params.get("a")] ? params.get("a") : names[0], b: params.get("b") && T[params.get("b")] ? params.get("b") : names[1],
    site: params.get("site") || (IS_PRO ? "a" : "neutral"), type: params.get("type") || (IS_PRO ? "reg" : "ncaa") };
  if (st.a === st.b) st.b = names.find((n) => n !== st.a);
  app.innerHTML = `
      <div class="page-head"><div><h1>Matchups</h1></div>${art("neural")}</div>
      <div class="card">
        <div class="lab-pick"><div><label>Team A</label><div id="ca"></div></div><div class="vs-mid">vs</div><div><label>Team B</label><div id="cb"></div></div></div>
        <div class="controls" style="margin:12px 0 0">
          <select id="site" aria-label="Site"><option value="neutral">Neutral site (no travel)</option><option value="a">Team A home</option><option value="b">Team B home</option>
            ${VEC.venues.map((v, i) => `<option value="v${i}">${esc(v.group)}: ${esc(v.city)}</option>`).join("")}</select>
          <select id="gtype" aria-label="Game type">${IS_PRO ? `<option value="reg">Regular season</option><option value="ncaa">Playoffs</option>${LEAGUE === "nba" ? `<option value="conf">Play-in</option>` : ""}`
            : `<option value="ncaa">NCAA tournament</option><option value="reg">Regular season</option><option value="conf">Conference tournament</option>`}</select>
          <button class="icon-btn" id="swap" title="Swap teams" style="width:auto;padding:0 12px">⇄ swap</button>
        </div>
      </div>
      <div id="mres" class="section"></div>`;
  $("#site").value = st.site; $("#gtype").value = st.type;
  const go = () => {
    st.site = $("#site").value; st.type = $("#gtype").value;
    history.replaceState(null, "", `#/matchup?a=${encodeURIComponent(st.a)}&b=${encodeURIComponent(st.b)}&site=${st.site}&type=${st.type}`);
    renderMatchup(st, T, ids);
  };
  combo($("#ca"), names, st.a, (n) => { if (n === st.b) return false; st.a = n; go(); });
  combo($("#cb"), names, st.b, (n) => { if (n === st.a) return false; st.b = n; go(); });
  $("#site").addEventListener("change", go); $("#gtype").addEventListener("change", go);
  $("#swap").addEventListener("click", () => { [st.a, st.b] = [st.b, st.a]; const s = $("#site").value; if (s === "a" || s === "b") $("#site").value = s === "a" ? "b" : "a"; viewMatchupKeep(st); });
  go();
}
function viewMatchupKeep(st) { location.hash = `#/matchup?a=${encodeURIComponent(st.a)}&b=${encodeURIComponent(st.b)}&site=${$("#site").value}&type=${$("#gtype").value}`; }

function renderMatchup(st, T, ids) {
  const A = st.a, B = st.b, ta = T[A], tb = T[B];
  const opts = { loc: st.site === "a" ? 1 : st.site === "b" ? -1 : 0, type: st.type, venue: st.site.startsWith("v") ? VEC.venues[+st.site.slice(1)] : null };
  const r = predict(A, B, opts);
  const neutral = predict(A, B, { loc: 0, type: st.type, venue: null });
  const reg = predict(A, B, { loc: 0, type: "reg", venue: null });
  const gap = ((ta.power ?? 0) - (tb.power ?? 0)) * r.poss / 100;
  const edge = reg.mu - gap;
  const all = Object.values(T);
  // decomposition of the blended margin: (1-w) x linear parts + w x network margin
  const w = MODEL.w_net;
  const comps = [["Team strength (ratings)", r.parts.ratings], ["Site, travel & rest", r.parts.site],
    ["Injuries & availability", r.parts.injuries], ["Matchup network adjustment", w * (r.muN - r.muL)]];
  const mx = Math.max(4, ...comps.map((c) => Math.abs(c[1])), Math.abs(r.mu));
  const bdRow = (lab, v, bold) => `<div class="bd-row"><span class="${bold ? "" : "muted"}">${bold ? `<b>${esc(lab)}</b>` : esc(lab)}</span><div class="bd-bar"><span class="zero"></span><i style="${v >= 0 ? `left:50%;width:${(Math.abs(v) / mx) * 50}%` : `right:50%;width:${(Math.abs(v) / mx) * 50}%`};background:${v >= 0 ? "var(--ta, var(--accent))" : "var(--tb, var(--hot))"}"></i></div><span class="num" style="text-align:right">${bold ? `<b>${sgn(v)}</b>` : sgn(v)}</span></div>`;
  const inj = availChip;
  const ca = ids && ta.espn_id ? ids.byId[String(ta.espn_id)] : null, cb = ids && tb.espn_id ? ids.byId[String(tb.espn_id)] : null;
  const zp = ids && ca && cb && ca.feats && cb.feats ? zonePct(ids) : null;
  const edges = keyFactors(A, B, ta, tb, all)
    + (zp ? `<div class="section grid g2 top">${shotCard(ca, ta, A, "a", zp)}${shotCard(cb, tb, B, "b", zp)}</div>` : "");
  const tapeHead = `<div class="tape-row tape-head"><span class="tp a">${logo(ta, "sm")}${esc(ca && ca.abbr || A)}</span><span></span><span class="tp b">${esc(cb && cb.abbr || B)}${logo(tb, "sm")}</span></div>`;
  const people = STYLE && ca && cb ? `<div class="card"><h2>Personnel</h2><div class="tape">${tapeHead}
      <div class="tape-row" title="Roster type"><span class="tp a">${esc(arch("roster", ca.blocks.roster.primary).name)}</span><span class="tape-k">Type</span><span class="tp b">${esc(arch("roster", cb.blocks.roster.primary).name)}</span></div>
      ${tape("roster", ca, cb, true)}</div></div>` : "";
  const allDims = STYLE && ca && cb ? `<details class="section fold"><summary>All style dimensions</summary><div class="card tape">${tapeHead}
      ${BLOCKS.map(([bk, lab]) => `<h3 class="tape-grp">${lab}</h3>${tape(bk, ca, cb, false)}`).join("")}</div></details>` : "";
  $("#mres").dataset.tc = tcPair(ta, tb, st.site === "a" ? "1" : st.site === "b" ? "2" : "");
  $("#mres").innerHTML = `
      <div class="card">
        <div class="versus"><a href="#/team/${slugify(A)}" class="side teamcell">${logo(ta, "md")}<div><h2>${esc(A)}</h2><div class="small muted">#${ta.rank} · ${esc(ta.conf || "")} · ${inj(ta)}</div></div></a>
          <div class="score"><b class="num">${Math.round(r.ptsA)}</b><span class="faint small">projected</span><b class="num">${Math.round(r.ptsB)}</b></div>
          <a href="#/team/${slugify(B)}" class="side right teamcell"><div><h2>${esc(B)}</h2><div class="small muted">#${tb.rank} · ${esc(tb.conf || "")} · ${inj(tb)}</div></div>${logo(tb, "md")}</a></div>
        ${winCurve(r, ta, tb, A, B)}
        <div class="tiles" style="margin-top:14px">
          <div class="tile"><span class="k">Predicted margin</span><span class="v num">${sgn(r.mu)}</span><span class="r" title="One standard deviation">±${fmt(r.sigma)}</span></div>
          <div class="tile"><span class="k">Power gap</span><span class="v num">${sgn(gap)}</span></div>
          <div class="tile"><span class="k">Matchup effect</span><span class="v num">${sgn(edge)}</span><span class="r">${Math.abs(edge) < 0.3 ? "about even" : `helps ${esc(edge > 0 ? A : B)}`}</span></div>
          <div class="tile"><span class="k">Site effect</span><span class="v num">${sgn(r.mu - neutral.mu)}</span></div>
          <div class="tile"><span class="k">Network vs linear</span><span class="v num">${sgn(r.muN - r.muL)}</span></div>
        </div>
      </div>
      ${edges}
      <div class="section grid g2 top">
        ${people}
        <div class="card"><h2>How the forecast is built</h2>
          <div class="breakdown"><div class="bd-row bd-ends"><span></span><div><span>← ${esc(B)}</span><span>${esc(A)} →</span></div><span></span></div>${comps.map(([l, v]) => bdRow(l, v)).join("")}${bdRow("Predicted margin", r.mu, true)}</div></div>
      </div>
      ${IS_PRO ? seriesHtml(A, B, st.type) : ""}
      ${allDims}`;
}

// ---------------------------------------------------------------- win chance as a curve
// The forecast's margin is roughly normal, so the win chance at any margin m is Phi(m / sigma). The curve shows that
// S-shape; this game sits on it at the predicted margin, split into each team's chance.
function winCurve(r, ta, tb, A, B) {
  const W = 640, H = 170, L = 8, R = 8, T = 12, Bm = 26, s = r.sigma, span = Math.max(20, Math.ceil(2.5 * s / 5) * 5);
  const x = (m) => L + ((m + span) / (2 * span)) * (W - L - R), y = (p) => T + (1 - p) * (H - T - Bm);
  const pts = []; for (let i = 0; i <= 80; i++) { const m = -span + (2 * span * i) / 80; pts.push([x(m), y(Phi(m / s))]); }
  const line = pts.map(([a, b], i) => `${i ? "L" : "M"}${a.toFixed(1)} ${b.toFixed(1)}`).join("");
  const mu = Math.max(-span, Math.min(span, r.mu)), cx = x(mu), cy = y(r.p), base = y(0), top = y(1);
  const right = cx < W / 2, anchor = right ? "start" : "end", dx = right ? 12 : -12;
  const ab = (t, n) => esc(t.abbr || n);
  return `<svg class="wcurve" viewBox="0 0 ${W} ${H}" role="img" aria-label="Win probability ${esc(A)} ${pct(r.p, 1)}, ${esc(B)} ${pct(1 - r.p, 1)}">
    <path d="${line}L${x(span)} ${base}L${x(-span)} ${base}Z" class="wc-a"/><path d="${line}L${x(span)} ${top}L${x(-span)} ${top}Z" class="wc-b"/>
    <path d="${line}" class="wc-line"/><line x1="${x(0)}" x2="${x(0)}" y1="${top}" y2="${base}" class="wc-even"/>
    <line x1="${cx}" x2="${cx}" y1="${cy}" y2="${base}" class="wc-sa"/><line x1="${cx}" x2="${cx}" y1="${top}" y2="${cy}" class="wc-sb"/>
    <circle cx="${cx}" cy="${cy}" r="6" class="wc-dot"/>
    <text x="${cx + dx}" y="${(cy + base) / 2 + 6}" text-anchor="${anchor}" class="wc-pa">${esc(A)} ${pct(r.p)}</text>
    <text x="${cx + dx}" y="${(cy + top) / 2 + 6}" text-anchor="${anchor}" class="wc-pb">${esc(B)} ${pct(1 - r.p)}</text>
    <text x="${x(-span)}" y="${H - 6}" class="wc-ax">${ab(tb, B)} by ${span}</text><text x="${x(0)}" y="${H - 6}" text-anchor="middle" class="wc-ax">Even</text>
    <text x="${x(span)}" y="${H - 6}" text-anchor="end" class="wc-ax">${ab(ta, A)} by ${span}</text></svg>`;
}

// ---------------------------------------------------------------- key factors, hoop to hoop
// Each factor counts both ends of the floor: how Team A's offense fares against Team B's defense, and the other way.
// The ball sits closer to the hoop of the team the factor favors. Numbers stay in the hover text.
const BATTLES = [["Scoring", "eff_o", 1, "eff_d", -1], ["Three-point shooting", "tp_o", 1, "tp_d", -1], ["Inside scoring", "twop_o", 1, "twop_d", -1],
  ["Turnovers", "tov_o", -1, "tov_d", 1], ["Offensive rebounding", "orb_o", 1, "orb_d", -1], ["Free throws", "ftr_o", 1, "ftr_d", -1]];
function battles(off, def, all) {
  const P = (k, v) => pctRank(all.map((t) => t[k]).filter(isNum), v);
  const good = (k, v, s) => (s > 0 ? P(k, v) : 1 - P(k, v));
  const rank = (k, v, s) => 1 + all.map((t) => t[k]).filter((x) => isNum(x) && s * (x - v) > 0).length;
  return BATTLES.map(([lab, ko, so, kd, sd]) => {
    const po = good(ko, off[ko], so), pd = good(kd, def[kd], sd);
    return { lab, edge: po - pd, ro: rank(ko, off[ko], so), rd: rank(kd, def[kd], sd) };
  });
}
const HOOP = `<svg class="hoop" viewBox="0 0 48 64" aria-hidden="true"><path class="bb" d="M4 6V44"/><path class="arm" d="M4 22H12"/>
  <ellipse class="rim" cx="26" cy="24" rx="14" ry="4"/><path class="net" d="M12 24L17 46H35L40 24M17 46L21 24M35 46L31 24M14.5 35H37.5M26 24V46"/></svg>`;
const BALL = `<svg class="ball" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11"/><path d="M1 12H23M12 1V23M4.2 4.2C8 8 8 16 4.2 19.8M19.8 4.2C16 8 16 16 19.8 19.8"/></svg>`;
function keyFactors(A, B, ta, tb, all) {
  const n = all.length, ba = battles(ta, tb, all), bb = battles(tb, ta, all);
  const rows = ba.map((x, i) => {
    const y = bb[i], favA = (x.edge - y.edge) / 2;   // > 0: favors Team A
    const pos = Math.abs(favA) < 0.06 ? 50 : 50 - Math.max(-1, Math.min(1, favA * 2.4)) * 44;
    const tip = `${x.lab}. ${A} offense ${ord(x.ro)}, ${B} defense ${ord(x.rd)}. ${B} offense ${ord(y.ro)}, ${A} defense ${ord(y.rd)}. Ranks of ${n}.`;
    return `<div class="kf-row" title="${esc(tip)}"><span class="kf-lab">${esc(x.lab)}</span><div class="kf-track"><span class="kf-ball" style="left:${pos.toFixed(1)}%">${BALL}</span></div></div>`;
  }).join("");
  const end = (t, nm, cls) => `<div class="kf-end ${cls}">${HOOP}${logo(t, "md")}<span>${esc(t.abbr || nm)}</span></div>`;
  return `<div class="section card"><h2>Key factors</h2><div class="kf">${end(ta, A, "a")}<div class="kf-rows">${rows}</div>${end(tb, B, "b")}</div></div>`;
}

// ---------------------------------------------------------------- shot charts
// Each team's shot diet on offense, and the shots its defense gives up, by zone. Darker = more than most teams.
const ZONES = ["rim", "smid", "lmid", "c3", "ab3"];
const ZONE_NAME = { rim: "At the rim", smid: "Short mid-range", lmid: "Long mid-range", c3: "Corner threes", ab3: "Threes above the break" };
const zoneShares = (f, side) => {
  const g = (k) => (f[`${side}_${k}`] || [0])[0];
  const three = g("three_rate"), c3 = g("c3_share");
  return { rim: g("rim_rate"), smid: g("smid_rate"), lmid: Math.max(0, 1 - g("rim_rate") - g("smid_rate") - three), c3: three * c3, ab3: three * (1 - c3) };
};
function zonePct(ids) {
  const rows = ids.teams.filter((t) => t.feats);
  const out = {};
  ["off", "def"].forEach((side) => {
    const all = rows.map((t) => zoneShares(t.feats, side));
    out[side] = (sh) => Object.fromEntries(ZONES.map((z) => [z, pctRank(all.map((s) => s[z]), sh[z])]));
  });
  return out;
}
// half court, baseline on top, 10 units to the foot, cut at 31 feet
function shotCourt(card, side, nm, zp) {
  const sh = zoneShares(card.feats, side), p = zp[side](sh);
  const shapes = { ab3: "M0 0H500V312H0Z", c3: "M0 0H33.5V98.8H0ZM466.5 0H500V98.8H466.5Z", lmid: "M33.5 0V98.8A221.5 221.5 0 0 0 466.5 98.8V0Z",
    smid: "M110 0V52A140 140 0 0 0 390 52V0Z", rim: "M190 0V52A60 60 0 0 0 310 52V0Z" };
  const lab = { rim: [250, 94], smid: [250, 170], lmid: [112, 196], ab3: [250, 288] };
  const verb = side === "off" ? "takes" : "allows";
  const zone = (z) => `<g class="zone"><title>${esc(`${ZONE_NAME[z]}: ${nm} ${verb} ${pct(sh[z])} of shots here (${ord(p[z] * 100)} percentile)`)}</title><path d="${shapes[z]}" class="base"/><path d="${shapes[z]}" class="tint" style="fill-opacity:${(0.04 + 0.6 * p[z] * p[z]).toFixed(2)}"/></g>`;
  const t = (z, x, y, sm) => `<text x="${x}" y="${y}" class="zn${sm ? " sm" : ""}">${Math.round(sh[z] * 100)}${sm ? "" : "%"}</text>`;
  return `<svg class="court" viewBox="0 0 500 312" role="img" aria-label="${esc(nm)} shots ${side === "off" ? "taken" : "allowed"} by zone">${["ab3", "c3", "lmid", "smid", "rim"].map(zone).join("")}
    <g class="lines"><path d="M0 0H500V312H0Z"/><path d="M190 0V190H310V0"/><path d="M190 190A60 60 0 0 0 310 190"/><path d="M33.5 0V98.8A221.5 221.5 0 0 0 466.5 98.8V0"/><path d="M220 40H280"/><circle cx="250" cy="52" r="7.5"/></g>
    ${Object.entries(lab).map(([z, [x, y]]) => t(z, x, y)).join("")}${t("c3", 16.75, 58, true)}${t("c3", 483.25, 58, true)}</svg>`;
}
function shotCard(card, t, nm, cls, zp) {
  return `<div class="card shots" style="--o:var(--t${cls}, var(${cls === "a" ? "--accent" : "--hot"}));--o-ink:var(--t${cls}-ink, var(${cls === "a" ? "--accent-ink" : "--brand"}))">
    <div class="ball-h">${logo(t, "sm")}<h2>${esc(nm)}</h2></div>
    <div class="shot-pair"><div><h3>Shots</h3>${shotCourt(card, "off", nm, zp)}</div><div><h3>Shots allowed</h3>${shotCourt(card, "def", nm, zp)}</div></div></div>`;
}

// tale of the tape: each team's end of a style dimension, as a word
const poleWord = (f, p) => (p < 0.34 ? f.low : p > 0.66 ? f.high : "Middle");
function tape(block, ca, cb, onlyGaps) {
  const fs = STYLE.blocks[block].factors;
  let rows = fs.map((f, i) => ({ f, pa: ca.blocks[block].pct[i], pb: cb.blocks[block].pct[i] }));
  if (onlyGaps) rows = rows.filter((r) => Math.abs(r.pa - r.pb) >= 0.25).sort((x, y) => Math.abs(y.pa - y.pb) - Math.abs(x.pa - x.pb)).slice(0, 3);
  const side = (f, p, cls) => { const w = esc(poleWord(f, p)), n = `<em>${Math.round(p * 100)}</em>`;
    return `<span class="tp ${cls}${p < 0.34 || p > 0.66 ? "" : " mid"}">${cls === "a" ? w + n : n + w}</span>`; };
  return rows.map((r) => `<div class="tape-row" title="${esc(r.f.desc || "")}">${side(r.f, r.pa, "a")}<span class="tape-k">${esc(r.f.name)}</span>${side(r.f, r.pb, "b")}</div>`).join("");
}

// best-of-N series from the two home/away game probabilities and the league's home pattern
function seriesProb(ph, pa, n, sites, wa = 0, wb = 0) {
  const need = Math.floor(n / 2) + 1, memo = {};
  const f = (a, b) => {
    if (a >= need) return 1;
    if (b >= need) return 0;
    const k = a + "," + b;
    if (!(k in memo)) { const p = sites[a + b] ? ph : pa; memo[k] = p * f(a + 1, b) + (1 - p) * f(a, b + 1); }
    return memo[k];
  };
  return f(wa, wb);
}
function seriesHtml(A, B, type) {
  const fmtc = (VEC.playoff_format || {}), lens = [...new Set(fmtc.rounds || [7])].sort((x, y) => x - y);
  const pat = (n) => ((fmtc.patterns || {})[n] || [1, 1, 0, 0, 1, 0, 1].slice(0, n));
  const t = type === "reg" ? "ncaa" : type;
  const aHome = predict(A, B, { loc: 1, type: t, venue: null }).p, aAway = predict(A, B, { loc: -1, type: t, venue: null }).p;
  const rows = lens.map((n) => {
    const pA = seriesProb(aHome, aAway, n, pat(n)), pB = 1 - seriesProb(1 - aAway, 1 - aHome, n, pat(n));
    return `<tr><td class="l">Best of ${n}</td><td class="num"><b>${pct(pA, 1)}</b></td><td class="num"><b>${pct(pB, 1)}</b></td></tr>`;
  }).join("");
  return `<div class="section card"><h2>Playoff series</h2>
      <table class="series"><thead><tr><th class="l nosort">${esc(A)} win</th><th class="nosort">With home court</th><th class="nosort">Without</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="note">One game: ${pct(aHome)} at home, ${pct(aAway)} on the road</p></div>`;
}

export { viewMatchup };
