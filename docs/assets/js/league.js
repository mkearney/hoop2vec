// Which league this page is for (body[data-league]), and the words and constants that change with it.

import { $ } from "./util.js";

const app = $("#app");
const cache = {};
// league: the same app serves the men's and women's sites
const LEAGUE = document.body.dataset.league || "mens";
const IS_W = LEAGUE === "womens";                       // women's college
const IS_PRO = LEAGUE === "nba" || LEAGUE === "wnba";   // pro leagues: playoffs instead of a bracket, no prospects
const FEMALE = LEAGUE === "womens" || LEAGUE === "wnba";
const ESPN_ONLY = LEAGUE !== "mens";                    // every stat from ESPN box scores (no Torvik)
const LG = IS_PRO ? LEAGUE.toUpperCase() : "D-I";       // "an average D-I team" / "an average NBA team"
const PRO = FEMALE ? "WNBA" : "NBA";
const GAME_MIN = LEAGUE === "nba" ? 48 : 40;
const RATE_SRC = ESPN_ONLY ? "box scores" : "season stats";
// Column definitions, shown when you hover over or tap a column header (see "column headers" below). Plain language
// on purpose: the Method page and the code have the details. Player columns are keyed by their players.json field.
const PDEF = {
  value: `How well a player plays while on the floor. It's points per 100 possessions compared with an average ${LG} player, so 0 is average.`,
  impact: `How much a player has added to the team. It's how far the player's Value is above a typical backup's, times the share of the minutes played. Missed games count as zero.`,
  wpa: `Win probability added: how much the player moved the team's chance to win, added up over the season. +1.00 is one win more than an average ${LG} player would have added in the same minutes. It counts the plays the player makes and how the team does with the player on the floor, adjusted for teammates and opponents. Close games count most.`,
  wpa_g: `Win probability added in a full game: +10 lifts an even matchup from a 50 to a 60 percent chance to win. It's pulled toward average until a player has a lot of minutes.`,
  o: "The offense part of Value.", d: "The defense part of Value.",
  mpg: "Minutes per game, in games played.", ppg: "Points per game.", rpg: "Rebounds per game.", apg: "Assists per game.",
  spg: "Steals per game.", bpg: "Blocks per game.", tpg: "Turnovers per game.", tpm: "Threes made per game.", tpa: "Threes attempted per game.",
  usg: "Usage rate: the share of the team's plays that end with the player's shot, free throws, or turnover while on the floor.",
  ts: "True shooting percentage. It measures scoring efficiency and counts the extra point on threes and the points from free throws.",
  efg: "Effective field goal percentage. It's FG% with a made three counted as one and a half makes, since it's worth 50 percent more.",
  fg_pct: "Field goal percentage: the share of shots that go in. Free throws don't count.",
  tp_pct: "Three-point percentage.", ft_pct: "Free throw percentage.",
  ortg: "Offensive rating: points produced per 100 possessions the player ends.",
  ast_pct: "Assist rate: the share of teammates' baskets the player assisted while on the floor.",
  to_pct: "Turnover rate: the share of the player's plays that end in a turnover. Lower is better.",
  orb_pct: "Offensive rebound rate: the share of the team's misses the player grabs while on the floor.",
  drb_pct: "Defensive rebound rate: the share of opponents' misses the player grabs while on the floor.",
  stl_pct: "Steal rate: steals per 100 opponent possessions while on the floor.",
  blk_pct: "Block rate: the share of opponents' two-point shots the player blocks while on the floor.",
  avail: `Chance the player plays in the next game, from ${IS_W ? "recent missed games and hand-entered reports" : "injury reports and recent missed games"}.`,
  cls: IS_PRO ? "Years in the league. R is a rookie." : "Class: freshman, sophomore, junior, or senior.",
  ht: "Height.", pos: "Position.", role: "The player's role, from stats and height.",
  rec: "Recruiting score from 0 to 100, based on high school ranking. Higher is better.",
  g: "Games played.", gs: "Games started.",
  min_pct: `Percent of the available minutes played, counting missed games. 100 would be every minute of every game.`,
};
const TOPN = IS_PRO ? 8 : 25;
const seasonLabel = (x) => (LEAGUE === "wnba" ? String(x) : `${x - 1}–${String(x).slice(2)}`);
const ROUND_NAMES = ["Opening Round", "Round of 64", "Round of 32", "Sweet 16", "Elite 8", "Final Four", "Championship"];
const BLOCKS = [["offense", "Offense", "of"], ["defense", "Defense", "df"], ["roster", "Personnel", "ro"]];
// Every view has its own address under the league's folder: /mens/ (ratings), /mens/players/, /mens/team/duke/,
// /mens/player/duke/5106223/. The Pages build writes a real page at each fixed one (hoop2vec/site.py), and docs/404.html
// opens the app for the rest, so a refresh or a shared link lands on the same view.
const BASE = `/${LEAGUE}/`;
const href = (...parts) => {
  const p = parts.filter((x) => x !== null && x !== undefined && x !== "").join("/");
  return !p || p === "ratings" ? BASE : `${BASE}${p}/`;
};

export { app, cache, LEAGUE, IS_W, IS_PRO, ESPN_ONLY, LG, PRO, GAME_MIN, RATE_SRC, PDEF, TOPN, seasonLabel,
  ROUND_NAMES, BLOCKS, BASE, href };
