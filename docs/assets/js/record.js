// Track record: locked forecasts against the betting line. Same page and code as hike2vec's js/record.js; only the
// imports, where the record lives, and how a team is looked up differ.

import { $, esc, isNum, fmt, sgn, pct, slugify, art, inTZ, timeFmt, etTime, clamp, onLeave } from "./util.js";
import { app, LEAGUE, href } from "./league.js";
import { logo } from "./colors.js";
import { showTip, hideTip } from "./tooltip.js";
import { TEAMS, BY_ESPN, RATINGS, teams } from "./data.js";

// hoop2vec/bets.py locks our forecast next to the line about 12 hours before each game (48 for football), on the
// repository's bets branch, and never edits it. track.json there sums those picks up for both sites, so a model update
// can't change a past result. The page reads the freshest copy and falls back to the one the site build copies.
const TRACK = ["https://raw.githubusercontent.com/mkearney/hoop2vec/bets/track.json", "/bets/data/track.json"];
const LEDGER_URL = "https://github.com/mkearney/hoop2vec/commits/bets/";
const START = "tip-off";
const SPOT = "mark";
const SHOW = 25;
const teamOf = (id, abbr) => {
  const t = BY_ESPN[id] || RATINGS.teams.find((x) => x.abbr && x.abbr === abbr);
  return t && TEAMS[t.team] ? TEAMS[t.team] : t;
};

async function track() {
  for (const u of TRACK) {
    try { const r = await fetch(u, { cache: "no-store" }); if (r.ok) return await r.json(); } catch (e) { /* try the next copy */ }
  }
  return null;
}
// Spreads read the betting way everywhere: the favorite and a minus ("KC −10.5"). Our forecast reads the same way, so
// it lines up with the line beside it. r.line is the home team's spread; r.model is our home margin.
const num1 = (v) => (Number.isInteger(v) ? String(v) : Number(v).toFixed(1));
const wl = (x) => (x && x.w + x.l + (x.push || 0) ? `${x.w}-${x.l}${x.push ? "-" + x.push : ""}` : "–");
const team = (r, side) => {
  const t = teamOf(r[side + "_id"], r[side]);
  return { t, name: t ? t.team : r[side], short: (t && t.abbr) || r[side] };
};
const spread = (who, v) => `${esc(who.short)} ${v === 0 ? "pick" : (v < 0 ? "−" : "+") + num1(Math.abs(v))}`;
const fav = (h, a, homeSpread) => (!isNum(homeSpread) ? "–" : Math.abs(homeSpread) < 0.05 ? "Even" : homeSpread < 0 ? spread(h, homeSpread) : spread(a, -homeSpread));
const ours = (r, h, a) => fav(h, a, isNum(r.model) ? -Math.round(r.model * 10) / 10 : null);
const line = (r, h, a) => fav(h, a, r.line);
const side = (r, h, a) => (!isNum(r.line) ? "–" : r.side === "home" ? spread(h, r.line) : spread(a, -r.line));
const nm = (x) => {
  const label = `<span class="rec-full">${esc(x.name)}</span><span class="rec-abbr">${esc(x.short)}</span>`;
  return x.t ? `<a href="${href("team", slugify(x.name))}" title="${esc(x.t.name || x.name)}">${label}</a>` : label;
};
// away on top, the home team under it with an @ (stacked on a phone, one line on a wider screen)
const game = (h, a) => `<span class="rec-game"><span>${logo(a.t)}${nm(a)}</span><span><span class="at">@</span>${logo(h.t)}${nm(h)}</span></span>`;
const result = (res) => `<span class="pill ${res === "win" ? "good" : res === "loss" ? "bad" : ""}">${res === "win" ? "Won" : res === "loss" ? "Lost" : res === "push" ? "Push" : "–"}</span>`;
const day = (iso) => inTZ(new Date(iso), { month: "short", day: "numeric" }, "toLocaleDateString");

async function viewRecord() {
  const [d] = await Promise.all([track(), teams()]);
  // no record yet (or it didn't load): the same page, with dashes and empty tables
  const L = (d && d.leagues && d.leagues[LEAGUE]) || {};
  const s = L.summary || {}, open = L.open || [], done = L.graded || [], series = L.series || [];
  const n = s.n, tile = (k, v, r) => `<div class="tile"><span class="k">${k}</span><span class="v num">${v}</span><span class="r">${r}</span></div>`;
  const be = "break-even 52.4%";
  const tiles = [
    tile("Closer to the final margin", n ? pct(s.closer) : "–", n ? `${s.closer_n} of ${n} · line ${s.line_closer_n}` : ""),
    tile("Average miss", n ? `${fmt(s.miss_model)} pts` : "–", n ? `Line ${fmt(s.miss_line)} pts` : ""),
    tile("Against the spread", wl(s.ats), s.ats && isNum(s.ats.win) ? `${pct(s.ats.win, 1)} · ${be}` : ""),
    s.total ? tile("Over/under", wl(s.total), isNum(s.total.win) ? `${pct(s.total.win, 1)} · ${be}` : "") : "",
    tile("Line moved our way", s.clv_n ? pct(s.clv_beat) : "–", s.clv_n ? `${isNum(s.clv) && Math.abs(s.clv) >= 0.05 ? `${sgn(s.clv)} pts avg · ` : ""}${s.clv_n} game${s.clv_n === 1 ? "" : "s"}` : ""),
  ].join("");
  const th = (label, title, cls = "") => `<th class="nosort ${cls}"${title ? ` title="${title}"` : ""}>${label}</th>`;
  const OURS = th("Our forecast", "Our forecast of the final margin when it was locked"), LINE = th("Line", "The point spread when our forecast was locked");
  const rowOpen = (r) => {
    const h = team(r, "home"), a = team(r, "away");
    return `<tr><td class="l">${day(r.start)}<span class="faint rec-time"> ${timeFmt(r.start)}</span></td><td class="l">${game(h, a)}</td><td>${ours(r, h, a)}</td><td>${line(r, h, a)}</td><td><b>${side(r, h, a)}</b></td></tr>`;
  };
  const rowDone = (r) => {
    const h = team(r, "home"), a = team(r, "away");
    const w = r.home_score > r.away_score ? h : r.away_score > r.home_score ? a : null;
    const fin = isNum(r.home_score) ? `${w ? esc(w.short) + " " : ""}${Math.max(r.home_score, r.away_score)}–${Math.min(r.home_score, r.away_score)}` : "–";
    const closer = r.closer === "model" ? `<span class="pos">Us</span>` : r.closer === "line" ? "Line" : r.closer === "tie" ? "Even" : "";
    return `<tr><td class="l faint">${day(r.start)}</td><td class="l">${game(h, a)}</td><td>${ours(r, h, a)}</td><td>${line(r, h, a)}</td><td>${fin}</td><td>${closer}</td><td>${side(r, h, a)}${result(r.result)}</td></tr>`;
  };
  const doneTable = (all) => `<div class="tbl-wrap"><table class="rec stick2"><thead><tr>${th("Date", "", "l")}${th("Game", "", "l")}${OURS}${LINE}${th("Final")}
      ${th("Closer", "Whose number was closer to the final margin: our forecast or the line")}${th("Our side", "Our side of the line, and how it did")}</tr></thead>
      <tbody>${(all ? done : done.slice(0, SHOW)).map(rowDone).join("")}</tbody></table></div>
      ${!all && done.length > SHOW ? `<button class="rec-more" id="rec-more">Show all ${done.length}</button>` : ""}`;
  app.innerHTML = `<div class="page-head"><div><h1>Track record</h1></div>${art(SPOT)}</div>
      <div class="tiles">${tiles}</div>
      ${series.length >= 2 ? `<div class="card section"><div class="section-head"><h2 style="margin:0">Average miss</h2></div><div class="chart" id="rec-chart"></div></div>` : ""}
      <div class="section"><div class="section-head"><h2 style="margin:0">Locked before ${START}</h2></div>
        ${open.length ? `<div class="card flush"><div class="tbl-wrap"><table class="rec stick2"><thead><tr>${th(START[0].toUpperCase() + START.slice(1), "", "l")}${th("Game", "", "l")}${OURS}${LINE}
          ${th("Our side", "The side of the line our forecast favors")}</tr></thead><tbody>${open.map(rowOpen).join("")}</tbody></table></div></div>`
          : `<div class="card faint">Nothing locked right now.</div>`}</div>
      <div class="section"><div class="section-head"><h2 style="margin:0">Results</h2></div>
        ${done.length ? `<div class="card flush" id="rec-done">${doneTable(false)}</div>` : `<div class="card faint">No results yet.</div>`}</div>
      <p class="note rec-foot"><a href="${LEDGER_URL}">Commit history</a>${d && d.updated ? `<span>Updated ${esc(etTime(String(d.updated).replace("T", " ").slice(0, 16)))}</span>` : ""}</p>`;
  const more = $("#rec-more");
  if (more) more.addEventListener("click", () => { $("#rec-done").innerHTML = doneTable(true); });
  const el = $("#rec-chart");
  if (!el) return;
  const draw = () => recordChart(el, series);
  draw();
  let rw = 0;
  const onResize = () => { clearTimeout(rw); rw = setTimeout(draw, 150); };
  addEventListener("resize", onResize);
  onLeave(() => removeEventListener("resize", onResize));
}

// running average miss: our forecast against the line on one axis, each named at its end
function recordChart(el, series) {
  const pts = series.filter((p) => isNum(p[1]) && isNum(p[2]));
  if (pts.length < 2) return;
  const W = Math.max(300, Math.min(1200, el.clientWidth || 760)), H = W < 500 ? 190 : 240, P = { l: 30, r: 46, t: 14, b: 24 };   // drawn at the card's own width, so the labels keep their size
  const ys = pts.flatMap((p) => [p[1], p[2]]);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = Math.max(0.5, (hi - lo) * 0.15); lo = Math.max(0, lo - pad); hi += pad;
  const n = pts.length - 1;
  const x = (i) => P.l + (i / n) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const step = [0.5, 1, 2, 5, 10].find((st) => (hi - lo) / st <= 5) || 20;
  let grid = "";
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) grid += `<line class="grid-line" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${P.l - 6}" y="${y(v) + 3.5}" text-anchor="end">${num1(+v.toFixed(1))}</text>`;
  const path = (k) => pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
  const dd = (iso) => new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric" });
  const ticks = [0, Math.floor(n / 2), n].filter((v, i, a) => a.indexOf(v) === i)
    .map((i) => `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === n ? "end" : "middle"}">${dd(pts[i][0])}</text>`).join("");
  const last = pts[n];
  // end labels: keep them 13px apart when the two lines finish close together
  let yu = y(last[1]), yl = y(last[2]);
  if (Math.abs(yu - yl) < 13) { const mid = (yu + yl) / 2, up = yu <= yl ? -1 : 1; yu = mid + up * 6.5; yl = mid - up * 6.5; }
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Average miss on the final margin, in points: our forecast ${fmt(last[1])}, the line ${fmt(last[2])}, over ${last[3]} games.">
      ${grid}<path d="${path(2)}" class="rec-line-mkt"/><path d="${path(1)}" class="rec-line-us"/>
      <line class="hover-line" id="rh" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      <circle cx="${x(n)}" cy="${y(last[2])}" r="3.5" class="rec-dot-mkt"/><circle cx="${x(n)}" cy="${y(last[1])}" r="3.5" class="rec-dot-us"/>
      <g id="rd" style="display:none"><circle r="3.5" class="rec-dot-mkt"/><circle r="3.5" class="rec-dot-us"/></g>
      <text class="rec-end" x="${x(n) + 8}" y="${yu + 4}">Us</text><text class="rec-end" x="${x(n) + 8}" y="${yl + 4}">Line</text>${ticks}
      <rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="rz"/></svg>`;
  const svg = $("svg", el), rz = $("#rz", el), rh = $("#rh", el), rd = $("#rd", el), [cm, cu] = rd.querySelectorAll("circle");
  const move = (e) => {
    const b = svg.getBoundingClientRect();
    const i = clamp(Math.round(((((e.clientX - b.left) / b.width) * W - P.l) / (W - P.l - P.r)) * n), 0, n), p = pts[i];
    rh.setAttribute("x1", x(i)); rh.setAttribute("x2", x(i)); rh.style.display = ""; rd.style.display = "";
    cm.setAttribute("cx", x(i)); cm.setAttribute("cy", y(p[2])); cu.setAttribute("cx", x(i)); cu.setAttribute("cy", y(p[1]));
    showTip(`<b>Through ${dd(p[0])}</b><br>Us: ${fmt(p[1])} points<br>Line: ${fmt(p[2])} points<br><span class="faint">${p[3]} game${p[3] === 1 ? "" : "s"}</span>`, e);
  };
  rz.addEventListener("pointermove", move);
  rz.addEventListener("pointerdown", move);
  rz.addEventListener("pointerleave", () => { rh.style.display = rd.style.display = "none"; hideTip(); });
}

export { viewRecord };
