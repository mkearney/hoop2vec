// The Matchups page: any two teams, anywhere.

import { $, esc, isNum, fmt, pct, ord, slugify, art, pctRank } from "./util.js";
import { app, LEAGUE, IS_PRO, BLOCKS } from "./league.js";
import { logo, tcPair } from "./colors.js";
import { combo, seg, onSeg } from "./controls.js";
import { get, teams, availChip, STYLE, style, identities, arch } from "./data.js";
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

async function renderMatchup(st, T, ids) {
  const A = st.a, B = st.b, ta = T[A], tb = T[B];
  const opts = { loc: st.site === "a" ? 1 : st.site === "b" ? -1 : 0, type: st.type, venue: st.site.startsWith("v") ? VEC.venues[+st.site.slice(1)] : null };
  const r = predict(A, B, opts);
  const all = Object.values(T);
  // decomposition of the blended margin: (1-w) x linear parts + w x network margin
  const w = MODEL.w_net;
  const comps = [["Team strength", r.parts.ratings, "Ratings from every game this season"], ["Site and travel", r.parts.site, "Home court, travel, and rest"],
    ["Injuries", r.parts.injuries, "Players out, or back, compared with each team's usual lineup"], ["Matchup model", w * (r.muN - r.muL), "How the neural network's read of these two styles moves the line"]];
  const inj = availChip;
  const ca = ids && ta.espn_id ? ids.byId[String(ta.espn_id)] : null, cb = ids && tb.espn_id ? ids.byId[String(tb.espn_id)] : null;
  const [fa, fb] = await Promise.all([A, B].map((n) => get(`teams/${slugify(n)}.json`, true)));
  if (st.a !== A || st.b !== B) return;   // the pick changed while the team files loaded
  const hasShots = fa && fb && fa.shots && fb.shots;
  const hasAtt = hasShots && [fa, fb].every((f) => ((f.shots.o || [])[0] || []).length > 3);   // older builds wrote points only
  if (!hasAtt) shotMode = "pts";
  const edges = keyFactors(A, B, ta, tb, all, comps)
    + (hasShots ? `<div class="section shot-sec">${hasAtt ? `<div class="shot-tog">${seg("shm", [["pts", "Points"], ["fga", "Shots"]], shotMode)}</div>` : ""}<div class="grid g2 top" id="shotgrid"></div></div>` : "");
  const drawShots = () => { $("#shotgrid").innerHTML = shotCard(fa.shots, ta, A, "a") + shotCard(fb.shots, tb, B, "b"); };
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
          <div class="score" title="${esc(A)} by ${fmt(r.mu)}, give or take ${fmt(r.sigma)}"><b class="num">${Math.round(r.ptsA)}</b><span class="faint small">projected</span><b class="num">${Math.round(r.ptsB)}</b></div>
          <a href="#/team/${slugify(B)}" class="side right teamcell"><div><h2>${esc(B)}</h2><div class="small muted">#${tb.rank} · ${esc(tb.conf || "")} · ${inj(tb)}</div></div>${logo(tb, "md")}</a></div>
        <div class="split" style="margin-top:14px" role="img" aria-label="Win probability ${esc(A)} ${pct(r.p, 1)}, ${esc(B)} ${pct(1 - r.p, 1)}"><div style="width:${(r.p * 100).toFixed(1)}%">${pct(r.p, 1)}</div><div style="width:${(100 - r.p * 100).toFixed(1)}%">${pct(1 - r.p, 1)}</div></div>
      </div>
      ${edges}
      ${people ? `<div class="section">${people}</div>` : ""}
      ${IS_PRO ? seriesHtml(A, B, st.type) : ""}
      ${allDims}`;
  if (hasShots) drawShots();
  if (hasAtt) onSeg("shm", (v) => { shotMode = v; drawShots(); });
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
// a hoop seen from the side, facing right (the right-hand one is mirrored in CSS): backboard, rim, and net
const HOOP = `<svg class="hoop" viewBox="0 0 44 48" aria-hidden="true">
  <rect class="bb" x="3" y="4" width="5" height="30" rx="1.5"/><rect class="bb-sq" x="4.6" y="18" width="1.8" height="9" rx=".5"/><path class="arm" d="M8 27.5H12.5"/>
  <path class="net" d="M13 28.5L16.5 44H33.5L37 28.5M16.5 44L22 28.8M22 44L28 28.8M28 44L33 29M15 36.5L20 28.8M18.5 44L13.8 31.5M24.5 44L18 29M30.5 44L23.5 29M35.2 36.5L29 29M15 36.5H35.2"/>
  <ellipse class="rim" cx="25" cy="28.5" rx="12.5" ry="2.2"/></svg>`;
// the logo's basketball (hoop2vec/brand.py), without the brackets, with its seams drawn in black. The fill is the
// logo's gradient (#h2v-ball).
const BALL = `<svg viewBox="-45 -45 90 90" aria-hidden="true"><clipPath id="bb-clip"><circle r="42.8"/></clipPath><circle r="42.8" fill="url(#h2v-ball)"/><path clip-path="url(#bb-clip)" d="M0 -42.8V42.8M-42.6 4.78A46 13.5 0 0 1 42.6 4.78M-35.97 -25.52A16.4 26.3 0 1 1 -35.97 25.52M35.97 -25.52A16.4 26.3 0 1 0 35.97 25.52" fill="none" stroke="#111" stroke-width="4.4"/></svg>`;
// one strip of floor between the two hoops. f: -1 (all Team B) to 1 (all Team A)
function lane(lab, f, tip) {
  const pos = 50 - f * 40, side = f > 0.04 ? "a" : f < -0.04 ? "b" : "";
  const trail = side ? `<i class="kf-trail ${side}" style="${f > 0 ? `left:calc(${pos.toFixed(1)}% + 11px);right:50%` : `left:50%;right:calc(${(100 - pos).toFixed(1)}% + 11px)`}"></i>` : "";
  return `<div class="kf-row" title="${esc(tip)}"><span class="kf-lab">${esc(lab)}</span>
    <div class="kf-court"><span class="kf-hoop a">${HOOP}</span><div class="kf-floor"><i class="paint a"></i><i class="paint b"></i><i class="arc a"></i><i class="arc b"></i><i class="mid"></i>
      ${trail}<span class="kf-shadow" style="left:${pos.toFixed(1)}%"></span><span class="kf-ball" style="left:${pos.toFixed(1)}%">${BALL}</span></div><span class="kf-hoop b">${HOOP}</span></div></div>`;
}
function keyFactors(A, B, ta, tb, all, comps) {
  const n = all.length, ba = battles(ta, tb, all), bb = battles(tb, ta, all);
  const clamp = (v) => Math.max(-1, Math.min(1, v));
  const pts = (v) => `${v >= 0 ? A : B} +${fmt(Math.abs(v))} points`;
  const forecast = comps.map(([lab, v, why]) => lane(lab, Math.abs(v) < 0.3 ? 0 : clamp(v / 10), `${why}. ${Math.abs(v) < 0.05 ? "No edge" : pts(v)}.`)).join("");
  const factors = ba.map((x, i) => {
    const y = bb[i], favA = (x.edge - y.edge) / 2;   // > 0: favors Team A
    return lane(x.lab, Math.abs(favA) < 0.06 ? 0 : clamp(favA * 2.4),
      `${A} offense ${ord(x.ro)}, ${B} defense ${ord(x.rd)}. ${B} offense ${ord(y.ro)}, ${A} defense ${ord(y.rd)}. Ranks of ${n}.`);
  }).join("");
  return `<div class="section card kf-card"><div class="kf">
    <div class="kf-head"><span class="kf-lab"></span><div class="kf-names"><span class="a">${logo(ta, "sm")}${esc(A)}</span><span class="b">${esc(B)}${logo(tb, "sm")}</span></div></div>
    <h3 class="kf-grp">Forecast</h3>${forecast}<h3 class="kf-grp">On the floor</h3>${factors}</div></div>`;
}

// ---------------------------------------------------------------- shot charts
// Where each team's points come from (offense) and where opponents score on it (defense): made-shot points by
// one-foot cell, blurred into a heat map in the team color. Both courts of a card share one scale. The toggle swaps
// points for attempts. Cells are [x, y, points, attempts].
let shotMode = "pts";
const HW = 51, HH = 32, SIGMA = 2;   // grid: x 0..50 ft, y -5..26 ft from the basket
const KERNEL = (() => { const k = []; for (let i = -6; i <= 6; i++) k.push(Math.exp(-0.5 * (i / SIGMA) ** 2)); const t = k.reduce((x, y) => x + y); return k.map((v) => v / t); })();
function heatGrid(cells) {
  const k = shotMode === "fga" ? 3 : 2;
  let g = new Float64Array(HW * HH), tot = 0;
  for (const c of cells) { const [x, y] = c, p = c[k] || 0; const r = y + 5; if (x >= 0 && x < HW && r >= 0 && r < HH) { g[r * HW + x] += p; tot += p; } }
  const pass = (src, dx, dy) => { const out = new Float64Array(HW * HH);
    for (let r = 0; r < HH; r++) for (let c = 0; c < HW; c++) { let v = 0;
      for (let i = -6; i <= 6; i++) { const rr = r + i * dy, cc = c + i * dx; if (rr >= 0 && rr < HH && cc >= 0 && cc < HW) v += src[rr * HW + cc] * KERNEL[i + 6]; }
      out[r * HW + c] = v; }
    return out; };
  g = pass(pass(g, 1, 0), 0, 1);
  if (tot) for (let i = 0; i < g.length; i++) g[i] /= tot;
  return g;
}
// white pixels whose alpha is the heat; used as a mask over a team-color rect, so it follows the theme
function heatImage(g, top) {
  const cv = document.createElement("canvas"); cv.width = HW; cv.height = HH;
  const cx = cv.getContext("2d"), im = cx.createImageData(HW, HH);
  for (let i = 0; i < g.length; i++) { im.data.set([255, 255, 255, Math.round(255 * 0.92 * Math.min(1, g[i] / top) ** 0.6)], i * 4); }
  cx.putImageData(im, 0, 0);
  return cv.toDataURL();
}
// half court, baseline on top, 10 units to the foot, cut at 31 feet; the image's pixel centers sit on whole feet
function shotCourt(g, top, id, label) {
  return `<svg class="court" viewBox="0 0 500 312" role="img" aria-label="${esc(label)}"><mask id="${id}"><image href="${heatImage(g, top)}" x="-5" y="-2.5" width="${HW * 10}" height="${HH * 10}" preserveAspectRatio="none"/></mask>
    <rect width="500" height="312" class="base"/><rect width="500" height="312" class="tint" mask="url(#${id})"/>
    <g class="lines"><path d="M0 0H500V312H0Z"/><path d="M190 0V190H310V0"/><path d="M190 190A60 60 0 0 0 310 190"/><path d="M33.5 0V98.8A221.5 221.5 0 0 0 466.5 98.8V0"/><path d="M220 40H280"/><circle cx="250" cy="52" r="7.5"/></g></svg>`;
}
function shotCard(shots, t, nm, cls) {
  const off = heatGrid(shots.o || []), def = heatGrid(shots.d || []);
  const top = Math.max(...off, ...def) || 1;
  return `<div class="card shots" style="--o:var(--t${cls}, var(${cls === "a" ? "--accent" : "--hot"}))">
    <div class="ball-h">${logo(t, "sm")}<h2>${esc(nm)}</h2></div>
    <div class="shot-pair"><div><h3>Offense</h3>${shotCourt(off, top, `hm-${cls}-o`, shotMode === "fga" ? `Where ${nm} shoots` : `Where ${nm} scores`)}</div><div><h3>Defense</h3>${shotCourt(def, top, `hm-${cls}-d`, shotMode === "fga" ? `Where opponents shoot against ${nm}` : `Where opponents score on ${nm}`)}</div></div></div>`;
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
