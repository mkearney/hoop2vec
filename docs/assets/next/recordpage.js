// Track record: our forecasts against the betting line. Both sites share this page. Each site's record.js says where its
// copy of the record is, and what its teams and its season so far are.
//
// Our forecast is locked next to the line before every game and never edited, so a change to a model can't change a past
// result. One file, track.json on hoop2vec's bets branch, sums it up for both sites.

import { $, esc, isNum, fmt, pct, art, inTZ, etTime, slugify } from "../js/util.js";
import { app, LEAGUE, href } from "../js/league.js";
import { logo, teamVars, css, isDark } from "./colors.js";
import { ICON, title, versus, slab, spread, signed, say, fitNames, fitSides } from "./parts.js";
import { facts, season } from "./profile.js";
import { keep } from "./shell.js";

const FRESH = "https://raw.githubusercontent.com/mkearney/hoop2vec/bets/track.json", LEDGER = "https://github.com/mkearney/hoop2vec/commits/bets/";
async function track(copy) {
  for (const url of [FRESH, copy]) {
    try { const r = await fetch(url, { cache: "no-store" }); if (r.ok) return await r.json(); } catch (e) { /* try the next copy */ }
  }
  return null;
}

// ---------------------------------------------------------------- the lists
// Two lines a game, as on the Games page. Our spread and the betting line each sit beside their favorite, and the side of
// the line we took is in that team's color, or gray if it lost. After the game, the number that was closer is heavier.
const cell = (cls, text) => `<span class="v ${cls}">${text}</span>`;
const LEAN = "The side of the betting line our forecast takes. It turns gray if that side loses.";
function game(r, teamOf) {
  const done = isNum(r.home_score), up = r.home_score - r.away_score;
  const side = (k) => {
    const home = k === "home", t = teamOf(r[`${k}_id`], r[k]), name = t ? t.team : r[k], ours = r.side === k, tag = t ? "a" : "div";
    const us = isNum(r.model) && (home ? r.model >= 0 : r.model < 0), line = isNum(r.line) && (home ? r.line <= 0 : r.line > 0);
    const near = (who) => (done && r.closer === who ? "near" : "");
    return `<${tag} class="tm${(done ? (home ? up > 0 : up < 0) : ours) ? " fav" : ""}"${t ? ` href="${href("team", slugify(name))}"` : ""}><span class="who">${logo(t)}${home ? "<i>@</i>" : ""}<span class="nm">${esc(name)}</span></span>${done ? cell("pts", Math.round(r[`${k}_score`])) : ""}${
      cell(`us ${near("model")}`, us ? spread(r.model) : "")}${cell(near("line"), line ? spread(r.line) : "")}<span class="p">${ours && isNum(r.line) ? `<span style="${css(teamVars(t))}">${slab(signed(home ? r.line : -r.line), 0, done && r.result !== "win" ? "miss" : "")}</span>` : ""}</span></${tag}>`;
  };
  return `<div class="game">${side("away")}${side("home")}</div>`;
}
// groups: [a day or a start time, its games]
function list(groups, done, teamOf) {
  const names = [...(done ? [["pts", "Final"]] : []), ["us", "Ours"], ["", "Line"]];
  return `<div class="games graded">${groups.map(([label, gs], n) => `<div class="cols"><b>${esc(label)}</b>${names.map(([cls, x]) => cell(cls, n ? "" : x)).join("")}<span class="p"${n ? "" : say(LEAN)}>${n ? "" : "Our side"}</span></div>${gs.map((r) => game(r, teamOf)).join("")}`).join("")}</div>`;
}
function groupBy(xs, f) {
  const m = new Map();
  for (const x of xs) { const k = f(x); if (!m.has(k)) m.set(k, []); m.get(k).push(x); }
  return [...m];
}
const dayOf = (r) => inTZ(new Date(r.start), { weekday: "short", month: "short", day: "numeric" }, "toLocaleDateString");
const startOf = (r) => `${dayOf(r)}, ${inTZ(new Date(r.start), { hour: "numeric", minute: "2-digit" })}`;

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
  const d = await track(copy), L = (d && d.leagues && d.leagues[LEAGUE]) || {}, s = L.summary || {}, open = L.open || [], done = L.graded || [], n = s.n || 0;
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
            ["Win chances", fmt(all.log_loss, 3), all.line && all.line.n > 0.9 * all.n ? `log loss, line ${fmt(all.line.line, 3)}` : "log loss, a coin gets 0.693", `Log loss grades the chances themselves. A confident miss costs the most, lower is better, and a coin flip gets 0.693.${all.line ? ` In the ${all.line.n.toLocaleString()} games with a line, we got ${fmt(all.line.ours, 3)} and the line got ${fmt(all.line.line, 3)}.` : ""}`],
            ...(isNum(all.ats) ? [["Spread picks", pct(all.ats), "at the last line", "How often our side of the closing line won."]] : [])])}</section>` : ""}
        <section class="sec"><h2>Locked before ${esc(start)}</h2>${open.length ? list(groupBy(open, startOf), false, teamOf) : `<p class="none">Nothing is locked right now.</p>`}</section></div>
        <div>${chart ? `<section class="sec"><div class="hd"><h2>Average miss</h2><span>points from the final margin</span></div><div class="run" style="--tc:${us[dark ? 1 : 0].replace(/^#?/, "#")}"></div></section>` : ""}
        ${done.length ? `<section class="sec"><div class="hd"><h2>Results</h2><span>The heavier number was closer</span></div>${list(groupBy(whole ? done : done.slice(0, SHOW), dayOf), true, teamOf)}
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
