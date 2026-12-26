// Track record: this site's side of recordpage.js.

import { TEAMS, BY_ESPN, get, teams } from "../js/data.js";
import * as page from "./recordpage.js";

const teamOf = (id, abbr) => BY_ESPN[id] || Object.values(TEAMS).find((t) => t.abbr && t.abbr === abbr);

async function viewRecord(args, params) {
  const [games] = await Promise.all([get("games.json", true), teams()]), x = games && games.season_accuracy;
  return page.viewRecord({
    copy: "/bets/data/track.json", start: "tip-off", hours: 12, us: ["#f75f11", "#ff691a"], teamOf,
    season: x && x.n ? { ...x, line: x.market_n ? { n: x.market_n, ours: x.model_log_loss_on_market_games, line: x.market_log_loss } : null } : null,
  }, params);
}

export { viewRecord };
