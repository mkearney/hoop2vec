// A game's own page for basketball: what its parts say. gamepage.js draws them.

import { esc, isNum, ord, pct, clamp, timeFmt } from "../js/util.js";
import { href } from "../js/league.js";
import { get, teams, BY_ESPN, labHref } from "../js/data.js";
import { LIVE_ON, FEED, REG, QLEN, OTLEN, GAME_S, HALVES, isOT, LIVE, liveModel, feedNick, isOther, pregameFor, readGame } from "../js/live.js";
import { qName, qLong, qOf, otName, swingsOf, nameIn, momentText, boxTeams } from "../js/moments.js";
import { logo, logoUrl, gameVars, css } from "./colors.js";
import { floor } from "../js/court.js";
import { slab, spread } from "./parts.js";
import { open } from "./shell.js";
import { gamePage } from "./gamepage.js";
import { playerHref } from "./player.js";

const paused = (G) => /HALFTIME|END_PERIOD/.test((G.status.type || {}).name || "");
function status(G) {
  if (G.state === "pre") return `${new Date(G.date).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}, ${timeFmt(G.date)}`;
  if (G.state === "post") return isOT(G.q) ? "Final, overtime" : "Final";
  if (/HALFTIME/.test((G.status.type || {}).name || "")) return "Halftime";
  return paused(G) ? `End of the ${qOf(G.q)}` : `${qLong(G.q)}, ${G.status.displayClock || ""}`;
}

// the feed's words for a play, without the college feed's capitals and periods
const told = (s) => String(s || "").replace(/ (?:(?:Defensive|Offensive|Deadball) (?:Team )?Rebound|Steal|Block)\.$/, (m) => m.slice(0, -1).toLowerCase()).replace(/(?<![JS]r)\.$/, "").replace(/ 's /g, "’s ");

// ---------------------------------------------------------------- the chart
function plan(G) {
  const extra = Math.max(0, G.q - REG, ...G.points.map((p) => (p.t > GAME_S ? Math.ceil((p.t - GAME_S) / OTLEN) : 0)));
  const reg = Array.from({ length: REG }, (_, k) => k), ot = Array.from({ length: extra }, (_, k) => k);
  return { total: GAME_S + extra * OTLEN, marks: [...reg.slice(1).map((k) => k * QLEN), ...ot.map((k) => GAME_S + k * OTLEN)],
    labels: [...reg.map((k) => [(k + 0.5) * QLEN, qLong(k + 1).replace(" quarter", "")]), ...ot.map((k) => [GAME_S + (k + 0.5) * OTLEN, otName(REG + 1 + k)])] };
}
const about = (G, p) => ({ hs: p.hs, as: p.as, text: p.play && !p.end && !p.now ? told(p.play.text) : "",
  when: p.end ? "Final" : p.now ? `${qName(p.q)} ${G.status.displayClock || ""}` : p.start && !p.play ? `Start of the ${qOf(p.q)}` : `${qName(p.q)} ${p.play ? p.play.clk : ""}` });

// ---------------------------------------------------------------- the biggest swings, in game order
function swings(G) {
  if (!LIVE) return [];
  const names = {}, pts = (p) => (p.hs1 - p.hs0) + (p.as1 - p.as0), clock = (m) => `${qName(m.q)} ${esc(m.play.clk)}`;
  for (const b of G.box.players || []) for (const a of ((b.statistics || [])[0] || {}).athletes || []) if (a.athlete) names[String(a.athlete.id)] = a.athlete.shortName || a.athlete.displayName;
  return swingsOf(G).sort((a, b) => a.i - b.i).map(({ d, from, moments }) => {
    const t = d > 0 ? G.home : G.away, x = moments[moments.length - 1], first = moments[0], score = `${esc(G.away.abbr)} ${x.as}, ${esc(G.home.abbr)} ${x.hs}`;
    if (moments.length === 1) return { d, when: `${clock(x)}, ${score}`, text: esc(told(momentText(x))) };
    // a run: the score of it, and who had the points
    const by = (home) => (home ? x.hs - from.hs : x.as - from.as), who = new Map();
    for (const m of moments) for (const p of m.plays) if (pts(p) > 0 && p.team === t.id) { const k = names[p.pid] || nameIn(p.text); if (k) who.set(k, (who.get(k) || 0) + pts(p)); }
    return { d, when: `${clock(first)} to ${first.q === x.q ? esc(x.play.clk) : clock(x)}, ${score}`,
      text: `${esc(t.nick)} ${by(t === G.home)}–${by(t !== G.home)} run: ${[...who].sort((a, b) => b[1] - a[1]).map(([k, v]) => `${esc(k)} ${v}`).join(", ")}` };
  });
}

// ---------------------------------------------------------------- the box score
const NUMBERS = [["Field goals", "fieldGoalsMade-fieldGoalsAttempted", 1, "Made and attempted, and the share that went in"], ["Threes", "threePointFieldGoalsMade-threePointFieldGoalsAttempted", 1, "Three-pointers made and attempted"],
  ["Free throws", "freeThrowsMade-freeThrowsAttempted", 1, "Free throws made and attempted"], ["Rebounds", "totalRebounds", 1], ["Offensive rebounds", "offensiveRebounds", 1, "Rebounds of the team’s own misses, which give it another shot"],
  ["Assists", "assists", 1, "Passes that led straight to a basket"], ["Turnovers", "totalTurnovers", -1, "Possessions lost without a shot"], ["Steals", "steals", 1], ["Blocks", "blocks", 1],
  ["Points in the paint", "pointsInPaint", 1, "Points scored close to the basket"], ["Fast break points", "fastBreakPoints", 1, "Points scored before the defense sets up"], ["Largest lead", "largestLead", 1]];
function numbers(G) {
  const box = boxTeams(G), a = box[G.away.id], h = box[G.home.id];
  if (!a || !h) return null;
  const read = (s) => { const m = /^(\d+)-(\d+)$/.exec(s || ""); return m ? { text: `${m[1]}–${m[2]}${+m[2] ? ` <small>${Math.round((100 * m[1]) / m[2])}%</small>` : ""}`, v: +m[2] ? m[1] / m[2] : NaN } : { text: s ? esc(s) : "–", v: parseFloat(s) }; };
  return NUMBERS.map(([label, k, good, tip]) => { const x = read(a[k]), y = read(h[k]), d = good * (x.v - y.v); return [label, x.text, y.text, d > 0 ? "a" : d < 0 ? "b" : "", tip || ""]; });
}
function players(G) {
  const rows = [];
  for (const b of G.box.players || []) {
    const id = String((b.team || {}).id), s = (b.statistics || [])[0];
    if (!s || !G.T[id]) continue;
    for (const a of s.athletes || []) {
      if (!a.stats || !a.stats.length || a.didNotPlay) continue;
      const v = Object.fromEntries(s.keys.map((k, i) => [k, a.stats[i]])), who = a.athlete || {};
      rows.push({ t: G.T[id], pid: who.id, name: who.shortName || who.displayName || "", min: +v.minutes || 0, pts: +v.points || 0, reb: +v.rebounds || 0, ast: +v.assists || 0, pm: parseFloat(v.plusMinus) });
    }
  }
  const top = rows.filter((p) => p.min > 0).sort((a, b) => b.pts - a.pts || b.min - a.min).slice(0, 10), plus = top.some((p) => isNum(p.pm));   // college box scores don't have plus-minus
  if (!top.length) return "";
  const sign = (v) => (isNum(v) ? (v > 0 ? `+${v}` : v < 0 ? `−${-v}` : "0") : "–"), site = (p) => p.t.site;
  return `<table class="tbl plain box"><thead><tr><th class="l"><span class="sr">Player</span></th><th>Min</th><th>Reb</th><th>Ast</th>${plus ? "<th>+/−</th>" : ""}<th class="on"><span>Pts</span></th></tr></thead><tbody>${top.map((p) => `<tr class="${p.t === G.home ? "for-b" : "for-a"}">
    <td class="l"><${site(p) && p.pid ? `a href="${playerHref(site(p).team, p.pid)}"` : "span"} class="who">${logo(p.t)}<span class="nm">${esc(p.name)}</span></${site(p) && p.pid ? "a" : "span"}></td><td>${p.min}</td><td>${p.reb}</td><td>${p.ast}</td>${plus ? `<td>${sign(p.pm)}</td>` : ""}
    <td class="sl">${slab(p.pts, p.pts / (top[0].pts || 1))}</td></tr>`).join("")}</tbody></table>`;
}

// ---------------------------------------------------------------- every play, newest first, by quarter or half
function folds(G) {
  const by = new Map();
  for (const p of G.plays) if (p.q >= 1 && !/Substitution/.test(p.typ)) by.set(p.q, [...(by.get(p.q) || []), p]);
  return [...by.keys()].sort((a, b) => b - a).map((q) => {
    const ps = by.get(q), end = ps[ps.length - 1], pts = G.points.filter((x) => x.q === q), d = pts.length > 1 ? pts[pts.length - 1].wp - pts[0].wp : null;
    return { key: `q${q}`, title: qLong(q), sub: `${G.away.abbr} ${end.as1 - (ps[0].as0 ?? 0)}, ${G.home.abbr} ${end.hs1 - (ps[0].hs0 ?? 0)}`, d, who: isNum(d) ? (d >= 0 ? G.home : G.away).abbr : "", now: G.state === "in" && q === G.q,
      rows: () => ps.slice().reverse().map((p) => { const t = G.T[p.team]; return { clk: p.clk, team: p.team, text: told(p.text) || p.typ, quiet: isOther(p), score: `${p.as1}–${p.hs1}`, scored: p.hs1 !== p.hs0 || p.as1 !== p.as0,
        d: isNum(p.dwp) && t ? (t.side === "home" ? p.dwp : -p.dwp) : null, big: isNum(p.dwp) && Math.abs(p.dwp) >= 0.05, helped: p.dwp > 0 ? "b" : "a" }; }) };
  });
}

async function viewGame([id]) {
  if (!LIVE_ON) { open(href("games"), true); return new Promise(() => {}); }
  const [games] = await Promise.all([get("games.json", true), liveModel(), teams()]);
  let pg = null;
  const load = async () => {
    const r = await fetch(`${FEED}/summary?event=${encodeURIComponent(id)}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const js = await r.json(), comp = ((js.header || {}).competitions || [])[0] || {}, side = (k) => ((comp.competitors || []).find((c) => c.homeAway === k) || {}).team || {};
    const name = (t) => (BY_ESPN[String(t.id)] || {}).team || feedNick(t);
    pg = pg || pregameFor(games, id, name(side("away")), name(side("home")), comp.date, side("home").id);
    return readGame(js, pg);
  };
  return gamePage({
    load, status, plan, about, swings, numbers, players, folds, plays: "Every play", periods: Array.from({ length: REG }, (_, k) => (HALVES ? `${ord(k + 1)}` : String(k + 1))),
    has: (G) => (paused(G) ? null : G.poss),
    before: (G) => ({ a: G.pg && isNum(G.pg.pts_away) ? Math.round(G.pg.pts_away) : "", b: G.pg && isNum(G.pg.pts_home) ? Math.round(G.pg.pts_home) : "" }),
    aside: () => "",
    scene: (G) => (G.state === "pre" && G.pg ? `<div class="wood" style="${css(gameVars(G.away, G.home, G.neutral ? "" : "b"))}">${floor(clamp(G.pg.pre / 10, -1, 1), logoUrl(G.away), logoUrl(G.home))}</div>` : ""),
    forecast({ pg: f, home, away }) {
      if (!f) return null;
      const fav = f.p_home >= 0.5 ? home : away;
      return { text: `${esc(fav.abbr)} ${spread(f.pre)}, ${pct(Math.max(f.p_home, 1 - f.p_home))}`, href: labHref(f.team_a, f.team_b, f.loc) };
    },
    title: (G) => (G.state === "pre" ? `${G.away.abbr} at ${G.home.abbr}` : `${G.state === "in" ? "● " : ""}${G.away.abbr} ${G.away.score}, ${G.home.abbr} ${G.home.score} · ${G.state === "post" ? "Final" : `${qName(G.q)} ${G.status.displayClock || ""}`}`),
  });
}

export { viewGame };
