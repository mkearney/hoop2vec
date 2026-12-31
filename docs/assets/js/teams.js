// Teams: every team and its numbers, with a tab for each set of columns. The address and the data call this page
// "ratings".

import { $, esc } from "./util.js";
import { IS_PRO, LG, GAME_MIN, href } from "./league.js";
import { teams, RATINGS, STYLE, style, styleWords } from "./data.js";
import { ICON, tabs, pick, say } from "./parts.js";
import { keep, redraw, drawSide, showing } from "./shell.js";
import { col, table, settle, sortBy, opened, moved } from "./table.js";

// ---------------------------------------------------------------- the columns
const inches = (v) => `${Math.floor(Math.round(v) / 12)}'${Math.round(v) % 12}"`;
const record = col("wins", "W-L", 0, 1, "Wins and losses.", { val: (t) => t.wins / Math.max(1, t.wins + t.losses), show: (t) => `${t.wins}–${t.losses}` });
const power = col("power", "Power", 1, 1, `How many points per 100 possessions this team would beat an average ${LG} team by on a neutral floor. 0 is average.`, { sign: true });
const roster = col("roster", "Roster", 1, 1, "Strength from the players alone: each player’s Value times the player’s share of minutes, added up. Points per 100 possessions.", { sign: true });
const off = col("eff_o", "Off", 1, 1, "Points scored per 100 possessions against an average defense."), def = col("eff_d", "Def", 1, -1, "Points allowed per 100 possessions against an average offense. Lower is better.");
// the strongest of a team's styles, with the next one in a tip
const kind = (k, block, label, tip) => {
  const words = (t) => (STYLE && t.leans && t.leans[k] ? styleWords(block, t.leans[k]) : []);
  return col(k, label, "word", 0, tip, { val: (t) => words(t)[0], show: (t) => { const [first, next] = words(t); return `<span${say(next && `Also: ${next}`)}>${esc(first)}</span>`; } });
};
const VIEWS = {
  ratings: { label: "Ratings", main: "power", cols: [record, off, def, power,
    col("adjem", "Net", 1, 1, "Off minus Def: how many points per 100 possessions this team would beat an average team by.", { sign: true }),
    col("adjt", "Tempo", 1, 0, `Possessions per ${GAME_MIN} minutes against an average opponent.`),
    col("sos", "Schedule", 1, 1, `Strength of schedule: the average Power of the opponents faced. 0 is an average ${LG} schedule.`, { sign: true }), roster,
    col("injury_pts", "Injuries", 1, 1, "Points the next game’s forecast gains or loses from who’s expected to play, compared with recent games. A minus means a regular is likely out.", { sign: true }),
    col("k_em", "Dynamic", 1, 1, "A rating that updates after every game and starts each season from the roster. Offense minus defense, in points per 100 possessions.", { sign: true })] },
  offense: { label: "Offense", main: "eff_o", cols: [
    col("efg_o", "eFG%", 1, 1, "Effective field goal percentage: shooting accuracy, with a made three counted as one and a half makes."),
    col("tov_o", "TO%", 1, -1, "Turnover rate: the share of possessions that end in a turnover. Lower is better."),
    col("orb_o", "OR%", 1, 1, "Offensive rebound rate: the share of its own misses the team gets back."), off,
    col("ftr_o", "FT rate", 1, 1, "Free throws taken per 100 shots from the field."), col("tpar_o", "3PA%", 1, 0, "Share of shots taken from three."),
    col("tp_o", "3P%", 1, 1, "Three-point percentage."), col("twop_o", "2P%", 1, 1, "Two-point percentage."), col("ast_o", "Ast%", 1, 1, "Share of made baskets that came off an assist.")] },
  defense: { label: "Defense", main: "eff_d", cols: [
    col("efg_d", "eFG%", 1, -1, "Opponents’ effective field goal percentage, with a made three counted as one and a half makes. Lower is better."),
    col("tov_d", "TO%", 1, 1, "Share of opponents’ possessions that end in a turnover. Higher is better."),
    col("orb_d", "OR%", 1, -1, "Share of their own misses that opponents get back. Lower is better."), def,
    col("ftr_d", "FT rate", 1, -1, "Opponents’ free throws per 100 shots from the field. Lower is better."), col("tpar_d", "3PA%", 1, 0, "Share of opponents’ shots taken from three."),
    col("tp_d", "3P%", 1, -1, "Opponents’ three-point percentage."), col("twop_d", "2P%", 1, -1, "Opponents’ two-point percentage."),
    col("blk_d", "Blk%", 1, 1, "Block rate: the share of opponents’ two-point shots the team blocks."), col("stl_d", "Stl%", 1, 1, "Steal rate: steals per 100 opponent possessions.")] },
  roster: { label: "Roster", main: "roster", cols: [
    col("star", "Best", 1, 1, "Value of the team’s best regular, a player who’s on the floor for at least a quarter of the game.", { sign: true }),
    col("height", "Height", 1, 1, "Average height, weighted by minutes.", { show: (t) => inches(t.height) }),
    col("experience", IS_PRO ? "Years" : "Class", 1, 1, IS_PRO ? "Average years in the league, weighted by minutes." : "Average class, weighted by minutes: 1 is all freshmen and 4 is all seniors."), roster,
    col("continuity", "Back", "%", 1, "Share of minutes played by players who were on the team last season."),
    col("bench", "Bench", "%", 0, "Share of minutes that go to players outside the top five."),
    col("elo", "Elo", 0, 1, "Elo rating: it rises with wins and falls with losses, more when the result is a surprise."),
    col("form", "Form", 1, 1, "Last five games: how much better or worse the team played than its ratings expected, in points per 100 possessions.", { sign: true })] },
  identity: { label: "Styles", main: "power", cols: [
    kind("o", "offense", "Offense", "What stands out most about how this team scores."),
    kind("d", "defense", "Defense", "What stands out most about what this team allows."), power,
    kind("r", "roster", "Roster", "What stands out most about how the roster is built.")] },
};
if (!IS_PRO) Object.values(VIEWS).forEach((v) => v.cols.unshift(col("conf", "Conf", "word", 0, "Conference.", { wide: true })));

// ---------------------------------------------------------------- the page
// Playoffs has an address of its own, so its tab is a link, and from there the other tabs are too. The conference comes along.
const ORDER = ["ratings", "offense", "defense", ...(IS_PRO ? ["playoffs"] : []), "roster", "identity"];
const teamTabs = (cur, conf, order = ORDER) => tabs("view", order.map((v) => {
  if (v !== "playoffs" && cur !== "playoffs") return [v, VIEWS[v].label];
  const q = String(new URLSearchParams([["view", v], ["conf", conf]].filter(([k, x]) => x && !(k === "view" && (x === "ratings" || x === "playoffs")))));
  return [v, v === "playoffs" ? "Playoffs" : VIEWS[v].label, (v === "playoffs" ? href(v) : href()) + (q ? `?${q}` : "")];
}), cur);
// the conference menu over the names
const FULL = { E: "East", W: "West" }, confs = () => [...new Set(RATINGS.teams.map((t) => t.conf).filter(Boolean))].sort();
const confPick = (cur) => pick("conf", [["", "All teams"], ...confs().map((c) => [c, FULL[c] || c])], cur, "Conference");
const confAsked = (params) => (confs().includes(params.get("conf")) ? params.get("conf") : "");
const teamRow = (t) => ({ id: t.slug, href: href("team", t.slug), team: t, name: t.team });

// aside: the list that stays open beside a team (shell.js). It has the phone's columns, and leaves the address alone.
async function viewTeams(args, params, aside = false) {
  await teams();
  const names = style();   // of the styles, which only the Identity tab shows
  const S = { view: VIEWS[params.get("view")] ? params.get("view") : "ratings", conf: confAsked(params), ...opened(params) };
  if (S.view === "identity") await names; else names.then(() => { if (S.view === "identity" && showing(page)) (aside ? drawSide : redraw)(); });
  const html = () => {
    const V = VIEWS[S.view], byPower = V.main === "power";
    return `${aside ? "" : `<h1 class="sr">Teams</h1>`}${teamTabs(S.view, S.conf, aside ? ORDER.filter((v) => VIEWS[v]) : ORDER)}
      ${table({ id: S.view, ...(aside && { slim: true, have: $("#side").clientWidth }), all: RATINGS.teams, rows: RATINGS.teams.filter((t) => !S.conf || t.conf === S.conf), cols: V.cols, main: V.main, state: S, first: confPick(S.conf), who: teamRow, rank: byPower ? (t) => t.rank : null, under: byPower ? moved("yesterday", RATINGS.teams.length) : null })}
      ${S.view === "identity" ? `<a class="then" href="${href("styles")}">What each style means${ICON.right}</a>` : ""}`;
  };
  const set = (f, how = "glide") => (v) => { f(v); if (!aside) keep({ view: S.view === "ratings" ? "" : S.view, conf: S.conf, sort: S.sort, flip: S.flip }); return how; };
  const page = { title: "Teams", html, after: () => settle(aside ? $("#side") : undefined), set: { conf: set((v) => { S.conf = v; }), sort: set((k) => sortBy(S, k, VIEWS[S.view].main)), view: set((v) => { S.view = v; S.sort = ""; S.flip = false; }, "fade") } };
  return page;
}

export { viewTeams, teamTabs, teamRow, confPick, confAsked };
