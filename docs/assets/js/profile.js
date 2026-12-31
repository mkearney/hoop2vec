// What a team's page and a player's page are made of, beyond parts.js: short facts, who's hurt, a schedule, a rating
// through the season, and tables that run season by season. Both sites share this file.

import { $, $$, esc, isNum, ord, clamp } from "./util.js";
import { app } from "./league.js";
import { showTip } from "./tooltip.js";
import { logo } from "./colors.js";
import { ICON, MINUS, minus, say, curly, hurt, whole, runs, BOLD, WIDE } from "./parts.js";
import { room, wide, follow } from "./shell.js";

// ---------------------------------------------------------------- short facts
// Two to a line where they're short, and a line each where they aren't. rows: [name, what it is, a few words that go
// before it, or under it if there's no room, tip], or nothing at all.
const size = (html) => String(html ?? "").replace(/<[^>]+>/g, "").replace(/&[a-z]+;/g, "-").length;
const FITS = 150, long = (k, v, note) => 7.4 * size(k) + 8.1 * size(v) + (note ? 6 * size(note) + 16 : 8);   // half of a small phone, and about how wide one is, in pixels
function facts(rows) {
  const xs = rows.filter(Boolean).map(([k, v, note, tip]) => ({ k, v: minus(v), note, tip, wide: long(k, v, note) > FITS }));
  let left = null;   // a short one that's still alone on its line
  for (const x of xs) { if (x.wide) { if (left) left.wide = true; left = null; } else left = left ? null : x; }
  if (left) left.wide = true;
  return `<dl class="facts">${xs.map((x) => `<div${x.wide ? ` class="wide"` : ""}${say(x.tip)}><dt>${esc(x.k)}</dt><dd><span>${x.v}</span>${x.note ? `<small>${x.note}</small>` : ""}</dd></div>`).join("")}</dl>`;
}
// On a computer with room for it, a team's players sit beside its injuries and schedule (.beside). This is how wide their
// table gets there, or nothing where it has the page to itself.
const beside = () => (wide.matches && innerWidth >= 1200 ? Math.floor(((room() - 56) * 7) / 12) : 0);
// what the colors on a shot chart mean. few: a third one, for shots that don't have a color
const key = (good, bad, few) => `<p class="key"><span>${esc(good)}</span><span class="bad">${esc(bad)}</span>${few ? `<span class="few">${esc(few)}</span>` : ""}</p>`;

// ---------------------------------------------------------------- who's hurt
// The news about an injury, without who reported it
const news = (s) => s.replace(/&#39;|'/g, "’").replace(/&amp;/g, "&").replace(/, (?:per|according to) [^,]+$/, ".").replace(/,? (?:per|according to) [A-Z][^,]*? of [A-Z][\w.]*(?: [A-Z][\w.]*)*/g, "").replace(/, (?:[A-Z]+ (?:reporter|writer) )?[A-Z][^,]*? reports(?=\.|$)/g, "").trim();
// One line with the counts, which opens to a line for each player. A short list is open from the start on a computer.
// xs: { name, href, maybe: could still play, kind: "out", what: a few words after the name, back: when, note }
function injuries(xs, title = "Injuries") {
  if (!xs.length) return "";
  const kinds = new Map();
  for (const x of xs) kinds.set(x.kind, (kinds.get(x.kind) || 0) + 1);
  const line = (x) => `<li><div>${hurt(x.maybe, x.kind)}${x.href ? `<a href="${esc(x.href)}">${esc(curly(x.name))}</a>` : `<b>${esc(curly(x.name))}</b>`}<small>${esc(curly(x.what))}</small><span>${esc(x.back || "")}</span></div>${x.note ? `<p>${esc(curly(news(x.note)))}</p>` : ""}</li>`;
  return `<details class="fold" data-keep="injuries"${wide.matches && xs.length <= 5 ? " open" : ""}><summary><span><b>${esc(title)}</b><small>${[...kinds].map(([k, n]) => `${n} ${esc(k)}`).join(", ")}</small></span>${ICON.down}</summary><ul class="hurts">${xs.map(line).join("")}</ul></details>`;
}

// ---------------------------------------------------------------- one team's games, a line each
// groups: [the group's name, what its middle column is, games]. A game: { id, href, when, away, t: the other team, name,
// rank and note for either side of the name, res: the spread or the score, ot: it went to overtime, won: true, false, or
// nothing yet, p: the team's chance to win before the game }.
function schedule(groups) {
  const row = (g) => {
    const tag = g.href ? "a" : "span", mark = [g.away ? "@" : "", g.rank].filter(Boolean).join(" ");
    return `<tr data-row="g-${esc(g.id)}" class="${[g.href && "go", g.won === false && "lost"].filter(Boolean).join(" ")}"><td class="k">${esc(g.when)}</td><td class="l"><${tag} class="who"${g.href ? ` href="${esc(g.href)}"` : ""}>${logo(g.t)}<span class="id">${mark ? `<i>${mark}</i>` : ""}<span class="nm" data-abbr="${esc(g.t.abbr || "")}">${esc(g.name)}</span>${g.note ? `<small>${g.note}</small>` : ""}</span></${tag}></td>
      <td class="main">${g.res}${g.ot ? " <small>OT</small>" : ""}</td><td>${isNum(g.p) ? `${whole(g.p)}%` : ""}</td></tr>`;
  };
  const longest = Math.max(...groups.flatMap(([, , games]) => games.map((g) => runs(g.res) + (g.ot ? 2.5 : 0))));   // a spread or a score
  return `<table class="tbl plain sched"><colgroup><col><col><col style="width:${Math.ceil(longest * (wide.matches ? WIDE : BOLD)) + 8}px"><col></colgroup>${groups.filter((x) => x[2].length).map(([label, mid, games]) => `<tbody><tr class="cols"><th scope="col" colspan="2" class="l">${label}</th><th scope="col">${mid}</th><th scope="col"><span${say("This team’s chance to win, as we saw it before the game.")}>Win %</span></th></tr>${games.map(row).join("")}</tbody>`).join("")}</table>`;
}

// the months or weeks along the bottom of a chart. One that would touch the next gives way. xs: [where, name, centered]
function along(xs, y, cls) {
  let next = Infinity;
  return xs.slice().reverse().map(([x, name, mid]) => {
    const long = 6.4 * name.length, from = mid ? x - long / 2 : x;
    if (from + long + 8 > next) return "";
    next = from;
    return `<text class="${cls}" x="${x.toFixed(1)}" y="${y}"${mid ? ` text-anchor="middle"` : ""}>${esc(name)}</text>`;
  }).join("");
}

// ---------------------------------------------------------------- the season, game by game
// A bar for every game, in order: up for a win in the team's color, down for a loss in gray, as long as the margin. The
// games still to come are pale, as long as the margin we expect. games: { when, t: the other team, name, at: "at" or "vs",
// done, v: the margin, score, p: the chance to win before the game, m: the margin we expected }. ticks: [game, label].
function slate(el, games, ticks) {
  const from = games.map((g) => g.done).lastIndexOf(true) + 1;
  if (!el || games.length < 2) return;
  const W = Math.round(el.clientWidth || 390), pad = parseFloat(getComputedStyle(el).getPropertyValue("--pad")) || 0, step = (W - 2 * pad) / games.length, few = step >= 18;
  const top = Math.max(8, ...games.map((g) => g.v || 0)), low = Math.max(8, ...games.map((g) => -(g.v || 0)));
  const H = W < 600 ? 172 : 220, foot = few ? 26 : 22, head = 18, k = (H - 2 * head) / (top + low), zero = head + top * k, n = (v) => v.toFixed(1), wide = Math.max(1.6, step - Math.max(1, Math.min(6, 0.26 * step)));
  const x = (i) => pad + i * step + (step - wide) / 2;
  const bar = (g, i) => { const h = Math.max(1.5, Math.abs(g.v || 0) * k); return `<rect class="${g.done ? "" : "next "}${g.v > 0 ? "up" : "down"}" x="${n(x(i))}" y="${n(g.v > 0 ? zero - h : zero)}" width="${n(wide)}" height="${n(h)}"/>`; };
  const ahead = from < games.length ? from : -1, played = games.map((g, i) => [g, i]).filter(([g]) => g.done), best = played.slice().sort((a, b) => b[0].v - a[0].v)[0], worst = played.slice().sort((a, b) => a[0].v - b[0].v)[0];
  const name = (g) => (g.t && g.t.abbr) || g.name, tag = ([g, i], up) => { const at = clamp(x(i) + wide / 2, pad + 30, W - pad - 30); return `<text class="slate-tag" x="${n(at)}" y="${n(up ? zero - g.v * k - 5 : zero - g.v * k + 13)}">${esc(name(g))} ${g.v > 0 ? "+" : MINUS}${Math.abs(g.v)}</text>`; };
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H + foot}" role="img" aria-label="Every game this season, by margin">
    ${games.map(bar).join("")}<path class="slate-zero" d="M${pad} ${n(zero)}H${W - pad}"/>
    ${ahead < 0 ? "" : `<text class="slate-m" x="${n(Math.min(pad + ahead * step + 1, W - pad - 48))}" y="${n(zero - Math.max(0, ...games.slice(ahead).map((g) => g.v || 0)) * k - (few ? 20 : 8))}">Upcoming</text>`}
    ${few ? games.map((g, i) => (g.v === null ? "" : `<text class="slate-n${g.done ? "" : " next"}" x="${n(x(i) + wide / 2)}" y="${n(g.v > 0 ? zero - Math.abs(g.v) * k - 4 : zero + Math.abs(g.v) * k + 12)}">${Math.round(Math.abs(g.v))}</text>`)).join("") : `${best && best[0].v > 0 ? tag(best, true) : ""}${worst && worst[0].v < 0 ? tag(worst, false) : ""}`}
    ${few ? games.map((g, i) => (g.t && g.t.logo ? `<image href="${esc(logoSrcOf(g.t))}" x="${n(x(i) + wide / 2 - 8.5)}" y="${H + 4}" width="17" height="17"/>` : "")).join("") : along(ticks.map(([i, label]) => [x(i), label]), H + 15, "slate-m")}
    <g class="slate-hover" visibility="hidden"><rect y="0" width="${n(step)}" height="${H}"/></g><rect class="run-hit" width="${W}" height="${H + foot}"/></svg>`;
  const svg = $("svg", el), hit = $(".run-hit", el), hover = $(".slate-hover", el);
  follow(hit, hover, (e) => {
    const b = svg.getBoundingClientRect(), i = clamp(Math.floor((((e.clientX - b.left) / b.width) * W - pad) / step), 0, games.length - 1), g = games[i];
    hover.setAttribute("visibility", "visible"); hover.setAttribute("transform", `translate(${n(pad + i * step)} 0)`);
    showTip(`<b>${esc(g.when)}, ${g.at} ${esc(curly(g.name))}</b>${g.score ? `<span>${esc(g.score)}</span>` : ""}${isNum(g.m) ? `<span>${g.done ? "We had" : "We have"} them ${g.m > 0 ? "winning" : "losing"} by ${Math.abs(g.m).toFixed(1)}, ${whole(g.p)} percent to win</span>` : ""}`, e);
  });
}
const logoSrcOf = (t) => { const m = /src="([^"]+)"/.exec(logo(t)); return m ? m[1] : ""; };

// ---------------------------------------------------------------- a rating through the season
// A line in the team's color above or below average, which is 0, with the latest number at its end. A second rating, when
// there is one, is the thin gray line. names: one or two. rows: { when, v: [a number for each], rank: [the same], note: a
// last line for its tip }, oldest first. ticks: [row, label] along the bottom. zero: false for numbers with no average to
// show, which get a few plain lines across instead. base: what the 0 line is called. show: how to write a number, when it
// isn't a rating.
function season(el, { names, rows, ticks, zero = true, base = "Average", show = null }) {
  if (!el || rows.length < 2) return;
  const on = names.map((_, j) => j).filter((j) => rows.some((r) => isNum(r.v[j]))), all = rows.flatMap((r) => on.map((j) => r.v[j]).filter(isNum));
  const W = Math.round(el.clientWidth || 390), foot = 24, H = W < 600 ? 180 : 230, pad = parseFloat(getComputedStyle(el).getPropertyValue("--pad")) || 0, right = 74 + pad, left = zero ? 0 : pad + 28;   // a plain grid’s numbers stand left of the lines
  const lo = Math.min(...(zero ? [0] : []), ...all), hi = Math.max(...(zero ? [0] : []), ...all), room = Math.max(zero ? 1 : 0.5, 0.1 * (hi - lo));
  const x = (i) => left + (i / (rows.length - 1)) * (W - right - left), y = (v) => 14 + (1 - (v - lo + room) / (hi - lo + 2 * room)) * (H - 14), n = (v) => v.toFixed(1), sign = show || ((v) => (zero ? `${v < 0 ? MINUS : "+"}${Math.abs(v).toFixed(1)}` : v.toFixed(1)));
  const runOf = (j) => { let d = "", down = false; rows.forEach((r, i) => { const v = r.v[j]; if (isNum(v)) d += `${down ? "L" : "M"}${n(x(i))} ${n(y(v))}`; down = isNum(v); }); return d; };
  // the latest number of each line goes in the right margin, and two that would touch move apart
  const ends = on.map((j) => { const i = rows.map((r) => isNum(r.v[j])).lastIndexOf(true); return { j, i, v: rows[i].v[j], at: y(rows[i].v[j]), rank: rows[i].rank[j] }; }).sort((a, b) => a.at - b.at);
  if (ends.length > 1 && ends[1].at - ends[0].at < 36) { const mid = clamp((ends[0].at + ends[1].at) / 2, 32, H - 36); ends[0].at = mid - 18; ends[1].at = mid + 18; }
  for (const e of ends) e.at = clamp(e.at, 14, H - 18);
  const first = rows.findIndex((r) => isNum(r.v[on[0]])), wash = zero && on.length === 1 ? `<path class="run-wash" d="${runOf(on[0])}V${n(y(0))}H${n(x(first))}Z"/>` : "";
  // The zero line's name goes at the first place along it that the lines leave clear, on the side they're not on.
  const at = (j, px) => { const f = clamp((px - left) / (W - right - left), 0, 1) * (rows.length - 1), i = Math.floor(f), a = rows[i].v[j], b = (rows[i + 1] || rows[i]).v[j]; return isNum(a) && isNum(b) ? y(a + (f - i) * (b - a)) : NaN; };
  const name = () => {
    const long = 7 * base.length, clear = (px, py) => on.every((j) => { for (let d = -4; d <= long + 4; d += 4) if (Math.abs(at(j, px + d) - py + 4) < 9) return false; return true; });
    for (let px = pad; px < W - right - long; px += 6) for (const d of on.some((j) => at(j, px + long) > y(0)) ? [-7, 16] : [16, -7]) if (clear(px, y(0) + d)) return [px, y(0) + d];
    return [pad, y(0) + 16];
  }, [bx, by] = zero ? name() : [];
  const step = [0.5, 1, 2, 5, 10, 20, 50].find((s) => (hi - lo + 2 * room) / s <= 4) || 100, marks = [];
  if (!zero) for (let v = Math.ceil((lo - room) / step) * step; y(v) > 14; v += step) if (y(v) < H - 4) marks.push(v);
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H + foot}" role="img" aria-label="${esc(on.map((j) => names[j]).join(" and "))} through the season. ${esc(ends.map((e) => `${names[e.j]} ${sign(e.v)} now`).join(", "))}.">
    ${wash}${zero ? `<path class="run-zero" d="M0 ${n(y(0))}H${n(W - right)}"/><text class="run-avg" x="${n(bx)}" y="${n(by)}">${base}</text>`
    : marks.map((v) => `<path class="run-grid" d="M${left} ${n(y(v))}H${n(W - right)}"/><text class="run-avg" x="${pad}" y="${n(y(v) + 4)}">${+v.toFixed(1)}</text>`).join("")}
    ${on.slice().reverse().map((j) => `<path class="run-line${j ? " also" : ""}" d="${runOf(j)}"/>`).join("")}
    ${ends.map((e) => `<circle class="run-dot${e.j ? " also" : ""}" cx="${n(x(e.i))}" cy="${n(y(e.v))}" r="${e.j ? 3.5 : 4.5}"/><text class="run-now${e.j ? " also" : ""}" x="${W - right + 11}" y="${n(e.at + 4)}">${sign(e.v)}</text><text class="run-as" x="${W - right + 11}" y="${n(e.at + 18)}">${esc(names[e.j])}${isNum(e.rank) ? `, ${ord(e.rank)}` : ""}</text>`).join("")}
    ${along(ticks.map(([i, label]) => [Math.max(x(i), pad), label, x(i) > pad + 12]), H + 17, "run-as")}
    <g class="run-hover" visibility="hidden"><path d="M0 14V${H}"/><circle r="4.5"/></g><rect class="run-hit" width="${W}" height="${H + foot}"/></svg>`;
  const svg = $("svg", el), hit = $(".run-hit", el), hover = $(".run-hover", el);
  const move = (e) => {
    const b = svg.getBoundingClientRect(), i = clamp(Math.round(((((e.clientX - b.left) / b.width) * W - left) / (W - right - left)) * (rows.length - 1)), 0, rows.length - 1), r = rows[i], j = on.find((k) => isNum(r.v[k]));
    if (j === undefined) return;
    hover.setAttribute("visibility", "visible"); hover.setAttribute("transform", `translate(${n(x(i))} 0)`); $("circle", hover).setAttribute("cy", n(y(r.v[j])));
    showTip(`<b>${esc(r.when)}</b>${on.filter((k) => isNum(r.v[k])).map((k) => `<span>${esc(names[k])} ${sign(r.v[k])}${isNum(r.rank[k]) ? `, ${ord(r.rank[k])}` : ""}</span>`).join("")}${r.note ? `<span>${esc(r.note)}</span>` : ""}`, e);
  };
  follow(hit, hover, move);
}

// ---------------------------------------------------------------- numbers by season
// The newest season is on top. The season and its team stay in place while the numbers slide. cols: [name, tip]. rows: {
// season, t: the team, name, href, cells: HTML }. total: the cells of a line for all of them. what: the table's name, on a
// page with more than one.
function ledger(cols, rows, total, what = "") {
  const over = wide.matches ? room() - 200 - 130 * cols.length : 0, group = over > 0 ? `<colgroup><col style="width:200px">${`<col style="width:130px">`.repeat(cols.length)}<col></colgroup>` : "";   // a short table's numbers stay near each other, and its lines still end where the page does
  const end = (cell) => (group ? `<${cell} aria-hidden="true"></${cell}>` : ""), cells = (xs) => xs.map((x) => `<td>${x}</td>`).join("") + end("td");
  return `<div class="slide" data-keep="ledger-${esc(what)}"><table class="tbl ledger${group ? " even" : ""}">${group}<thead><tr><th scope="col" class="l">${what ? `<b>${esc(what)}</b>` : "Season"}</th>${cols.map(([name, tip]) => `<th scope="col"><span${say(tip)}>${esc(name)}</span></th>`).join("")}${end("th")}</tr></thead>
    <tbody>${rows.map((r) => `<tr><td class="l"><span class="who"><b>${esc(r.season)}</b>${r.href ? `<a href="${esc(r.href)}" aria-label="${esc(r.name)}">${logo(r.t)}<span class="nm">${esc(curly(r.name))}</span></a>` : `<small>${esc(curly(r.name))}</small>`}</span></td>${cells(r.cells)}</tr>`).join("")}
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

export { facts, beside, key, injuries, schedule, season, slate, ledger, slides };
