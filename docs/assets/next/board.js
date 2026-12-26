// The Games page both sites share: one day or week at a time, its best game on top, then live games, the rest by start
// time, and finals last. On a wide screen, the matchup of the game you point at sits beside the list. Each site's
// games.js turns its own data into the shape parts.js lists (see gameRow) and hands it over.

import { $, $$, esc } from "../js/util.js";
import { app } from "../js/league.js";
import { tabs, gameRow, gameList, feature, fitNames, ICON } from "./parts.js";
import { redraw, wide } from "./shell.js";

// the best game: two highly ranked teams and a close call. A game that's on beats one that isn't.
const pull = (g) => g.a.t.rank + g.b.t.rank + 14 * Math.abs(g.p - 0.5) - (g.state === "in" ? 1000 : 0);
const bestOf = (gs) => gs.filter((g) => g.state !== "post" && g.href).sort((x, y) => pull(x) - pull(y))[0];

// make() gives the page's current state, and again after any choice or any news:
//   { title, periods: [{ key, label, games }], cur, pick(key), columns, group(g): the start time a game goes under,
//     line(g): [left, right] under the best game, filters, set: what the filters do, earlier: { key, label } for the
//     last period's results, foot, empty, peek(g): the panel on a wide screen }
function board(make) {
  let b = make(), shown = null, mine = false, sig = "";   // shown: the game in the panel, mine once the reader picks one. sig: which games are where
  const games = () => (b.periods.find((p) => p.key === b.cur) || { games: [] }).games;
  const groups = (skip) => {
    const gs = games().filter((g) => g !== skip), out = [], blank = b.columns.slice(1).map(() => "");
    const add = (label, first, xs) => { if (xs.length) out.push([label, out.length ? (first === b.columns[0] ? [] : [first, ...blank]) : [first, ...b.columns.slice(1)], xs]); };
    add(`<span class="on-air">Live</span>`, "Score", gs.filter((g) => g.state === "in"));
    const times = new Map();
    for (const g of gs.filter((x) => x.state === "pre")) { const t = b.group(g); if (!times.has(t)) times.set(t, []); times.get(t).push(g); }
    for (const [t, xs] of times) add(esc(t), b.columns[0], xs);
    add("Final", "Score", gs.filter((g) => g.state === "post"));
    return out;
  };
  const top = () => bestOf(games());
  const listed = () => groups(wide.matches ? null : top());   // on a phone the best game is only at the top
  const order = () => JSON.stringify(groups().map(([, , gs]) => gs.map((g) => g.id + g.state)));
  const html = () => {
    const best = top(), gs = listed();
    sig = order();
    return `<h1 class="sr">${esc(b.title)}</h1>${tabs("period", b.periods.map((p) => [p.key, p.label]), b.cur)}
      ${b.filters ? `<div class="filters">${b.filters}</div>` : ""}
      <div class="split"><div>${best ? feature(best, ...b.line(best)) : ""}${gs.length ? gameList(gs, b.columns.length) : best ? "" : b.empty}
      ${b.earlier ? `<button class="then" data-set="period" data-v="${esc(b.earlier.key)}">${esc(b.earlier.label)}${ICON.right}</button>` : ""}
      ${b.foot ? `<p class="acc">${b.foot}</p>` : ""}</div><aside class="peek"></aside></div>`;
  };
  const show = (g) => {
    const el = $(".peek", app); if (!el || !wide.matches) return;
    shown = g ? g.id : null;
    el.innerHTML = g ? b.peek(g) : "";
    $$(".game", app).forEach((x) => x.classList.toggle("on", x.dataset.game === shown));
  };
  const find = (id) => games().find((g) => g.id === id);
  const after = () => { fitNames(); show((mine && find(shown)) || top() || games()[0]); };
  const point = (e) => { const x = e.target.closest(".game"); if (x && x.dataset.game !== shown) { mine = true; show(find(x.dataset.game)); } };
  app.addEventListener("mouseover", point);
  app.addEventListener("focusin", point);
  const again = (f) => (v) => { f(v); b = make(); mine = false; return "fade"; };
  return {
    title: b.title, html, after,
    set: { period: again((v) => b.pick(v)), ...Object.fromEntries(Object.entries(b.set || {}).map(([k, f]) => [k, again(f)])) },
    // the scoreboard has news: redraw the rows that changed, or the whole list when a game starts or ends
    news() {
      b = make();
      if (order() !== sig) { redraw(); return; }
      document.documentElement.classList.add("still");
      const best = top(), f = $(".feature", app);
      if (f && best && best.state === "in") f.outerHTML = feature(best, ...b.line(best));
      for (const g of games().filter((x) => x.state === "in")) {
        const el = $(`.game[data-game="${CSS.escape(g.id)}"]`, app);
        if (el) el.outerHTML = gameRow(g);
      }
      after();
    },
    off() { app.removeEventListener("mouseover", point); app.removeEventListener("focusin", point); },
  };
}

export { board, bestOf };
