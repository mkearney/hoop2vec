// A player's own page: shot chart, profile, and career table.

import { $, esc, isNum, fmt, sgn, ord, slugify, dayKey, pctRank } from "./util.js";
import { app, LEAGUE, IS_W, IS_PRO, ESPN_ONLY, LG, GAME_MIN, PDEF, seasonLabel, href } from "./league.js";
import { logo, tcOf } from "./colors.js";
import { seg, onSeg } from "./controls.js";
import { floorRow } from "./court.js";
import { get, TEAMS, teams, teamLink } from "./data.js";
import { htFmt } from "./players.js";

// ================================================================ PLAYER PAGES (career + shot chart)
const playerHref = (team, pid) => href("player", slugify(team), pid);
// Injury labels: "Out (Hip)" plus, on team rosters, the feed's news line (inj_note) and estimated return (inj_ret).
// Data published before those fields carried the whole news line in the label ("Out (Landale (hip) is out…)"):
// that gets split the same way, with the body part pulled from the first parentheses.
const injParts = (p) => {
  const s = String(p.status || ""), i = s.indexOf(" (");
  let part = i < 0 ? "" : s.slice(i + 2).replace(/\)$/, ""), note = p.inj_note || "";
  if (part.length > 30) { note = note || part; const m = /\(([^()]{1,30})\)/.exec(part); part = m ? m[1] : ""; }
  return { label: i < 0 ? s : s.slice(0, i), part: part.toLowerCase(), note, ret: p.inj_ret };
};
const injShort = (p) => { const x = injParts(p); return x.label + (x.part ? ` · ${x.part}` : ""); };   // "Out · hip"
const injPill = (p) => `<span class="pill bad" title="${esc(injParts(p).note || injShort(p))}">✚ ${esc(injShort(p))}</span>`;
const injNote = (p) => {
  const x = injParts(p), back = x.ret && x.ret >= dayKey(new Date()) ? `Est. return ${new Date(x.ret + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" })}. ` : "";
  return back || x.note ? `<div class="inj-note" title="Tap to show all">${esc(back)}${esc(x.note)}</div>` : "";
};
document.addEventListener("click", (e) => { const n = e.target.closest(".inj-note"); if (n) n.classList.toggle("open"); });
// cls "stretch": the link covers its whole .linkrow, so a tap anywhere on a leaderboard row opens the player
const playerLink = (p, cls = "") => (p.pid ? `<a href="${playerHref(p.team, p.pid)}" class="plink ${cls}"><b>${esc(p.name)}</b></a>` : `<b>${esc(p.name)}</b>`);
// court geometry in feet, basket at (25, 0), y toward half court (ESPN's shot coordinates)
function courtSpec(season) {
  const s = Number(season);
  if (IS_PRO) return LEAGUE === "nba" ? { arc: 23.75, corner: 22, lane: 16, ra: 4 } : (s >= 2013 ? { arc: 22.15, corner: 21.65, lane: 16, ra: 4 } : { arc: 20.5, corner: 20.5, lane: 16, ra: 4 });
  const pro3 = IS_W ? s >= 2022 : s >= 2020;   // NCAA moved to the 22' 1.75" line: men 2019-20, women 2021-22
  return pro3 ? { arc: 22.15, corner: 21.65, lane: 12, ra: 4 } : { arc: 20.75, corner: 20.75, lane: 12, ra: 4 };
}
const BASE = -5.25, TOP = 34, CORNER_Y = 8;   // baseline and top of the drawn floor (feet from the basket); corner-3 cutoff
const sy = (y) => +(TOP - y).toFixed(3);       // court y -> svg y (basket near the bottom)
const ZONE_INFO = { rim: ["At the rim", "Layups, dunks, tips, and shots within 4 ft"], smid: ["Short mid-range", "Twos from 5–14 ft"],
  lmid: ["Long mid-range", "Twos from 15 ft out to the 3-point line"], c3: ["Corner 3", "Threes from the corners"], ab3: ["Above-the-break 3", "Threes outside the corners"],
  mid: ["Other 2s", "Twos away from the rim"], three: ["3-pointers", "Every three"] };
const SCHEME_ZONES = { full: ["rim", "smid", "lmid", "c3", "ab3"], dist: ["rim", "smid", "lmid", "three"], coarse: ["rim", "mid", "three"] };
function courtPaths(c) {
  const yc = Math.sqrt(Math.max(c.arc ** 2 - c.corner ** 2, 0));   // where the straight corner line meets the arc
  const xl = 25 - c.corner, xr = 25 + c.corner;
  const inside = `M${xl} ${sy(BASE)}L${xl} ${sy(yc)}A${c.arc} ${c.arc} 0 0 1 ${xr} ${sy(yc)}L${xr} ${sy(BASE)}Z`;
  const circ = (r, cy = 0) => `M${25 - r} ${sy(cy)}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`;
  const court = `M0 0H50V${sy(BASE)}H0Z`;
  const corners = `M0 ${sy(BASE)}H${xl}V${sy(CORNER_Y)}H0Z M${xr} ${sy(BASE)}H50V${sy(CORNER_Y)}H${xr}Z`;
  return { inside, court, corners, yc, xl, xr,
    zone: { rim: circ(c.ra), smid: circ(14) + circ(c.ra), lmid: inside + circ(14), c3: corners, ab3: court + inside + corners,
      mid: inside + circ(c.ra), three: court + inside } };
}
function courtLines(c, P) {
  const lw = c.lane / 2, ft = 19 + BASE;   // free-throw line 19 ft from the baseline
  return `<g class="court-lines">
      <rect x="0" y="0" width="50" height="${sy(BASE)}"/>
      <path d="M${P.xl} ${sy(BASE)}L${P.xl} ${sy(P.yc)}A${c.arc} ${c.arc} 0 0 1 ${P.xr} ${sy(P.yc)}L${P.xr} ${sy(BASE)}"/>
      <rect x="${25 - lw}" y="${sy(ft)}" width="${c.lane}" height="${(ft - BASE).toFixed(2)}"/>
      <path d="M19 ${sy(ft)}A6 6 0 0 1 31 ${sy(ft)}"/><path d="M19 ${sy(ft)}A6 6 0 0 0 31 ${sy(ft)}" stroke-dasharray=".8 .8"/>
      <path d="M${25 - c.ra} ${sy(0)}A${c.ra} ${c.ra} 0 0 1 ${25 + c.ra} ${sy(0)}"/>
      <line x1="22" y1="${sy(-1.25)}" x2="28" y2="${sy(-1.25)}" class="board"/><circle cx="25" cy="${sy(0)}" r=".75"/></g>`;
}
// FG% vs league in points -> diverging fill (blue above, red below, gray near average)
const zoneFill = (d, floor = 18) => {
  if (!isNum(d)) return "var(--surface-3)";
  const t = Math.max(-1, Math.min(1, d / 10));
  return `color-mix(in srgb, ${t >= 0 ? "var(--heat-pos)" : "var(--heat-neg)"} ${Math.round(floor + (80 - floor) * Math.abs(t))}%, var(--surface-2))`;
};
function zoneStats(pz, lz, keys) {
  const tot = keys.reduce((s, k) => s + (pz[k] ? pz[k][0] : 0), 0), ltot = keys.reduce((s, k) => s + (lz[k] ? lz[k][0] : 0), 0);
  const out = {};
  keys.forEach((k) => {
    const [a, m] = pz[k] || [0, 0], [la, lm] = lz[k] || [0, 0];
    const fg = a ? (100 * m) / a : null, lfg = la ? (100 * lm) / la : null;
    out[k] = { a, m, fg, lfg, d: isNum(fg) && isNum(lfg) && a >= 5 ? fg - lfg : null, share: tot ? a / tot : 0, lshare: ltot ? la / ltot : 0 };
  });
  return { z: out, tot };
}
// flip: lower is better (a team's defense, where the FG% is the opponents'), so blue means below average
function shotChart(season, mode, rec, lg, flip = false) {
  const L = (lg && lg.seasons[season]) || { scheme: "full", zones: {} };
  const keys = SCHEME_ZONES[L.scheme] || SCHEME_ZONES.full;
  const { z } = zoneStats((rec.zones || {})[season] || {}, L.zones || {}, keys);
  if (flip) keys.forEach((k) => { if (isNum(z[k].d)) z[k].d = -z[k].d; });
  const c = courtSpec(season), P = courtPaths(c);
  const located = mode === "loc" && rec.shots && rec.shots[season];
  const zones = keys.map((k) => `<path d="${P.zone[k]}" fill-rule="evenodd" style="fill:${zoneFill(z[k].d)}" opacity="${located ? 0.22 : 0.92}"><title>${esc(ZONE_INFO[k][0])}: ${z[k].m}/${z[k].a}${isNum(z[k].fg) ? ` (${fmt(z[k].fg)}%, league ${fmt(z[k].lfg)}%)` : ""}</title></path>`).join("");
  let marks = "";
  if (located) {
    const cells = rec.shots[season];
    const mx = Math.max(...cells.map((x) => x[3]), 1);
    const order = SCHEME_ZONES.full;
    marks = cells.map(([x, y, zi, a, m]) => {
      const zk = keys.includes(order[zi]) ? order[zi] : (zi >= 3 ? "three" : zi === 0 ? "rim" : keys.includes("mid") ? "mid" : order[zi]);
      const r = (0.24 + 0.52 * Math.sqrt(a / mx)).toFixed(2);
      return `<circle cx="${x}" cy="${sy(y)}" r="${r}" style="fill:${zoneFill(z[zk] ? z[zk].d : null, 42)}" class="shot"><title>${m}/${a} from ${Math.round(Math.hypot(x - 25, y))} ft</title></circle>`;
    }).join("");
  } else {
    // label spots (x list, y of the FG% baseline) clear of the court lines for every league's geometry
    const anchor = { rim: [[25], 2.4], smid: [[14.3, 35.7], 5.6], lmid: [[25], 17.4], c3: [[1.5, 48.5], 2.4], ab3: [[25], 28.5], mid: [[25], 17.4], three: [[25], 28.5] };
    marks = keys.map((k) => {
      const s = z[k]; if (!s.a) return "";
      const [xs, y] = anchor[k], sm = k === "c3" ? " sm" : "";
      return xs.map((x) => `<text x="${x}" y="${sy(y)}" class="zlab${sm}">${fmt(s.fg, 0)}%</text><text x="${x}" y="${sy(y - (sm ? 1.2 : 1.5))}" class="zsub${sm}">${s.m}/${s.a}</text>`).join("");
    }).join("");
  }
  return `<svg class="court" viewBox="-0.5 -0.5 51 ${(sy(BASE) + 1).toFixed(2)}" role="img" aria-label="Shot chart, ${seasonLabel(season)}">
      <defs><clipPath id="courtclip"><rect x="0" y="0" width="50" height="${sy(BASE)}"/></clipPath></defs>
      <rect x="0" y="0" width="50" height="${sy(BASE)}" class="court-bg"/>
      <g clip-path="url(#courtclip)">${zones}</g>${courtLines(c, P)}<g clip-path="url(#courtclip)">${marks}</g></svg>`;
}
// A team's shots from its one-foot cells ([x, y, points, attempts], basket at (25, 0)), sorted into the zones above
// and drawn like a player's chart. Makes are the points over the shot's value.
function teamShotChart(cells, season, mode, lg, flip = false) {
  const c = courtSpec(season), keys = SCHEME_ZONES.full, zones = {}, shots = [];
  keys.forEach((k) => (zones[k] = [0, 0]));
  const yc = Math.sqrt(Math.max(c.arc ** 2 - c.corner ** 2, 0));
  for (const [x, y, pts, a] of cells) {
    if (!a) continue;
    const r = Math.hypot(x - 25, y), three = Math.abs(x - 25) >= c.corner && y <= yc ? true : r >= c.arc;
    const zi = three ? (y <= CORNER_Y ? 3 : 4) : r <= c.ra ? 0 : r <= 14 ? 1 : 2;
    const m = Math.round(pts / (three ? 3 : 2));
    zones[keys[zi]][0] += a; zones[keys[zi]][1] += m;
    shots.push([x, y, zi, a, m]);
  }
  // a league that only records broad zones: fold the full set into its scheme's zones
  const L = (lg && lg.seasons[season]) || {};
  if (L.scheme === "dist") zones.three = [zones.c3[0] + zones.ab3[0], zones.c3[1] + zones.ab3[1]];
  if (L.scheme === "coarse") { zones.mid = [zones.smid[0] + zones.lmid[0], zones.smid[1] + zones.lmid[1]]; zones.three = [zones.c3[0] + zones.ab3[0], zones.c3[1] + zones.ab3[1]]; }
  return shotChart(season, mode, { zones: { [season]: zones }, shots: { [season]: shots } }, lg, flip);
}
function careerTable(rows) {
  if (!rows || !rows.length) return `<p class="muted">No season lines yet.</p>`;
  const valLab = "Value";
  const cols = [["g", "G", 0, PDEF.g], ["mpg", "MPG", 1, PDEF.mpg], ["ppg", "PTS", 1, PDEF.ppg], ["rpg", "REB", 1, PDEF.rpg], ["apg", "AST", 1, PDEF.apg],
    ["spg", "STL", 1, PDEF.spg], ["bpg", "BLK", 1, PDEF.bpg], ["tp", "3P%", 1, PDEF.tp_pct],
    ["ft", "FT%", 1, PDEF.ft_pct], ["ts", "TS%", 1, PDEF.ts]]
    .concat(ESPN_ONLY ? [] : [["usg", "Usg%", 1, PDEF.usg]])
    .concat([["val", valLab, 1, ESPN_ONLY ? `The season's Value before it's pulled toward the prior: points per 100 possessions compared with an average ${LG} player.`
      : "The season's Value: points per 100 possessions compared with an average D-I player. Box plus/minus before 2014–15."]])
    .concat(rows.some((r) => isNum(r.wpa)) ? [["wpa", "WPA", 2, PDEF.wpa]] : []);
  const body = rows.slice().reverse().map((r) => `<tr><td class="l">${seasonLabel(r.season)}</td>
      <td class="l">${TEAMS[r.team] ? teamLink(r.team) : esc(r.team || "")}</td>${IS_PRO ? "" : `<td class="faint">${esc(r.cls || "")}</td>`}
      ${cols.map(([k, , d]) => `<td class="num">${k === "val" || k === "wpa" ? sgn(r[k], d) : fmt(r[k], d)}</td>`).join("")}</tr>`).join("");
  // career per-game averages, weighted by games (minutes for MPG-weighted rates)
  const G = rows.reduce((s, r) => s + (r.g || 0), 0);
  const wavg = (k, w = (r) => r.g || 0) => { let n = 0, d = 0; rows.forEach((r) => { if (isNum(r[k])) { n += w(r) * r[k]; d += w(r); } }); return d ? n / d : null; };
  const sum = (k) => rows.reduce((s, r) => s + (isNum(r[k]) ? r[k] : 0), 0);
  const totals = rows.length > 1 ? `<tr class="total"><td class="l"><b>Career</b></td><td class="l faint small">${rows.length} seasons</td>${IS_PRO ? "" : "<td></td>"}
      ${cols.map(([k, , d]) => `<td class="num">${k === "g" ? G : ["fg", "tp", "ft", "ts", "usg"].includes(k) ? "" : k === "wpa" ? sgn(sum(k), d) : k === "val" ? sgn(wavg(k, (r) => (r.g || 0) * (r.mpg || 0)), d) : fmt(wavg(k), d)}</td>`).join("")}</tr>` : "";
  return `<div class="tbl-wrap"><table class="career"><thead><tr><th class="l nosort">Season</th><th class="l nosort">Team</th>${IS_PRO ? "" : `<th class="nosort">Yr</th>`}${cols.map(([, l, , t]) => `<th class="nosort" title="${esc(t || "")}">${l}</th>`).join("")}</tr></thead><tbody>${body}${totals}</tbody></table></div>`;
}
// The profile: where the player ranks among the league's rotation players (15+ minutes a game), one floor row each.
// [field, label, digits, signed]
const PROFILE = [["value", "Value", 1, true], ["impact", "Impact", 1, true], ["wpa", "WPA", 2, true], ["wpa_g", `WPA per ${GAME_MIN}`, 1, true], ["ppg", "Points", 1], ["ts", "True shooting", 1], ["usg", "Usage", 1],
  ["ast_pct", "Assist rate", 1], ["orb_pct", "Off. rebounds", 1], ["drb_pct", "Def. rebounds", 1], ["stl_pct", "Steals", 1], ["blk_pct", "Blocks", 1]];
function profile(p, all) {
  const pool = all.filter((x) => x.mpg >= 15);
  return PROFILE.filter(([k]) => isNum(p[k])).map(([k, lab, dg, signed]) => {
    const r = pctRank(pool.map((x) => x[k]).filter(isNum), p[k]);
    const tip = `${ord(100 * r)} percentile among ${LG} players with 15+ minutes a game. ${PDEF[k] || ""}`;
    return floorRow(lab, r, signed ? sgn(p[k], dg) : fmt(p[k], dg), tip);
  }).join("");
}
async function viewPlayer(slug, params, pidArg) {
  const [d] = await Promise.all([get("players.json"), teams()]);
  const pid = Number(pidArg);
  const p = d.players.find((x) => x.pid === pid && slugify(x.team) === slug) || d.players.find((x) => x.pid === pid);
  const [shard, lg] = await Promise.all([get(`players/${slug}.json`, true), get("shots_league.json", true)]);
  const rec = (shard && shard.players[String(pid)]) || { career: [], zones: {}, shots: {} };
  if (!p && !rec.career.length) { app.innerHTML = `<div class="card">Player not found. <a href="${href("players")}">All players</a></div>`; return; }
  const name = p ? p.name : `Player ${pid}`, team = p ? p.team : (shard && shard.team);
  document.title = [name, team, "hoop2vec"].filter(Boolean).join(" · ");
  const t = TEAMS[team];
  const line = p ? [["PTS", p.ppg], ["REB", p.rpg], ["AST", p.apg], ["MIN", p.mpg]].map(([k, v]) => `<div><b class="num">${fmt(v)}</b><span>${k}</span></div>`).join("") : "";
  // pros: the postseason's own career lines and shots, for a player who's been in one
  const post = rec.post || { career: [], zones: {}, shots: {} };
  const seasonsOf = (r) => [...new Set([...Object.keys(r.zones || {}), ...Object.keys(r.shots || {})])].map(Number);
  const charts = [...seasonsOf(rec).map((s) => [s, rec]), ...seasonsOf(post).map((s) => [s, post])].sort((a, b) => b[0] - a[0]);   // a season, then its playoffs
  let chart = charts.find(([s, r]) => s === Number(params.get("season")) && r === rec) || charts.find(([, r]) => r === rec) || charts[0];
  let mode = params.get("view") === "zones" ? "zones" : "loc";
  const bio = p ? [p.pos, htFmt(p.ht), IS_PRO ? (p.cls ? (p.cls === "R" ? "Rookie" : `Year ${p.cls}`) : "") : p.cls, p.role, p.conf].filter(Boolean) : [];
  const prof = p ? profile(p, d.players) : "";
  app.innerHTML = `<div class="wood player-page" data-tc="${esc(tcOf(t))}">
      <div class="card team-card">
        <div class="team-hero">${logo(t, "lg")}<div class="meta"><h1>${esc(name)}</h1>
          <div class="badges">${team ? `<a class="pill acc" href="${href("team", slugify(team))}">${esc(team)}</a>` : ""}${bio.map((b) => `<span class="pill">${esc(b)}</span>`).join("")}${p && p.status ? injPill(p) : ""}</div></div>
          ${line ? `<div class="hero-line" title="Per game, ${esc(String(p.g))} games">${line}</div>` : ""}</div>
      </div>
      <div class="section grid g2 top">
        <div class="card"><div class="chart-head"><h2>Shot chart</h2><div class="controls">
          ${charts.length ? `<select id="shseason" aria-label="Season">${charts.map((c, i) => `<option value="${i}" ${c === chart ? "selected" : ""}>${seasonLabel(c[0])}${c[1] === post ? " postseason" : ""}</option>`).join("")}</select>` : ""}
          <span id="shmode"></span></div></div>
          <div id="shchart"></div><p class="note" id="shnote"></p></div>
        ${prof ? `<div class="card"><h2>Profile</h2><div class="fr-list">${prof}</div></div>` : ""}
      </div>
      <div class="section card flush"><div class="chart-head" style="padding:16px 20px 6px"><h2>Career</h2>${post.career.length ? seg("cphase", [["reg", "Regular season"], ["post", "Postseason"]], "reg") : ""}</div>
        <div id="career">${careerTable(rec.career)}</div></div></div>`;
  if (post.career.length) onSeg("cphase", (v) => { $("#career").innerHTML = careerTable((v === "post" ? post : rec).career); });
  const draw = () => {
    const [season, from] = chart || [];
    const has = from && from.shots && from.shots[season];
    if (!has && mode === "loc") mode = "zones";
    $("#shmode").innerHTML = has ? seg("shm", [["loc", "Shots"], ["zones", "Zones"]], mode) : "";
    if (has) onSeg("shm", (v) => { mode = v; draw(); });
    $("#shchart").innerHTML = chart ? shotChart(String(season), mode, from, lg) : `<p class="muted">No play-by-play shots yet.</p>`;
    const L = lg && lg.seasons[String(season)];
    $("#shnote").innerHTML = !chart ? "" : `<span class="shot-key" title="FG% from each zone against the ${LG} average there. Full color is 10 points."><span><i style="background:var(--heat-pos)"></i>Above ${LG} avg</span><span><i style="background:var(--heat-neg)"></i>Below</span></span>`
      + (L && L.scheme !== "full" ? ` The play-by-play didn't record ${L.scheme === "coarse" ? "shot distances or locations" : "court locations"} this season, so zones are broader.` : "")
      + (!has && L && L.scheme === "full" ? " Exact spots weren't kept for this season, so the chart shows zones." : "");
  };
  draw();
  const sel = $("#shseason");
  if (sel) sel.addEventListener("change", () => { chart = charts[Number(sel.value)]; mode = "loc"; draw(); });
}

export { playerHref, injShort, injPill, injNote, playerLink, viewPlayer, teamShotChart };
