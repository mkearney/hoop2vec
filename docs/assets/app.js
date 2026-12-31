// hoop2vec's front end starts here: which pages there are, what the menus say, and what search looks through. One app
// serves all four leagues (html[data-league]), and each league's data lives in docs/<league>/data. The frame and the
// router are in shell.js. Every file is a native ES module, with no build step.

import { ord, slugify } from "./js/util.js";
import { LEAGUE, IS_PRO, href } from "./js/league.js";
import { get, teams, TEAMS } from "./js/data.js";
import { sbTick } from "./js/scoreboard.js";
import { loadModel } from "./js/model.js";
import { start } from "./js/shell.js";

// A page's code loads the first time someone opens the page. The page as built asks for the first one's early (site.py),
// and shell.js loads the rest once that page is up.
const page = (file, view) => {
  const load = () => import(`./js/${file}.js`);
  return Object.assign(async (...args) => (await load())[view](...args), { load });
};

// what search looks through: each list comes when its file does
const search = () => ({
  teams: teams().then(() => Object.values(TEAMS).sort((a, b) => a.rank - b.rank).map((t) => ({ name: t.team, also: `${t.location || ""} ${t.abbr || ""}`, href: href("team", t.slug || slugify(t.team)), team: t, note: ord(t.rank) }))),
  players: Promise.all([get("players.json", true), teams()]).then(([d]) => (d ? d.players : []).filter((p) => p.pid).map((p) => ({ name: p.name, href: href("player", slugify(p.team), p.pid), team: TEAMS[p.team], note: p.team }))),
});

// The page's structured data follows the data that loaded, since the HTML can be a day old and data/*.json never is.
async function structured() {
  const el = document.getElementById("ld"), r = await get("ratings.json", true);
  if (!el || !r) return;
  try {
    const ld = JSON.parse(el.textContent), page = (ld["@graph"] || []).find((x) => x["@type"] === "WebPage"), at = /^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})/.exec(r.updated || "");
    if (!page) return;
    if (at) page.dateModified = `${at[1]}T${at[2]}:00Z`;
    const top = r.teams.slice().sort((a, b) => a.rank - b.rank).slice(0, 5);
    page.mainEntity = { "@type": "ItemList", name: "Power ratings: top 5", itemListOrder: "https://schema.org/ItemListOrderAscending", numberOfItems: top.length,
      itemListElement: top.map((t) => ({ "@type": "ListItem", position: t.rank, item: { "@type": "SportsTeam", name: t.team } })) };
    el.textContent = JSON.stringify(ld).replace(/<\//g, "<\\/");
  } catch (e) { /* leave the published version */ }
}

start({
  site: "hoop2vec", round: true, themeKey: "hoop2vec-theme",
  leagues: [["nba", "NBA"], ["wnba", "WNBA"], ["mens", "NCAAB"], ["womens", "NCAAW"]],
  more: [...(IS_PRO ? [] : [["bracket", "Bracket"], ["prospects", "Prospects"], ["top25", "Top 25"]]), ["record", "Track record"], ["styles", "Styles"],
    ...(LEAGUE === "mens" ? [["compare", "Ratings compared"]] : []), ["method", "Method"]],
  section: { team: "ratings", playoffs: "ratings", player: "players", game: "games", guide: "styles", bets: "more", privacy: "more" },
  beside: { team: "ratings", player: "players", game: "games" }, follows: { matchup: "games" },   // the lists that stay open on a computer with room for them (flank in shell.js)
  common: ["games", "players", "matchup", "record", "styles", "method"],   // every league has these
  outside: { "/": "home", "/bets/": "bets", "/privacy/": "privacy", "/signin/": "signin" },
  routes: {
    home: page("home", "viewHome"), bets: page("bets", "viewBets"), privacy: page("privacy", "viewPrivacy"), signin: page("signin", "viewSignin"), games: page("games", "viewGames"), game: page("game", "viewGame"), matchup: page("matchup", "viewMatchup"),
    ratings: page("teams", "viewTeams"), team: page("team", "viewTeam"), players: page("players", "viewPlayers"), player: page("player", "viewPlayer"),
    record: page("record", "viewRecord"), styles: page("styles", "viewStyles"), guide: page("styles", "viewGuide"), method: page("method", "viewMethod"),
    ...(IS_PRO ? { playoffs: page("playoffs", "viewPlayoffs") } : { prospects: page("prospects", "viewProspects"), bracket: page("bracket", "viewBracket") }),
    ...(LEAGUE === "mens" ? { compare: page("compare", "viewCompare") } : {}),
  },
  titles: { home: "Basketball Analytics", bets: "Simulated bets", privacy: "Privacy", signin: "Sign in", games: "Games", game: "Game", matchup: "Matchups", ratings: "Teams", team: "Team", playoffs: "Playoffs", players: "Players", player: "Player", prospects: "Prospects", record: "Track record", method: "Method", styles: "Styles", guide: "Styles", bracket: "Bracket", compare: "Ratings compared" },
  links: [["Simulated bets", "/bets/"], ["Privacy", "/privacy/"], ["GitHub", "https://github.com/mkearney/hoop2vec"]],
  search,
}).then(() => loadModel().catch(() => {}));   // a tap on a game opens its matchup right away
structured();
if (document.getElementById("me")?.hidden === false) import("./js/me.js").then(({ account }) => account());   // someone's signed in (site.py ME_JS)
setTimeout(sbTick, 1500);   // the dot on Games, while games are on
