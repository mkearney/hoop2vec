// Track record: our forecasts against the betting line. Both sites share this page. Each site's record.js says where its
// copy of the record is, and what its teams and its season so far are.
//
// Our forecast is locked next to the line before every game and never edited, so a change to a model can't change a past
// result. One file, track.json on hoop2vec's bets branch, sums it up for both sites.

import { $, esc, isNum, fmt, pct, art, inTZ, etTime, slugify } from "../js/util.js";
import { app, LEAGUE, href } from "../js/league.js";
import { isDark } from "./colors.js";
import { ICON, title, versus, gameList, OURS, fitNames, fitSides } from "./parts.js";
import { facts, season } from "./profile.js";
import { keep, newest } from "./shell.js";

const FRESH = "https://raw.githubusercontent.com/mkearney/hoop2vec/bets/track.json", LEDGER = "https://github.com/mkearney/hoop2vec/commits/bets/";

// ---------------------------------------------------------------- the lists
// The games table, with the side of the line we took at the end. After a game, whatever turned out right is in bold: the
// winner, the closer of our spread and the line, and our side when it won.
const SPREADS = [["Ours", OURS], ["Line", "The betting line for the same team when we locked our forecast."]], SIDE = ["Our side", "The side of the betting line our forecast takes. It’s in bold if that side won."];
function game(r, teamOf) {
  const done = isNum(r.home_score), side = (k) => { const abbr = r[k], t = teamOf(r[`${k}_id`], abbr); return { t: t || { team: abbr, abbr }, name: t ? t.team : abbr, href: t ? href("team", slugify(t.team)) : "", pts: done ? Math.round(r[`${k}_score`]) : "" }; };
  const ours = isNum(r.line) && r.side ? esc(r[r.side]) : "";
  return { id: `${r.start}-${r.home}`, a: side("away"), b: side("home"), home: "b", state: done ? "post" : "pre", won: !done || r.home_score === r.away_score ? "" : r.home_score > r.away_score ? "b" : "a", p: r.model < 0 ? 1 : 0,
    spreads: [isNum(r.model) ? -r.model : null, isNum(r.line) ? r.line : null], near: { model: 0, line: 1 }[r.closer], end: done && ours ? (r.result === "win" ? `<b>${ours}</b>` : ours) + `<span class="sr">, ${{ win: "won", loss: "lost" }[r.result] || "tied"}</span>` : ours };
}
// groups: [a day or a start time, its games]
const list = (groups, teamOf) => gameList(SPREADS, groups.map(([label, gs]) => [esc(label), gs.map((r) => game(r, teamOf))]), { end: SIDE, short: true });
function groupBy(xs, f) {
  const m = new Map();
  for (const x of xs) { const k = f(x); if (!m.has(k)) m.set(k, []); m.get(k).push(x); }
  return [...m];
}
const dayOf = (r) => inTZ(new Date(r.start), { weekday: "short", month: "short", day: "numeric" }, "toLocaleDateString");
const startOf = (r) => { const d = new Date(r.start); return `${inTZ(d, { weekday: "short" }, "toLocaleDateString")} ${inTZ(d, { hour: "numeric", minute: "2-digit" })}`; };   // these all start within half a day

// ---------------------------------------------------------------- the page
const tally = (x) => (x && x.w + x.l + (x.push || 0) ? [x.w, x.l, ...(x.push ? [x.push] : [])].join("–") : "–");
const right = (x) => (x && isNum(x.win) ? `${pct(x.win)} right` : "");
const LINE = `<svg class="badge as-line" viewBox="0 0 38 38" aria-hidden="true"><path d="M4 19h30"/></svg>`;   // the betting line, as the chart draws it
const PAY = " At the usual odds, you have to be right 52.4 percent of the time to break even.";
const SHOW = 25;
// site: { copy: this site's own copy of the record, start: "tip-off" or "kickoff", hours: how long before it a forecast
//   locks, us: the ball's color, by day and by night, teamOf(id, abbr), season: every game so far, or nothing: { n, accuracy,
//   mae, log_loss, line: { ours, line }, ats } }
async function viewRecord({ copy, start, hours, us, teamOf, season: all }, params) {
  const d = await newest(FRESH, copy), L = (d && d.leagues && d.leagues[LEAGUE]) || {}, s = L.summary || {}, open = L.open || [], done = L.graded || [], n = s.n || 0;
  const every = (L.series || []).filter((p) => isNum(p[1]) && isNum(p[2])), later = every.filter((p) => p[3] >= 10), rows = later.length > 1 ? later : every;   // an average of a few games jumps around too much to draw
  const on = (day) => new Date(`${day}T12:00:00Z`).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  let whole = params.get("games") === "all";   // every result, or the latest ones
  const chart = rows.length > 1;
  const html = () => {
    const p = n ? s.closer_n / Math.max(1, s.closer_n + s.line_closer_n) : 0.5, dark = isDark(), moved = isNum(s.clv) && Math.abs(s.clv) >= 0.05;
    return `${title("Track record")}
      <div class="open"><div><div>${n ? versus({ t: { color: us[dark ? 1 : 0] }, mark: art("ball", "badge"), name: document.documentElement.dataset.site, num: s.closer_n, p }, { t: { color: dark ? "3a424e" : "16181c" }, mark: LINE, name: "Betting line", num: s.line_closer_n, p: 1 - p }, { own: true, state: "in" }) : ""}
      <div class="line"><b>${n ? "Closer to the final margin" : "No results yet"}</b>${n ? `<span>${n} games${s.tie_n ? `, ${s.tie_n} tied` : ""}</span>` : ""}</div>
      ${n ? facts([!chart && ["Average miss", fmt(s.miss_model), `line ${fmt(s.miss_line)}`, "How far each forecast was from the final margin, on average, in points."],
        ["Spread picks", tally(s.ats), right(s.ats), `Our side of the betting line, won and lost.${PAY}`],
        ...(s.total ? [["Over/under", tally(s.total), right(s.total), `Our picks on the total points, won and lost.${PAY}`]] : []),
        ["Line moved", s.clv_n ? pct(s.clv_beat) : "–", s.clv_n ? "our way" : "", `How often the betting line moved toward our forecast after we locked it, in ${s.clv_n || 0} games.${moved ? ` On average it moved ${Math.abs(s.clv).toFixed(1)} points ${s.clv > 0 ? "toward us" : "away from us"}.` : ""}`]]) : ""}</div>
        ${all && all.n ? `<section class="sec"><div class="hd"><h2>Every game</h2><span>${all.n.toLocaleString()} this season</span></div>
          ${facts([["Winners", pct(all.accuracy), "picked right", "How often the team we favored won."], ["Average miss", fmt(all.mae), "", "How far our forecast was from the final margin, on average, in points."],
            ["Win chances", fmt(all.log_loss, 3), all.line && all.line.n > 0.9 * all.n ? `error, line ${fmt(all.line.line, 3)}` : "error, a coin gets 0.693", `This is log loss, which grades the chances themselves. A confident miss costs the most, lower is better, and a coin flip gets 0.693.${all.line ? ` In the ${all.line.n.toLocaleString()} games with a line, we got ${fmt(all.line.ours, 3)} and the line got ${fmt(all.line.line, 3)}.` : ""}`],
            ...(isNum(all.ats) ? [["Spread picks", pct(all.ats), "at the last line", "How often our side of the closing line won."]] : [])])}</section>` : ""}
        <section class="sec"><h2>Locked before ${esc(start)}</h2>${open.length ? list(groupBy(open, startOf), teamOf) : `<p class="none">Nothing is locked right now.</p>`}</section></div>
        <div>${chart ? `<section class="sec"><div class="hd"><h2>Average miss</h2><span>points from the final margin</span></div><div class="run" style="--tc:${us[dark ? 1 : 0].replace(/^#?/, "#")}"></div></section>` : ""}
        ${done.length ? `<section class="sec"><div class="hd"><h2>Results</h2><span>Bold means won or closer</span></div>${list(groupBy(whole ? done : done.slice(0, SHOW), dayOf), teamOf)}
          ${!whole && done.length > SHOW ? `<button class="then" data-set="whole" data-v="1">All ${done.length} results${ICON.right}</button>` : ""}</section>` : ""}</div>
      </div>
      <p class="acc">We lock each forecast ${hours} hours before ${esc(start)} and never edit it. <a class="link" href="${LEDGER}">See every one</a>.${d && d.updated ? ` Updated ${esc(etTime(String(d.updated).replace("T", " ").slice(0, 16)))}.` : ""}</p>`;
  };
  const after = () => {
    fitSides(); fitNames();
    if (chart) season($(".run", app), { names: ["Ours", "Line"], zero: false, rows: rows.map((p) => ({ when: `Through ${on(p[0])}`, v: [p[1], p[2]], rank: [], note: `${p[3]} games` })), ticks: [[0, on(rows[0][0])], [Math.floor((rows.length - 1) / 2), on(rows[Math.floor((rows.length - 1) / 2)][0])]] });
  };
  return { title: "Track record", html, after, set: { whole() { whole = true; keep({ games: "all" }); return ""; } } };
}

export { viewRecord };
