// Track record: locked forecasts against the betting line.

import { $, esc, isNum, fmt, pct, slugify, art, inTZ, timeFmt, clamp, onLeave } from "./util.js";
import { app, LEAGUE, IS_PRO } from "./league.js";
import { logo } from "./colors.js";
import { showTip, hideTip } from "./tooltip.js";
import { TEAMS, BY_ESPN, RATINGS, teams } from "./data.js";

// ---------------------------------------------------------------- track record: locked forecasts against the line
// hoop2vec/bets.py locks our forecast next to the line about 12 hours before each game, on the repository's bets
// branch, and never edits it. track.json sums those picks up, so a model update can't change a past result.
const TRACK_URL = "https://raw.githubusercontent.com/mkearney/hoop2vec/bets/track.json";
const TRACK_SHOW = 25;
async function viewRecord() {
  const fetchJ = (u) => fetch(u, { cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))));
  const [d] = await Promise.all([fetchJ(TRACK_URL).catch(() => fetchJ("../bets/data/track.json")).catch(() => null), teams()]);
  const L = d && d.leagues && d.leagues[LEAGUE];
  const byAbbr = {};
  RATINGS.teams.forEach((t) => { if (t.abbr) byAbbr[t.abbr] = t; });
  const team = (r, side) => BY_ESPN[r[side + "_id"]] || byAbbr[r[side]] || { team: r[side] };
  const label = (t) => `<span class="rec-full">${esc(t.team)}</span>${t.abbr ? `<span class="rec-abbr">${esc(t.abbr)}</span>` : ""}`;
  const nm = (t) => (TEAMS[t.team] ? `<a href="#/team/${slugify(t.team)}" title="${esc(t.team)}">${label(t)}</a>` : label(t));
  const gameCell = (r) => { const a = team(r, "away"), h = team(r, "home"); return `<span class="rec-game"><span>${logo(TEAMS[a.team] && a)}${nm(a)}</span><span><span class="faint">at</span>${logo(TEAMS[h.team] && h)}${nm(h)}</span></span>`; };
  // every number is "Team by N" from the home margin, so our forecast, the line, and the final read the same way
  const by = (r, m) => { if (!isNum(m)) return "–"; const t = team(r, m >= 0 ? "home" : "away"); return Math.abs(m) < 0.05 ? "Even" : `${esc(t.abbr || t.team)} by ${fmt(Math.abs(m), Number.isInteger(Math.abs(m)) ? 0 : 1)}`; };
  const day = (iso) => inTZ(new Date(iso), { month: "short", day: "numeric" }, "toLocaleDateString");
  const head = `<div class="page-head"><div><h1>Track record</h1>
      <p class="sub">Our forecast against the betting line. Each forecast is locked about 12 hours before tip-off and never changes, even when the models do.</p></div>${art("mark")}</div>`;
  if (!L) {
    app.innerHTML = `${head}<div class="card"><p class="muted">The record starts with the next ${IS_PRO ? LEAGUE.toUpperCase() : "college"} game that has a line. Forecasts show up here once they're locked.</p></div>`;
    return;
  }
  const s = L.summary, n = s.n, a = s.ats || {};
  const tile = (k, v, sub) => `<div class="card bet-tile"><div class="k">${k}</div><div class="v num">${v}</div><div class="s">${sub}</div></div>`;
  const tiles = [
    tile("Closer to the final", n ? pct(s.closer) : "–", n ? `${s.closer_n} of ${n} games. The line was closer in ${s.line_closer_n}.` : "Results come in after the first games end"),
    tile("Average miss", n ? `${fmt(s.miss_model)} pts` : "–", n ? `The line missed by ${fmt(s.miss_line)}` : "Points between the forecast and the final margin"),
    tile("Against the spread", a.w + a.l + (a.push || 0) ? `${a.w}-${a.l}${a.push ? "-" + a.push : ""}` : "–", a.w + a.l ? `${pct(a.win, 1)} won. Breaking even takes 52.4%.` : "Our side of every line"),
    tile("Line moved our way", s.clv_n ? pct(s.clv_beat) : "–", s.clv_n ? `${s.clv_n} games, by tip-off` : "Needs a closing line"),
  ].join("");
  const pill = (c) => (c === "model" ? `<span class="pill acc">hoop2vec</span>` : c === "line" ? `<span class="pill edge">Line</span>` : `<span class="pill">Tie</span>`);
  const openRows = L.open.map((r) => `<tr><td class="l">${day(r.start)}<span class="faint rec-time"> ${timeFmt(r.start)}</span></td><td class="l">${gameCell(r)}</td>
      <td class="l"><b>${by(r, r.model)}</b></td><td class="l">${by(r, -r.line)}</td><td class="num">${fmt(Math.abs(r.model + r.line))}</td></tr>`).join("");
  const gradedRows = (all) => (all ? L.graded : L.graded.slice(0, TRACK_SHOW)).map((r) => `<tr><td class="l">${day(r.start)}</td><td class="l">${gameCell(r)}</td>
      <td class="l">${by(r, r.model)}</td><td class="l">${by(r, -r.line)}</td><td class="l"><b>${by(r, r.home_score - r.away_score)}</b> <span class="faint">${r.away_score}-${r.home_score}</span></td><td>${pill(r.closer)}</td></tr>`).join("");
  const gradedTable = (all) => `<div class="tbl-wrap"><table><thead><tr><th class="l nosort">Date</th><th class="l nosort">Game</th><th class="l nosort">hoop2vec</th><th class="l nosort">Line</th>
        <th class="l nosort" title="The final margin, then the score (away first)">Final</th><th class="nosort" title="Whose number was closer to the final margin">Closer</th></tr></thead><tbody>${gradedRows(all)}</tbody></table></div>
        ${!all && L.graded.length > TRACK_SHOW ? `<p class="bet-more"><button id="rec-more">Show all ${L.graded.length}</button></p>` : ""}`;
  app.innerHTML = `${head}
      <div class="bet-tiles">${tiles}</div>
      <div class="card section"><div class="chart-head"><h2>Average miss so far</h2>
        <div class="rec-legend"><span><i style="background:var(--accent)"></i>hoop2vec</span><span><i style="background:var(--hot)"></i>Line</span></div></div>
        <p class="note" style="margin-top:-6px">Points between each forecast and the final margin, averaged over every game to date. Lower is better.</p><div class="chart" id="rec-chart"></div></div>
      <div class="card flush section"><div class="bet-head"><h2>Locked</h2><p class="note">Saved before tip-off, next to the line at that moment.</p></div>
        ${L.open.length ? `<div class="tbl-wrap"><table><thead><tr><th class="l nosort">Starts</th><th class="l nosort">Game</th><th class="l nosort">hoop2vec</th><th class="l nosort">Line</th>
          <th class="nosort" title="Points between our forecast and the line">Gap</th></tr></thead><tbody>${openRows}</tbody></table></div>` : `<p class="bet-empty">Nothing locked right now.</p>`}</div>
      <div class="card flush section"><div class="bet-head"><h2>Results</h2><p class="note">Newest first.</p></div>
        <div id="rec-graded">${L.graded.length ? gradedTable(false) : `<p class="bet-empty">No results yet.</p>`}</div></div>
      <p class="note">Every forecast is a public, timestamped commit: <a href="https://github.com/mkearney/hoop2vec/commits/bets/">the full history</a>. The same picks drive the <a href="../bets/">simulated bets</a>. Updated ${esc(new Date(d.updated).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }))}.</p>`;
  const more = () => { const b = $("#rec-more"); if (b) b.addEventListener("click", () => { $("#rec-graded").innerHTML = gradedTable(true); }); };
  more();
  const el = $("#rec-chart");
  const draw = () => recordChart(el, L.series);
  draw();
  let rw = 0;
  const onResize = () => { clearTimeout(rw); rw = setTimeout(draw, 150); };
  addEventListener("resize", onResize);
  onLeave(() => removeEventListener("resize", onResize));
}
// running average miss: two series (hoop2vec and the line) on one axis, each labeled at its end
function recordChart(el, pts) {
  if (!el) return;
  if (pts.length < 2) { el.innerHTML = `<p class="note">The chart starts once games have finished on two different days.</p>`; return; }
  const W = Math.max(300, Math.min(1200, el.clientWidth || 760)), H = W < 500 ? 190 : 240, P = { l: 30, r: 46, t: 12, b: 24 };   // drawn at the card's own width, so the labels keep their size
  const ys = pts.flatMap((p) => [p[1], p[2]]);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = Math.max(0.5, (hi - lo) * 0.15); lo = Math.max(0, lo - pad); hi += pad;
  const n = pts.length - 1;
  const x = (i) => P.l + (i / n) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const step = [0.5, 1, 2, 5, 10].find((st) => (hi - lo) / st <= 5) || 20;
  let grid = "";
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) grid += `<line class="grid-line" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${P.l - 6}" y="${y(v) + 3.5}" text-anchor="end">${+v.toFixed(1)}</text>`;
  const path = (k) => pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
  const dd = (iso) => new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric" });
  const ticks = [0, Math.floor(n / 2), n].filter((v, i, a) => a.indexOf(v) === i)
    .map((i) => `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === n ? "end" : "middle"}">${dd(pts[i][0])}</text>`).join("");
  const last = pts[n];
  // end labels: keep them 13px apart when the two lines finish close together
  let ym = y(last[1]), yl = y(last[2]);
  if (Math.abs(ym - yl) < 13) { const mid = (ym + yl) / 2, up = ym <= yl ? -1 : 1; ym = mid + up * 6.5; yl = mid - up * 6.5; }
  const dot = (cx, cy, c) => `<circle cx="${cx}" cy="${cy}" r="4" fill="${c}" stroke="var(--surface)" stroke-width="2"/>`;
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Average miss in points to date. hoop2vec ${fmt(last[1])}, the line ${fmt(last[2])}, over ${last[3]} games.">
      ${grid}
      <path d="${path(2)}" fill="none" stroke="var(--hot)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <path d="${path(1)}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <line class="hover-line" id="rh" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      ${dot(x(n), y(last[2]), "var(--hot)")}${dot(x(n), y(last[1]), "var(--accent)")}
      <g id="rd" style="display:none"><circle r="4" fill="var(--hot)" stroke="var(--surface)" stroke-width="2"/><circle r="4" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/></g>
      <text class="end" x="${x(n) + 9}" y="${ym + 4}">${fmt(last[1])}</text><text class="end" x="${x(n) + 9}" y="${yl + 4}">${fmt(last[2])}</text>${ticks}
      <rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="rz"/></svg>`;
  const svg = $("svg", el), rz = $("#rz", el), rh = $("#rh", el), rd = $("#rd", el), [c1, c2] = rd.querySelectorAll("circle");
  const move = (e) => {
    const b = svg.getBoundingClientRect();
    const i = clamp(Math.round(((((e.clientX - b.left) / b.width) * W - P.l) / (W - P.l - P.r)) * n), 0, n), p = pts[i];
    rh.setAttribute("x1", x(i)); rh.setAttribute("x2", x(i)); rh.style.display = ""; rd.style.display = "";
    c1.setAttribute("cx", x(i)); c1.setAttribute("cy", y(p[2])); c2.setAttribute("cx", x(i)); c2.setAttribute("cy", y(p[1]));
    showTip(`<b>Through ${dd(p[0])}</b><br>hoop2vec missed by ${fmt(p[1])}<br>The line missed by ${fmt(p[2])}<br><span class="faint">${p[3]} games</span>`, e);
  };
  rz.addEventListener("pointermove", move);
  rz.addEventListener("pointerdown", move);
  rz.addEventListener("pointerleave", () => { rh.style.display = rd.style.display = "none"; hideTip(); });
}

export { viewRecord };
