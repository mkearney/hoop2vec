// Games: the day's games with our forecasts, live scores, and results.

import { esc, isNum, fmt, inTZ, timeFmt, dayKey, gameDay, boardDay, ord } from "../js/util.js";
import { LEAGUE, IS_PRO, href } from "../js/league.js";
import { get, teams, TEAMS, labHref } from "../js/data.js";
import { LIVE_ON, REG, HALVES, isOT, liveModel, aIsHome } from "../js/live.js";
import { SB, boardWP, boardFor, sbTick } from "../js/scoreboard.js";
import { board } from "./board.js";
import { pick, spread, whole } from "./parts.js";
import { gamePanel } from "./matchup.js";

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
  const g = { id: x.id || `${x.date}|${x.team_a}|${x.team_b}`, start: x.start, state, home: x.loc === 0 ? "" : "b", raw: x,
    p: flip ? 1 - now : now, pre: flip ? 1 - x.p_a : x.p_a, m: isNum(m) ? (flip ? -m : m) : null, tag: x.loc === 0 && x.city ? x.city : "" };
  const mid = sb && /HALFTIME|END_PERIOD/.test(sb.name || "");
  const sides = [[x.team_a, seen[0] ? seen[0].score : x.pts_a, seen[0]], [x.team_b, seen[1] ? seen[1].score : x.pts_b, seen[1]]].map(([name, pts, s]) => {
    const t = TEAMS[name];
    return { t: t || { team: name, rank: 999 }, name, pts: isNum(pts) ? Math.round(pts) : "", note: t ? `#${t.rank}` : "", has: state === "in" && !mid && s && sb.poss === s.id };
  });
  [g.a, g.b] = flip ? sides.reverse() : sides;
  if (state === "post") g.won = g.a.pts > g.b.pts ? "a" : "b";
  if (state === "in") g.clock = clockOf(sb);
  // a live game's clock sits where the spread was
  const second = (k) => (state === "in" ? (k === "a" ? `<span class="clock">${esc(g.clock)}</span>` : "") : isNum(g.m) && (g.pre >= 0.5) === (k === "a") ? spread(g.m) : "");
  g.a.cells = [g.a.pts, second("a")]; g.b.cells = [g.b.pts, second("b")];
  const id = LIVE_ON ? x.id || (sb && sb.id) : null;
  g.href = state !== "pre" ? (id ? href("game", id) : "") : labHref(g.a.name, g.b.name, x.loc === 0 ? 0 : -1);
  return g;
}

// ---------------------------------------------------------------- the page
// college picks: games with a top-25 team, or one conference's. They stick between visits.
const KEY = `hoop2vec-games-${LEAGUE}`, S = { top: true, conf: "", day: "" };
try { const v = JSON.parse(localStorage.getItem(KEY) || "{}"); if (typeof v.top === "boolean") S.top = v.top; if (typeof v.conf === "string") S.conf = v.conf; } catch (e) { /* storage blocked */ }
const save = () => { try { localStorage.setItem(KEY, JSON.stringify({ top: S.top, conf: S.conf })); } catch (e) { /* ignore */ } };
const clockTime = (iso) => { const d = new Date(iso); return iso && !isNaN(d) ? inTZ(d, { hour: "numeric", minute: "2-digit" }) : "Time not set"; };
const tip = (x) => { const t = x.start ? Date.parse(x.start) : NaN; return isNaN(t) ? Infinity : t; };
const short = (x) => esc(x.t.abbr || x.name);

async function viewGames() {
  const [d] = await Promise.all([get("games.json"), teams(), LIVE_ON ? liveModel() : null]);
  const same = (x) => `${x.date}|${x.team_a}|${x.team_b}`, today = boardDay(), rk = (n) => (TEAMS[n] || {}).rank || 999, conf = (n) => (TEAMS[n] || {}).conf;
  const over = d.recent.map((x) => ({ ...x, final: true })), done = new Set(over.map(same)), byDay = {};
  // upcoming still holds last night's late games until the day rolls over at 4 a.m.
  for (const x of [...over, ...d.upcoming.filter((x) => !done.has(same(x)) && gameDay(x) >= today)]) (byDay[gameDay(x)] ||= []).push(x);
  const days = Object.keys(byDay).sort(), top = Object.keys(TEAMS).length > 100 ? 25 : 10;
  const confs = [...new Set(Object.values(TEAMS).map((t) => t.conf).filter(Boolean))].sort();
  if (S.conf && !confs.includes(S.conf)) S.conf = "";
  if (!days.includes(S.day)) S.day = days.includes(today) ? today : days.find((x) => x > today) || days[days.length - 1] || "";
  const near = (by) => dayKey(new Date(Date.parse(today + "T12:00:00") + by * 864e5)), names = { [today]: "Today", [near(1)]: "Tomorrow", [near(-1)]: "Yesterday" };
  const name = (day) => {
    if (names[day]) return names[day];
    const x = new Date(day + "T12:00:00"), far = Math.abs(x - Date.now()) > 6.5 * 864e5;
    return `${x.toLocaleDateString(undefined, far ? { month: "short" } : { weekday: "short" })} ${x.getDate()}`;
  };
  const keep = (x) => IS_PRO || ((!S.conf || conf(x.team_a) === S.conf || conf(x.team_b) === S.conf) && (!S.top || rk(x.team_a) <= top || rk(x.team_b) <= top || !!x.id));
  const rank = (g) => g.a.t.rank + g.b.t.rank;
  const page = board(() => {
    const all = byDay[S.day] || [], before = days[days.indexOf(S.day) - 1], acc = d.season_accuracy;
    const games = all.filter(keep).map(toGame).sort((x, y) => tip(x) - tip(y) || rank(x) - rank(y));
    return {
      title: "Games", periods: days.map((day) => ({ key: day, label: name(day), games: day === S.day ? games : [] })), cur: S.day, pick: (v) => { S.day = v; },
      columns: ["Proj", "Spread", "Win %"], group: (g) => clockTime(g.start),
      line: (g) => { const f = g.m > 0 ? g.a : g.b; return g.state === "in" ? [esc(g.clock), `${short(g.pre >= 0.5 ? g.a : g.b)} ${whole(Math.max(g.pre, 1 - g.pre))}% at tip-off`]
        : [timeFmt(g.start), `${Math.abs(g.m) < 0.05 ? "Even" : `${short(f)} ${spread(g.m)}`}, ${g.a.pts}–${g.b.pts}`]; },
      filters: IS_PRO ? "" : pick("show", [["1", `Top ${top}`], ["0", "All games"]], S.top ? "1" : "0", "Which games") + pick("conf", [["", "All conferences"], ...confs.map((c) => [c, c])], S.conf, "Conference"),
      set: { show(v) { S.top = v === "1"; if (S.top) S.conf = ""; save(); }, conf(v) { S.conf = v; if (v) S.top = false; save(); } },   // a conference means all its games
      earlier: before && S.day >= today ? { key: before, label: `${names[before] === "Yesterday" ? "Yesterday’s" : name(before)} results` } : null,
      foot: acc && acc.n ? `<b>${Math.round(100 * acc.accuracy)} percent</b> of winners picked in ${acc.n.toLocaleString()} games this season. The average miss is ${fmt(acc.mae)} points.` : "",
      empty: `<p class="none">${all.length ? `No games for these picks. <button class="link" data-set="show" data-v="0">Show all ${all.length}</button>` : "No games scheduled."}</p>`,
      peek: gamePanel,
    };
  });
  if (LIVE_ON) {
    SB.subs.add(page.news);
    if (Date.now() - SB.at > 25000) sbTick();
  }
  page.leave = () => { SB.subs.delete(page.news); page.off(); };
  return page;
}

export { viewGames, toGame };
