// Method: which backtests this site shows (see methodpage.js).

import { IS_PRO } from "../js/league.js";
import * as page from "./methodpage.js";

const show = (bt) => {
  const rows = IS_PRO ? [] : (bt && bt.per_season) || [], outside = bt && bt.subsets && bt.subsets.torvik_games;
  return {
    why: `Each season is predicted by models trained only on earlier ones, and every model is scored on the same games. Betting lines${outside ? " and an outside rating’s stored odds" : ""} are here to compare with, and the models never see them. Older lines are a consensus and easier to beat than one sportsbook’s.`,
    tables: [["all", IS_PRO ? "All games" : "All Division I games"], ["holdout", "The two most recent seasons"], ["ncaa", IS_PRO ? "Playoff games" : "NCAA tournament games"],
      ["torvik_games", "Games with an outside rating’s odds"], ["book_line_games", "Games with a sportsbook’s line"], ["consensus_line_games", "Games with a consensus line"]],
    bench: { market: "Betting line", torvik: "Outside rating" },
    seasons: ["NCAA tournament log loss by season", rows, ((bt && bt.models) || []).map((m) => m.key).filter((k) => rows.some((s) => s[k] != null))],
  };
};
const viewMethod = (_, params) => page.viewMethod(params, show);

export { viewMethod };
