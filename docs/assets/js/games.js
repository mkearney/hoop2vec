// Games: the day's games with our forecasts, live scores, and results.

import { isNum, inTZ, dayKey, boardDay, ord } from "./util.js";
import { LEAGUE, IS_PRO, href } from "./league.js";
import { get, teams, TEAMS, labHref } from "./data.js";
import { LIVE_ON, REG, HALVES, isOT, aIsHome } from "./live.js";
import { SB, boardWP, boardFor, sbTick } from "./scoreboard.js";
import { board } from "./board.js";
import { pick, OURS } from "./parts.js";
import { keep, wide, redraw, showing, isHere } from "./shell.js";
import { loadModel } from "./model.js";

// ---------------------------------------------------------------- one game, in the shape the lists use
// the clock as briefly as it reads: "3rd 4:12", "Half", "End 3rd", "OT 1:20"
const period = (q) => (isOT(q) ? (q === REG + 1 ? "OT" : `${q - REG}OT`) : `${ord(q)}${HALVES ? " half" : ""}`);
const clockOf = (b) => (/HALFTIME/.test(b.name || "") ? "Half" : `${/END_PERIOD/.test(b.name || "") ? "End " : ""}${period(b.q).replace(" half", "")}${/END_PERIOD/.test(b.name || "") ? "" : ` ${b.disp || ""}`}`);
// x is a record of games.json. Its team_a is the visitor unless loc is 1. A game that's on, or just over, takes its
// score from the scoreboard.
function toGame(x) {
  const flip = x.loc > 0, sb = LIVE_ON ? boardFor(x) : null;
  const state = x.final || (sb && sb.state === "post") ? "post" : sb && sb.state === "in" ? "in" : "pre";
  const aHome = sb ? aIsHome(x, sb.home.id) : flip;   // is team_a the scoreboard's home team
  const m = isNum(x.margin) ? x.margin : x.pred_margin;
  const w = state === "in" ? boardWP(sb, isNum(m) ? (aHome ? m : -m) : 0) : null, now = isNum(w) ? (aHome ? w : 1 - w) : x.p_a;
  const fromBoard = state !== "pre" && !x.final;
  const seen = fromBoard ? (aHome ? [sb.home, sb.away] : [sb.away, sb.home]) : [null, null];
  const made = x.final ? [] : [x.pts_a, x.pts_b].filter(isNum).map(Math.round);
  const g = { id: x.id || `${x.date}|${x.team_a}|${x.team_b}`, start: x.start, state, home: x.loc === 0 ? "" : "b", raw: x,
    p: flip ? 1 - now : now, spreads: [isNum(m) ? (flip ? -m : m) : null], made: (flip ? made.reverse() : made).join("–"), tag: x.loc === 0 && x.city ? x.city : "" };
  const mid = sb && /HALFTIME|END_PERIOD/.test(sb.name || "");
  const sides = [[x.team_a, seen[0] ? seen[0].score : x.pts_a, seen[0]], [x.team_b, seen[1] ? seen[1].score : x.pts_b, seen[1]]].map(([name, pts, s]) => {
    const t = TEAMS[name];
    return { t: t || { team: name, rank: 999 }, name, pts: isNum(pts) ? Math.round(pts) : "", note: t ? `#${t.rank}` : "", has: state === "in" && !mid && s && sb.poss === s.id };
  });
  [g.a, g.b] = flip ? sides.reverse() : sides;
  if (state === "post") g.won = g.a.pts > g.b.pts ? "a" : "b";
  if (state === "in") g.clock = clockOf(sb);
  const id = LIVE_ON ? x.id || (sb && sb.id) : null;
  g.href = state !== "pre" ? (id ? href("game", id) : "") : labHref(g.a.name, g.b.name, x.loc === 0 ? 0 : -1);
  return g;
}

// ---------------------------------------------------------------- the page
// college picks: games with a top-25 team, or one conference's. They stick between visits, and the address has them too.
const KEY = `hoop2vec-games-${LEAGUE}`, S = { top: true, conf: "", day: "" };
try { const v = JSON.parse(localStorage.getItem(KEY) || "{}"); if (typeof v.top === "boolean") S.top = v.top; if (typeof v.conf === "string") S.conf = v.conf; } catch (e) { /* storage blocked */ }
const save = () => { try { localStorage.setItem(KEY, JSON.stringify({ top: S.top, conf: S.conf })); } catch (e) { /* ignore */ } };
const gameDay = (x) => (x.start && !isNaN(new Date(x.start)) ? dayKey(new Date(x.start)) : x.date);   // the day it tips off, where the reader is
const clockTime = (iso) => { const d = new Date(iso); return iso && !isNaN(d) ? inTZ(d, { hour: "numeric", minute: "2-digit" }) : "Time not set"; };
const tip = (x) => { const t = x.start ? Date.parse(x.start) : NaN; return isNaN(t) ? Infinity : t; };
const SPREADS = [["Spread", OURS]];

// What a forecast is made of, for the columns on a computer. A phone never needs that code.
let parts;
const loadParts = () => Promise.all([import("./matchup.js"), loadModel()]).then(([m]) => { parts = m.gameParts; }, () => {});

// aside: the list that stays open beside a game (shell.js). It leaves the address alone.
async function viewGames(args, params, aside = false) {
  const [d] = await Promise.all([get("games.json"), teams(), wide.matches && !aside ? loadParts() : null]);
  const same = (x) => `${x.date}|${x.team_a}|${x.team_b}`, today = boardDay(), rk = (n) => (TEAMS[n] || {}).rank || 999, conf = (n) => (TEAMS[n] || {}).conf;
  const over = d.recent.map((x) => ({ ...x, final: true })), done = new Set(over.map(same)), byDay = {};
  // upcoming still holds last night's late games until the day rolls over at 4 a.m.
  for (const x of [...over, ...d.upcoming.filter((x) => !done.has(same(x)) && gameDay(x) >= today)]) (byDay[gameDay(x)] ||= []).push(x);
  const days = Object.keys(byDay).sort(), top = Object.keys(TEAMS).length > 100 ? 25 : 10;
  const confs = [...new Set(Object.values(TEAMS).map((t) => t.conf).filter(Boolean))].sort();
  if (!aside && (params.has("show") || params.has("conf"))) { S.conf = params.get("conf") || ""; S.top = !S.conf && params.get("show") !== "all"; }
  if (S.conf && !confs.includes(S.conf)) S.conf = "";
  const fits = (x) => IS_PRO || ((!S.conf || conf(x.team_a) === S.conf || conf(x.team_b) === S.conf) && (!S.top || rk(x.team_a) <= top || rk(x.team_b) <= top || !!x.id));
  // the page opens on the first day from today on with a game to show
  const usual = () => { const ahead = days.filter((x) => x >= today); return ahead.find((x) => byDay[x].some(fits)) || ahead[0] || days[days.length - 1] || ""; };
  const has = (day) => (byDay[day] || []).some((x) => { const to = toGame(x).href; return to && isHere(to); });   // the game the list is beside
  S.day = aside ? [S.day, ...days].find(has) || usual() : days.includes(params.get("day")) ? params.get("day") : usual();
  const saved = () => { save(); if (!aside) keep({ day: S.day === usual() ? "" : S.day, show: S.top || S.conf ? "" : "all", conf: S.conf }); };
  const near = (by) => dayKey(new Date(Date.parse(today + "T12:00:00") + by * 864e5)), names = { [today]: "Today", [near(1)]: "Tomorrow", [near(-1)]: "Yesterday" };
  const name = (day) => {
    if (names[day]) return names[day];
    const x = new Date(day + "T12:00:00"), far = Math.abs(x - Date.now()) > 6.5 * 864e5;
    return `${x.toLocaleDateString(undefined, far ? { month: "short" } : { weekday: "short" })} ${x.getDate()}`;
  };
  const rank = (g) => g.a.t.rank + g.b.t.rank;
  const page = board(() => {
    if (wide.matches && !aside && !parts) loadParts().then(() => { if (parts && showing(page)) redraw(); });   // a tablet that was turned on its side
    const all = byDay[S.day] || [], before = days[days.indexOf(S.day) - 1];
    const games = all.filter(fits).map(toGame).sort((x, y) => tip(x) - tip(y) || rank(x) - rank(y));
    return {
      title: "Games", periods: days.map((day) => ({ key: day, label: name(day), games: day === S.day ? games : [] })), cur: S.day, pick: (v) => { S.day = v; saved(); },
      spreads: SPREADS, group: (g) => clockTime(g.start),
      filters: IS_PRO ? "" : pick("show", [["1", `Top ${top}`], ["0", "All games"]], S.top ? "1" : "0", "Which games") + pick("conf", [["", "All conferences"], ...confs.map((c) => [c, c])], S.conf, "Conference"),
      set: { show(v) { S.top = v === "1"; if (S.top) S.conf = ""; saved(); }, conf(v) { S.conf = v; if (v) S.top = false; saved(); } },   // a conference means all its games
      earlier: before && S.day >= today ? { key: before, label: `${names[before] === "Yesterday" ? "Yesterday’s" : name(before)} results`, games: () => byDay[before].filter(fits).map(toGame) } : null,
      empty: `<p class="none">${all.length ? `No games for these picks. <button class="link" data-set="show" data-v="0">Show all ${all.length}</button>` : "No games scheduled."}</p>`,
      parts,
    };
  }, aside);
  if (LIVE_ON) {
    SB.subs.add(page.news);
    if (Date.now() - SB.at > 25000) sbTick();
  }
  page.leave = () => SB.subs.delete(page.news);
  return page;
}

export { viewGames, toGame, SPREADS };
