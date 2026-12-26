// Home: basketball's games and records for the page both sites share (homepage.js).

import { LG } from "../js/league.js";
import { get, teams } from "../js/data.js";
import { LIVE_ON, liveModel } from "../js/live.js";
import { homePage } from "./homepage.js";
import { toGame, COLUMNS, line } from "./games.js";

async function viewHome() {
  const [d] = await Promise.all([get("games.json"), teams(), LIVE_ON ? liveModel() : null]);
  const same = (x) => `${x.date}|${x.team_a}|${x.team_b}`, done = new Set(d.recent.map(same));
  return homePage({ title: "Basketball ratings and forecasts", columns: COLUMNS, line, games: () => d.upcoming.filter((x) => !done.has(same(x))).map(toGame),
    record: (t) => `${t.wins}–${t.losses}`, tip: "How many points per 100 possessions this team would beat an average team in its league by, on a neutral floor." });
}

export { viewHome };
