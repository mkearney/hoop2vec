// The live scoreboard: scores on the Games page and the nav's live dot.

import { $, isNum } from "./util.js";
import { IS_PRO } from "./league.js";
import { get } from "./data.js";
import { LIVE_ON, FEED, BOARD_Q, secs, LIVE, liveModel, wpOf, possAfter, feedNick, playOf } from "./live.js";

// ---------------------------------------------------------------- the scoreboard (the lists of games, the nav's dot)
// Read only while a game could be on: from ten minutes before tip-off to four hours after, by the schedule in
// games.json.
const SB = { map: new Map(), names: new Map(), at: 0, timer: 0, subs: new Set() };
const gameWindow = (games) => {
  const now = Date.now();
  return (games ? games.upcoming : []).some((g) => { const k = Date.parse(g.start || ""); return (IS_PRO || g.id) && !isNaN(k) && k - 10 * 60e3 <= now && now <= k + 4 * 3600e3; });
};
function readBoard(js) {
  const m = new Map();
  for (const e of js.events || []) {
    const c = (e.competitions || [])[0] || {}, st = c.status || e.status || {}, sit = c.situation || {};
    const t = {};
    for (const x of c.competitors || []) t[x.homeAway] = { id: String(x.team.id), abbr: x.team.abbreviation, nick: feedNick(x.team), score: Number(x.score) || 0 };
    if (!t.home || !t.away) continue;
    // who has the ball: the feed's own flag when it has one, else from the last play
    let poss = sit.possession ? String(sit.possession) : null;
    const lp = sit.lastPlay;
    if (!poss && lp && lp.team) poss = possAfter(playOf(lp), null, t.home.id, t.away.id);
    m.set(String(e.id), { id: String(e.id), state: (st.type || {}).state, name: (st.type || {}).name, q: st.period, clock: secs(st.displayClock), disp: st.displayClock,
      home: t.home, away: t.away, neutral: !!c.neutralSite, poss });
  }
  return m;
}
function boardWP(b, pre) {
  if (!LIVE || !b || b.state !== "in" || !isNum(b.clock) || !b.q) return null;
  return wpOf({ diff: b.home.score - b.away.score, pre: isNum(pre) ? pre : 0, q: b.q, clock: b.clock,
    poss: b.poss === b.home.id ? 1 : b.poss === b.away.id ? -1 : 0, home: b.neutral ? 0.5 : 1 });
}
// by ESPN id; the pros also by the two names (team_a is the visitors there). A college game without an id has no page.
const boardFor = (x) => SB.map.get(String(x.id || "")) || (IS_PRO && SB.names.get(`${x.team_a}|${x.team_b}`)) || null;
async function sbTick() {
  clearTimeout(SB.timer);
  if (!LIVE_ON) return;
  const games = await get("games.json", true).catch(() => null);
  const on = () => gameWindow(games) || [...SB.map.values()].some((b) => b.state === "in");
  if (!on()) { setNavLive(false); return; }
  if (!document.hidden) {
    try {
      const r = await fetch(`${FEED}/scoreboard${BOARD_Q}`);
      if (r.ok) {
        SB.map = readBoard(await r.json()); SB.at = Date.now();
        SB.names = new Map([...SB.map.values()].map((b) => [`${b.away.nick}|${b.home.nick}`, b]));
      }
    } catch (e) { /* keep the last copy */ }
    const live = [...SB.map.values()].filter((b) => b.state === "in");
    if (live.length) await liveModel();
    setNavLive(live.length > 0);
    SB.subs.forEach((f) => f());
  }
  if (on()) SB.timer = setTimeout(sbTick, 30000);
}
function setNavLive(on) {
  const a = $('#nav a[data-route="games"]');
  if (a) { a.classList.toggle("has-live", on); a.setAttribute("aria-label", on ? "Games, live now" : "Games"); }
}
document.addEventListener("visibilitychange", () => { if (LIVE_ON && !document.hidden && Date.now() - SB.at > 25000) sbTick(); });

export { SB, boardWP, boardFor, sbTick };
