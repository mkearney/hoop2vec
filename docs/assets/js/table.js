// The table that Teams, Players, Prospects, and Playoffs share: a rank, a name, and a column for each number, with the one
// it's sorted by in bold. On a phone the rank, the name, and the number in bold stay in place while the ones between them
// slide.

import { $, $$, esc, isNum, clamp } from "./util.js";
import { app } from "./league.js";
import { logo } from "./colors.js";
import { say, whole, runs, DIGIT, BOLD, WIDE, curly, fitNames, MINUS } from "./parts.js";
import { room, wide, isHere } from "./shell.js";

// ---------------------------------------------------------------- columns
// d is how many digits follow the point, "%" for a chance, or "word". up is 1 when more is better, -1 when less is, and
// 0 when it's neither. more can hold: sign (it counts from zero, so it shows + and −), val(r) and show(r) when the value
// or its text isn't just r[k], best(r) when what makes a number stand out isn't being among the best few, and wide (it
// needs a wide screen). A column can also be a drawing: draw(r), under head, width pixels wide.
const col = (k, label, d, up, tip = "", more = {}) => ({ k, label, d, up, tip, ...more });
const value = (c, r) => (c.val ? c.val(r) : r[c.k]);
const has = (v) => (typeof v === "string" ? v !== "" : isNum(v));
function digits(v, d) {
  const s = Math.abs(v).toFixed(d);
  return Math.abs(v) >= 1000 ? s.replace(/\B(?=(\d{3})+(?!\d))/, ",") : s;
}
function textOf(c, r) {
  const v = value(c, r);
  if (!has(v)) return "–";
  if (c.show) return c.show(r);
  if (c.d === "word") return curly(v).split(" ").map((x) => (x.includes("-") ? `<span class="one">${esc(x)}</span>` : esc(x))).join(" ");   // a line never breaks at a hyphen
  if (c.d === "%") return v > 0 ? `${whole(v)}%` : "–";
  const s = digits(v, c.d), zero = !/[1-9]/.test(s);
  return (zero ? "" : v < 0 ? MINUS : c.sign ? "+" : "") + s;
}
// how wide a column has to be, in pixels, for its name and its longest value, when a digit is this wide
function widthOf(c, rows, big, digit) {
  if (c.draw) return c.width;
  const xs = rows.map((r) => value(c, r)), nums = xs.filter((v) => typeof v === "number" && !Number.isNaN(v));
  // the widest number is the largest or the smallest one; anything with its own text gets a look at the first few hundred
  const ends = nums.length && !c.show ? [rows[xs.indexOf(Math.max(...nums))], rows[xs.indexOf(Math.min(...nums))]] : rows.slice(0, 400);
  // words take two lines on a phone
  const longest = Math.max(0, ...ends.map((r) => (c.d !== "word" ? digit * runs(textOf(c, r)) : big ? 6.6 * runs(textOf(c, r)) : 6 * Math.max(...String(value(c, r) || "").split(" ").map(runs), runs(textOf(c, r)) / 2 + 2))));
  return Math.ceil(Math.max((big ? 6.5 : 6) * runs(c.label), longest) + (c.d !== "word" ? 8 : big ? 28 : 18));
}

// ---------------------------------------------------------------- sorting
// Best first: down from the most, or up from the least where less is better, or from A to Z. Rows without the number
// come last either way.
const order = (c, flip) => {
  const dir = (c.d === "word" || c.up < 0 ? 1 : -1) * (flip ? -1 : 1);
  return (x, y) => {
    const a = value(c, x), b = value(c, y);
    if (!has(a) || !has(b)) return has(b) - has(a);
    return dir * (typeof a === "string" ? a.localeCompare(b) : a - b);
  };
};
// A tap on a column's name sorts by it, and a second tap turns the order around. main is the column it starts with.
function sortBy(state, k, main) {
  state.flip = (state.sort || main) === k && !state.flip;
  state.sort = k === main ? "" : k;
  state.drawn = 0;
}
// how a table was left, from the page's address, with enough rows to get back to where the reader was
const opened = (params) => ({ sort: params.get("sort") || "", flip: params.has("flip"), drawn: Math.ceil(((history.state && history.state.y) || 0) / 34) + 40 });
// Which numbers in a column stand out: the top 25 of a long list, the top 5 of a league, or the top 3 of a roster. When too
// many are tied for the last of those places, none of them has it.
function bestFew(c, rows) {
  const few = rows.length > 60 ? 25 : rows.length > 20 ? 5 : rows.length > 8 ? 3 : 0, s = c.up < 0 ? -1 : 1;
  const xs = rows.map((r) => value(c, r)).filter(isNum).map((v) => s * v).sort((a, b) => b - a), last = xs[few - 1];
  if (!few || xs.length <= few) return () => false;
  return xs.lastIndexOf(last) < 1.5 * few ? (v) => s * v >= last : (v) => s * v > last;
}

// How many places a team has moved in the rankings since the last update. Under its rank in a list, only a move of some
// size shows, since most teams shift a place most days. since: "yesterday" or "last week". n: how many teams there are.
const step = (t) => (isNum(t.rank_prev) ? t.rank_prev - t.rank : 0);
const moved = (since, n) => (t) => { const by = step(t); return Math.abs(by) < Math.max(2, n / 50) ? "" : `<small class="moved${by > 0 ? "" : " dn"}"${say(`${by > 0 ? "Up" : "Down"} ${Math.abs(by)} since ${since}`)}><span class="sr">${by > 0 ? "up" : "down"} </span>${Math.abs(by)}</small>`; };

// ---------------------------------------------------------------- the table
// spec: { id: which table this is, rows, all: everyone they're ranked against (rows, when left out), cols, main: the column
//   it's sorted by until the reader picks another, state: { sort, flip, drawn } for sortBy, first: what heads the names,
//   who(r): { id, href, team, name, mark, bare: no logo }, rank(r): the rank in the main column when the data has one,
//   under(r): a line under that rank, least: the least room for a name on a phone, have: how many pixels wide it can be,
//   aside: what holds a list that stays open beside a page (shell.js), which has the phone's form on any screen, empty: what to say with no rows,
//   plain: no ranks, slim: the phone's form on any screen, foot: the totals, for a last row, sized: the rows to size the columns
//   by, kind: a name for tables on one page that sort together, which comes before the column's when it's tapped ("rush.yds") }
const STEP = 100;   // long tables grow by this many rows as the reader nears the end
// what a name comes down to where there's no room for it: a team's initials, or a player's first initial and last name
const brief = (x) => (x.team && x.team.team === x.name ? x.team.abbr || "" : x.name.replace(/^(\S)\S* /, "$1. "));
const more = new WeakMap(), eyes = new WeakMap();   // for what holds each table: what draws more of its rows, and what watches for its end
function table({ id, rows, all = rows, cols, main, state, first = "", who, rank, under, least = 120, aside = null, have = aside ? aside.clientWidth : room(), empty = "", plain = false, slim = false, foot = null, sized = all, kind = "" }) {
  const host = aside || app, big = wide.matches && !aside && !slim, shown = cols.filter((c) => big || !c.wide), find = (k) => shown.find((c) => c.k === k && !c.draw), lead = find(main);
  const by = find(state.sort) || lead, bold = by.d === "word" ? lead : by;   // sorting by words leaves the bold number be
  const list = rows.slice().sort(order(by, state.flip)), place = new Map(all.slice().sort(order(bold)).map((r, i) => [r, i + 1]));
  // The main column comes right after the name. On a phone the one in bold is last, where it stays put, and the main one
  // takes its place.
  const rest = shown.filter((c) => c !== lead), names = big ? [lead, ...rest] : [...rest.map((c) => (c === bold ? lead : c)), bold];

  // The widths. On a phone the name gets what's left beside as many whole columns as fit. When they all fit, or on a
  // computer, every column gets an even part of what's left, up to a point: numbers too far apart are hard to follow.
  // A plain table has no rank column at all: Safari gives one with no width half of the name's, but only above the rows.
  const count = String(all.length).length;
  const k = plain ? 0 : (big ? 24 : 7) + (big ? 9 : 7) * count, w = names.map((c) => widthOf(c, sized, big, big ? WIDE : DIGIT)), sum = (xs) => xs.reduce((t, x) => t + x, 0);
  let nm = 240, over = 0;   // over: what's left at the end of a row that every column fits in with room to spare
  if (big) {
    const spare = () => Math.floor(have - k - nm - sum(w));
    nm -= clamp(-spare(), 0, 60);   // a small window takes room from the name before a column slides off
    const extra = Math.max(0, spare()) / w.length;
    w.forEach((x, i) => (w[i] = Math.floor(Math.max(x, Math.min(x + extra, names[i].d === "word" ? 220 : 130)))));
    const left = spare();
    if (left >= 120) over = left; else if (left > 0) nm += left;   // the lines end where the page does
  } else {
    // Whichever column is in bold, it gets the same room, with a little for the arrow beside its name. The few that need a
    // lot more only get it while they're the one.
    const last = w.length - 1, left = (n) => have - k - w[last] - sum(w.slice(0, n)), inBold = (c) => Math.max(widthOf(c, sized, big, BOLD), 6.6 * runs(c.label) + 16) + 6;
    w[last] = Math.max(inBold(bold), ...shown.filter((c) => !c.draw && c.d !== "word").map(inBold).filter((x) => x < 90));
    let n = last;
    while (n > 1 && left(n) < least) n--;
    if (n === last) { const extra = Math.min(26, Math.max(0, left(n) - 1.4 * least) / n); for (let i = 0; i < last; i++) w[i] += extra; }
    nm = left(n);
  }
  const fits = big && k + nm + sum(w) <= have, px = (x) => `<col style="width:${x.toFixed(1)}px">`, group = `<colgroup>${[...(plain ? [] : [k]), nm, ...w, ...(over ? [over] : [])].map(px).join("")}</colgroup>`, gap = (cell) => (over ? `<${cell} aria-hidden="true"></${cell}>` : "");

  const last = (i) => !big && i === names.length - 1, name = (...xs) => { const cls = xs.filter(Boolean).join(" "); return cls ? ` class="${cls}"` : ""; };
  const head = (c, i) => c.draw ? `<th scope="col" class="drawn">${c.head}</th>` : `<th scope="col"${name(c === bold && "on", last(i) && "pin", c === by && c !== bold && "by", c.d === "word" && "t")} aria-sort="${c !== by ? "none" : (c.up < 0 || c.d === "word") === !state.flip ? "ascending" : "descending"}"><button data-set="sort" data-v="${esc(kind ? `${kind}.${c.k}` : c.k)}"${say(c.tip)}>${esc(c.label)}${c === by && state.flip ? " ↑" : ""}</button></th>`;
  const best = new Map(names.filter((c) => c.up && !c.best).map((c) => [c, bestFew(c, all)]));
  const cell = (c, r, i) => {
    if (c.draw) return `<td class="drawn">${c.draw(r)}</td>`;
    const v = value(c, r);
    return `<td${name(c === bold ? has(v) && "main" : c.d === "word" ? "t" : isNum(v) && (c.best ? c.best(r) : c.up && best.get(c)(v)) && "best", last(i) && "pin")}>${textOf(c, r)}</td>`;
  };
  const line = (r) => {
    const x = who(r), tag = x.href ? "a" : "span", at = !has(value(bold, r)) ? "" : bold === lead && rank ? rank(r) : place.get(r) || "";
    return `<tr data-row="${esc(x.id)}"${x.href ? ` class="go"` : ""}>${plain ? "" : `<td class="k">${at}${bold === lead && under ? under(r) : ""}</td>`}<td class="l"><${tag} class="who"${x.href ? ` href="${esc(x.href)}"` : ""}>${x.bare ? "" : logo(x.team)}<span class="nm" data-abbr="${esc(curly(brief(x)))}">${esc(curly(x.name))}</span>${x.mark || ""}</${tag}></td>${names.map((c, i) => cell(c, r, i)).join("")}${gap("td")}</tr>`;
  };
  const totals = foot ? `<tr class="total">${plain ? "" : `<td class="k"></td>`}<td class="l">Team</td>${names.map((c, i) => `<td${last(i) ? ` class="pin"` : ""}>${has(value(c, foot)) ? textOf(c, foot) : ""}</td>`).join("")}${gap("td")}</tr>` : "";
  const lines = (from, to) => list.slice(from, to).map(line).join("");
  const open = aside ? list.slice(0, 1000).findIndex((r) => { const { href } = who(r); return href && isHere(href); }) : -1;   // the line the list opens on
  let drawn = Math.min(list.length, Math.max(STEP, state.drawn || 0, open + 40));
  more.delete(host);
  if (drawn < list.length) more.set(host, () => {
    const from = drawn, body = $(".wt tbody", host);
    drawn = state.drawn = Math.min(list.length, drawn + STEP);
    body.insertAdjacentHTML("beforeend", lines(from, drawn));
    fitNames([...body.rows].slice(from).map((tr) => $(".who", tr)));
    if (drawn === list.length) { more.delete(host); $(".wt + .rest", host).remove(); }
  });
  // The names of the columns sit in a table of their own, so they can stay at the top of the screen while the rows
  // slide sideways (settle, below). The rows keep a hidden copy for screen readers.
  return `<div class="wt${fits ? " fits" : ""}" style="--k:${k}px;--w:${(k + nm + sum(w) + over).toFixed(1)}px">
    <div class="head"><table class="tbl">${group}<thead><tr><th class="l"${plain ? "" : ` colspan="2"`}>${first}</th>${names.map(head).join("")}${gap("th")}</tr></thead></table></div>
    <div class="body" data-keep="table-${esc(id)}"><table class="tbl">${group}<thead><tr>${[...(plain ? [] : ["Rank"]), "Name", ...names.map((c) => c.label)].map((x) => `<th scope="col"><span class="sr">${esc(x)}</span></th>`).join("")}${gap("th")}</tr></thead><tbody>${lines(0, drawn)}${totals}</tbody></table></div>
    </div>${more.has(host) ? `<div class="rest"></div>` : ""}${list.length ? "" : empty}`;
}

// Once the table is on the page: the names of the columns follow the rows sideways, names that don't fit get narrower
// letters, and a long table grows as its end comes near.
function settle(el = app) {
  fitNames($$(".who", el));
  if (!eyes.has(el)) eyes.set(el, new IntersectionObserver((seen) => { const grow = more.get(el); if (grow && seen.some((x) => x.isIntersecting)) grow(); }, { root: el === app ? $("#pane") : el, rootMargin: "1200px" }));   // #pane: what scrolls, when it isn't the page (shell.js)
  const eye = eyes.get(el);
  eye.disconnect();
  for (const box of $$(".wt", el)) {
    const head = $(".head", box), body = $(".body", box);
    const follow = () => { head.scrollLeft = body.scrollLeft; box.classList.toggle("end", body.scrollLeft >= body.scrollWidth - body.clientWidth - 2); };
    body.onscroll = follow; follow();
  }
  const rest = $(".rest", el); if (rest) eye.observe(rest);
}

export { col, textOf, table, settle, sortBy, opened, step, moved };
