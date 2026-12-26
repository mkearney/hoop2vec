// The pieces every page is built from: icons, the big tabs, menus that look like words, the slab, the top of a page, and a
// list of games.

import { $, $$, esc, isNum, pct, clamp, art } from "../js/util.js";
import { app } from "../js/league.js";
import { logo, badge, teamVars, gameVars, css } from "./colors.js";

const icon = (box, d, w = 1.8) => `<svg class="ico" viewBox="0 0 ${box} ${box}" aria-hidden="true" stroke-width="${w}"><path d="${d}"/></svg>`;
const ICON = {
  down: icon(12, "M2 4.2 6 8.2 10 4.2", 2), right: icon(14, "M2 7h10M8 3l4 4-4 4"),
  find: icon(20, "M14.5 8.6a5.9 5.9 0 1 1-11.8 0 5.9 5.9 0 0 1 11.8 0M13.2 13.2l4.3 4.3"), close: icon(20, "m4 4 12 12M16 4 4 16"),
};
// a plus beside a player who's out (solid) or might be (hollow)
const hurt = (maybe, tip = maybe ? "Questionable" : "Out") => `<svg class="hurt${maybe ? " maybe" : ""}" viewBox="0 0 9 9" role="img" aria-label="${esc(tip)}" data-tip="${esc(tip)}"><path d="M3 0h3v3h3v3H6v3H3V6H0V3h3z"/></svg>`;
// the logo's ball beside the team that has it
const HAS_BALL = art("dot", "poss") + `<span class="sr"> has the ball</span>`;

// a line that explains something, for an attribute: it shows under a mouse or a tapping finger (shell.js)
const say = (text) => (text ? ` data-tip="${esc(text)}" aria-description="${esc(text)}"` : "");

// the data has straight apostrophes and quotes
const curly = (s) => String(s ?? "").replace(/'(?=\d\d)|(?<=\w)'(?=\w|\s|$)/g, "’").replace(/"([^"]*)"/g, "“$1”");

// ---------------------------------------------------------------- numbers
const MINUS = "−";
// a chance without its percent sign: 57, >99, <1. No game is a sure thing, even when the model rounds to one.
const whole = (p) => esc(pct(isNum(p) ? clamp(p, 0.001, 0.999) : p).replace("%", ""));
// a chance inside a sentence
const percent = (p) => pct(p).replace("%", " percent");
// a spread the betting way: the favorite's side gets the minus. The second one is a line from one team's side, so it
// has a plus when that team is the underdog.
const spread = (m) => (!isNum(m) ? "–" : Math.abs(m) < 0.05 ? "0" : `${MINUS}${Math.abs(m).toFixed(1)}`);
const signed = (m) => (isNum(m) && m >= 0.05 ? `+${m.toFixed(1)}` : spread(m));
// ---------------------------------------------------------------- choices
// Everything a reader can pick carries data-set, the name of the choice, and the shell hands it to the page (shell.js).
// A page's views, a tab for each. items: [value, label, address], a link when it has an address of its own.
const tabs = (key, items, cur) => `<div class="tabs"><div role="group" data-keep="tabs">${items.map(([v, l, url]) => {
  const on = v === cur;
  return url ? `<a href="${esc(url)}" class="${on ? "on" : ""}"${on ? ` aria-current="page"` : ""}>${esc(l)}</a>`
    : `<button data-set="${key}" data-v="${esc(v)}" class="${on ? "on" : ""}" aria-pressed="${on}">${esc(l)}</button>`;
}).join("")}</div></div>`;
// a page with one view: its name, where the tabs would be
const title = (name) => `<div class="tabs"><div><h1 class="on">${esc(name)}</h1></div></div>`;
// A menu that looks like a word: the current pick and a small arrow, with the phone's own list behind it. opts:
// [value, label, shorter label for the word], or { label, opts } for a group.
const pick = (key, opts, cur, label) => {
  const flat = opts.flatMap((o) => (Array.isArray(o) ? [o] : o.opts)), on = flat.find((o) => String(o[0]) === String(cur)) || flat[0];
  const opt = (o) => `<option value="${esc(o[0])}"${on === o ? " selected" : ""}>${esc(o[1])}</option>`;
  return `<span class="pick"><span>${esc(on ? on[2] || on[1] : "")}</span>${ICON.down}<select data-set="${key}" aria-label="${esc(label)}">${
    opts.map((o) => (Array.isArray(o) ? opt(o) : `<optgroup label="${esc(o.label)}">${o.opts.map(opt).join("")}</optgroup>`)).join("")}</select></span>`;
};
// two or three short words in a row, the current one in ink
const words = (key, opts, cur) => `<span class="words" role="group">${opts.map(([v, l]) => `<button data-set="${key}" data-v="${esc(v)}" class="${String(v) === String(cur) ? "on" : ""}" aria-pressed="${String(v) === String(cur)}">${esc(l)}</button>`).join("")}</span>`;

// How many digits a text is as wide as, to size what holds it before it's drawn
const runs = (html) => [...String(html).replace(/<[^>]+>/g, "").replace(/&[a-z]+;/g, "<")].reduce((t, x) => t + (/[.,:'’ il]/.test(x) ? 0.5 : /[%A-Zmw]/.test(x) ? 1.5 : 1), 0);

// ---------------------------------------------------------------- the slab
// The one number in a row that gets the team's color. Its length is the number (g: 0 to 1). cls "off" is plain text, for
// a number below average, and "miss" is gray, for a favorite that lost. room: how many digits to leave room for, which a
// column of them shares, so a small number with more digits ("<1%") is never the longer one.
const slab = (text, g, cls = "", room = runs(text)) => `<span class="slab ${cls}" style="--n:${+room.toFixed(1)};--g:${clamp(g || 0, 0, 1).toFixed(3)}">${text}</span>`;

// ---------------------------------------------------------------- the top of a page
// The top of a team's or a player's page is the row a reader tapped to get there, set bigger: the logo, the name, and the
// one number on the team's color. photo: a cutout of the player that takes the logo's place, unless it doesn't load
const lead = (t, { name, sub, num, cap, photo = "", tag = "h1" }) => `<header class="lead${photo ? " posed" : ""}" style="${css(teamVars(t))}">${badge(t)}${photo ? `<img class="face" src="${esc(photo)}" alt="" onerror="this.parentElement.classList.remove('posed');this.remove()">` : ""}
  <div class="nm-box"><${tag} class="nm">${esc(curly(name))}</${tag}><p>${sub}</p></div><div class="mark"><span>${cap}</span>${slab(num, 1)}</div></header>`;
// Two teams at the top of a page, a line each, the way a list of games has them. The better chance is on that team's color,
// and after a final the winning score is. Each side: { t: team, name, num: its score, p: its chance to win, and if they
// apply url (the name is a link), has (the ball), more (after the name), mark (instead of a logo), and fresh (the number
// just changed) }. state: "pre", "in" or "post". menus: the names open a menu. own: each in its own color, where nothing
// else on the page needs the two to differ.
function versus(a, b, { home = "", menus, own, state = "pre" } = {}) {
  const more = (k) => (a[k] === b[k] ? null : a[k] > b[k] ? a : b), over = state === "post", up = over ? more("num") : more("p") || a, lead = state === "pre" ? up : more("num");
  return `<div class="versus ${state}"${own ? "" : ` style="${css(gameVars(a.t, b.t, home))}"`}>${[a, b].map((x) => {
    const tag = x.url ? "a" : "div", cls = x === up ? "" : "off", fresh = x.fresh ? " fresh" : "";
    return `<div class="tm ${own ? "" : x === a ? "for-a" : "for-b"}${x === lead ? " fav" : ""}"${own ? ` style="${css(teamVars(x.t))}"` : ""}>${x.mark || badge(x.t)}<${tag} class="nm-row"${x.url ? ` href="${esc(x.url)}"` : ""}><span class="nm">${esc(curly(x.name))}</span>${x.has ? HAS_BALL : ""}${x.more || ""}${menus ? ICON.down : ""}</${tag}>
    ${over || x.num === undefined ? "" : `<span class="pts${fresh}">${x.num}</span>`}<span class="p${over ? fresh : ""}">${over ? slab(x.num, 1, cls) : isNum(x.p) ? slab(`${whole(x.p)}%`, 1, cls) : ""}</span></div>`;
  }).join("")}</div>`;
}

// ---------------------------------------------------------------- a list of games
// Every page that lists games uses the same shape, made by each site's games.js:
//   { id, href, a, b, home, p, pre, m, spreads, state, clock, won, tag }
// a is the visitor and b the home team (home is "b", or "" on a neutral site), each { t: team, name, rank, note, pts,
// has }. p is a's chance to win now and pre its chance before the game, m its margin in our forecast, spreads what goes
// beside our favorite, state "pre", "in" or "post", won "a" or "b" after a final, and tag a short line about the game (a
// bowl, a neutral site).
// The numbers sit on one line, our favorite's. An upright phone has room for the ones a game is about: the spreads
// before it, and the score once it starts. The rest wait for a wider screen, or a tap (ui.css).
const cell = (cls, text) => `<span class="v ${cls}">${text}</span>`;
function gameRow(g) {
  const up = g.p >= 0.5 ? "a" : "b", miss = g.state === "post" && g.won !== up;
  const side = (k) => {
    const x = g[k], fav = k === up, first = (g.pre >= 0.5) === (k === "a");
    const strong = g.state === "post" ? g.won === k : g.state === "in" ? x.pts > g[k === "a" ? "b" : "a"].pts : fav;
    const p = Math.max(g.p, 1 - g.p), mark = [k === "b" && g.home ? "@" : "", x.rank].filter(Boolean).join(" ");
    return `<span class="tm${strong ? " fav" : ""}"><span class="who">${logo(x.t)}${mark ? `<i>${mark}</i>` : ""}<span class="nm">${esc(curly(x.name))}</span>${x.has ? HAS_BALL : ""}${x.note ? `<small>${x.note}</small>` : ""}</span>${cell("pts", x.pts)}${
      g.state === "in" && g.clock ? cell("clock", k === "a" ? esc(g.clock) : "") : g.spreads.map((s) => cell("", first ? s : "")).join("")}<span class="p">${fav ? slab(whole(p), 2 * p - 1, miss ? "miss" : "") : ""}</span></span>`;
  };
  const tag = g.href ? "a" : "div";
  return `<${tag} class="game ${g.state}"${g.href ? ` href="${esc(g.href)}" data-field` : ""} data-game="${esc(g.id)}" style="${css(teamVars(g[up].t))}">${g.tag ? `<span class="tag">${esc(g.tag)}</span>` : ""}${side("a")}${side("b")}</${tag}>`;
}
// columns: the projected score's name, each spread's, and the chance's. groups: [start time, games in one state]. A group
// names only the columns that aren't what the group above it had. score is the first column's name once a game starts.
const gameList = (columns, groups, score = "Score") => {
  const had = [], end = columns.length - 1;
  return `<div class="games n${end}">${groups.map(([label, gs]) => {
    const state = gs[0].state, names = columns.map((c, j) => (j === end || state === "pre" ? c : !j ? score : state === "in" ? "" : c));
    const heads = names.map((c, j) => { const same = had[j] === c; had[j] = c; return `<span class="${j === end ? "p" : j ? "v" : "v pts"}">${same ? "" : c}</span>`; });
    return `<div class="cols ${state}"><b>${label}</b>${heads.join("")}</div>${gs.map(gameRow).join("")}`;
  }).join("")}</div>`;
};
// the top of the panel beside a list of games: the game, which opens its page, and what we said before it once it starts
function panelTop(g) {
  const f = g.pre >= 0.5 ? g.a : g.b, name = `${esc(curly(g.a.name))} ${g.home ? "at" : "vs."} ${esc(curly(g.b.name))}`;
  return `<div class="hd"><h2>${g.href ? `<a href="${esc(g.href)}">${name}${ICON.right}</a>` : name}</h2></div>${
    g.state === "in" ? `<div class="line"><span>Before the game</span><b>${esc(f.t.abbr || f.name)} ${spread(g.m)}, ${whole(Math.max(g.pre, 1 - g.pre))}%</b></div>` : ""}`;
}

// ---------------------------------------------------------------- strips and the tape
// One row of a court or a field: what it's about, what it comes to, and the drawing (court.js, field.js). tip says more
// (see say). note: a few words before the number.
const strip = (label, art, right, tip = "", note = "") => `<div class="strip"${say(tip)}><span>${esc(label)}</span><b>${note ? `<small>${note}</small>` : ""}${right}</b>${art}</div>`;
// The same numbers for two teams, with the better one heavier unless both read the same. rows: [label, a, b, which is
// better ("a", "b", or ""), tip]
const tape = (rows) => `<div class="tape">${rows.map(([l, a, b, better, tip]) => {
  const best = `${a}` === `${b}` ? "" : better, how = (k) => (best ? (best === k ? "up" : "dn") : "");
  return `<span class="${how("a")}">${a}</span><span${say(tip)}>${esc(l)}</span><span class="${how("b")}">${b}</span>`;
}).join("")}</div>`;

// A small table that doesn't sort: the names of its columns, and rows of cells. The first column is words.
const minus = (x) => String(x).replace(/(^|>)-(?=\d)/g, `$1${MINUS}`);
const sheet = (names, rows) => `<table class="tbl plain sheet"><thead><tr>${names.map((x, i) => `<th scope="col"${i ? "" : ` class="l"`}>${esc(x)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((x, i) => `<td${i ? "" : ` class="l"`}>${i ? minus(x) : x}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
// something to read that stays out of the way until it's asked for
const fold = (title, inner) => `<details class="fold"><summary><span>${esc(title)}</span>${ICON.down}</summary><div class="prose">${inner}</div></details>`;

// ---------------------------------------------------------------- names
// A name too long for its line gets narrower letters, down to the font's narrowest, before it loses any. So does the
// note after it (a rank, a quarterback), which goes when even that isn't enough.
const NARROWEST = 62, squeeze = (room, need, from = 100) => `${Math.max(NARROWEST, Math.floor(from * (Math.max(room - 2, 1) / need) ** 1.25))}%`;
function fitNames(of = $$(".games .who, .tbl .who, .seeds .who", app)) {
  const lines = of.filter((w) => w.offsetParent).map((w) => ({ w, n: $(".nm", w), s: $("small", w) })).filter((x) => x.n);
  for (const { n, s } of lines) { n.style.fontStretch = ""; if (s) { s.style.fontStretch = ""; s.hidden = false; } }
  const tight = (xs, el) => xs.filter((x) => x[el] && x[el].scrollWidth > x[el].clientWidth + 0.5);
  const notes = tight(lines, "s").map((x) => [x, squeeze(x.s.clientWidth, x.s.scrollWidth)]);
  for (const [x, to] of notes) x.s.style.fontStretch = to;
  const gone = tight(notes.map(([x]) => x), "s");
  for (const x of gone) x.s.hidden = true;
  // what's left for the name is the line's width, less an injury mark or the ball after it
  const beside = (n) => [...n.parentElement.children].filter((x) => x.matches("svg") && n.compareDocumentPosition(x) & 4).reduce((t, x) => t + x.getBoundingClientRect().width + 6, 0);
  const names = lines.map(({ w, n }) => [n, w.getBoundingClientRect().right - n.getBoundingClientRect().left - beside(n), n.scrollWidth]).filter(([, room, need]) => need > room - 1);   // scrollWidth is rounded, and half a pixel is enough to lose a letter
  for (const [n, room, need] of names) n.style.fontStretch = squeeze(room, need);
}
// the same for the names at the top of a page
function fitSides() {
  const all = $$(".lead .nm, .versus .nm", app);
  all.forEach((n) => (n.style.fontStretch = n.style.fontSize = ""));
  const long = all.filter((n) => n.scrollWidth > n.clientWidth).map((n) => [n, squeeze(n.clientWidth, n.scrollWidth, parseFloat(getComputedStyle(n).fontStretch))]);
  for (const [n, to] of long) n.style.fontStretch = to;
  // The few that are still too long at the narrowest letters get smaller ones. Some browsers round every letter to a whole
  // pixel, so a size that should fit might not, and it comes down until it does.
  for (const [n] of long) for (let px = parseFloat(getComputedStyle(n).fontSize); n.scrollWidth > n.clientWidth && px > 9;) n.style.fontSize = `${(px *= Math.min(0.985, n.clientWidth / n.scrollWidth)).toFixed(1)}px`;
}

export { ICON, MINUS, minus, say, curly, hurt, whole, percent, spread, signed, runs, tabs, title, pick, words, slab, versus, lead, gameRow, gameList, panelTop, strip, tape, sheet, fold, fitNames, fitSides };
