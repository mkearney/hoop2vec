// The Matchups page: any two teams, anywhere.

import { $, esc, isNum, fmt, sgn, pct, ord, slugify, art, pctRank } from "./util.js";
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
    history.replaceState(null, "", `#/matchup?a=${encodeURIComponent(st.a)}&b=${encodeURIComponent(st.b)}&site=${st.site}&type=${st.type}${params.get("v") ? `&v=${params.get("v")}` : ""}`);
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
  const P = (k, v) => pctRank(all.map((t) => t[k]).filter(isNum), v);
  // the four factors, in order of how much of a team's efficiency margin each explains (shooting most, free throws least)
  const duels = [["Shooting", "efg_o", 1, "efg_d", 1, "Shooting"], ["Turnovers", "tov_o", -1, "tov_d", -1, "Turnovers"],
    ["Offensive rebounding", "orb_o", 1, "orb_d", 1, "Off. boards"], ["Free throws", "ftr_o", 1, "ftr_d", 1, "Free throws"]];
  // rank among every team with the stat, 1st = best; better = higher when the sign is positive
  const rankOf = (k, v, sign) => 1 + all.map((t) => t[k]).filter((x) => isNum(x) && sign * (x - v) > 0).length;
  const duel = (off, def) => duels.map(([lab, ko, so, kd, sd, short]) => ({ lab, short,
    po: so > 0 ? P(ko, off[ko]) : 1 - P(ko, off[ko]), pd: sd > 0 ? 1 - P(kd, def[kd]) : P(kd, def[kd]),
    ro: rankOf(ko, off[ko], so), rd: rankOf(kd, def[kd], -sd) }));
  // decomposition of the blended margin: (1-w) x linear parts + w x network margin
  const w = MODEL.w_net;
  const comps = [["Team strength (ratings)", r.parts.ratings], ["Site, travel & rest", r.parts.site],
    ["Injuries & availability", r.parts.injuries], ["Matchup network adjustment", w * (r.muN - r.muL)]];
  const mx = Math.max(4, ...comps.map((c) => Math.abs(c[1])), Math.abs(r.mu));
  const bdRow = (lab, v, bold) => `<div class="bd-row"><span class="${bold ? "" : "muted"}">${bold ? `<b>${esc(lab)}</b>` : esc(lab)}</span><div class="bd-bar"><span class="zero"></span><i style="${v >= 0 ? `left:50%;width:${(Math.abs(v) / mx) * 50}%` : `right:50%;width:${(Math.abs(v) / mx) * 50}%`};background:${v >= 0 ? "var(--ta, var(--accent))" : "var(--tb, var(--hot))"}"></i></div><span class="num" style="text-align:right">${bold ? `<b>${sgn(v)}</b>` : sgn(v)}</span></div>`;
  const inj = availChip;
  const ca = ids && ta.espn_id ? ids.byId[String(ta.espn_id)] : null, cb = ids && tb.espn_id ? ids.byId[String(tb.espn_id)] : null;
  const zp = ids && ca && cb && ca.feats && cb.feats ? zonePct(ids) : null;
  const v = new URLSearchParams(location.hash.split("?")[1] || "").get("v");
  const edges = !zp ? "" : v === "a" ? optA(A, B, ta, tb, all) : v === "b" ? optB(A, B, ta, tb, all) : v === "c" ? optC(A, B, ta, tb, ca, cb, zp, all)
    : `<div class="section grid g2 top">${withBall(ca, cb, A, B, "a", "b", duel(ta, tb), zp, ta)}${withBall(cb, ca, B, A, "b", "a", duel(tb, ta), zp, tb)}</div>`;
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
        <div class="split" style="margin-top:14px" role="img" aria-label="Win probability ${esc(A)} ${pct(r.p, 1)}, ${esc(B)} ${pct(1 - r.p, 1)}"><div style="width:${(r.p * 100).toFixed(1)}%">${pct(r.p, 1)}</div><div style="width:${(100 - r.p * 100).toFixed(1)}%">${pct(1 - r.p, 1)}</div></div>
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

// ---------------------------------------------------------------- where each team has an edge
// Each "with the ball" card pairs one team's offense with the other team's defense on the same scale: a half court
// shaded by shot zone, the four factors as ranks, and the style clashes that differ most from an ordinary game.
const ZONES = ["rim", "smid", "lmid", "c3", "ab3"];
const ZONE_NAME = { rim: "At the rim", smid: "Short mid-range", lmid: "Long mid-range", c3: "Corner threes", ab3: "Threes above the break" };
const zoneShares = (f, side) => {
  const g = (k) => (f[`${side}_${k}`] || [0])[0];
  const three = g("three_rate"), c3 = g("c3_share");
  return { rim: g("rim_rate"), smid: g("smid_rate"), lmid: Math.max(0, 1 - g("rim_rate") - g("smid_rate") - three), c3: three * c3, ab3: three * (1 - c3) };
};
// percentiles of every zone share among all teams, for offense ("off") and defense ("def")
function zonePct(ids) {
  const rows = ids.teams.filter((t) => t.feats);
  const out = {};
  ["off", "def"].forEach((side) => {
    const all = rows.map((t) => zoneShares(t.feats, side));
    out[side] = (sh) => Object.fromEntries(ZONES.map((z) => [z, pctRank(all.map((s) => s[z]), sh[z])]));
  });
  return out;
}
// half court, baseline on top, 10 units to the foot, cut at 33 feet
function court(off, def, on, dn, zp) {
  const so = zoneShares(off.feats, "off"), sd = zoneShares(def.feats, "def");
  const po = zp.off(so), pd = zp.def(sd);
  const fill = (z) => { const f = (po[z] + pd[z]) / 2; return (0.03 + 0.5 * f * f).toFixed(2); };
  const tip = (z) => `${ZONE_NAME[z]}: ${on} takes ${pct(so[z])} of its shots here (${ord(po[z] * 100)} percentile). ${dn} allows ${pct(sd[z])} (${ord(pd[z] * 100)}).`;
  const shapes = {
    ab3: "M0 0H500V312H0Z",
    c3: "M0 0H33.5V98.8H0ZM466.5 0H500V98.8H466.5Z",
    lmid: "M33.5 0V98.8A221.5 221.5 0 0 0 466.5 98.8V0Z",
    smid: "M110 0V52A140 140 0 0 0 390 52V0Z",
    rim: "M190 0V52A60 60 0 0 0 310 52V0Z",
  };
  const lab = { rim: [250, 80], smid: [250, 152], lmid: [112, 182], ab3: [250, 276] };
  const zone = (z) => `<g class="zone"><title>${esc(tip(z))}</title><path d="${shapes[z]}" class="base"/><path d="${shapes[z]}" class="tint" style="fill-opacity:${fill(z)}"/></g>`;
  const num = (z, x, y, small) => `<text x="${x}" y="${y}" class="zn o${small ? " sm" : ""}">${Math.round(so[z] * 100)}</text><text x="${x}" y="${y + (small ? 22 : 28)}" class="zn d${small ? " sm" : ""}">${Math.round(sd[z] * 100)}</text>`;
  return `<svg class="court" viewBox="0 0 500 312" role="img" aria-label="Shot zones: ${esc(on)} shot share and ${esc(dn)} shots allowed">
    ${["ab3", "c3", "lmid", "smid", "rim"].map(zone).join("")}
    <g class="lines"><path d="M0 0H500V312H0Z"/><path d="M190 0V190H310V0"/><path d="M190 190A60 60 0 0 0 310 190"/>
      <path d="M33.5 0V98.8A221.5 221.5 0 0 0 466.5 98.8V0"/><path d="M220 40H280"/><circle cx="250" cy="52" r="7.5"/></g>
    ${Object.entries(lab).map(([z, [x, y]]) => num(z, x, y)).join("")}${num("c3", 16.75, 42, true)}${num("c3", 483.25, 42, true)}
    <text x="490" y="302" class="unit">% of shots</text>
  </svg>`;
}
// offense tendency vs what the defense allows. inv: lower is better for the offense (turnovers)
const CLASH = [["orb", "Offensive boards", false, "rebounds", "of its misses"], ["tov", "Ball security", true, "turns it over on", "of trips"],
  ["trans", "Transition", false, "runs on", "of trips"], ["ft", "Free throws", false, "draws", "free throws per 100 shots"],
  ["ast", "Ball movement", false, "assists on", "of its baskets"], ["pullup", "Pull-up jumpers", false, "takes", "of its shots as pull-ups"]];
const CLASH_KEY = { orb: "orb_rate", tov: "tov_rate", trans: "trans_rate", ft: "ft_rate", ast: "ast_fgm", pullup: "pullup_rate" };
function clashes(off, def, on, dn, oa, da) {
  const rows = CLASH.map(([k, lab, inv, verb, unit]) => {
    const [ov, op] = off.feats[`off_${CLASH_KEY[k]}`] || [null, 50], [dv, dp] = def.feats[`def_${CLASH_KEY[k]}`] || [null, 50];
    const o = inv ? 100 - op : op, d = inv ? 100 - dp : dp;
    const adv = (o + d) / 2 - 50;
    const v = (x) => (k === "ft" ? Math.round(x * 100) : pct(x));
    return { lab, o, d, adv, size: Math.abs(o - 50) + Math.abs(d - 50),
      tip: `${on} ${verb} ${v(ov)} ${unit} (${ord(op)} percentile). ${dn} allows ${v(dv)} (${ord(dp)}).` };
  }).sort((a, b) => b.size - a.size);
  return `<div class="clash"><div class="clash-ax"><span></span><div><span>less</span><span>more</span></div><span></span></div>
    ${rows.map((r) => { const lo = Math.min(r.o, r.d), hi = Math.max(r.o, r.d), who = r.adv >= 10 ? "o" : r.adv <= -10 ? "d" : "";
      return `<div class="clash-row" title="${esc(r.tip)}"><span class="cl-lab">${esc(r.lab)}</span>
        <div class="cl-track"><i class="gap ${who}" style="left:${lo}%;width:${hi - lo}%"></i><i class="ring" style="left:${r.d}%"></i><i class="dot" style="left:${r.o}%"></i></div>
        <span class="cl-edge ${who}">${who ? esc(who === "o" ? oa : da) : ""}</span></div>`; }).join("")}</div>`;
}
// the four factors as national ranks: the offense's rank against the defense's rank
function factorRanks(rows) {
  return `<div class="ff">${rows.map((d) => { const w = d.ro <= d.rd ? "o" : "d";
    return `<div class="ff-cell" title="${esc(d.lab)}: offense ranks ${ord(d.ro)}, defense ranks ${ord(d.rd)}"><span class="ff-lab">${esc(d.short)}</span>
      <span class="ff-n o${w === "o" ? " win" : ""}">${d.ro}</span><span class="ff-n d${w === "d" ? " win" : ""}">${d.rd}</span></div>`; }).join("")}</div>`;
}
function withBall(off, def, on, dn, oc, dc, ffRows, zp, ot) {
  const oa = off.abbr || on, da = def.abbr || dn;
  const io = arch("offense", off.blocks.offense.primary), id = arch("defense", def.blocks.defense.primary);
  return `<div class="card ball" style="--o:var(--t${oc}, var(${oc === "a" ? "--accent" : "--hot"}));--o-ink:var(--t${oc}-ink, var(${oc === "a" ? "--accent-ink" : "--brand"}));--d:var(--t${dc}, var(${dc === "a" ? "--accent" : "--hot"}));--d-ink:var(--t${dc}-ink, var(${dc === "a" ? "--accent-ink" : "--brand"}))">
    <div class="ball-h">${logo(ot, "sm")}<h2>${esc(on)} with the ball</h2></div>
    ${io && id ? `<div class="ball-id"><span class="o">${esc(io.name)}</span> <span class="faint">vs</span> <span class="d">${esc(id.name)}</span></div>` : ""}
    <div class="key"><span class="o"><i></i>${esc(on)} offense</span><span class="d"><i></i>${esc(dn)} defense allows</span></div>
    ${court(off, def, on, dn, zp)}
    ${factorRanks(ffRows)}
    ${clashes(off, def, on, dn, oa, da)}
  </div>`;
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

// ---------------------------------------------------------------- mockup options (?v=a|b|c)
// each battle: how good the offense is at something (po, 0-1 percentile) against how good the defense is at stopping it (pd)
const BATTLES = [["Scoring", "eff_o", 1, "eff_d", -1], ["Threes", "tp_o", 1, "tp_d", -1], ["Twos", "twop_o", 1, "twop_d", -1],
  ["Turnovers", "tov_o", -1, "tov_d", 1], ["Off. rebounds", "orb_o", 1, "orb_d", -1], ["Free throws", "ftr_o", 1, "ftr_d", -1]];
function battles(off, def, all) {
  const P = (k, v) => pctRank(all.map((t) => t[k]).filter(isNum), v);
  const good = (k, v, s) => (s > 0 ? P(k, v) : 1 - P(k, v));
  const rank = (k, v, s) => 1 + all.map((t) => t[k]).filter((x) => isNum(x) && s * (x - v) > 0).length;
  return BATTLES.map(([lab, ko, so, kd, sd]) => {
    const po = good(ko, off[ko], so), pd = good(kd, def[kd], sd);
    return { lab, po, pd, edge: po - pd, ro: rank(ko, off[ko], so), rd: rank(kd, def[kd], sd) };
  });
}
// one row of the tug of war: Team A always on the left, Team B on the right. aOff: Team A has the ball
function tugRow(b, aOff, n) {
  const ra = aOff ? b.ro : b.rd, rb = aOff ? b.rd : b.ro;
  const toA = aOff ? b.edge > 0 : b.edge < 0, w = Math.min(Math.abs(b.edge), 1) * 50, even = Math.abs(b.edge) < 0.1;
  return `<div class="tug" title="${esc(b.lab)}: offense ranks ${ord(b.ro)}, defense ranks ${ord(b.rd)} of ${n}"><span class="tug-n${toA && !even ? " a" : ""}">${ra}</span>
    <div class="tug-mid"><span class="tug-lab">${esc(b.lab)}</span><div class="tug-bar">${even ? `<i class="even"></i>` : `<i class="${toA ? "a" : "b"}" style="${toA ? "right" : "left"}:50%;width:${w.toFixed(1)}%"></i>`}</div></div>
    <span class="tug-n r${!toA && !even ? " b" : ""}">${rb}</span></div>`;
}
const tugHead = (A, B, ta, tb) => `<div class="tug tug-top"><span class="tp a">${logo(ta, "sm")}${esc(A)}</span><span class="faint small">national rank</span><span class="tp b">${esc(B)}${logo(tb, "sm")}</span></div>`;
function optA(A, B, ta, tb, all) {
  const n = all.length;
  return `<div class="section card tug-card"><h2>Where the edges are</h2>${tugHead(A, B, ta, tb)}
    <h3 class="tug-grp">${esc(A)} with the ball</h3>${battles(ta, tb, all).map((b) => tugRow(b, true, n)).join("")}
    <h3 class="tug-grp">${esc(B)} with the ball</h3>${battles(tb, ta, all).map((b) => tugRow(b, false, n)).join("")}</div>`;
}
const grade = (p) => (p >= 0.8 ? "A" : p >= 0.6 ? "B" : p >= 0.4 ? "C" : p >= 0.2 ? "D" : "F");
function optB(A, B, ta, tb, all) {
  const ba = battles(ta, tb, all), bb = battles(tb, ta, all), n = all.length;
  const cell = (p, r, win) => `<td class="gr${win ? " win" : ""}" title="${ord(r)} of ${n}"><span class="g g${grade(p)}">${grade(p)}</span></td>`;
  return `<div class="section card"><h2>Report card</h2><table class="grades"><thead>
    <tr><th class="nosort"></th><th class="nosort" colspan="2">${logo(ta, "sm")} <span class="wide">${esc(A)} with the ball</span><span class="narrow">${esc(ta.abbr || A)} ball</span></th><th class="nosort" colspan="2">${logo(tb, "sm")} <span class="wide">${esc(B)} with the ball</span><span class="narrow">${esc(tb.abbr || B)} ball</span></th></tr>
    <tr class="sub"><th class="nosort"></th><th class="nosort">${esc(ta.abbr || A)} O</th><th class="nosort">${esc(tb.abbr || B)} D</th><th class="nosort">${esc(tb.abbr || B)} O</th><th class="nosort">${esc(ta.abbr || A)} D</th></tr></thead><tbody>
    ${ba.map((x, i) => { const y = bb[i]; return `<tr><td class="l">${esc(x.lab)}</td>${cell(x.po, x.ro, x.edge >= 0.1)}${cell(x.pd, x.rd, x.edge <= -0.1)}${cell(y.po, y.ro, y.edge >= 0.1)}${cell(y.pd, y.rd, y.edge <= -0.1)}</tr>`; }).join("")}
    </tbody></table><div class="key" style="margin:10px 0 0"><span class="faint">A is top 20 percent nationally, F bottom 20. Outlined: the side with the edge.</span></div></div>`;
}
// a simpler court: one number per zone (the offense's share of shots); shaded where the defense also gives that shot up
function court2(off, def, on, dn, zp) {
  const so = zoneShares(off.feats, "off"), sd = zoneShares(def.feats, "def"), po = zp.off(so), pd = zp.def(sd);
  const shapes = { ab3: "M0 0H500V312H0Z", c3: "M0 0H33.5V98.8H0ZM466.5 0H500V98.8H466.5Z", lmid: "M33.5 0V98.8A221.5 221.5 0 0 0 466.5 98.8V0Z",
    smid: "M110 0V52A140 140 0 0 0 390 52V0Z", rim: "M190 0V52A60 60 0 0 0 310 52V0Z" };
  const lab = { rim: [250, 92], smid: [250, 166], lmid: [112, 192], ab3: [250, 286] };
  const op = (z) => { const f = Math.min(po[z], pd[z]); return f >= 0.5 ? (0.15 + 0.7 * (f - 0.5) * 2).toFixed(2) : "0"; };
  const zone = (z) => `<g class="zone"><title>${esc(`${ZONE_NAME[z]}: ${on} takes ${pct(so[z])} of its shots here (${ord(po[z] * 100)} percentile). ${dn} allows ${pct(sd[z])} (${ord(pd[z] * 100)}).`)}</title><path d="${shapes[z]}" class="base"/><path d="${shapes[z]}" class="tint" style="fill-opacity:${op(z)}"/></g>`;
  const t = (z, x, y, sm) => `<text x="${x}" y="${y}" class="zn o${sm ? " sm" : ""}">${Math.round(so[z] * 100)}${sm ? "" : "%"}</text>`;
  return `<svg class="court c2" viewBox="0 0 500 312" role="img" aria-label="Where ${esc(on)} shoots">${["ab3", "c3", "lmid", "smid", "rim"].map(zone).join("")}
    <g class="lines"><path d="M0 0H500V312H0Z"/><path d="M190 0V190H310V0"/><path d="M190 190A60 60 0 0 0 310 190"/><path d="M33.5 0V98.8A221.5 221.5 0 0 0 466.5 98.8V0"/><path d="M220 40H280"/><circle cx="250" cy="52" r="7.5"/></g>
    ${Object.entries(lab).map(([z, [x, y]]) => t(z, x, y)).join("")}${t("c3", 16.75, 56, true)}${t("c3", 483.25, 56, true)}</svg>`;
}
function optC(A, B, ta, tb, ca, cb, zp, all) {
  const n = all.length;
  const card = (off, def, on, dn, ot, oc, dc, aOff, rows) => `<div class="card ball" style="--o:var(--t${oc}, var(${oc === "a" ? "--accent" : "--hot"}));--o-ink:var(--t${oc}-ink, var(${oc === "a" ? "--accent-ink" : "--brand"}))">
    <div class="ball-h">${logo(ot, "sm")}<h2>${esc(on)} with the ball</h2></div>
    <div class="key"><span class="o sq"><i></i>${esc(on)} shoots here a lot and ${esc(dn)} allows it</span></div>
    ${court2(off, def, on, dn, zp)}<div class="c2-rows">${tugHead(A, B, ta, tb)}${rows.map((b) => tugRow(b, aOff, n)).join("")}</div></div>`;
  return `<div class="section grid g2 top">${card(ca, cb, A, B, ta, "a", "b", true, battles(ta, tb, all))}${card(cb, ca, B, A, tb, "b", "a", false, battles(tb, ta, all))}</div>`;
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
