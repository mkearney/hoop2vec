// Shot charts: a half court with every shot a player or a team took, or its zones, colored by how the shooting compares
// with the league's.

import { esc, isNum, fmt } from "./util.js";
import { LEAGUE, IS_W, IS_PRO, seasonLabel } from "./league.js";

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
// a shot from a zone with too few of them to say how the shooting there compares
const FEW = "var(--shot-few, var(--surface-3))";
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
// flip: lower is better (a team's defense, where the FG% is the opponents'), so blue means below average. rim: the room
// around the court for a line that frames it.
function shotChart(season, mode, rec, lg, flip = false, rim = 0.5) {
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
      return `<circle cx="${x}" cy="${sy(y)}" r="${r}" style="fill:${z[zk] && isNum(z[zk].d) ? zoneFill(z[zk].d, 42) : FEW}" class="shot"><title>${m}/${a} from ${Math.round(Math.hypot(x - 25, y))} ft</title></circle>`;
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
  return `<svg class="court" viewBox="${-rim} ${-rim} ${50 + 2 * rim} ${(sy(BASE) + 2 * rim).toFixed(2)}" role="img" aria-label="Shot chart, ${seasonLabel(season)}">
      <defs><clipPath id="courtclip"><rect x="0" y="0" width="50" height="${sy(BASE)}"/></clipPath></defs>
      <rect x="0" y="0" width="50" height="${sy(BASE)}" class="court-bg"/>
      <g clip-path="url(#courtclip)">${zones}</g>${courtLines(c, P)}<g clip-path="url(#courtclip)">${marks}</g></svg>`;
}
// A team's shots from its one-foot cells ([x, y, points, attempts], basket at (25, 0)), sorted into the zones above
// and drawn like a player's chart. Makes are the points over the shot's value.
function teamShotChart(cells, season, mode, lg, flip = false, rim = 0.5) {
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
  return shotChart(season, mode, { zones: { [season]: zones }, shots: { [season]: shots } }, lg, flip, rim);
}

export { FEW, shotChart, teamShotChart };
