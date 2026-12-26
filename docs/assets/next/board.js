// The Games page both sites share: one day or week at a time, live games first, then the rest by start time, and finals
// last. A computer also has a column for each part of the forecast, and when every game is over there are two lists side by
// side instead. Each site's games.js turns its own data into the shape parts.js lists (see gameRow) and hands it over.

import { $, esc } from "../js/util.js";
import { app } from "../js/league.js";
import { tabs, gameRow, gameList, worth, runs, fitNames, ICON } from "./parts.js";
import { redraw, room, wide } from "./shell.js";

// how good a game is: two highly ranked teams and a close call. A game that's on beats one that isn't.
const pull = (g) => g.a.t.rank + g.b.t.rank + 14 * Math.abs(g.p - 0.5) - (g.state === "in" ? 1000 : 0);

// make() gives the page's current state, and again after any choice or any news:
//   { title, periods: [{ key, label, games }], cur, pick(key), spreads (see gameList), group(g): the start time a game goes
//     under, filters, set: what the filters do, earlier: { key, label } for the last period's results, empty, parts(g):
//     what the forecast is made of, [name, tip, points for the visitor] for each part, or nothing for a game that's over }
function board(make) {
  let b = make(), sig = "", big = null;   // sig: which games are where. big: how a computer's table is laid out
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
  // A computer's table has a column for each part of the forecast that counts for something in any of these games, when they
  // all fit. A name needs 186 pixels and a number 60, and every number gets the same bit of what's left.
  const layout = (gs) => {
    const rows = new Map(games().map((g) => [g.id, b.parts(g)]).filter(([, xs]) => xs)), first = [...rows.values()][0] || [];
    const used = first.map((_, i) => i).filter((i) => [...rows.values()].some((xs) => Math.abs(xs[i][2]) >= 0.05)), words = new Map(games().map((g) => [g.id, rows.has(g.id) && used.map((i) => worth(g.a.t, g.b.t, rows.get(g.id)[i][2]))]));
    const numbers = b.spreads.length + 2, time = 16 + 7 * Math.max(...gs.map(([label]) => runs(label))), part = 10 + 6.6 * Math.max(9.5, ...[...words.values()].flatMap((xs) => xs || []).map(runs));
    const left = room() - time - 20 - 60 * numbers - part * used.length, fits = left >= 2 * 186, name = fits ? Math.min(206, left / 2) : 206;
    return { time, name, part: part + (left - 2 * name) / (numbers + used.length), heads: fits ? used.map((i) => first[i]) : [], of: (g) => fits && words.get(g.id) };
  };
  const order = () => JSON.stringify(groups().map(([, gs]) => gs.map((g) => g.id + g.state)));
  const html = () => {
    const gs = groups(), over = wide.matches && gs.length === 1 && gs[0][0] === "Final" && gs[0][1].length > 1, half = over ? Math.ceil(gs[0][1].length / 2) : 0;
    sig = order(); big = wide.matches && !over && gs.length ? layout(gs) : null;
    return `<h1 class="sr">${esc(b.title)}</h1>${tabs("period", b.periods.map((p) => [p.key, p.label]), b.cur)}
      ${b.filters ? `<div class="filters">${b.filters}</div>` : ""}
      ${over ? `<div class="finals">${[gs[0][1].slice(0, half), gs[0][1].slice(half)].map((xs) => gameList(b.spreads, [["Final", xs]])).join("")}</div>` : gs.length ? gameList(b.spreads, gs, { big }) : b.empty}
      ${b.earlier ? `<button class="then" data-set="period" data-v="${esc(b.earlier.key)}">${esc(b.earlier.label)}${ICON.right}</button>` : ""}`;
  };
  const again = (f) => (v) => { f(v); b = make(); return "fade"; };
  return {
    title: b.title, html, after: () => fitNames(),
    set: { period: again((v) => b.pick(v)), ...Object.fromEntries(Object.entries(b.set || {}).map(([k, f]) => [k, again(f)])) },
    // the scoreboard has news: redraw the rows that changed, or the whole list when a game starts or ends
    news() {
      b = make();
      if (order() !== sig) { redraw(); return; }
      for (const g of games().filter((x) => x.state === "in")) {
        const row = $(`[data-game="${CSS.escape(g.id)}"]`, app); if (!row) continue;
        const on = row.contains(document.activeElement);
        row.outerHTML = gameRow(g, { big });
        const next = $(`[data-game="${CSS.escape(g.id)}"]`, app), link = $("a", next);
        fitNames([...next.querySelectorAll(".who")]);
        if (on && link) link.focus({ preventScroll: true });
      }
    },
  };
}

export { board, pull };
