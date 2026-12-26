// The table that Teams, Players, Prospects, and Playoffs share: a rank and a name, plain numbers, and one slab in the
// team's color that always holds the column the table is sorted by. On a phone the rank, the name, and the slab stay in
// place while the numbers between them slide.

import { $, esc, isNum } from "../js/util.js";
import { app } from "../js/league.js";
import { logo, teamVars, css } from "./colors.js";
import { say, slab, whole, runs, curly, fitNames, MINUS } from "./parts.js";
import { wide } from "./shell.js";

// ---------------------------------------------------------------- columns
// d is how many digits follow the point, "%" for a chance, or "word". up is 1 when more is better, -1 when less is, and
// 0 when it's neither. more can hold: sign (it counts from zero, so it shows + and −), val(r) and show(r) when the value
// or its text isn't just r[k], mid (what counts as average), best(r) when what makes a number stand out isn't being among
// the best few, and wide (it needs a wide screen). A column can also be a drawing: draw(r), under head, width pixels wide.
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
  if (c.d === "word") return v.split(" ").map((x) => (x.includes("-") ? `<span class="one">${esc(x)}</span>` : esc(x))).join(" ");   // a line never breaks at a hyphen
  if (c.d === "%") return v > 0 ? `${whole(v)}%` : "–";
  const s = digits(v, c.d), zero = !/[1-9]/.test(s);
  return (zero ? "" : v < 0 ? MINUS : c.sign ? "+" : "") + s;
}
// how wide a column has to be, in pixels, for its name and its longest value
function widthOf(c, rows, big) {
  if (c.draw) return c.width;
  const xs = rows.map((r) => value(c, r)), nums = xs.filter((v) => typeof v === "number" && !Number.isNaN(v));
  // the widest number is the largest or the smallest one; anything with its own text gets a look at the first few hundred
  const ends = nums.length && !c.show ? [rows[xs.indexOf(Math.max(...nums))], rows[xs.indexOf(Math.min(...nums))]] : rows.slice(0, 400);
  // words take two lines on a phone
  const longest = Math.max(0, ...ends.map((r) => (c.d !== "word" ? 7.5 * runs(textOf(c, r)) : big ? 6.6 * runs(textOf(c, r)) : 6 * Math.max(...String(value(c, r) || "").split(" ").map(runs), runs(textOf(c, r)) / 2 + 2))));
  return Math.ceil(Math.max(6 * runs(c.label), longest) + (c.d === "word" ? 18 : 8));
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
// spec: { id: which table this is, rows, all: everyone they're ranked against (rows, when left out), cols, main: the
//   column the slab holds until the reader sorts by another, state: { sort, flip, drawn } for sortBy, first: what heads
//   the names, who(r): { id, href, team, name, mark, bare: no logo }, rank(r): the rank in the main column when the data has one,
//   under(r): a line under that rank, least: the least room for a name on a phone, empty: what to say with no rows }
const STEP = 100;   // long tables grow by this many rows as the reader nears the end
let more = null;
function table({ id, rows, all = rows, cols, main, state, first = "", who, rank, under, least = 120, empty = "" }) {
  more = null;
  const big = wide.matches, shown = cols.filter((c) => big || !c.wide), find = (k) => shown.find((c) => c.k === k && !c.draw), lead = find(main);
  const by = find(state.sort) || lead, seat = by.d === "word" ? lead : by;   // the slab needs a number, so sorting by words leaves it be
  const plain = shown.filter((c) => c !== lead).map((c) => (c === seat ? lead : c));   // the main number takes the seat of the one that took its own
  const list = rows.slice().sort(order(by, state.flip)), place = new Map(all.slice().sort(order(seat)).map((r, i) => [r, i + 1]));

  // how long each slab is: from average, which gets no color, to the best
  const s = seat.up < 0 ? -1 : 1, nums = all.map((r) => value(seat, r)).filter(isNum).map((v) => s * v).sort((a, b) => a - b), top = nums[nums.length - 1];
  // (zero, unless hardly anyone here is above it: football's second level is measured from its own middle)
  const mid = seat.mid !== undefined ? s * seat.mid : seat.sign && nums[Math.floor(0.9 * nums.length)] > 0 ? 0 : seat.d === "%" ? 0.01 : nums[nums.length >> 1];
  const long = (v) => (isNum(v) && top > mid ? Math.max(0, (s * v - mid) / (top - mid)) : 0);

  // The widths. On a phone the name gets what's left beside as many whole columns as fit. When they all fit, or on a
  // computer, every column gets an even part of what's left, up to a point: numbers too far apart are hard to follow.
  const pad = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--pad")) || 16, count = String(all.length).length;
  const w = plain.map((c) => widthOf(c, all, big)), sum = (xs) => xs.reduce((t, x) => t + x, 0);
  const k = big ? 24 + 9 * count : pad + 7 + 7 * count;
  let nm = 240, sl = big ? 170 : 84 + pad, rest = 0;   // rest: what's left at the end of a row that every column fits in with room to spare
  if (big) {
    w[w.length - 1] += 12;
    const spare = () => Math.floor(app.clientWidth - 2 * pad - k - nm - sl - sum(w));
    nm -= Math.min(50, Math.max(0, -spare())); sl -= Math.min(40, Math.max(0, -spare()));   // a small window takes room from the name and the slab before a column slides off
    const extra = Math.max(0, spare()) / w.length;
    w.forEach((x, i) => (w[i] = Math.floor(Math.max(x, Math.min(x + extra, plain[i].d === "word" ? 220 : 130)))));
    const left = spare(); if (left > 0) { if (left < 120) nm += left; else rest = left; }   // the lines end where the page does
  } else {
    const left = (n) => app.clientWidth - k - sl - sum(w.slice(0, n));
    let n = w.length;
    while (n > 1 && left(n) < least) n--;
    if (n === w.length) { const extra = Math.min(26, Math.max(0, left(n) - 1.4 * least) / n); w.forEach((x, i) => (w[i] = x + extra)); }
    nm = left(n);
  }
  const px = (x) => `<col style="width:${x.toFixed(1)}px">`, group = `<colgroup>${px(k)}${px(nm)}${big ? px(sl) : ""}${w.map(px).join("")}${big ? "" : px(sl)}${rest ? px(rest) : ""}</colgroup>`, gap = (cell) => (rest ? `<${cell} aria-hidden="true"></${cell}>` : "");

  const head = (c, on) => c.draw ? `<th scope="col" class="drawn">${c.head}</th>` : `<th scope="col" class="${on ? "on" : ""}${c === by && !on ? "by" : ""}${c.d === "word" ? " t" : ""}" aria-sort="${c !== by ? "none" : (c.up < 0 || c.d === "word") === !state.flip ? "ascending" : "descending"}"><button data-set="sort" data-v="${esc(c.k)}"${say(c.tip)}>${esc(c.label)}${c === by && state.flip ? " ↑" : ""}</button></th>`;
  const best = new Map(plain.filter((c) => c.up && !c.best).map((c) => [c, bestFew(c, all)]));
  const cell = (c, r) => {
    if (c.draw) return `<td class="drawn">${c.draw(r)}</td>`;
    const v = value(c, r);
    return `<td${c.d === "word" ? ` class="t"` : isNum(v) && (c.best ? c.best(r) : c.up && best.get(c)(v)) ? ` class="best"` : ""}>${textOf(c, r)}</td>`;
  };
  const digits = Math.max(1, ...list.slice(0, 400).filter((r) => long(value(seat, r)) > 0).map((r) => runs(textOf(seat, r))));   // every slab leaves room for as many
  const line = (r) => {
    const x = who(r), tag = x.href ? "a" : "span", v = value(seat, r), g = long(v), at = !has(v) ? "" : seat === lead && rank ? rank(r) : place.get(r) || "";
    const main = `<td class="sl">${slab(textOf(seat, r), g, g > 0 ? "" : "off", digits)}</td>`;
    return `<tr data-row="${esc(x.id)}" style="${css(teamVars(x.team))}"><td class="k">${at}${seat === lead && under ? under(r) : ""}</td><td class="l"><${tag} class="who"${x.href ? ` href="${esc(x.href)}"` : ""}>${x.bare ? "" : logo(x.team)}<span class="nm">${esc(curly(x.name))}</span>${x.mark || ""}</${tag}></td>${big ? main : ""}${plain.map((c) => cell(c, r)).join("")}${big ? "" : main}${gap("td")}</tr>`;
  };
  const lines = (from, to) => list.slice(from, to).map(line).join("");
  let drawn = Math.min(list.length, Math.max(STEP, state.drawn || 0));
  if (drawn < list.length) more = () => {
    const from = drawn, body = $(".wt tbody", app);
    drawn = state.drawn = Math.min(list.length, drawn + STEP);
    body.insertAdjacentHTML("beforeend", lines(from, drawn));
    fitNames([...body.rows].slice(from).map((tr) => $(".who", tr)));
    if (drawn === list.length) { more = null; $(".wt + .rest", app).remove(); }
  };
  // The names of the columns sit in a table of their own, so they can stay at the top of the screen while the rows
  // slide sideways (settle, below). The rows keep a hidden copy for screen readers.
  const names = big ? [seat, ...plain] : [...plain, seat];
  return `<div class="wt" style="--k:${k}px;--nm:${nm.toFixed(1)}px;--sl:${sl}px;--w:${(k + nm + sl + sum(w) + rest).toFixed(1)}px">
    <div class="head"><table class="tbl">${group}<thead><tr><th class="l" colspan="2">${first}</th>${names.map((c) => head(c, c === seat)).join("")}${gap("th")}</tr></thead></table></div>
    <div class="body" data-keep="table-${esc(id)}"><table class="tbl">${group}<thead><tr>${["Rank", "Name", ...names.map((c) => c.label)].map((x) => `<th scope="col"><span class="sr">${esc(x)}</span></th>`).join("")}${gap("th")}</tr></thead><tbody>${lines(0, drawn)}</tbody></table></div>
    </div>${more ? `<div class="rest"></div>` : ""}${list.length ? "" : empty}`;
}

// Once the table is on the page: the names of the columns follow the rows sideways, names that don't fit get narrower
// letters, and a long table grows as its end comes near.
const eye = new IntersectionObserver((seen) => { if (more && seen.some((x) => x.isIntersecting)) more(); }, { rootMargin: "1200px" });
function settle() {
  const box = $(".wt", app); fitNames(); eye.disconnect();
  if (!box) return;
  const head = $(".head", box), body = $(".body", box);
  const follow = () => { head.scrollLeft = body.scrollLeft; box.classList.toggle("end", body.scrollLeft >= body.scrollWidth - body.clientWidth - 2); };
  body.onscroll = follow; follow();
  const rest = $(".rest", app); if (rest) eye.observe(rest);
}

export { col, textOf, table, settle, sortBy, opened, step, moved };
