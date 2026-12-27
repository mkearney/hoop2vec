// Playoffs (NBA and WNBA): every team's chances of each step to the title, as one of the tabs on Teams, and the series
// once they start.

import { esc, isNum, fmt, pct, ord, slugify } from "./util.js";
import { LEAGUE, seasonLabel } from "./league.js";
import { get, teams, TEAMS, labHref } from "./data.js";
import { lead, gameList, whole, sheet, fold, fitSides } from "./parts.js";
import { keep, roomy } from "./shell.js";
import { teamTabs, teamRow, confPick, confAsked } from "./teams.js";
import { col, table, settle, sortBy, opened } from "./table.js";

// "Conference semifinals" is too long to head a column of percentages
const brief = (round) => round.replace(/^W?NBA /, "").replace("Conference ", "Conf ").replace("semifinals", "semis").replace("Semifinals", "Semis");
const reach = (round) => `Chance to reach the ${/NBA/.test(round) ? round : round.toLowerCase()}.`;
function columns(d, before) {
  const step = (i) => col(`r${i}`, i ? brief(d.rounds[i]) : "Playoffs", "%", 1, i ? reach(d.rounds[i]) : "Chance to make the playoffs.", { val: (t) => (before ? t.pre_round : t.p_round)[i] });
  const last = d.rounds.length - 1, middle = d.rounds.slice(1, last).map((_, i) => step(i + 1));
  const title = col("title", "Title", "%", 1, "Chance to win the title.", { val: (t) => (before ? t.pre_title : t.p_title) });
  const record = (label, tip) => col("w", label, 0, 1, tip, { val: (t) => t.w / Math.max(1, t.w + t.l), show: (t) => `${t.w}–${t.l}` });
  if (d.phase !== "regular") { const wl = record("W-L", "Wins and losses in the regular season."); return roomy.matches ? [wl, ...middle, step(last), title] : [...middle, step(last), title, wl]; }
  const wins = col("proj_w", "Wins", 0, 1, `Average final wins in ${d.n_sims.toLocaleString()} simulated seasons.`), range = col("w_lo", "Range", 0, 1, "Wins in the middle 80 percent of the simulated seasons.", { show: (t) => `${Math.round(t.w_lo)}–${Math.round(t.w_hi)}` });
  const now = record("Now", "Wins and losses so far.");
  const seeds = d.format.play_in ? [col("p_top6", "Top 6", "%", 1, "Chance of seeds 1 to 6, which go straight into the playoffs."), col("p_playin", "Play-in", "%", 0, "Chance of seeds 7 to 10, which go to the play-in.")] : [];
  // in the order of the season where there's room for it all, and on a phone with what matters most first
  return roomy.matches ? [now, wins, range, ...seeds, step(0), ...middle, step(last), title] : [wins, step(0), step(last), title, ...middle, ...seeds, range, now];
}

// a series reads like a game: how many each side has won, and the chance of the favorite, or of the winner beforehand
function seriesList(d) {
  const side = (name, pts) => ({ t: TEAMS[name], name, pts });
  const rounds = [...new Set(d.series.map((x) => x.round))].sort((x, y) => y - x);
  return `<div class="rounds">${rounds.map((r) => {
    const xs = d.series.filter((x) => x.round === r);
    return gameList([], [[`${esc(d.rounds[r - 1] || `Round ${r}`)} <small>best of ${xs[0].n}</small>`, xs.map((x) => {
      const p = 1 - (x.done && isNum(x.p_hi_pre) ? x.p_hi_pre : x.p_hi);
      return { id: `${r}-${slugify(x.hi)}`, href: labHref(x.lo, x.hi, -1, "ncaa"), a: side(x.lo, x.w_lo), b: side(x.hi, x.w_hi), home: "", p, spreads: [], state: x.done ? "post" : "in", won: x.done ? (x.w_hi > x.w_lo ? "b" : "a") : "" };
    })]]);
  }).join("")}</div>`;
}

const MODELS = { home_court: "Home-court team wins", blend: "Our model", net: "Matchup network", net_mmai: "Matchup network, core stats", linear: "Linear game model", kalman: "Dynamic rating", efficiency: "Adjusted efficiency", elo: "Elo" };
function method(d) {
  const f = d.format, bt = d.backtest, order = (n) => f.patterns[n].map((x) => (x ? "H" : "A")).join("");
  const models = bt && bt.models ? Object.keys(bt.models).sort((a, b) => bt.models[a].log_loss - bt.models[b].log_loss) : [];
  return fold("How the playoff odds work", `<p>${f.by_conference ? "Seeds come from each conference’s standings, with a play-in for seeds 7 to 10." : `The top ${f.direct} teams make the playoffs, regardless of conference.`} Series are best of ${[...new Set(f.rounds)].join(", ").replace(/, (\d+)$/, " or $1")}, with home court to the better seed. We play out the rest of the season ${d.n_sims.toLocaleString()} times.</p>
    <p>Each time, the game model gives every remaining game a winner. Team strength isn’t fixed. Each simulated season moves every team up or down by a random amount, sized by how much ratings have moved between this point of a season and its end. Early in the season that’s a lot. By April it’s small.</p>
    <p>Ties in the standings go to head-to-head record among the tied teams, then ${f.by_conference ? "conference record, then " : ""}a coin flip. The official rules have a few more steps, which rarely decide anything. Once the regular season ends, the official seeds replace the simulated ones.</p>
    <p>${f.play_in ? "The play-in is three single games. Seed 7 hosts seed 8, and the winner is the 7 seed. Seed 9 hosts seed 10, and the winner plays the loser of the first game for the 8 seed. " : ""}A series comes from two numbers: the better seed’s chance in a home game, and its chance on the road. The order of home games (${Object.keys(f.patterns).map((n) => `${order(n)} in a best of ${n}`).join(", ")}) turns those into the chance to win the series from any score.</p>
    ${models.length ? `<h3>${bt.n} playoff series, ${bt.seasons[0]} to ${bt.seasons[1]}</h3>
    ${sheet(["Model", "Log loss", "Brier", "Right"], models.map((k) => [esc(MODELS[k] || k), fmt(bt.models[k].log_loss, 3), fmt(bt.models[k].brier, 3), pct(bt.models[k].accuracy)]))}
    <p>Log loss and Brier score both grade the chances themselves, and lower is better. Right is how often the favorite won.</p>` : ""}`);
}

async function viewPlayoffs(args, params) {
  const [d] = await Promise.all([get("playoffs.json"), teams()]);
  const before = d.phase === "complete" && d.teams.some((t) => isNum(t.pre_title)), S = { conf: confAsked(params), ...opened(params) };
  const rows = d.teams.filter((t) => TEAMS[t.team] && (d.phase === "regular" || t.p_playoffs > 0));   // once the playoffs start, only the teams in them
  const chance = (t) => (before ? t.pre_title : t.p_title) || 0, won = rows.find((t) => t.team === d.champion);
  const html = () => `<h1 class="sr">Playoffs</h1>${teamTabs("playoffs", S.conf)}
    ${won ? lead(TEAMS[won.team], { tag: "h2", name: won.team, sub: `${esc(seasonLabel(d.season))} champions`, num: `${whole(chance(won))}%`, cap: `Our chance going in, ${ord(1 + rows.filter((t) => chance(t) > chance(won)).length)}` }) : ""}
    ${table({ id: "playoffs", all: rows, rows: rows.filter((t) => !S.conf || TEAMS[t.team].conf === S.conf), cols: columns(d, before), main: "title", state: S, first: confPick(S.conf), who: (t) => teamRow(TEAMS[t.team]) })}
    ${before ? `<p class="acc">These are the odds from before the playoffs.</p>` : ""}
    ${d.series.length ? `<section class="sec"><h2>Series</h2>${seriesList(d)}</section>` : ""}
    <section class="sec">${method(d)}</section>`;
  const set = (f) => (v) => { f(v); keep({ conf: S.conf, sort: S.sort, flip: S.flip }); return "glide"; };
  return { title: `${seasonLabel(d.season)} ${LEAGUE.toUpperCase()} playoffs`, html, after() { settle(); fitSides(); }, set: { conf: set((v) => { S.conf = v; }), sort: set((k) => sortBy(S, k, "title")) } };
}

export { viewPlayoffs };
