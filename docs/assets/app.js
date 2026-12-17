/* hoop2vec front end: one static SPA for ratings, players, prospects, team identities, the matchups page, games, bracket and method.
   Shared by docs/mens/ and docs/womens/ (body[data-league]); each league's data lives in docs/<league>/data: meta, ratings, teams/<slug>, games, bracket, model + vectors (in-browser game model),
   style (style dictionary), season_<S> (identity cards), seasons, backtest, power_history.
   This file is the entry point: the theme switch and the router. Each page's code is a native ES module in js/, which
   the browser loads through import (no build step). */

import { $, $$, esc, etTime, art, leave, go } from "./js/util.js";
import { app, LEAGUE, BASE, href } from "./js/league.js";
import { relogo } from "./js/colors.js";
import { hideTip } from "./js/tooltip.js";
import { get } from "./js/data.js";
import { viewRatings } from "./js/ratings.js";
import { viewCompare } from "./js/compare.js";
import { viewPlayers } from "./js/players.js";
import { viewPlayer } from "./js/player.js";
import { viewProspects } from "./js/prospects.js";
import { viewTeam } from "./js/team.js";
import { viewBracket } from "./js/bracket.js";
import { viewMatchup } from "./js/matchup.js";
import { viewGames } from "./js/games.js";
import { viewGame } from "./js/game.js";
import { sbTick } from "./js/scoreboard.js";
import { viewStyles, viewGuide } from "./js/styles.js";
import { viewPlayoffs } from "./js/playoffs.js";
import { viewRecord } from "./js/record.js";
import { viewMethod } from "./js/method.js";
import "./js/tables.js";   // side effects only

// iPhone Safari zooms in when a reader taps a search box or menu set in type under 16px, and stays zoomed. A maximum
// scale stops that zoom; Safari still lets readers pinch to zoom. Other phones don't zoom on a tap and keep the default.
const vp = $('meta[name="viewport"]');
if (vp && (/iP(hone|od|ad)/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1))
  && !/maximum-scale/.test(vp.content)) vp.content += ", maximum-scale=1";

// ---------------------------------------------------------------- theme & router
const root = document.documentElement;
try { const t = localStorage.getItem("hoop2vec-theme"); if (t) root.dataset.theme = t; } catch (e) { /* storage blocked */ }
$("#theme").addEventListener("click", () => {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("hoop2vec-theme", root.dataset.theme); } catch (e) { /* ignore */ }
  relogo();
});
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", relogo);
const routes = { playoffs: viewPlayoffs, ratings: viewRatings, compare: viewCompare, players: viewPlayers, prospects: viewProspects, team: viewTeam, bracket: viewBracket, matchup: viewMatchup, games: viewGames, record: viewRecord,
  styles: viewStyles, guide: viewGuide, method: viewMethod, player: viewPlayer, game: viewGame };
const NAV = { team: "ratings", compare: "ratings", guide: "styles", player: "players", game: "games" };
async function route() {
  hideTip();
  leave();   // a live view stops its updates
  const [name = "ratings", arg, arg2] = location.pathname.slice(BASE.length).split("/").filter(Boolean);
  const params = new URLSearchParams(location.search);
  $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.route === (NAV[name] || name)));
  // on a phone the sections scroll sideways (style.css): center the active one
  const nav = $("#nav"), on = $("#nav a.active");
  if (on && nav.scrollWidth > nav.clientWidth) {
    nav.scrollLeft += on.getBoundingClientRect().left - nav.getBoundingClientRect().left - (nav.clientWidth - on.offsetWidth) / 2;
  }
  const fn = routes[name] || viewRatings;
  // tab title per section (link previews use the static tags in the page head)
  const sec = { ratings: "Ratings", compare: "Ratings compared", players: "Players", prospects: "Prospects", bracket: "Bracket", playoffs: "Playoffs",
    matchup: "Matchups", games: "Games", game: "Game", record: "Track record", styles: "Styles", guide: "Style guide", method: "Method" }[name];
  const lgName = { mens: "Men's college", womens: "Women's college", nba: "NBA", wnba: "WNBA" }[LEAGUE];
  document.title = [name === "team" && arg ? decodeURIComponent(arg).replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()) : sec,
    lgName, "hoop2vec"].filter(Boolean).join(" · ");
  // Go to the top as the placeholder goes in, not after the data arrives: the placeholder is a screen tall (#app in
  // style.css), so from the top the footer stays out of view while it loads and nothing visible jumps when it lands.
  app.innerHTML = `<div class="loading">${art("mark")}<span>Loading…</span></div>`;
  window.scrollTo({ top: 0 });
  try {
    await fn(arg ? decodeURIComponent(arg) : null, params, arg2 ? decodeURIComponent(arg2) : null);
  } catch (e) {
    console.error(e);
    app.innerHTML = `<div class="card">Could not load data (${esc(e.message)}). The daily pipeline may not have run yet.</div>`;
  }
  const y = history.state && history.state.y;
  if (y) window.scrollTo({ top: y });
}
window.addEventListener("popstate", route);
// Back from a player or team page lands where you left the list. A click on a link to another view opens it here
// without reloading the page (go() in util.js): it notes the scroll position in the history entry it leaves, and
// route() returns to it when the back button brings that entry back. A new page opens at the top.
if ("scrollRestoration" in history) history.scrollRestoration = "manual";
// a path in this league's app ("" is ratings), not a data file or the top 25 page
const inApp = (path) => path === BASE || (path.startsWith(BASE) && path.slice(BASE.length).split("/")[0] in routes);
document.addEventListener("click", (e) => {
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const a = e.target.closest && e.target.closest("a[href]");
  if (!a || (a.target && a.target !== "_self") || a.hasAttribute("download")) return;
  const u = new URL(a.href, location.href);
  if (u.origin !== location.origin || !inApp(u.pathname)) return;
  e.preventDefault();
  if (u.pathname + u.search !== location.pathname + location.search) go(u.pathname + u.search);
});
// Links from before the sites had a page per view put it after a # (/mens/#/team/duke). They open the same view at
// its new address.
if (location.hash.startsWith("#/")) {
  const [p, q] = location.hash.slice(2).split("?");
  history.replaceState(null, "", href(...p.split("/").filter(Boolean)) + (q ? `?${q}` : ""));
}
// structured data (page head) follows the data actually loaded: HTML can be cached, data/*.json never is
function syncLd(updated, ratings) {
  const el = document.getElementById("ld");
  if (!el) return;
  try {
    const ld = JSON.parse(el.textContent), page = (ld["@graph"] || []).find((x) => x["@type"] === "WebPage");
    if (!page) return;
    const m = /^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})/.exec(updated || "");
    if (m) page.dateModified = `${m[1]}T${m[2]}:00Z`;
    if (ratings && ratings.teams) {
      const top = ratings.teams.slice().sort((a, b) => a.rank - b.rank).slice(0, 5);
      page.mainEntity = { "@type": "ItemList", name: "Power ratings: top 5", itemListOrder: "https://schema.org/ItemListOrderAscending", numberOfItems: top.length,
        itemListElement: top.map((t) => ({ "@type": "ListItem", position: t.rank, item: { "@type": "SportsTeam", name: t.team } })) };
    }
    el.textContent = JSON.stringify(ld).replace(/<\//g, "<\\/");
  } catch (e) { /* leave the published version */ }
}
Promise.all([get("meta.json", true), get("ratings.json", true)]).then(([m, r]) => syncLd(r && r.updated, r));
get("meta.json", true).then((m) => {
  if (m) $("#updated").textContent = `Updated ${etTime(m.updated)}`;
});

route();
setTimeout(sbTick, 1500);   // live scores: the nav's dot, while games are on

// the phone league menu (site.py switcher) closes on a tap outside it or Escape
const lgPick = $(".lg-pick");
if (lgPick) {
  document.addEventListener("click", (e) => { if (lgPick.open && !lgPick.contains(e.target)) lgPick.open = false; });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") lgPick.open = false; });
}
