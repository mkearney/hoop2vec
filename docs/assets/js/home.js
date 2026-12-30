// Home: basketball's games and records for the page both sites share (homepage.js).

import { get, teams } from "./data.js";
import { homePage } from "./homepage.js";
import { toGame, SPREADS } from "./games.js";

async function viewHome() {
  const [d] = await Promise.all([get("games.json"), teams()]);
  const same = (x) => `${x.date}|${x.team_a}|${x.team_b}`, done = new Set(d.recent.map(same));
  const page = await homePage({ title: "Basketball Analytics", spreads: SPREADS, games: () => d.upcoming.filter((x) => !done.has(same(x))).map(toGame),
    record: (t) => `${t.wins}–${t.losses}`, tip: "How many points per 100 possessions this team would beat an average team in its league by, on a neutral floor." });
  return { ...page, html: () => `${page.html()}<p class="acc" style="padding-block:28px"><a class="link" href="/privacy/">Privacy</a></p>` };   // Google asks for this link before it lets readers sign in
}

export { viewHome };
