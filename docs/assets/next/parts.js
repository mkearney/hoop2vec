// The pieces every page is built from: icons, the big tabs, menus that look like words, the two-color field, the slab,
// and a list of games.

import { $, $$, esc, isNum, pct, clamp, art } from "../js/util.js";
import { app } from "../js/league.js";
import { logo, badge, teamVars, gameVars, bannerVars, css } from "./colors.js";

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
// Good numbers are set heavier and weak ones lighter, in ten steps (h0 to h9): the type is the heat map. p is the share
// of the field a number beats, 0 to 1.
const heft = (p) => `h${Math.round(9 * clamp(p, 0, 1))}`;

// ---------------------------------------------------------------- choices
// Everything a reader can pick carries data-set, the name of the choice, and the shell hands it to the page (shell.js).
// The big words at the top of a page: its title and its menu at once. items: [value, label, address], a link when it has
// an address of its own.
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
// a number below average, and "miss" is gray, for a favorite that lost.
const slab = (text, g, i = 0, cls = "") => `<span class="slab ${cls}" style="--n:${+runs(text).toFixed(1)};--g:${clamp(g || 0, 0, 1).toFixed(3)};--i:${i}">${text}</span>`;

// ---------------------------------------------------------------- the two-color field
// Two colors (c, from colors.js) that meet at p, a share of the width. When they need different inks, the words are drawn
// once in each, and they change where the cut crosses them.
function field(c, p, cls, inner) {
  const same = c["--ta-on"] === c["--tb-on"];
  return `<div class="field ${cls}" style="${css(c)};--s:${(100 * clamp(p, 0, 1)).toFixed(1)}%"><div class="fa">${same ? "" : inner}</div><div class="fb" aria-hidden="true" inert>${same ? "" : inner}</div>${same ? `<div class="fw">${inner}</div>` : ""}</div>`;
}
// Two teams on a field, one in each corner, cut at the first one's chance to win. Each side: { t: team, name, big, under }, and if they apply url (the name is a
// link), has (the ball), and fresh (the number just changed). menus: the names open a menu.
const duel = (a, b, { p, home = "", cls = "", menus }) => field(gameVars(a.t, b.t, home), p, cls, `<div class="duel">${[[a, ""], [b, " r"]].map(([x, cls]) => {
  const tag = x.url ? "a" : "div";
  return `<div class="side${cls}"><${tag} class="who${x.name.length > 10 ? " long" : ""}"${x.url ? ` href="${esc(x.url)}"` : ""}>${badge(x.t)}<span class="nm">${esc(curly(x.name))}</span>${x.has ? HAS_BALL : ""}${menus ? ICON.down : ""}</${tag}>
    <div class="big${x.fresh ? " fresh" : ""}">${x.big}</div>${x.under ? `<div class="under">${x.under}</div>` : ""}</div>`;
}).join("")}</div>`);
const share = (p) => `${whole(p)}<sup>%</sup>`;
// One team, or one of its players, on the team's own two colors, with one number as big as it gets. photo: a cutout of the
// player that takes the logo's place, unless it doesn't load
const banner = (t, { name, sub, big, cap, photo = "", tag = "h1" }) => field(bannerVars(t), 0.72, `hero${photo ? " posed" : ""}`, `<div class="solo"><${tag} class="nm">${name}</${tag}><div class="sub">${sub}</div><div class="big">${big}</div><div class="cap">${cap}</div>${badge(t, "xl")}${photo ? `<img class="face" src="${esc(photo)}" alt="" onerror="this.remove()">` : ""}</div>`);
// a person's name on two lines, or on one where a phone's on its side and there's room (fitSides)
const stack = (name) => { const cut = name.indexOf(" "); return cut > 0 ? `${esc(name.slice(0, cut))} <br>${esc(name.slice(cut + 1))}` : esc(name); };
// plain numbers, four to a row: [name, number, a few words under it, tip]
const nums = (xs) => `<div class="nums">${xs.map(([k, v, under, tip]) => `<div${say(tip)}><span>${esc(k)}</span><b>${minus(v)}</b><i>${under || ""}</i></div>`).join("")}</div>`;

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
function gameRow(g, i = 0) {
  const up = g.p >= 0.5 ? "a" : "b", miss = g.state === "post" && g.won !== up;
  const side = (k) => {
    const x = g[k], fav = k === up, first = (g.pre >= 0.5) === (k === "a");
    const strong = g.state === "post" ? g.won === k : g.state === "in" ? x.pts > g[k === "a" ? "b" : "a"].pts : fav;
    const p = Math.max(g.p, 1 - g.p), mark = [k === "b" && g.home ? "@" : "", x.rank].filter(Boolean).join(" ");
    return `<span class="tm${strong ? " fav" : ""}"><span class="who">${logo(x.t)}${mark ? `<i>${mark}</i>` : ""}<span class="nm">${esc(curly(x.name))}</span>${x.has ? HAS_BALL : ""}${x.note ? `<small>${x.note}</small>` : ""}</span>${cell("pts", x.pts)}${
      g.state === "in" && g.clock ? cell("clock", k === "a" ? esc(g.clock) : "") : g.spreads.map((s) => cell("", first ? s : "")).join("")}<span class="p">${fav ? slab(whole(p), 2 * p - 1, i, miss ? "miss" : "") : ""}</span></span>`;
  };
  const tag = g.href ? "a" : "div";
  return `<${tag} class="game ${g.state}"${g.href ? ` href="${esc(g.href)}" data-field` : ""} data-game="${esc(g.id)}" style="${css(teamVars(g[up].t))}">${g.tag ? `<span class="tag">${esc(g.tag)}</span>` : ""}${side("a")}${side("b")}</${tag}>`;
}
// columns: the projected score's name, each spread's, and the chance's. groups: [start time, games in one state]. A group
// names only the columns that aren't what the group above it had. score is the first column's name once a game starts.
const gameList = (columns, groups, score = "Score") => {
  const had = [], end = columns.length - 1;
  let i = 0;
  return `<div class="games n${end}">${groups.map(([label, gs]) => {
    const state = gs[0].state, names = columns.map((c, j) => (j === end || state === "pre" ? c : !j ? score : state === "in" ? "" : c));
    const heads = names.map((c, j) => { const same = had[j] === c; had[j] = c; return `<span class="${j === end ? "p" : j ? "v" : "v pts"}">${same ? "" : c}</span>`; });
    return `<div class="cols ${state}"><b>${label}</b>${heads.join("")}</div>${gs.map((g) => gameRow(g, i++)).join("")}`;
  }).join("")}</div>`;
};
// the day's best game, full width, with one line under it
const feature = (g, left, right) => {
  const side = (k) => { const x = g[k], p = k === "a" ? g.p : 1 - g.p, on = g.state === "in"; return { t: x.t, name: x.name, big: on ? x.pts : share(p), under: on ? `${whole(p)}%` : "" }; };
  return `<a class="feature ${g.state}" href="${esc(g.href)}" data-game="${esc(g.id)}">${duel(side("a"), side("b"), { p: g.p, home: g.home, cls: g.state })}<span class="line"><b>${left}</b><span>${right}</span></span></a>`;
};

// ---------------------------------------------------------------- strips and the tape
// One row of a court or a field: what it's about, the number at the end if there is one, and the drawing (court.js,
// field.js). tip says more (see say).
const strip = (label, art, right = null, tip = "") => `<div class="strip"${say(tip)}><span>${esc(label)}</span>${right === null ? "" : `<b>${right}</b>`}${art}</div>`;
// The same numbers for two teams, with the better one heavier. rows: [label, a, b, which is better ("a", "b", or ""), tip]
const tape = (rows) => `<div class="tape">${rows.map(([l, a, b, better, tip]) => `<span class="${better === "a" ? "up" : better === "b" ? "dn" : ""}">${a}</span><span${say(tip)}>${esc(l)}</span><span class="${better === "b" ? "up" : better === "a" ? "dn" : ""}">${b}</span>`).join("")}</div>`;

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
// the same for the names on a field
function fitSides() {
  const all = $$(".duel .nm, .solo .nm", app);
  all.forEach((n) => { n.style.fontStretch = n.style.fontSize = ""; n.classList.remove("two"); });
  all.filter((n) => n.scrollWidth > 1.3 * n.clientWidth && $("br", n)).forEach((n) => n.classList.add("two"));
  const long = all.filter((n) => n.scrollWidth > n.clientWidth).map((n) => [n, squeeze(n.clientWidth, n.scrollWidth, parseFloat(getComputedStyle(n).fontStretch))]);
  for (const [n, to] of long) n.style.fontStretch = to;
  // the few that are still too long at the narrowest letters get smaller ones
  const still = long.filter(([n]) => n.scrollWidth > n.clientWidth).map(([n]) => [n, (parseFloat(getComputedStyle(n).fontSize) * n.clientWidth) / (n.scrollWidth + 1)]);
  for (const [n, px] of still) n.style.fontSize = `${px.toFixed(1)}px`;
}

export { ICON, MINUS, say, curly, hurt, whole, percent, spread, signed, heft, runs, tabs, title, pick, words, slab, duel, share, banner, stack, nums, gameRow, gameList, feature, strip, tape, sheet, fold, fitNames, fitSides };
