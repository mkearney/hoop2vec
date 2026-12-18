// Compare (men's only): Power next to other sites' team ratings, from compare.json (hoop2vec/compare.py).
//
// Each site rates teams on its own scale (points per 100 possessions, per 70, per game), and the scales differ in shape
// as well as size: one site spreads its top ten far apart, another bunches them. So the page places every site by rank
// on Power's scale: a site's 5th-best team sits at Power's 5th-best value. Two sites that agree on a rank share a spot,
// and the axis reads in Power's points. (Matching each site's average and spread instead put Power below every other
// site on most top-25 teams that all of them ranked the same, because Power bunches the top more than they do.) The
// average across sites (Power included) sets the order. Spread is the widest gap between two sites on one team.
// A site that publishes only its top N (COOPER's free top 25) is placed by rank among all D-I teams, so its 5th-best
// team still sits at Power's 5th-best value, and teams outside its list get no dot.
// Column headers use each site's short label (SHORT), with the full name on hover.

import { $, $$, esc, isNum, fmt, sgn, stamp, ord, art } from "./util.js";
import { app, href, seasonLabel } from "./league.js";
import { seg, onSeg } from "./controls.js";
import { get, RATINGS, teams, teamLink } from "./data.js";
import { showTip, hideTip } from "./tooltip.js";

const C = { top: "25", conf: "", q: "", sort: "avg", dir: 1, hl: "" };
const SHORT = { power: "h2v", kenpom: "KP", trank: "TRK", bpi: "BPI", haslam: "HAS", tr: "TMR", cooper: "COOP" };
let D = null;   // { sites, rows } built once per data load

const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length;

// the logo's ball without the brackets (the page template from hoop2vec/brand.py), seams in black (style.css)
let BALL_SVG = "";
const ball = () => BALL_SVG || (BALL_SVG = art("ball").replace(/class="art [^"]*"/, 'class="art cs-ball"'));

function build(cmp) {
  const all = RATINGS.teams.filter((t) => isNum(t.power));
  const sites = [{ key: "power", name: "hoop2vec" }, ...cmp.sites];
  const raw = (t, k) => (k === "power" ? t.power : ((cmp.teams[t.team] || {})[k]));
  // Power's values best to worst; a site's k-th best team of n sits where Power's team at the same share of the list does
  const pw = all.map((t) => t.power).sort((a, b) => b - a);
  const atShare = (q) => { const i = q * (pw.length - 1), j = Math.floor(i); return pw[j] + (i - j) * ((pw[j + 1] ?? pw[j]) - pw[j]); };
  const place = {}, rank = {};
  sites.forEach(({ key, top }) => {
    const order = all.filter((t) => isNum(raw(t, key))).sort((a, b) => raw(b, key) - raw(a, key));
    const n = top ? all.length : order.length;   // a top-N site's k-th team is k-th of every team
    rank[key] = Object.fromEntries(order.map((t, i) => [t.team, i + 1]));
    place[key] = Object.fromEntries(order.map((t, i) => [t.team, key === "power" ? t.power : atShare(i / Math.max(1, n - 1))]));
  });
  const rows = all.map((t) => {
    const by = {};
    sites.forEach(({ key }) => { const x = raw(t, key); if (isNum(x)) by[key] = { raw: x, v: place[key][t.team], rank: rank[key][t.team] }; });
    const vs = Object.values(by).map((b) => b.v);
    return { t, by, avg: mean(vs), lo: Math.min(...vs), hi: Math.max(...vs), spread: Math.max(...vs) - Math.min(...vs) };
  });
  rows.sort((a, b) => b.avg - a.avg).forEach((r, i) => (r.rank = i + 1));
  return { sites, rows };
}

async function viewCompare() {
  await teams();
  const cmp = await get("compare.json", true);
  if (!cmp || !cmp.sites || !cmp.sites.length) {
    app.innerHTML = `<div class="page-head"><div class="title-row"><h1>Ratings Compared</h1></div></div><div class="card">Other sites' ratings come in with the next daily update.</div>`;
    return;
  }
  D = build(cmp);
  const confs = [...new Set(RATINGS.teams.map((t) => t.conf).filter(Boolean))].sort();
  app.innerHTML = `
      <div class="page-head"><div class="title-row">
        <h1>Ratings Compared</h1>${stamp([seasonLabel(RATINGS.season)], cmp.updated)}
      </div><a class="pill t25-link cs-back" href="${href("ratings")}"><svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><path d="M9.5 3.5 5 8l4.5 4.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg><span>Power ratings</span></a></div>
      <div class="controls">
        <input type="search" id="q" placeholder="Search teams…" value="${esc(C.q)}" aria-label="Search teams">
        <select id="conf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === C.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        ${seg("top", [["25", "Top 25"], ["100", "Top 100"], ["all", "All"]], C.top)}
      </div>
      <div class="cs-key" id="key" role="group" aria-label="Highlight a site">${D.sites.map((s) =>
        `<button class="cs-chip ${s.key === "power" ? "ours" : ""} ${C.hl === s.key ? "on" : ""}" data-k="${s.key}" aria-pressed="${C.hl === s.key}">${s.key === "power" ? ball() : "<i></i>"}${esc(s.name)}</button>`).join("")}</div>
      <div class="card flush tbl-wrap"><table id="tbl" class="cs-table stick2"></table></div>`;
  $("#q").addEventListener("input", (e) => { C.q = e.target.value; draw(); });
  $("#conf").addEventListener("change", (e) => { C.conf = e.target.value; draw(); });
  onSeg("top", (v) => { C.top = v; draw(); });
  $("#key").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    C.hl = C.hl === b.dataset.k || b.dataset.k === "power" ? "" : b.dataset.k;
    $$("#key button").forEach((x) => { x.classList.toggle("on", x.dataset.k === C.hl); x.setAttribute("aria-pressed", x.dataset.k === C.hl); });
    draw();
  });
  draw();
}

// axis ticks: a round step that gives about five
function ticks(lo, hi) {
  const step = [2, 5, 10, 20].find((s) => (hi - lo) / s <= 6) || 25;
  const out = [];
  for (let x = Math.ceil(lo / step) * step; x <= hi; x += step) out.push(x);
  return out;
}

function draw() {
  hideTip();
  const q = C.q.toLowerCase();
  let rows = D.rows.filter(({ t }) => (!C.conf || t.conf === C.conf) && (!q || t.team.toLowerCase().includes(q) || (t.location || "").toLowerCase().includes(q)));
  if (C.top !== "all") rows = rows.slice(0, +C.top);   // rows are in average order here
  const key = C.sort, d = C.dir;
  const val = (r) => (key === "avg" ? r.rank : key === "team" ? r.t.team : key === "spread" ? r.spread : (r.by[key] || {}).rank);
  rows = rows.slice().sort((a, b) => {
    const x = val(a), y = val(b);
    if (typeof x === "string") return d * x.localeCompare(y);
    return d * ((x ?? 1e9) - (y ?? 1e9));
  });
  const lo0 = Math.min(...rows.map((r) => r.lo)), hi0 = Math.max(...rows.map((r) => r.hi));
  const pad = Math.max(1, (hi0 - lo0) * 0.04), lo = lo0 - pad, hi = hi0 + pad;
  const X = (v) => (100 * (v - lo)) / (hi - lo);
  const tk = rows.length ? ticks(lo, hi) : [];
  const grid = tk.map((x) => `<b style="left:${X(x).toFixed(2)}%"></b>`).join("");
  const others = D.sites.filter((s) => s.key !== "power");

  const th = (k, label, cls = "", title = "") => `<th data-k="${k}" class="${cls} ${key === k ? "sorted" : ""}" title="${esc(title)}" scope="col">${label}${key === k ? (d > 0 ? " ↑" : " ↓") : ""}</th>`;
  const head = `<thead><tr>${th("avg", "#", "rankcol", "Rank by the average of every site's rating.")}${th("team", "Team", "l")}
    <th class="cs-axis nosort" scope="col" title="Each site's rating on Power's scale: points per 100 possessions better than an average D-I team. The line spans the sites, and the tick marks their average."><div class="cs-ticks">${tk.filter((x) => X(x) > 4 && X(x) < 96).map((x) => `<span style="left:${X(x).toFixed(2)}%">${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x)}</span>`).join("")}</div></th>
    ${D.sites.map((s) => th(s.key, esc(SHORT[s.key] || s.name), `cs-site ${s.key === "power" ? "ours" : ""} ${C.hl === s.key ? "hl" : ""}`, `${s.name}'s rank${s.top ? ` (its top ${s.top} only)` : ""}. Shaded blue where it rates the team higher than the average of the sites, red where lower.`)).join("")}
    ${th("spread", "Spread", "", "The gap between the highest and lowest site's rating, in Power's points.")}</tr></thead>`;

  const body = rows.map((r) => {
    const dot = (s) => {
      const b = r.by[s.key];
      if (!b) return "";
      const left = `left:${X(b.v).toFixed(2)}%`;
      return s.key === "power" ? `<span class="cs-dot ours" style="${left}">${ball()}</span>` : `<i class="cs-dot ${C.hl === s.key ? "hl" : ""}" style="${left}"></i>`;
    };
    const strip = `<div class="cs-strip" data-team="${esc(r.t.team)}">${grid}<span class="cs-range" style="left:${X(r.lo).toFixed(2)}%;width:${(X(r.hi) - X(r.lo)).toFixed(2)}%"></span>
      <span class="cs-avg" style="left:${X(r.avg).toFixed(2)}%"></span>${others.filter((s) => s.key !== C.hl).map(dot).join("")}${C.hl ? dot(others.find((s) => s.key === C.hl)) : ""}${dot(D.sites[0])}</div>`;
    const cells = D.sites.map((s) => {
      const b = r.by[s.key];
      if (!b) return `<td class="cs-rk faint"><span class="heat">–</span></td>`;
      const diff = b.v - r.avg, a = Math.round(Math.min(1, Math.abs(diff) / 5) * 28);
      const bg = Math.abs(diff) >= 1 ? `background: color-mix(in srgb, var(${diff > 0 ? "--heat-pos" : "--heat-neg"}) ${a}%, transparent)` : "";
      return `<td class="cs-rk ${C.hl === s.key ? "hl" : ""} ${s.key === "power" ? "ours" : ""}"><span class="heat" style="${bg}">${b.rank}</span></td>`;
    }).join("");
    return `<tr><td class="rankcol">${r.rank}</td><td class="l">${teamLink(r.t.team, r.t)}</td><td class="cs-cell">${strip}</td>${cells}<td>${fmt(r.spread, 1)}</td></tr>`;
  }).join("");

  const tbl = $("#tbl");
  tbl.innerHTML = head + `<tbody>${body || `<tr><td colspan="${D.sites.length + 4}" class="l faint">No teams match.</td></tr>`}</tbody>`;
  $$("th[data-k]", tbl).forEach((h) => h.addEventListener("click", () => {
    const k = h.dataset.k;
    if (C.sort === k) C.dir *= -1;
    else { C.sort = k; C.dir = k === "spread" ? -1 : 1; }
    draw();
  }));
  $$(".cs-strip", tbl).forEach((el) => {
    el.addEventListener("pointermove", (e) => tip(el.dataset.team, e));
    el.addEventListener("pointerleave", hideTip);
  });
}

function tip(team, e) {
  const r = D.rows.find((x) => x.t.team === team);
  if (!r) return;
  const line = (s) => {
    const b = r.by[s.key];
    if (!b) return "";
    return `<div class="cs-tip-row ${s.key === "power" ? "ours" : ""}">${s.key === "power" ? ball() : "<i></i>"}<b>${esc(s.name)}</b><span>${sgn(b.v)}</span><span class="faint">${ord(b.rank)}</span></div>`;
  };
  showTip(`<div class="cs-tip"><b>${esc(team)}</b>${D.sites.map(line).join("")}<div class="cs-tip-row avg"><i></i><b>Average</b><span>${sgn(r.avg)}</span><span class="faint">${ord(r.rank)}</span></div></div>`, e);
}

export { viewCompare };
