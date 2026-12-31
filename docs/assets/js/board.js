// The Games page both sites share: one day or week at a time, live games first, then the rest by start time, and finals
// last. When every game is over, a computer has two lists side by side. Each site's games.js turns its own data into the
// shape parts.js lists (see gameRow) and hands it over.

import { $, esc } from "./util.js";
import { app } from "./league.js";
import { tabs, gameRow, gameList, across, fitNames, ICON } from "./parts.js";
import { redraw, drawSide, room, wide } from "./shell.js";

// how good a game is: two highly ranked teams and a close call. A game that's on beats one that isn't.
const pull = (g) => g.a.t.rank + g.b.t.rank + 14 * Math.abs(g.p - 0.5) - (g.state === "in" ? 1000 : 0);

const SHORT = 10;   // with this many games or fewer, a computer has room for the last period's results under them

// make() gives the page's current state, and again after any choice or any news:
//   { title, periods: [{ key, label, games }], cur, pick(key), spreads (see gameList), group(g): the start time a game goes
//     under, filters, set: what the filters do, hidden: how many live games they leave out, earlier: { key, label, games() } for
//     the last period's results, empty, parts(g): what the forecast is made of, [name, tip, points for the visitor] for each
//     part, or nothing for a game that's over }
// aside: it's the list that stays open beside a game (shell.js), in the phone's form
function board(make, aside = false) {
  let b = make(), sig = "", big = null;   // sig: which games are where. big: how a wide table is laid out
  const host = () => (aside ? $("#side") : app), roomy = () => wide.matches && !aside;
  const games = () => (b.periods.find((p) => p.key === b.cur) || { games: [] }).games;
  const groups = () => {
    const gs = games(), out = [], add = (label, xs) => { if (xs.length) out.push([label, xs]); };
    add(`<span class="on-air">Live</span>`, gs.filter((g) => g.state === "in"));
    const times = new Map();
    for (const g of gs.filter((x) => x.state === "pre")) { const t = b.group(g); if (!times.has(t)) times.set(t, []); times.get(t).push(g); }
    for (const [t, xs] of times) add(esc(t), xs);
    add("Final", gs.filter((g) => g.state === "post"));
    return out;
  };
  const order = () => JSON.stringify([b.hidden || 0, ...groups().map(([, gs]) => gs.map((g) => g.id + g.state))]);
  const twoUp = (xs) => { const half = Math.ceil(xs.length / 2); return `<div class="finals">${[xs.slice(0, half), xs.slice(half)].filter((x) => x.length).map((x) => gameList(b.spreads, [["Final", x]])).join("")}</div>`; };
  const html = () => {
    const last = roomy() && b.earlier && games().length <= SHORT ? b.earlier.games() : [];
    const gs = groups(), over = gs.length === 1 && gs[0][0] === "Final", two = roomy() && over;
    sig = order(); big = gs.length && !over && !aside ? across(room(), b.spreads, gs, b.parts) : null;
    // Every bowl has a line of its own for its name. When start times don't get a column, they go on that line.
    const soon = big ? [] : gs.filter(([, xs]) => xs[0].state === "pre"), bowls = soon.length > 1 && soon.every(([, xs]) => xs.every((g) => g.tag)) && soon.flatMap(([when, xs]) => xs.map((g) => ({ ...g, when })));
    const list = bowls ? gs.filter((x) => !soon.includes(x) || x === soon[0]).map((x) => (x === soon[0] ? ["Upcoming", bowls] : x)) : gs;
    return `${aside ? "" : `<h1 class="sr">${esc(b.title)}</h1>`}${tabs("period", b.periods.map((p) => [p.key, p.label]), b.cur)}
      ${b.filters ? `<div class="filters">${b.filters}${b.hidden ? `<button class="on-air" data-set="show" data-v="0">${b.hidden} ${gs.some(([, xs]) => xs[0].state === "in") ? "more " : ""}live${ICON.right}</button>` : ""}</div>` : ""}
      ${two ? twoUp(gs[0][1]) : gs.length ? gameList(b.spreads, list, { big }) : b.empty}
      ${b.earlier ? `<button class="then" data-set="period" data-v="${esc(b.earlier.key)}">${esc(b.earlier.label)}${ICON.right}</button>${last.length ? twoUp(last) : ""}` : ""}`;
  };
  const again = (f) => (v) => { f(v); b = make(); return "fade"; };
  return {
    title: b.title, html, after: () => fitNames([...host().querySelectorAll(".who")]),
    set: { period: again((v) => b.pick(v)), ...Object.fromEntries(Object.entries(b.set || {}).map(([k, f]) => [k, again(f)])) },
    // the scoreboard has news: redraw the rows that changed, or the whole list when a game starts or ends
    news() {
      b = make();
      if (order() !== sig) { (aside ? drawSide : redraw)(); return; }
      for (const g of games().filter((x) => x.state === "in")) {
        const row = $(`[data-game="${CSS.escape(g.id)}"]`, host()); if (!row) continue;
        const on = row.contains(document.activeElement), open = !!$("[aria-current]", row);
        row.outerHTML = gameRow(g, { big });
        const next = $(`[data-game="${CSS.escape(g.id)}"]`, host()), link = $("a", next);
        if (open && link) link.setAttribute("aria-current", "page");
        fitNames([...next.querySelectorAll(".who")]);
        if (on && link) link.focus({ preventScroll: true });
      }
    },
  };
}

export { board, pull };
