// What a team's page and a player's page are made of, beyond parts.js: short facts, who's hurt, a schedule, a rating
// through the season, and tables that run season by season. Both sites share this file.

import { $, $$, esc, isNum, ord, clamp } from "../js/util.js";
import { app } from "../js/league.js";
import { showTip, hideTip } from "../js/tooltip.js";
import { logo } from "./colors.js";
import { ICON, MINUS, say, hurt, slab, whole } from "./parts.js";
import { wide } from "./shell.js";

// ---------------------------------------------------------------- short facts
// What doesn't get a big number of its own. rows: [name, what it is, a few words before that, tip], or nothing at all.
const facts = (rows) => `<dl class="facts">${rows.filter(Boolean).map(([k, v, note, tip]) => `<div${say(tip)}><dt>${esc(k)}</dt><dd>${note ? `<small>${note}</small>` : ""}${v}</dd></div>`).join("")}</dl>`;
// what the colors on a shot chart mean. few: a third one, for shots that don't have a color
const key = (good, bad, few) => `<p class="key"><span>${esc(good)}</span><span class="bad">${esc(bad)}</span>${few ? `<span class="few">${esc(few)}</span>` : ""}</p>`;

// ---------------------------------------------------------------- who's hurt
// The news about an injury, without who reported it
const news = (s) => s.replace(/&#39;|'/g, "’").replace(/&amp;/g, "&").replace(/, (?:per|according to) [^,]+$/, ".").replace(/,? (?:per|according to) [A-Z][^,]*? of [A-Z][\w.]*(?: [A-Z][\w.]*)*/g, "").replace(/, (?:[A-Z]+ (?:reporter|writer) )?[A-Z][^,]*? reports(?=\.|$)/g, "").trim();
// One line with the counts, which opens to a line for each player. A computer has room for them from the start. xs: { name, href, maybe: could still play, kind: "out",
// what: a few words after the name, back: when, note }
function injuries(xs, title = "Injuries") {
  if (!xs.length) return "";
  const kinds = new Map();
  for (const x of xs) kinds.set(x.kind, (kinds.get(x.kind) || 0) + 1);
  const line = (x) => `<li><div>${hurt(x.maybe, x.kind)}${x.href ? `<a href="${esc(x.href)}">${esc(x.name)}</a>` : `<b>${esc(x.name)}</b>`}<small>${esc(x.what || "")}</small><span>${esc(x.back || "")}</span></div>${x.note ? `<p>${esc(news(x.note))}</p>` : ""}</li>`;
  return `<details class="fold" data-keep="injuries"${wide.matches ? " open" : ""}><summary><span><b>${esc(title)}</b><small>${[...kinds].map(([k, n]) => `${n} ${esc(k)}`).join(", ")}</small></span>${ICON.down}</summary><ul class="hurts">${xs.map(line).join("")}</ul></details>`;
}

// ---------------------------------------------------------------- one team's games, a line each
// groups: [the group's name, what its middle column is, games]. A game: { id, href, when, away, t: the other team, name,
// rank and note for either side of the name, res: the spread or the score, won: true, false, or nothing yet, p: the
// team's chance to win before the game }. The chance is on the team's color when it's the favorite, and on gray when
// the favorite lost.
function schedule(groups) {
  let i = 0;
  const row = (g) => {
    const up = isNum(g.p) && g.p >= 0.5, tag = g.href ? "a" : "span", mark = [g.away ? "@" : "", g.rank].filter(Boolean).join(" ");
    return `<tr data-row="g-${esc(g.id)}" class="${g.won === true ? "won" : g.won === false ? "lost" : ""}"><td class="k">${esc(g.when)}</td><td class="l"><${tag} class="who"${g.href ? ` href="${esc(g.href)}"` : ""}>${logo(g.t)}${mark ? `<i>${mark}</i>` : ""}<span class="nm">${esc(g.name)}</span>${g.note ? `<small>${g.note}</small>` : ""}</${tag}></td>
      <td>${g.res}</td><td class="sl">${isNum(g.p) ? slab(whole(g.p), 2 * g.p - 1, i++, !up ? "off" : g.won === false ? "miss" : "") : ""}</td></tr>`;
  };
  return `<table class="tbl plain sched"><colgroup><col><col><col><col></colgroup>${groups.filter((x) => x[2].length).map(([label, mid, games]) => `<tbody><tr class="cols"><th scope="col" colspan="2" class="l"><b>${label}</b></th><th scope="col">${mid}</th><th scope="col" class="on"><span>Win %</span></th></tr>${games.map(row).join("")}</tbody>`).join("")}</table>`;
}

// ---------------------------------------------------------------- a rating through the season
// A line in the team's color above or below average, which is 0, with the latest number at its end. A second rating, when
// there is one, is the thin gray line. names: one or two. rows: { when, v: [a number for each], rank: [the same], note: a
// last line for its tip }, oldest first. ticks: [row, label] along the bottom. zero: false for numbers with no average to
// show, which get a few plain lines across instead.
function season(el, { names, rows, ticks, zero = true }) {
  if (!el || rows.length < 2) return;
  const on = names.map((_, j) => j).filter((j) => rows.some((r) => isNum(r.v[j]))), all = rows.flatMap((r) => on.map((j) => r.v[j]).filter(isNum));
  const W = Math.round(el.clientWidth || 390), foot = 24, H = W < 600 ? 180 : 230, pad = parseFloat(getComputedStyle(el).getPropertyValue("--pad")) || 0, right = 74 + pad, left = zero ? 0 : pad + 28;   // a plain grid’s numbers stand left of the lines
  const lo = Math.min(...(zero ? [0] : []), ...all), hi = Math.max(...(zero ? [0] : []), ...all), room = Math.max(zero ? 1 : 0.5, 0.1 * (hi - lo));
  const x = (i) => left + (i / (rows.length - 1)) * (W - right - left), y = (v) => 14 + (1 - (v - lo + room) / (hi - lo + 2 * room)) * (H - 14), n = (v) => v.toFixed(1), sign = (v) => (zero ? `${v < 0 ? MINUS : "+"}${Math.abs(v).toFixed(1)}` : v.toFixed(1));
  const runOf = (j) => { let d = "", down = false; rows.forEach((r, i) => { const v = r.v[j]; if (isNum(v)) d += `${down ? "L" : "M"}${n(x(i))} ${n(y(v))}`; down = isNum(v); }); return d; };
  // the latest number of each line goes in the right margin, and two that would touch move apart
  const ends = on.map((j) => { const i = rows.map((r) => isNum(r.v[j])).lastIndexOf(true); return { j, i, v: rows[i].v[j], at: y(rows[i].v[j]), rank: rows[i].rank[j] }; }).sort((a, b) => a.at - b.at);
  if (ends.length > 1 && ends[1].at - ends[0].at < 36) { const mid = clamp((ends[0].at + ends[1].at) / 2, 32, H - 36); ends[0].at = mid - 18; ends[1].at = mid + 18; }
  for (const e of ends) e.at = clamp(e.at, 14, H - 18);
  const first = rows.findIndex((r) => isNum(r.v[on[0]])), wash = zero && on.length === 1 ? `<path class="run-wash" d="${runOf(on[0])}V${n(y(0))}H${n(x(first))}Z"/>` : "";
  const step = [0.5, 1, 2, 5, 10, 20, 50].find((s) => (hi - lo + 2 * room) / s <= 4) || 100, marks = [];
  if (!zero) for (let v = Math.ceil((lo - room) / step) * step; y(v) > 14; v += step) if (y(v) < H - 4) marks.push(v);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H + foot}" role="img" aria-label="${esc(on.map((j) => names[j]).join(" and "))} through the season. ${esc(ends.map((e) => `${names[e.j]} ${sign(e.v)} now`).join(", "))}.">
    ${wash}${zero ? `<path class="run-zero" d="M0 ${n(y(0))}H${n(W - right)}"/><text class="run-avg" x="${pad}" y="${n(y(0) + (Math.abs(lo) > hi ? -7 : 16))}">Average</text>`
    : marks.map((v) => `<path class="run-grid" d="M${left} ${n(y(v))}H${n(W - right)}"/><text class="run-avg" x="${pad}" y="${n(y(v) + 4)}">${+v.toFixed(1)}</text>`).join("")}
    ${on.slice().reverse().map((j) => `<path class="run-line${j ? " also" : ""}" d="${runOf(j)}"/>`).join("")}
    ${ends.map((e) => `<circle class="run-dot${e.j ? " also" : ""}" cx="${n(x(e.i))}" cy="${n(y(e.v))}" r="${e.j ? 3.5 : 4.5}"/><text class="run-now${e.j ? " also" : ""}" x="${W - right + 11}" y="${n(e.at + 4)}">${sign(e.v)}</text><text class="run-as" x="${W - right + 11}" y="${n(e.at + 18)}">${esc(names[e.j])}${isNum(e.rank) ? `, ${ord(e.rank)}` : ""}</text>`).join("")}
    ${ticks.map(([i, label]) => `<text class="run-as" x="${n(Math.max(x(i), pad))}" y="${H + 17}"${x(i) > pad + 12 ? ` text-anchor="middle"` : ""}>${esc(label)}</text>`).join("")}
    <g class="run-hover" visibility="hidden"><path d="M0 14V${H}"/><circle r="4.5"/></g><rect class="run-hit" width="${W}" height="${H + foot}"/></svg>`;
  const svg = $("svg", el), hit = $(".run-hit", el), hover = $(".run-hover", el);
  const move = (e) => {
    const b = svg.getBoundingClientRect(), i = clamp(Math.round(((((e.clientX - b.left) / b.width) * W - left) / (W - right - left)) * (rows.length - 1)), 0, rows.length - 1), r = rows[i], j = on.find((k) => isNum(r.v[k]));
    if (j === undefined) return;
    hover.setAttribute("visibility", "visible"); hover.setAttribute("transform", `translate(${n(x(i))} 0)`); $("circle", hover).setAttribute("cy", n(y(r.v[j])));
    showTip(`<b>${esc(r.when)}</b>${on.filter((k) => isNum(r.v[k])).map((k) => `<span>${esc(names[k])} ${sign(r.v[k])}${isNum(r.rank[k]) ? `, ${ord(r.rank[k])}` : ""}</span>`).join("")}${r.note ? `<span>${esc(r.note)}</span>` : ""}`, e);
  };
  const out = () => { hover.setAttribute("visibility", "hidden"); hideTip(); };
  hit.addEventListener("pointermove", move); hit.addEventListener("pointerdown", move);
  hit.addEventListener("pointerleave", out); hit.addEventListener("pointercancel", out);
}

// ---------------------------------------------------------------- numbers by season
// The newest season is on top. The season and its team stay in place while the numbers slide. cols: [name, tip]. rows: {
// season, t: the team, name, href, cells: HTML }. total: the cells of a line for all of them. what: the table's name, on a
// page with more than one.
function ledger(cols, rows, total, what = "") {
  const cells = (xs) => xs.map((x) => `<td>${x}</td>`).join("");
  return `<div class="slide" data-keep="ledger-${esc(what)}"><table class="tbl plain ledger"><thead><tr><th scope="col" class="l">${what ? `<b>${esc(what)}</b>` : "Season"}</th>${cols.map(([name, tip]) => `<th scope="col"><span${say(tip)}>${esc(name)}</span></th>`).join("")}</tr></thead>
    <tbody>${rows.map((r) => `<tr><td class="l"><span class="who"><b>${esc(r.season)}</b>${r.href ? `<a href="${esc(r.href)}" aria-label="${esc(r.name)}">${logo(r.t)}<span class="nm">${esc(r.name)}</span></a>` : `<small>${esc(r.name)}</small>`}</span></td>${cells(r.cells)}</tr>`).join("")}
    ${total ? `<tr class="total"><td class="l"><b>Career</b></td>${cells(total)}</tr>` : ""}</tbody></table></div>`;
}

// a table that slides fades out on the right while there's more of it that way
function slides() {
  $$(".slide", app).forEach((el) => {
    const see = () => el.classList.toggle("more", el.scrollLeft < el.scrollWidth - el.clientWidth - 2), box = el.closest("details");
    el.onscroll = see; see();
    if (box) box.addEventListener("toggle", see);   // a closed one has no width yet
  });
}

export { facts, key, injuries, schedule, season, ledger, slides };
