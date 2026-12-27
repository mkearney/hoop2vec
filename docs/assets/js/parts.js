// The pieces every page is built from: icons, the big tabs, menus that look like words, the top of a page, and a list of
// games.

import { $, $$, esc, isNum, pct, clamp, art } from "./util.js";
import { app } from "./league.js";
import { logo, badge, teamVars, gameVars, css } from "./colors.js";

const icon = (box, d, w = 1.8) => `<svg class="ico" viewBox="0 0 ${box} ${box}" aria-hidden="true" stroke-width="${w}"><path d="${d}"/></svg>`;
const ICON = {
  down: icon(12, "M2 4.2 6 8.2 10 4.2", 2), right: icon(14, "M2 7h10M8 3l4 4-4 4"),
  find: icon(20, "M14.5 8.6a5.9 5.9 0 1 1-11.8 0 5.9 5.9 0 0 1 11.8 0M13.2 13.2l4.3 4.3"), close: icon(20, "m4 4 12 12M16 4 4 16"),
};
// a plus beside a player who's out (solid) or might be (hollow)
const hurt = (maybe, tip = maybe ? "Questionable" : "Out") => `<svg class="hurt${maybe ? " maybe" : ""}" viewBox="0 0 9 9" role="img" aria-label="${esc(curly(tip))}" data-tip="${esc(curly(tip))}"><path d="M3 0h3v3h3v3H6v3H3V6H0V3h3z"/></svg>`;
// the logo's ball beside the team that has it
const HAS_BALL = art("dot", "poss") + `<span class="sr"> with the ball</span>`;

// a line that explains something, for an attribute: it shows under a mouse or a tapping finger (shell.js)
const say = (text) => (text ? ` data-tip="${esc(curly(text))}" aria-description="${esc(curly(text))}"` : "");

// The data has straight apostrophes and quotes. A height (6'11") keeps its marks.
const curly = (s) => String(s ?? "").replace(/(?<!\d)'(?=\d\d)|(?<=\p{L})'|(?<=\d)'(?=s\b)/gu, "’").replace(/(?<=^|[\s(])"([^"]*)"/g, "“$1”");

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
  const opt = (o) => `<option value="${esc(o[0])}"${on === o ? " selected" : ""}>${esc(curly(o[1]))}</option>`;
  return `<span class="pick"><span>${esc(on ? curly(on[2] || on[1]) : "")}</span>${ICON.down}<select data-set="${key}" aria-label="${esc(label)}">${
    opts.map((o) => (Array.isArray(o) ? opt(o) : `<optgroup label="${esc(o.label)}">${o.opts.map(opt).join("")}</optgroup>`)).join("")}</select></span>`;
};
// two or three short words in a row, the current one in ink
const words = (key, opts, cur) => `<span class="words" role="group">${opts.map(([v, l]) => `<button data-set="${key}" data-v="${esc(v)}" class="${String(v) === String(cur) ? "on" : ""}" aria-pressed="${String(v) === String(cur)}">${esc(l)}</button>`).join("")}</span>`;

// How many digits a text is as wide as, to size what holds it before it's drawn, and how wide a digit is, in pixels: in a
// phone's list, in the number that list goes by, and in that one on a computer
const DIGIT = 7.8, BOLD = 9.6, WIDE = 10.2;
const runs = (html) => [...String(html).replace(/<[^>]+>/g, "").replace(/&[a-z]+;/g, "<")].reduce((t, x) => t + (/[.,:'’ il]/.test(x) ? 0.5 : /[A-Zmw]/.test(x) ? 1.5 : 1), 0);

// ---------------------------------------------------------------- the top of a page
// The slab: the one number a page is about, on its team's color. off: plain, for the side that isn't ahead.
const slab = (text, off = false) => `<span class="slab${off ? " off" : ""}">${text}</span>`;
// The top of a team's or a player's page is the row a reader tapped to get there, set bigger: the logo, the name, and the
// one number on the team's color. photo: a cutout of the player that takes the logo's place, unless it doesn't load
const lead = (t, { name, sub, num, cap, photo = "", tag = "h1" }) => `<header class="lead${photo ? " posed" : ""}" style="${css(teamVars(t))}">${badge(t)}${photo ? `<img class="face" src="${esc(photo)}" alt="" onerror="this.parentElement.classList.remove('posed');this.remove()">` : ""}
  <div class="nm-box"><${tag} class="nm">${esc(curly(name))}</${tag}><p>${sub}</p></div><div class="mark"><span>${cap}</span>${slab(num)}</div></header>`;
// Two teams at the top of a page, a line each, the way a list of games has them. The better chance is on that team's color,
// and after a final the winning score is. Each side: { t: team, name, num: its score, p: its chance to win, and if they
// apply url (the name is a link), has (the ball), more (after the name), mark (instead of a logo), and fresh (the number
// just changed) }. state: "pre", "in" or "post". menus: the names open a menu. own: each in its own color, where nothing
// else on the page needs the two to differ.
function versus(a, b, { home = "", menus, own, state = "pre" } = {}) {
  const more = (k) => (a[k] === b[k] ? null : a[k] > b[k] ? a : b), over = state === "post", up = over ? more("num") : more("p") || a, lead = state === "pre" ? up : more("num");
  return `<div class="versus ${state}"${own ? "" : ` style="${css(gameVars(a.t, b.t, home))}"`}>${[a, b].map((x) => {
    const tag = x.url ? "a" : "div", off = x !== up, fresh = x.fresh ? " fresh" : "";
    return `<div class="tm ${own ? "" : x === a ? "for-a" : "for-b"}${x === lead ? " fav" : ""}"${own ? ` style="${css(teamVars(x.t))}"` : ""}>${x.mark || badge(x.t)}<${tag} class="nm-row"${x.url ? ` href="${esc(x.url)}"` : ""}><span class="nm">${esc(curly(x.name))}</span>${x.has ? HAS_BALL : ""}${x.more || ""}${menus ? ICON.down : ""}</${tag}>
    ${over || x.num === undefined ? "" : `<span class="pts${fresh}">${x.num}</span>`}<span class="p${over ? fresh : ""}">${over ? slab(x.num, off) : isNum(x.p) ? slab(`${whole(x.p)}%`, off) : ""}</span></div>`;
  }).join("")}</div>`;
}

// ---------------------------------------------------------------- a list of games
// Every page that lists games uses the same table, a line for each one. Each site's games.js makes a game:
//   { id, href, a, b, home, p, spreads, made, state, clock, won, tag, end, near }
// a is the visitor and b the home team (home is "b", or "" on a neutral site), each { t: team, name, rank, note, under,
// pts, has, href }: note is a few words after the name, and under goes below the name where a line is short. The whole line
// is one link to the game's href. Without one, each name can have its own. p is a's chance to win, spreads a's margin in our
// forecast and by the betting line, made our score for the game, state "pre", "in" or "post", won "a" or "b" after a final,
// and tag a short line about the game (a bowl, a neutral site), which can start with when it's on. end takes the place of
// the chance in a list that's about something else, and near says which of the spreads was closer.
// One of the two names is in bold, and the numbers are that team's: our favorite, or the winner once it's over.
const CHANCE = ["Win %", "The chance of the team in bold. During a game it’s the chance right now, and after one it’s what we said beforehand."];
const OURS = "Our spread for the team in bold, which is our favorite, or the winner once a game is over. At −4.5 we had it winning by 4.5 points, and at +4.5 losing by that many.";
// what a part of a forecast is worth, as the team it helps and by how many points
const worth = (a, b, v) => (Math.abs(v) < 0.05 ? "Even" : `${esc((v > 0 ? a : b).abbr || (v > 0 ? a : b).team)} +${Math.abs(v).toFixed(1)}`);
// The parts of a forecast in tenths of a point, so that they add up to its spread as we list it. What's left over after
// rounding goes to the parts that rounding moved the most.
function tenths(parts, total) {
  const to = parts.map((v) => Math.round(v * 10)), over = Math.round(+total.toFixed(1) * 10) - to.reduce((s, v) => s + v, 0), by = Math.sign(over), lost = (i) => by * (parts[i] * 10 - to[i]);
  for (const i of parts.map((v, i) => i).sort((i, j) => lost(j) - lost(i)).slice(0, Math.abs(over))) to[i] += by;
  return to.map((v) => v / 10);
}
// made: whether the table has a column for our score. big: how a wide table is laid out (see across). time: when the game
// starts, for the first column of that one.
function gameRow(g, { made = true, big = null, time = "" } = {}) {
  const k = g.won || (g.p >= 0.5 ? "a" : "b"), p = k === "a" ? g.p : 1 - g.p, two = g.a.under || g.b.under, bold = g.state === "pre" ? 0 : g.near;
  const side = (s) => {
    const x = g[s], line = s === "a" && g.href, url = line ? g.href : g.href ? "" : x.href, tag = url ? "a" : "span";
    return `<td class="l${s === k ? " fav" : ""}">${s === "a" && g.tag ? `<span class="tag">${g.when ? `<b>${g.when}</b>` : ""}${esc(g.tag)}</span>` : ""}<${tag} class="who"${url ? ` href="${esc(url)}"` : ""}${line ? ` aria-label="${esc(curly(`${g.a.name} ${g.home ? "at" : "vs."} ${g.b.name}`))}"` : ""}>${logo(x.t)}<span class="id">${
      x.rank ? `<i>${x.rank}</i>` : ""}<span class="nm" data-abbr="${esc(x.t.abbr || "")}">${esc(curly(x.name))}</span>${x.note ? `<small>${x.note}</small>` : ""}${two ? `<small class="under">${x.under || "&nbsp;"}</small>` : ""}</span>${x.has ? HAS_BALL : ""}${g.state === "pre" ? "" : `<b class="pts">${x.pts}</b>`}</${tag}></td>`;
  };
  const clock = g.clock ? `<b class="clock">${esc(g.clock)}</b>` : "", spreads = g.spreads.map((m, i) => `<td class="v${i === bold ? " main" : ""}">${isNum(m) ? signed(k === "a" ? -m : m) : ""}</td>`).join("");
  return `<tr data-row="g-${esc(g.id)}" data-game="${esc(g.id)}" class="${g.state}${g.href ? " go" : ""}${two ? " two" : ""}">${big ? `<td class="time">${clock || time}</td>` : ""}${side("a")}<td class="at">${g.home ? "@" : ""}</td>${side("b")}${made ? `<td class="made">${g.made || ""}</td>` : ""}${
    clock && !big && spreads ? `<td class="v" colspan="${g.spreads.length}">${clock}</td>` : spreads}<td class="v">${g.end ?? `${whole(p)}%`}</td>${big ? (big.of(g) || big.heads.map(() => "")).map((x) => `<td class="part">${x}</td>`).join("") : ""}</tr>`;
}
// Where there's room, start times go in a column of their own, and a computer also has a column for each part of the forecast
// that counts for something in any of these games, when they all fit. This is how to lay that table out in so many pixels, or
// nothing when the times don't fit: how wide a time, a name, and a part are, heads: [name, tip] for each part, and of(g):
// what the parts are worth in a game. partsOf(g): [name, tip, points for the visitor] for each part, or nothing.
function across(have, spreads, groups, partsOf = () => null) {
  const games = groups.flatMap(([, gs]) => gs), rows = new Map(games.map((g) => [g.id, partsOf(g)]).filter(([, xs]) => xs)), first = [...rows.values()][0] || [];
  const used = first.map((_, i) => i).filter((i) => [...rows.values()].some((xs) => Math.abs(xs[i][2]) >= 0.05)), said = new Map([...rows].map(([id, xs]) => { const g = games.find((x) => x.id === id); return [id, used.map((i) => worth(g.a.t, g.b.t, xs[i][2]))]; }));
  const numbers = spreads.length + 1 + games.some((g) => g.made), time = 16 + 7 * Math.max(...groups.map(([label]) => runs(label)), ...games.map((g) => (g.state === "in" ? Math.max(8.5, runs(g.clock)) : 0))), part = 8 + 7 * Math.max(9.5, ...[...said.values()].flat().map(runs));
  // A clock is never much longer than "2nd 10:56". A number needs 60 pixels, and a name 170, or 186 to look right beside the
  // parts. A score and the ball make a name's column longer. Every number gets the same bit of what's left.
  const names = have - time - 20 - 60 * numbers, all = names - part * used.length >= 2 * 186, left = all ? names - part * used.length : names, name = Math.min(games.some((g) => g.state === "in") ? 236 : 206, left / 2);
  return name < 170 ? null : { time, name, part: part + (left - 2 * name) / (numbers + used.length), heads: all ? used.map((i) => first[i]) : [], of: (g) => all && said.get(g.id) };
}
// spreads: [name, tip] for each spread's column. groups: [start time, games in one state]. end: the last column, when it
// isn't the chance. short: initials instead of names where the table is narrow. big: a wide table's layout (across).
function gameList(spreads, groups, { end = CHANCE, short = false, big = null } = {}) {
  const has = (k) => groups.some(([, gs]) => gs.some((g) => g[k])), made = has("made"), cls = `tbl gt${short ? " short" : ""}${!big && spreads.length === 1 && has("clock") ? " timed" : ""}`;
  const numbers = [...(made ? [["Projected", "Our forecast of the final score.", "made"]] : []), ...spreads.map(([name, tip]) => [name, tip, "v"]), [...end, end === CHANCE ? "v" : "v last"], ...(big ? big.heads.map(([name, tip]) => [name, tip, "part"]) : [])];
  const label = ([name, tip]) => `<span${say(tip)}>${name}</span>`, cols = [["Away", "", "l"], ["At", "", "at"], ["Home", "", "l"], ...numbers];
  // each start time is beside the first game that has it
  if (big) return `<div class="games big" style="${["time", "name", "part"].map((k) => `--${k}:${big[k].toFixed(1)}px`).join(";")}"><table class="${cls}"><thead><tr>${[["Time", "", "l time"], ...cols].map((c) => `<th scope="col" class="${c[2]}">${c[2] === "at" ? "" : label(c)}</th>`).join("")}</tr></thead>${
    groups.map(([time, gs]) => `<tbody>${gs.map((g, i) => gameRow(g, { made, big, time: i ? `<span class="sr">${time}</span>` : time })).join("")}</tbody>`).join("")}</table></div>`;
  // Anywhere smaller, each start time gets a line of its own, and the first line also names the numbers. (A screen
  // reader gets the names from the table's real heading, which doesn't show.) A clock takes the spreads' place, so a group
  // of live games leaves their names to the next one.
  const seen = new Set();
  const heads = (live) => numbers.map((c, j) => { const skip = seen.has(j) || (live && spreads.some(([name]) => name === c[0])); if (!skip) seen.add(j); return `<td class="${c[2]}" aria-hidden="true">${skip ? "" : label(c)}</td>`; }).join("");
  return `<div class="games"><table class="${cls}"><thead><tr>${cols.map(([name, , c]) => `<th scope="col" class="${c}"><span class="sr">${name}</span></th>`).join("")}</tr></thead>${
    groups.map(([time, gs]) => `<tbody><tr class="cols"><th scope="rowgroup" colspan="3" class="l">${time}</th>${heads(!!gs[0].clock)}</tr>${gs.map((g) => gameRow(g, { made })).join("")}</tbody>`).join("")}</table></div>`;
}

// ---------------------------------------------------------------- strips and the tape
// One row of a court or a field: what it's about, what it comes to, and the drawing (court.js, field.js). tip says more
// (see say). note: a few words before the number.
const strip = (label, art, right, tip = "", note = "") => `<div class="strip"${say(tip)}><span>${esc(label)}</span><b>${note ? `<small>${note}</small>` : ""}${right}</b>${art}</div>`;
// The same numbers for two teams, with the better one heavier unless both read the same. rows: [label, a, b, which is
// better ("a", "b", or ""), tip]. Some have words in place of numbers (.say).
const tape = (rows) => `<div class="tape">${rows.map(([l, a, b, better, tip]) => {
  const best = `${a}` === `${b}` ? "" : better, words = /[a-z]{3}/i.test(`${a} ${b}`.replace(/<[^>]+>|&\w+;/g, "")), how = (k) => [best && (best === k ? "up" : "dn"), words && "say"].filter(Boolean).join(" ");
  return `<span class="${how("a")}">${a}</span><span${say(tip)}>${esc(l)}</span><span class="${how("b")}">${b}</span>`;
}).join("")}</div>`;

// A small table that doesn't sort: the names of its columns, and rows of cells. The first column is words.
const minus = (x) => String(x).replace(/(^|>)-(?=\d)/g, `$1${MINUS}`);
const sheet = (names, rows) => `<table class="tbl plain sheet"><thead><tr>${names.map((x, i) => `<th scope="col"${i ? "" : ` class="l"`}>${esc(x)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((x, i) => `<td${i ? "" : ` class="l"`}>${i ? minus(x) : x}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
// something to read that stays out of the way until it's asked for
const fold = (title, inner) => `<details class="fold"><summary><span>${esc(title)}</span>${ICON.down}</summary><div class="prose">${inner}</div></details>`;

// ---------------------------------------------------------------- names
// A name too long for its line gets narrower letters. When that isn't enough, the note after it goes (a rank, a record, or a
// quarterback), and then the letters narrow all the way to the font's limit, get smaller, and give way to the team's
// initials or a player's first one, which can take the room of the rank before them and get smaller too. A player's last
// name goes alone when even that doesn't fit. A list that's .short goes by initials from the start where it's narrow. A note
// under a name only gets narrower.
const NARROWEST = 40, NEAT = 62;
const span = document.createRange(), room = (n) => n.getBoundingClientRect().width, need = (n) => { span.selectNodeContents(n); return span.getBoundingClientRect().width; };
const cut = (n) => need(n) > room(n) + 0.2;
// Narrows the ones that are too long, and returns those. A line gets shorter evenly as its letters narrow, so how long it is
// at both ends says how narrow it has to be. Some computers round every letter to a whole pixel, so a line that should fit
// might not, and it narrows until it does.
function squeeze(ns, least = NARROWEST) {
  const long = ns.filter(cut), have = long.map((n) => room(n) - 1), full = long.map(need), width = (n) => parseFloat(n.style.fontStretch);
  for (const n of long) n.style.fontStretch = `${least}%`;
  const to = long.map(need).map((x, i) => clamp(Math.floor(least + (100 - least) * (have[i] - x) / (full[i] - x)), least, 100));
  long.forEach((n, i) => (n.style.fontStretch = `${to[i]}%`));
  for (let over = long; (over = over.filter((n) => width(n) > least && cut(n))).length;) for (const n of over) n.style.fontStretch = `${Math.max(least, width(n) - 2)}%`;
  return long;
}
// The few that are still too long get smaller letters. Some browsers round every letter to a whole pixel, so a size that
// should fit might not, and it comes down until it does.
function shrink(n) { for (let px = parseFloat(getComputedStyle(n).fontSize); cut(n) && px > 9;) n.style.fontSize = `${(px *= Math.min(0.985, room(n) / need(n))).toFixed(1)}px`; }
function fitNames(of = $$(".who", app)) {
  const all = of.map((w) => ({ n: $(".nm", w), note: $("small", w), rank: $("i", w) })).filter(({ n }) => n && n.offsetParent), slim = $$(".short").filter((t) => t.clientWidth < 460);
  const initials = (n) => { n.dataset.name = n.textContent; n.textContent = n.dataset.abbr; };
  for (const { n, note, rank } of all) { if (rank) rank.hidden = false; if (n.dataset.name) { n.textContent = n.dataset.name; delete n.dataset.name; } n.style.fontStretch = n.style.fontSize = ""; if (note) { note.hidden = false; note.style.fontStretch = ""; } if (n.dataset.abbr && slim.includes(n.closest(".short"))) initials(n); }
  const under = all.filter(({ n, note }) => note && note.matches(".under") && note.offsetTop > n.offsetTop + n.offsetHeight / 2).map(({ note }) => note);
  const again = (xs) => { for (const { n } of xs) n.style.fontStretch = ""; squeeze(xs.map(({ n }) => n)); };
  const narrowed = new Set(squeeze([...under, ...all.map(({ n }) => n)])), long = all.filter(({ n }) => narrowed.has(n));
  const tight = long.filter(({ n, note }) => note && !under.includes(note) && parseFloat(n.style.fontStretch) < NEAT);
  for (const { note } of tight) note.hidden = true;
  again(tight);
  const still = long.filter(({ n }) => cut(n));
  for (const { n } of still) n.style.fontSize = "var(--t2)";
  again(still);
  for (const x of still.filter(({ n }) => n.dataset.abbr && !n.dataset.name && cut(n))) {
    initials(x.n); x.n.style.fontSize = ""; again([x]);
    if (cut(x.n) && x.rank) { x.rank.hidden = true; again([x]); }
    if (cut(x.n)) { x.n.style.fontSize = "var(--t2)"; again([x]); }
    if (cut(x.n)) { x.n.textContent = x.n.textContent.replace(/^\S\. /, ""); again([x]); shrink(x.n); }
  }
}
// the same for the names at the top of a page
function fitSides() {
  const all = $$(".lead .nm, .versus .nm", app);
  all.forEach((n) => (n.style.fontStretch = n.style.fontSize = ""));
  squeeze(all, NEAT).forEach(shrink);
}

export { ICON, MINUS, minus, say, curly, hurt, whole, percent, spread, signed, runs, DIGIT, BOLD, WIDE, tabs, title, pick, words, versus, lead, gameRow, gameList, across, worth, tenths, OURS, strip, tape, sheet, fold, fitNames, fitSides };
