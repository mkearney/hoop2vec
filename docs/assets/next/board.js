// The Games page both sites share: one day or week at a time, live games first, then the rest by start time, and finals
// last. On a wide screen, what decides the game you point at sits beside the list, and when every game is over there are two
// lists instead. Each site's games.js turns its own data into the shape parts.js lists (see gameRow) and hands it over.

import { $, $$, esc } from "../js/util.js";
import { app } from "../js/league.js";
import { tabs, gameRow, gameList, fitNames, ICON } from "./parts.js";
import { redraw, wide } from "./shell.js";

// the best game: two highly ranked teams and a close call. A game that's on beats one that isn't.
const pull = (g) => g.a.t.rank + g.b.t.rank + 14 * Math.abs(g.p - 0.5) - (g.state === "in" ? 1000 : 0);
const bestOf = (gs) => gs.filter((g) => g.state !== "post" && g.href).sort((x, y) => pull(x) - pull(y))[0];

// make() gives the page's current state, and again after any choice or any news:
//   { title, periods: [{ key, label, games }], cur, pick(key), columns, group(g): the start time a game goes under,
//     filters, set: what the filters do, earlier: { key, label } for the last period's results, empty, peek(g): the
//     panel on a wide screen, for a game that isn't over }
function board(make) {
  let b = make(), shown = null, mine = false, sig = "";   // shown: the game in the panel, mine once the reader picks one. sig: which games are where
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
  const top = () => bestOf(games());
  const order = () => JSON.stringify(groups().map(([, gs]) => gs.map((g) => g.id + g.state)));
  const html = () => {
    const gs = groups(), earlier = b.earlier ? `<button class="then" data-set="period" data-v="${esc(b.earlier.key)}">${esc(b.earlier.label)}${ICON.right}</button>` : "";
    sig = order();
    return `<h1 class="sr">${esc(b.title)}</h1>${tabs("period", b.periods.map((p) => [p.key, p.label]), b.cur)}
      ${b.filters ? `<div class="filters">${b.filters}</div>` : ""}
      ${over(gs) ? finals(gs[0]) + earlier : `<div class="split"><div>${gs.length ? gameList(b.columns, gs) : b.empty}${earlier}</div><aside class="peek"></aside></div>`}`;
  };
  const over = (gs) => gs.length === 1 && gs[0][1].length > 1 && gs[0][1][0].state === "post";
  const finals = ([label, xs]) => { const half = Math.ceil(xs.length / 2); return `<div class="finals">${[xs.slice(0, half), xs.slice(half)].map((ys) => gameList(b.columns, [[label, ys]])).join("")}</div>`; };
  const show = (g) => {
    const el = $(".peek", app);
    if (!el || !wide.matches) return;
    shown = g ? g.id : null;
    el.innerHTML = g ? b.peek(g) : "";
    $$(".game", app).forEach((x) => x.classList.toggle("on", x.dataset.game === shown));
  };
  const find = (id) => games().find((g) => g.id === id && g.state !== "post");   // a final has nothing more to show
  const after = () => { fitNames(); show((mine && find(shown)) || top()); };
  const point = (e) => { const x = e.target.closest(".game"), g = x && x.dataset.game !== shown && find(x.dataset.game); if (g) { mine = true; show(g); } };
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
      for (const g of games().filter((x) => x.state === "in")) {
        const el = $(`.game[data-game="${CSS.escape(g.id)}"]`, app);
        if (el) el.outerHTML = gameRow(g);
      }
      after();
    },
    off() { app.removeEventListener("mouseover", point); app.removeEventListener("focusin", point); },
  };
}

export { board, bestOf, pull };
