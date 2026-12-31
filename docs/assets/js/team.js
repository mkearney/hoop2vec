// A team's own page: its Power, every game of the season, the next one, and everything behind the rating.

import { $, esc, isNum, fmt, sgn, pct, ord, slugify, inTZ, dayKey, pctRank } from "./util.js";
import { app, IS_PRO, LG, GAME_MIN, TOPN, BLOCKS, PDEF, href } from "./league.js";
import { get, teams, TEAMS, style, STYLE, identities, leans, styleWords, inLine, labHref, playerHref, injury, injuryText } from "./data.js";
import { LIVE_ON } from "./live.js";
import { SB, sbTick } from "./scoreboard.js";
import { strip as court } from "./court.js";
import { FEW, teamShotChart } from "./shots.js";
import { teamVars, css, TRAIL, LINE } from "./colors.js";
import { ICON, lead, gameList, strip, words, hurt } from "./parts.js";
import { facts, beside, key, injuries, schedule, season, slate } from "./profile.js";
import { toGame, SPREADS } from "./games.js";
import { redraw, keep, showing } from "./shell.js";
import { col, table, settle, sortBy, opened, step } from "./table.js";

// ---------------------------------------------------------------- the two ends of the floor
// One strip of court for each part of the game. The ball rolls further for a better rank.
// [name, field, 1 if a higher number is better, what the number is]
const ENDS = {
  o: ["Offense", [["Scoring", "eff_o", 1, "Points scored per 100 possessions"], ["Three-point shooting", "tp_o", 1, "Three-point percentage"], ["Inside scoring", "twop_o", 1, "Two-point percentage"],
    ["Turnovers", "tov_o", -1, "Share of possessions that end in a turnover"], ["Offensive rebounding", "orb_o", 1, "Share of its own misses the team gets back"], ["Free throws", "ftr_o", 1, "Free throws taken per 100 shots"]]],
  d: ["Defense", [["Scoring", "eff_d", -1, "Points allowed per 100 possessions"], ["Three-point shooting", "tp_d", -1, "Opponents’ three-point percentage"], ["Inside scoring", "twop_d", -1, "Opponents’ two-point percentage"],
    ["Turnovers", "tov_d", 1, "Share of opponents’ possessions that end in a turnover"], ["Defensive rebounding", "orb_d", -1, "Share of their own misses opponents get back"], ["Free throws", "ftr_d", -1, "Opponents’ free throws per 100 shots"]]],
};
function end(t, side, chart) {
  const [title, rows] = ENDS[side], all = Object.values(TEAMS);
  const row = ([label, k, s, what]) => {
    const xs = all.map((x) => x[k]).filter(isNum), p = pctRank(xs, t[k]), at = 1 + xs.filter((v) => s * (v - t[k]) > 0).length;
    return strip(label, court(0, 1.5 + 91 * (s > 0 ? p : 1 - p)), ord(at), `${what}: ${fmt(t[k])}, ${ord(at)} of ${xs.length}.`);
  };
  const shots = chart ? teamShotChart(chart.shots[side] || [], String(chart.lg.season), chart.mode, chart.lg, side === "d", 0) : "";
  return `<section class="sec"><div class="hd"><h2>${title}</h2>${chart && side === "o" ? words("chart", [["loc", "Shots"], ["zones", "Zones"]], chart.mode) : ""}</div>
    ${chart ? shots + key("Better than average", "Worse", shots.includes(FEW) && "Too few to say") : ""}
    <div class="strips wood" style="${css(teamVars(t, TRAIL))}">${rows.filter(([, k]) => isNum(t[k])).map(row).join("")}</div></section>`;
}

// ---------------------------------------------------------------- the roster
const stat = (k, label, d, up, more) => col(k, label, d, up, PDEF[{ inches: "ht" }[k] || k], more), CLASS = { R: 1, Fr: 1, So: 2, Jr: 3, Sr: 4 };   // R is a rookie
const ROSTER = [stat("mpg", "Min", 1, 1), stat("value", "Value", 1, 1, { sign: true }), stat("o", "Off", 1, 1, { sign: true }), stat("d", "Def", 1, 1, { sign: true }), stat("avail", "Plays", "%", 0),
  stat("cls", IS_PRO ? "Years" : "Class", 0, 0, { val: (p) => (p.cls ? CLASS[p.cls] || Number(p.cls) : null), show: (p) => esc(p.cls) }), stat("inches", "Height", 1, 0, { show: (p) => `${Math.floor(Math.round(p.inches) / 12)}'${Math.round(p.inches) % 12}"` })];

// ---------------------------------------------------------------- the page
const dateOf = (day, more) => new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", ...more });
// "Mon, Dec 28, 7:30 PM", or just the day while the time isn't set
const tipOff = (g) => (g.start ? `${inTZ(new Date(g.start), { weekday: "short", month: "short", day: "numeric" })}, ${inTZ(new Date(g.start), { hour: "numeric", minute: "2-digit" })}` : dateOf(g.raw.date, { weekday: "short" }));
const FULL = { E: "East", W: "West" }, NEAR = 5;   // how many games the schedule shows on each side of today

async function viewTeam([slug], params) {
  const T = await teams(), t = Object.values(T).find((x) => slugify(x.team) === slug);
  if (!t) return { title: "Team not found", html: () => `<h1 class="sr">Team not found</h1><p class="none">There’s no team at this address. <a class="link" href="${href("ratings")}">All teams</a></p>` };
  const [d, games, odds, lg] = await Promise.all([get(`teams/${slug}.json`), get("games.json", true), IS_PRO ? get("playoffs.json", true) : null, get("shots_league.json", true)]);
  const name = t.team, all = Object.values(T);
  const S = { chart: params.get("chart") === "zones" ? "zones" : "loc", all: params.get("games") === "all", ...opened(params) };

  // the next game, or the one that's on: the Games page's own record of it when it has one, since that knows when it starts
  const next = () => {
    const near = ((games && games.upcoming) || []).filter((x) => x.team_a === name || x.team_b === name).map(toGame).find((g) => g.state !== "post");
    const far = near ? null : d.schedule.find((g) => !g.played && g.date >= dayKey(new Date()));
    return near || (far ? toGame({ ...far, team_a: name, team_b: far.opp, p_a: far.p }) : null);
  };
  // a pro team's chances, until someone wins the title
  const run = odds && !odds.champion && odds.teams.find((x) => x.team === name), by = step(t);
  const chart = d.shots && lg && lg.seasons[String(lg.season)] ? { shots: d.shots, lg } : null;
  // The styles are in a file with every team's, so they land after the page is up, in lines that are there for them.
  const styles = Promise.all([identities(Number(params.get("season")) || 0), style()]).then(([ids]) => (ids && STYLE && t.espn_id ? ids.byId[String(t.espn_id)] : null)).catch(() => null);
  let card;
  const about = () => facts([["Offense", fmt(t.eff_o), ord(t.eff_o_rank), "Points scored per 100 possessions against an average defense."], ["Defense", fmt(t.eff_d), ord(t.eff_d_rank), "Points allowed per 100 possessions against an average offense. Lower is better."],
    ["Tempo", fmt(t.adjt), ord(t.adjt_rank), `Possessions per ${GAME_MIN} minutes against an average opponent.`], ["Schedule", sgn(t.sos), ord(t.sos_rank), "The average Power of the opponents faced so far. 1st is the hardest."], ["Roster", sgn(t.roster), ord(t.roster_rank), "Strength from the players alone: each player’s Value times the player’s share of minutes, added up. Points per 100 possessions."],
    ["Injuries", Math.abs(t.injury_pts || 0) < 0.1 ? "No change" : sgn(t.injury_pts), "", "Points the next game’s forecast gains or loses from who’s expected to play, compared with recent games."],
    run && ["Projected wins", Math.round(run.proj_w), "", "The wins we expect by the end of the season."], run && ["Playoffs", pct(run.p_round[0]), "", "Chance to make the playoffs."], run && ["Title", pct(run.p_title), "", `Chance to win the ${LG} title.`],
    [`Beats a top-${TOPN} team`, pct(t.win_vs_top25), "", `Chance to beat an average top ${TOPN} team on a neutral floor.`],
    ...(card === null ? [] : BLOCKS.map(([b, label]) => { const xs = card ? leans(b, card.blocks[b].pct) : []; return [`${b === "roster" ? "Roster" : label} style`, card ? esc(inLine(styleWords(b, xs))) : "", "", xs.map(([i]) => STYLE.blocks[b].factors[i].desc).join(" ")]; }))]);
  styles.then((c) => { card = c; const el = showing(page) && $(".facts", app); if (el) el.outerHTML = about(); });

  const fixture = (g, i) => {
    const o = T[g.opp], type = g.type === "post" ? "ncaa" : g.type === "conftourney" && !IS_PRO ? "conf" : "reg", won = g.played ? g.pts > g.opp_pts : null;
    return { id: g.id || i, when: dateOf(g.date), away: g.loc < 0, t: o, name: g.opp, note: o ? `#${o.rank}` : "", won, p: g.p, res: g.played ? `${won ? "W" : "L"} ${g.pts}–${g.opp_pts}` : isNum(g.margin) ? sgn(-g.margin) : "",
      href: g.played && LIVE_ON && g.id ? href("game", g.id) : !o ? "" : g.played ? href("team", o.slug) : labHref(name, g.opp, g.loc, type) };
  };
  const list = d.schedule.map(fixture), left = list.filter((g) => g.won === null), done = list.filter((g) => g.won !== null).reverse();
  const hurting = d.roster.filter((p) => p.status).map((p) => { const x = injury(p); return { name: p.player, href: p.pid ? playerHref(name, p.pid) : "", maybe: x.maybe, kind: x.kind, what: x.part, back: x.back >= dayKey(new Date()) ? `Back around ${dateOf(x.back)}` : "", note: x.note }; });
  const html = () => {
    const g = next(), few = S.all ? list.length : NEAR, wide = beside();
    const roster = `<section class="sec"><div class="hd"><h2>Players</h2><a href="${href("players")}?team=${encodeURIComponent(name)}">All player stats ${ICON.right}</a></div>
        ${table({ id: "roster", rows: d.roster, cols: ROSTER, main: "value", state: S, least: 136, have: wide || undefined, first: `<b>${d.roster.length} players</b>`, who: (p) => ({ id: `p-${p.pid || p.player}`, href: p.pid ? playerHref(name, p.pid) : "", team: t, bare: true, name: p.player, mark: p.status ? hurt(injury(p).maybe, injuryText(p)) : "" }) })}</section>`;
    const games = `<section class="sec" style="${css(teamVars(t))}"><h2>Schedule</h2>${schedule([["Upcoming", "Spread", left.slice(0, few)], ["Results", "Score", done.slice(0, few)]])}
        ${list.length > left.slice(0, NEAR).length + done.slice(0, NEAR).length ? `<button class="then" data-set="all" data-v="${S.all ? "" : 1}">${S.all ? "Fewer games" : `All ${list.length} games`}</button>` : ""}</section>`;
    const line = d.history.length > 1 ? `<section class="sec"><h2>Through the season</h2><div class="run" style="${css(teamVars(t, LINE))}"></div></section>` : "";
    return `<div class="open"><div>${lead(t, { name, sub: esc([IS_PRO ? t.location : "", `${t.wins}–${t.losses}`, FULL[t.conf] || t.conf].filter(Boolean).join(", ")), num: sgn(t.power), cap: `Power, ${ord(t.rank)} of ${all.length}${by ? `, ${by > 0 ? "up" : "down"} ${Math.abs(by)} today` : ""}` })}
        ${about()}</div>
      <div><div class="slate" style="${css(teamVars(t, TRAIL))}"></div>
        ${g ? `<section class="sec"><div class="hd"><h2>${g.state === "in" ? "On now" : "Next"}</h2><a href="${href("matchup")}?a=${encodeURIComponent(name)}">Other matchups ${ICON.right}</a></div>${gameList(SPREADS, [[tipOff(g), [g]]])}</section>` : ""}${wide ? "" : injuries(hurting)}</div></div>
      <div class="both${wide ? " ends" : ""}">${end(t, "o", chart && { ...chart, mode: S.chart })}${end(t, "d", chart && { ...chart, mode: S.chart })}</div>
      ${wide ? `<div class="beside"><div>${roster}${line}</div><div>${injuries(hurting)}${games}</div></div>` : `${roster}<div class="both">${games}${line}</div>`}`;
  };
  // every game of the season, drawn at the top
  const every = d.schedule.map((g) => ({ when: dateOf(g.date), t: T[g.opp], name: g.opp, at: g.loc < 0 ? "at" : "vs", done: g.played, v: g.played ? g.pts - g.opp_pts : g.margin, score: g.played ? `${g.pts > g.opp_pts ? "Won" : "Lost"} ${g.pts}–${g.opp_pts}` : "", p: g.p, m: g.margin }));
  const starts = d.schedule.map((g, i) => [i, g.date.slice(0, 7), dateOf(g.date, { day: undefined })]).filter(([i, m], j, xs) => !j || m !== xs[j - 1][1]).map(([i, , m]) => [i, m]);
  // Power is the line that matters, and it's been saved every day since December 2026. Net, for the whole season, runs under it.
  const days = d.history.filter((h) => isNum(h.adjem) || isNum(h.power)), months = days.map((h, i) => [i, h.date.slice(0, 7), dateOf(h.date, { day: undefined })]).filter(([i, m], j, xs) => !j || m !== xs[j - 1][1]);
  const ticks = months.filter(([i], j) => !j || j === months.length - 1 || i - months[j - 1][0] > days.length / 12).map(([i, , m]) => [i, m]);
  const after = () => { settle(); slate($(".slate"), every, starts); season($(".run"), { names: ["Power", "Net"], rows: days.map((h, i) => ({ when: dateOf(h.date), v: i === days.length - 1 ? [t.power, t.adjem] : [h.power, h.adjem], rank: [h.power_rank, h.rank] })), ticks }); };
  const own = () => keep({ season: params.get("season"), chart: S.chart === "zones" ? "zones" : "", games: S.all ? "all" : "", sort: S.sort, flip: S.flip });
  const page = { title: name, html, after, set: { chart(v) { S.chart = v; own(); return ""; }, all(v) { S.all = !!v; own(); return ""; }, sort(k) { sortBy(S, k, "value"); own(); return "glide"; } } };
  // while the next game is on, its score comes from the scoreboard
  if (LIVE_ON) {
    const score = () => { const g = next(); return g ? [g.state, g.a.pts, g.b.pts, g.clock].join() : ""; };
    let was = score();
    const news = () => { const now = score(); if (now !== was) { was = now; redraw(); } };
    SB.subs.add(news); page.leave = () => SB.subs.delete(news);
    if (Date.now() - SB.at > 25000) sbTick();
  }
  return page;
}

export { viewTeam };
