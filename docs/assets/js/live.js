// Live win probability: the game feed and the in-browser model that reads it.

import { isNum, clamp } from "./util.js";
import { LEAGUE, IS_PRO } from "./league.js";
import { get, TEAMS, BY_ESPN } from "./data.js";

// ================================================================ LIVE (NBA, college)
// A game's own page (/mens/game/<id>/): score, win probability through the game, the biggest swings, team and player
// numbers, and every play. Every NBA game has one. In college, games.json gives an id (and so a page) to games with a
// team in the top 25 by Power, conference tournament games, and NCAA tournament games (pipeline.live_events). Win probability comes from the site's own model, run here in the browser from
// data/live_model.json (hoop2vec/winprob.py writes it, as plain trees), on the game states the play-by-play gives:
// the score, the clock, and who has the ball. While a game is on, the page re-reads the game feed every 20 seconds,
// only while the tab is visible. The Games page reads the scoreboard feed the same way, for live scores and win
// probability on its cards.
const LIVE_ON = LEAGUE === "nba" || LEAGUE === "mens" || LEAGUE === "womens";
const FEED = `https://site.api.espn.com/apis/site/v2/sports/basketball/${{ mens: "mens-college-basketball", womens: "womens-college-basketball" }[LEAGUE] || LEAGUE}`;
const BOARD_Q = IS_PRO ? "" : "?groups=50&limit=500";   // college: every Division I game, not just the featured ones
const secs = (s) => { const t = String(s ?? ""); const m = /^(\d+):(\d+(?:\.\d+)?)/.exec(t); return m ? +m[1] * 60 + +m[2] : /^\d+(\.\d+)?$/.test(t) ? +t : NaN; };
// regulation: two 20-minute halves in the men's college game, four quarters elsewhere (12 minutes in the NBA)
const REG = LEAGUE === "mens" ? 2 : 4, QLEN = { mens: 1200, nba: 720 }[LEAGUE] || 600, OTLEN = 300, GAME_S = REG * QLEN;
const HALVES = REG === 2;
const isOT = (q) => q > REG;
const plen = (q) => (isOT(q) ? OTLEN : QLEN);
const tAt = (q, c) => (!isOT(q) ? (q - 1) * QLEN + (QLEN - c) : GAME_S + (q - REG - 1) * OTLEN + (OTLEN - Math.min(c, OTLEN)));
let LIVE = null;   // the model, false when there is none
async function liveModel() { if (LIVE === null) LIVE = (LIVE_ON && (await get("live_model.json", true))) || false; return LIVE; }
function forest(m, x) {
  let s = m.base;
  for (const [f, t, l, r] of m.trees) { let k = 0; while (f[k] >= 0) k = x[f[k]] <= t[k] ? l[k] : r[k]; s += t[k]; }
  return s;
}
// the home team's chance to win. s: {diff, pre, q, clock, poss, home}, as winprob.features builds them (home view;
// poss 1 home, -1 visitors, 0 nobody; home 1, or 0.5 on a neutral floor)
function wpOf(s) {
  const left = isOT(s.q) ? Math.min(s.clock, OTLEN) : (REG - clamp(s.q, 1, REG)) * QLEN + s.clock;
  const sc = Math.sqrt(Math.max(left, 1) / GAME_S);
  const x = [s.diff, s.pre, left, (s.diff + (s.pre * left) / GAME_S) / sc, s.poss, (s.poss * (LIVE.poss_pts || 1)) / sc, isOT(s.q) ? 1 : 0, s.home];
  return 1 / (1 + Math.exp(-forest(LIVE.wp, x)));
}
// who has the ball after a play, as hoop2vec/sources/pbp.py's possession_after decides it (the two have to agree)
const FT_OF = /(\d) of (\d)/;
function possAfter(p, poss, hid, aid) {
  const typ = p.typ, low = p.low, tid = p.team;
  if (tid !== hid && tid !== aid) return poss;
  const other = tid === hid ? aid : hid;
  if (typ === "Jumpball") return low.includes("lost by") ? other : tid;   // college lists the winner and loser apart
  if (low.includes("free throw") || typ.startsWith("Free Throw")) {
    if (low.includes("technical") || typ.toLowerCase().includes("technical")) return poss;
    if (low.includes("flagrant") || typ.toLowerCase().includes("flagrant")) return tid;
    const m = FT_OF.exec(typ) || FT_OF.exec(low);
    return (!m || m[1] === m[2]) && p.scoring ? other : tid;
  }
  if (p.shooting) return p.scoring ? other : tid;
  if (typ.includes("Rebound")) return tid;
  if (typ.includes("Turnover") || low.includes("turnover")) return other;
  if (typ.includes("Technical") || low.includes("technical")) return poss;
  if (typ.includes("Foul")) return other;
  return poss;
}
// a team's short name in the feed: the nickname in the pros ("Heat"), the school in college ("Michigan", not "Wolverines")
const feedNick = (t) => (IS_PRO ? t.name || t.shortDisplayName : t.location || t.shortDisplayName || t.name) || "";
const isFT = (p) => /free throw/i.test(p.typ) || /free throw/.test(p.low);
const isOther = (p) => !p.team || /Substitution|Timeout|TimeOut|End Period|End Game|Challenge|Review|Delay of Game/i.test(p.typ);
const playOf = (p) => {
  const typ = String((p.type || {}).text || "").replace(/\n/g, " "), text = String(p.text || "").replace(/\s*\n\s*/g, " ").trim();
  return { id: String(p.id), typ, text, low: String(p.text || "").toLowerCase(), team: p.team && p.team.id ? String(p.team.id) : "",
    q: (p.period || {}).number || 0, clk: (p.clock || {}).displayValue || "", clock: secs((p.clock || {}).displayValue),
    hs: p.homeScore, as: p.awayScore, scoring: !!p.scoringPlay, shooting: !!p.shootingPlay,
    pids: (p.participants || []).map((x) => String((x.athlete || {}).id || "")), pid: String((((p.participants || [])[0] || {}).athlete || {}).id || "") };
};

// the pregame forecast for a game, from games.json: by ESPN id, else by the two teams and the date. team_a is the
// visitors in the pros; in college it can be either team, so the home team is found by its ESPN id.
function pregameFor(games, id, awayNick, homeNick, date, homeId) {
  if (!games) return null;
  const near = (d) => !date || !d || Math.abs(Date.parse(d + "T12:00:00Z") - Date.parse(date)) < 1.6 * 864e5;
  const all = [...(games.upcoming || []).map((g) => ({ ...g, up: true })), ...(games.recent || [])];
  const g = all.find((x) => x.id && String(x.id) === String(id)) || all.find((x) => x.team_a === awayNick && x.team_b === homeNick && near(x.date));
  if (!g) return null;
  const mA = isNum(g.margin) ? g.margin : g.pred_margin;
  const aHome = aIsHome(g, homeId, homeNick);
  return { p_home: aHome ? g.p_a : 1 - g.p_a, pre: isNum(mA) ? (aHome ? mA : -mA) : 0,
    pts_home: g.up ? (aHome ? g.pts_a : g.pts_b) : null, pts_away: g.up ? (aHome ? g.pts_b : g.pts_a) : null,
    team_a: g.team_a, team_b: g.team_b, loc: g.loc };
}
// whether a games.json game's team_a is the feed's home team: by ESPN id, else by name, else by the site's loc
function aIsHome(g, homeId, homeNick) {
  const a = TEAMS[g.team_a] || {}, b = TEAMS[g.team_b] || {};
  if (homeId && a.espn_id && String(a.espn_id) === String(homeId)) return true;
  if (homeId && b.espn_id && String(b.espn_id) === String(homeId)) return false;
  if (homeNick) { if (g.team_a === homeNick) return true; if (g.team_b === homeNick) return false; }
  return g.loc > 0;
}

// The feed's summary of one game -> everything the page shows. pg: the pregame forecast, if any.
function readGame(js, pg) {
  const comp = (js.header && js.header.competitions || [])[0] || {};
  const st = comp.status || {};
  const T = {};
  let home = null, away = null;
  for (const c of comp.competitors || []) {
    const t = c.team || {};
    const o = { id: String(t.id), abbr: t.abbreviation, nick: feedNick(t), name: t.displayName || t.name,
      color: t.color, alt_color: t.alternateColor, logo: (t.logos && t.logos[0] && t.logos[0].href) || t.logo, score: Number(c.score) || 0,
      side: c.homeAway, record: ((c.record || []).find((r) => r.type === "total") || {}).summary, lines: (c.linescores || []).map((l) => l.displayValue) };
    o.site = BY_ESPN[o.id] || (IS_PRO && TEAMS[o.nick]) || null;
    if (o.site && !IS_PRO) o.nick = o.site.team;   // the site's name for the school
    T[o.id] = o;
    if (c.homeAway === "home") home = o; else away = o;
  }
  if (!home || !away) throw new Error("this game isn't in the feed");
  const state = (st.type && st.type.state) || "pre";
  const G = { id: String(comp.id || (js.header || {}).id), T, home, away, state, status: st, date: comp.date, neutral: !!comp.neutralSite,
    venue: ((js.gameInfo || {}).venue || {}).fullName, pg, box: js.boxscore || {}, points: [] };
  G.q = st.period || 0; G.clock = secs(st.displayClock);
  G.plays = (js.plays || []).map(playOf);
  if (state === "post") G.final = { hs: home.score, as: away.score };
  let hs = 0, as = 0;
  G.plays.forEach((p) => { p.hs0 = hs; p.as0 = as; if (typeof p.hs === "number" && typeof p.as === "number") { hs = p.hs; as = p.as; } p.hs1 = hs; p.as1 = as; });
  if (LIVE) liveModelPass(G);
  return G;
}

// win probability after every moment of the game, as hoop2vec/sources/pbp.py's game_states builds the moments:
// plays at the same clock reading count as one moment, and each period starts with the ball where the rules put it
// (the team that lost the opening tip has it in the second and third quarters, the winner in the fourth)
function liveModelPass(G) {
  const { home, away, plays } = G, hid = home.id, aid = away.id;
  const pre = G.pg ? G.pg.pre : 0, hm = G.neutral ? 0.5 : 1;
  let poss = null, opener = null, q0 = 0, hs = 0, as = 0;
  const pts = [];
  const now = (q, c) => wpOf({ diff: hs - as, pre, q, clock: c, poss: poss === hid ? 1 : poss === aid ? -1 : 0, home: hm });
  plays.forEach((p, i) => {
    const q = p.q;
    if (q < 1) return;
    if (q !== q0) {
      // pros: the team that lost the opening tip has the ball in the 2nd and 3rd quarters, the winner in the 4th; college
      // uses a possession arrow that held balls also turn, so a period starts with nobody's ball until its first play
      if (q > 1 && q0) poss = !IS_PRO || isOT(q) ? null : opener ? (q === REG ? opener : opener === hid ? aid : hid) : null;
      q0 = q;
      pts.push({ q, c: plen(q), t: tAt(q, plen(q)), wp: now(q, plen(q)), start: true, hs, as, plays: [] });
    }
    poss = possAfter(p, poss, hid, aid);
    if (opener === null && q === 1 && poss !== null) opener = poss;
    hs = p.hs1; as = p.as1;
    if (p.typ === "End Period" || p.typ === "End Game" || !isNum(p.clock)) return;
    const x = { q, c: p.clock, t: tAt(q, p.clock), wp: now(q, p.clock), hs, as, poss, plays: [p] };
    const last = pts[pts.length - 1];
    if (last && last.q === q && last.c === p.clock) { x.plays = last.plays.concat(p); x.start = last.start; pts[pts.length - 1] = x; } else pts.push(x);
  });
  G.poss = poss;
  // now: the clock has run since the last play
  const lastP = pts[pts.length - 1];
  if (G.state === "in" && lastP && G.q === lastP.q && isNum(G.clock) && G.clock < lastP.c && !/HALFTIME|END_PERIOD/.test((G.status.type || {}).name || "")) {
    pts.push({ q: G.q, c: G.clock, t: tAt(G.q, G.clock), wp: now(G.q, G.clock), hs, as, poss, plays: [], now: true });
  }
  if (G.final) {
    const lastT = pts.length ? pts[pts.length - 1].t : GAME_S;
    pts.push({ q: 99, t: Math.max(lastT, isOT(G.q) ? tAt(G.q, 0) : GAME_S), wp: G.final.hs > G.final.as ? 1 : G.final.hs < G.final.as ? 0 : 0.5, end: true, hs: G.final.hs, as: G.final.as, plays: [] });
  }
  // a moment's change in win probability goes to its first made shot (an and-one's shot, not its free throw), else to
  // its last real play (not a substitution or timeout); never across the end of a period, where the ball goes where
  // the rules put it, not where the last play left it
  pts.forEach((x, k) => {
    const real = x.plays.filter((p) => !isOther(p));
    const lead = real.find((p) => p.scoring && !isFT(p)) || real[real.length - 1] || null;
    x.play = lead || x.plays[x.plays.length - 1] || null;
    x.plays.forEach((p) => { p.wpA = x.wp; });
    const prev = pts[k - 1];
    x.dwp = lead && prev && prev.q === x.q ? x.wp - prev.wp : 0;
    if (lead && prev && prev.q === x.q) lead.dwp = x.dwp;
  });
  G.points = pts;
  G.wp = pts.length ? pts[pts.length - 1].wp : null;
}

export { LIVE_ON, FEED, BOARD_Q, secs, REG, QLEN, OTLEN, GAME_S, HALVES, isOT, LIVE, liveModel, wpOf, possAfter,
  feedNick, isFT, isOther, playOf, pregameFor, aIsHome, readGame };
