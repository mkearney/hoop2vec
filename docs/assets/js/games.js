// Games: the day-by-day board of forecasts and results.

import { $, $$, esc, isNum, fmt, pct, slugify, art, timeFmt, dayKey, gameDay, boardDay,
  onLeave } from "./util.js";
import { app, LEAGUE, IS_PRO, seasonLabel, href } from "./league.js";
import { logo, tcPair } from "./colors.js";
import { seg, onSeg } from "./controls.js";
import { get, teams, RATINGS, teamLink, LAB_ICON, labHref } from "./data.js";
import { LIVE_ON, isOT, liveModel, aIsHome } from "./live.js";
import { BALL } from "./game.js";
import { qName, qOf } from "./moments.js";
import { SB, boardWP, boardFor, sbTick } from "./scoreboard.js";

// ================================================================ GAMES
// the home team is listed second, with an @ before it (none at a neutral site)
const AT = `<span class="at" aria-label="at">@</span>`;
// the Games page's college filters, kept per league so a fan's conference sticks between visits
const GKEY = `hoop2vec-games-${LEAGUE}`;
const GV = { top: true, conf: "", day: "", q: "", nres: 50 };
try { const v = JSON.parse(localStorage.getItem(GKEY) || "{}"); if (typeof v.top === "boolean") GV.top = v.top; if (typeof v.conf === "string") GV.conf = v.conf; } catch (e) { /* storage blocked */ }
const saveGV = () => { try { localStorage.setItem(GKEY, JSON.stringify({ top: GV.top, conf: GV.conf })); } catch (e) { /* ignore */ } };
async function viewGames() {
  const g = await get("games.json");
  const T = await teams();
  if (LIVE_ON) await liveModel();
  // finals from today stay on the board (with the score) until the day rolls over; they also go to the results list
  const today = boardDay();
  const gkey = (x) => `${x.date}|${x.team_a}|${x.team_b}`;
  const finals = g.recent.filter((x) => gameDay(x) === today).map((x) => ({ ...x, final: true }));
  const done = new Set(finals.map(gkey));
  const byDate = {};
  // upcoming keeps yesterday's unplayed games (late tip-offs still going); drop them once the board day rolls over
  [...g.upcoming.filter((x) => !done.has(gkey(x)) && gameDay(x) >= today), ...finals].forEach((x) => (byDate[gameDay(x)] = byDate[gameDay(x)] || []).push(x));
  const acc = g.season_accuracy;
  // Featured: both teams in the league's top tier (top 25 in college, the top third in the pros).
  const nTeams = Object.keys(T).length;
  const topN = nTeams > 100 ? 25 : Math.round(nTeams / 3);
  const rk = (n) => (T[n] || {}).rank || 999;
  const featured = (x) => rk(x.team_a) <= topN && rk(x.team_b) <= topN;
  const tip = (x) => { const t = x.start ? Date.parse(x.start) : NaN; return isNaN(t) ? Infinity : t; };  // earliest first; TBD last
  // a game in progress: the live score, the clock, and win probability, from the scoreboard feed
  const liveCard = (x, b) => {
    const ta = T[x.team_a], tb = T[x.team_b];
    const aHome = aIsHome(x, b.home.id), sa = aHome ? b.home : b.away, sb = aHome ? b.away : b.home;
    const w = boardWP(b, isNum(x.margin) ? (aHome ? x.margin : -x.margin) : 0);   // the home team's chance
    const wa = isNum(w) ? (aHome ? w : 1 - w) : null;                             // team_a's chance
    const clk = /HALFTIME/.test(b.name || "") ? "Halftime" : /END_PERIOD/.test(b.name || "") ? `End of ${isOT(b.q) ? "OT" : qOf(b.q)}` : `${qName(b.q)} ${b.disp || ""}`;
    const row = (t, team, s, o, p) => `<div class="g-team${s.score > o.score ? " fav" : ""}">${logo(team)}<a href="${href("team", slugify(t))}">${t === x.team_b && x.loc !== 0 ? AT : ""}${esc(t)}${b.poss === s.id && !/HALFTIME|END_PERIOD/.test(b.name || "") ? `<span class="sr"> has the ball</span>${BALL}` : ""}</a><span class="small faint">${isNum(p) ? `${pct(p)} to win` : ""}</span><b class="num">${s.score}</b></div>`;
    const pa = isNum(wa) ? wa : x.p_a;
    return `<div class="game live"><div class="g-meta small faint"><span class="ellip">${x.loc === 0 ? `Neutral${x.city ? " · " + esc(x.city) : ""}` : ""}</span><span class="live-pill"><i></i>${esc(clk)}</span></div>
        ${row(x.team_a, ta, sa, sb, wa)}${row(x.team_b, tb, sb, sa, isNum(wa) ? 1 - wa : null)}
        <div class="prob${isNum(w) ? "" : " stale"}" data-tc="${esc(tcPair(ta, tb, x.loc > 0 ? "1" : x.loc < 0 ? "2" : ""))}"><i style="width:${pa * 100}%"></i><i style="width:${(1 - pa) * 100}%"></i></div>
        <div class="g-foot small"><span></span><a class="lab-a stretch" href="${href("game", esc(b.id))}">Follow live →</a></div></div>`;
  };
  const card = (x0) => {
    const b = LIVE_ON ? boardFor(x0) : null;
    if (b && b.state === "in") return liveCard(x0, b);
    const aH = b ? aIsHome(x0, b.home.id) : false;
    const x = b && b.state === "post" && !x0.final ? { ...x0, final: true, pts_a: (aH ? b.home : b.away).score, pts_b: (aH ? b.away : b.home).score } : x0;
    const gid = LIVE_ON ? x.id || (b && b.id) : null;
    const ta = T[x.team_a], tb = T[x.team_b];
    const feat = featured(x);
    const favA = x.p_a >= 0.5;
    const fin = !!x.final, wonA = fin && x.pts_a > x.pts_b, ok = fin && favA === wonA;
    const site = x.loc === 0 ? `Neutral${x.city ? " · " + esc(x.city) : ""}` : "";
    const when = timeFmt(x.start);
    const row = (t, team, isA) => {
      const won = fin && (isA ? wonA : !wonA);
      const cls = fin ? (won ? "won" : "lost") : (isA === favA ? "fav" : "");
      return `<div class="g-team ${cls}">${logo(team)}<a href="${href("team", slugify(t))}">${!isA && x.loc !== 0 ? AT : ""}${esc(t)}</a><span class="faint small">${won ? `<span class="win-check" title="Winner">✓</span> ` : ""}#${team ? team.rank : "–"}</span><b class="num">${fin ? (isA ? x.pts_a : x.pts_b) : pct(isA ? x.p_a : 1 - x.p_a)}</b></div>`;
    };
    const pill = fin ? `<span class="pill final-pill">Final</span>` : feat ? `<span class="pill acc" title="Both teams are in the top ${topN} by Power">Top ${topN} matchup</span>` : "";
    // the model's spread the betting way (the favorite gets a minus) and its projected score, away team first
    const foot = fin
      ? `<span class="muted">Pre-game ${esc(favA ? x.team_a : x.team_b)} ${pct(Math.max(x.p_a, 1 - x.p_a))} <span class="${ok ? "pos" : "neg"}" title="${ok ? "Called it" : "Missed"}">${ok ? "✓" : "✗"}</span></span>`
      : `<span class="muted">Model <b>${Math.abs(x.margin) < 0.05 ? "Even" : `${esc(favA ? x.team_a : x.team_b)} −${fmt(Math.abs(x.margin))}`}</b>${isNum(x.pts_a) && isNum(x.pts_b) ? ` · ${Math.round(x.pts_a)}–${Math.round(x.pts_b)}` : ""}</span>`;
    return `<div class="game${feat ? " featured" : ""}${fin ? " final" : ""}"><div class="g-meta small faint"><span class="ellip">${[when ? `<span class="g-time">${esc(when)}</span>` : "", site].filter(Boolean).join(" · ")}</span>${pill}</div>
        ${row(x.team_a, ta, true)}${row(x.team_b, tb, false)}
        <div class="prob" role="img" aria-label="${fin ? "Pre-game: " : ""}${esc(x.team_a)} ${pct(x.p_a)}" data-tc="${esc(tcPair(ta, tb, x.loc > 0 ? "1" : x.loc < 0 ? "2" : ""))}"><i style="width:${x.p_a * 100}%"></i><i style="width:${(1 - x.p_a) * 100}%"></i></div>
        <div class="g-foot small">${foot}
          ${fin && gid ? `<a class="lab-a stretch" href="${href("game", esc(gid))}">Recap →</a>` : `<a class="lab-a" href="${labHref(x.team_a, x.team_b, x.loc)}">${LAB_ICON}Matchup →</a>`}</div></div>`;
  };
  const recent = g.recent.slice(-200).reverse();
  // a final, the way both sites list them: logos, the score with an en dash, the loser faded, and the favorite's
  // chance before tip-off with a check when it won. team_b is the home team (an @ before it, none at a neutral site).
  const resRow = (x) => {
    const favA = x.p_a >= 0.5, wonA = x.pts_a > x.pts_b, ok = favA === wonA, sc = `${x.pts_a}–${x.pts_b}`;
    return `<div class="res-row nod"><span class="ellip${wonA ? "" : " lost"}">${teamLink(x.team_a)}</span>
        ${LIVE_ON && x.id ? `<a class="sc num" href="${href("game", esc(x.id))}" title="Open the game: win probability and every play">${sc}</a>` : `<span class="sc num">${sc}</span>`}<span class="ellip at-row${wonA ? " lost" : ""}">${x.loc === 0 ? "" : AT}${teamLink(x.team_b)}</span>
        <span class="r pre small ${ok ? "pos" : "neg"}" title="${esc(favA ? x.team_a : x.team_b)}'s chance before tip-off">${ok ? "✓" : "✗"} ${pct(Math.max(x.p_a, 1 - x.p_a))}</span></div>`;
  };
  const resDays = (rs) => { const m = new Map(); rs.forEach((x) => { const d = gameDay(x); if (!m.has(d)) m.set(d, []); m.get(d).push(x); }); return [...m.entries()]; };
  // The schedule shows one day at a time, picked from a strip. College has a few hundred games a week, so it also
  // narrows to games with a top-25 team (and tournament games, which have their own pages) or to a conference.
  // A team search looks at every day.
  const PICK = !IS_PRO;
  const confs = [...new Set(Object.values(T).map((t) => t.conf).filter(Boolean))].sort();
  if (GV.conf && !confs.includes(GV.conf)) GV.conf = "";
  const confOf = (n) => (T[n] || {}).conf;
  const keep = (x) => !PICK || ((!GV.conf || confOf(x.team_a) === GV.conf || confOf(x.team_b) === GV.conf)
    && (!GV.top || rk(x.team_a) <= topN || rk(x.team_b) <= topN || !!x.id));
  const query = () => ($("#gq").value || "").trim().toLowerCase();
  const hit = (x, q) => x.team_a.toLowerCase().includes(q) || x.team_b.toLowerCase().includes(q);
  const days = Object.keys(byDate).sort();
  if (!days.includes(GV.day)) GV.day = days.includes(today) ? today : days[0] || "";
  const dayLong = (d) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
  const tmrw = dayKey(new Date(Date.parse(today + "T12:00:00") + 864e5));
  const dayShort = (d) => (d === today ? "Today" : d === tmrw ? "Tomorrow" : `${new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "short" })} ${+d.slice(8)}`);
  // finished games go to the bottom of the day, in tip-off order like the rest
  const over = (x) => { if (x.final) return 1; const b = LIVE_ON ? boardFor(x) : null; return b && b.state === "post" ? 1 : 0; };
  const sortDay = (xs) => xs.sort((a, b) => (over(a) - over(b)) || (tip(a) - tip(b)) || (featured(b) - featured(a)) || (rk(a.team_a) + rk(a.team_b) - rk(b.team_a) - rk(b.team_b)));
  const dayBlock = (d, ys) => {
    return `<h2 class="day">${dayLong(d)}</h2><div class="games">${sortDay(ys).map(card).join("")}</div>`;
  };
  app.innerHTML = `
      <div class="page-head"><div><h1>Games</h1></div>${art("arc")}</div>
      ${acc ? `<div class="tiles">
        <div class="tile"><span class="k">Games graded</span><span class="v num">${acc.n.toLocaleString()}</span><span class="r">${seasonLabel(RATINGS.season)} season</span></div>
        <div class="tile"><span class="k">Picked the winner</span><span class="v num">${pct(acc.accuracy)}</span><span class="r"></span></div>
        <div class="tile"><span class="k">Average miss</span><span class="v num">${fmt(acc.mae)}</span><span class="r">points</span></div>
        <div class="tile" title="${isNum(acc.market_log_loss) ? `On the ${acc.market_n} games with a betting line: model ${fmt(acc.model_log_loss_on_market_games, 3)}, line ${fmt(acc.market_log_loss, 3)}. ` : ""}Lower is better."><span class="k">Log loss</span><span class="v num">${fmt(acc.log_loss, 3)}</span><span class="r">${isNum(acc.market_log_loss) ? `line ${fmt(acc.market_log_loss, 3)}` : "coin flip 0.693"}</span></div></div>` : ""}
      <div class="section-head" style="margin-top:20px"><h2 style="margin:0">Schedule</h2><input type="search" id="gq" placeholder="Find a team…" aria-label="Find a team" value="${esc(GV.q)}"></div>
      ${PICK ? `<div class="controls">${seg("gtop", [["1", `Top ${topN}`, `Games with a top ${topN} team by Power, plus tournament games`], ["0", "All games"]], GV.top ? "1" : "0")}
        <select id="gconf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === GV.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></div>` : ""}
      <div id="gdays" class="days" role="group" aria-label="Day"></div>
      <div id="up"></div>
      <div class="section"><div class="section-head"><h2 style="margin:0">Results</h2></div><div id="res"></div></div>`;
  const draw = () => {
    const q = query();
    $("#gdays").innerHTML = q ? "" : days.map((d) => {
      const n = byDate[d].filter(keep).length;
      return `<button data-v="${d}" class="${d === GV.day ? "on" : ""}${n ? "" : " none"}" aria-pressed="${d === GV.day}">${esc(dayShort(d))}<span class="n num">${n}</span></button>`;
    }).join("");
    let html;
    if (q) html = days.map((d) => { const ys = byDate[d].filter((x) => hit(x, q)); return ys.length ? dayBlock(d, ys) : ""; }).join("");
    else {
      const all = byDate[GV.day] || [], ys = all.filter(keep);
      html = ys.length ? dayBlock(GV.day, ys)
        : all.length ? `<p style="margin-top:16px"><button class="chip" id="gall">Show all ${all.length} games</button></p>` : "";
    }
    $("#up").innerHTML = html || `<p class="faint">No games${q ? " for that team" : ""} in the next week.</p>`;
    const ga = $("#gall");
    if (ga) ga.addEventListener("click", () => { GV.top = false; GV.conf = ""; $("#gconf").value = ""; $$("#gtop button").forEach((b) => b.classList.toggle("on", b.dataset.v === "0")); saveGV(); both(); });
  };
  const drawRes = () => {
    const q = query();
    const rs = recent.filter((x) => (q ? hit(x, q) : keep(x)));
    $("#res").innerHTML = `${resDays(rs.slice(0, GV.nres)).map(([d, xs]) => `<h2 class="day">${dayLong(d)}</h2><div class="card flush">${xs.map(resRow).join("")}</div>`).join("") || `<p class="faint">No games yet${rs.length === recent.length ? "" : " for these filters"}.</p>`}
        ${rs.length > GV.nres ? `<div style="margin-top:10px"><span class="small muted">Showing ${GV.nres} of ${rs.length} results.</span> <button class="chip" id="resmore">Show 50 more</button></div>` : ""}`;
    const m = $("#resmore");
    if (m) m.addEventListener("click", () => { GV.nres += 50; drawRes(); });
  };
  const both = () => { GV.nres = 50; draw(); drawRes(); };
  $("#gq").addEventListener("input", (e) => { GV.q = e.target.value; both(); });
  if (PICK) {
    onSeg("gtop", (v) => { GV.top = v === "1"; saveGV(); both(); });
    $("#gconf").addEventListener("change", (e) => {
      GV.conf = e.target.value;
      if (GV.conf && GV.top) { GV.top = false; $$("#gtop button").forEach((b) => b.classList.toggle("on", b.dataset.v === "0")); }   // a conference means all its games
      saveGV(); both();
    });
  }
  $("#gdays").addEventListener("click", (e) => { const b = e.target.closest("button[data-v]"); if (b) { GV.day = b.dataset.v; draw(); } });
  draw(); drawRes();
  if (LIVE_ON) {   // live scores: redraw the schedule when the scoreboard has news
    SB.subs.add(draw);
    onLeave(() => SB.subs.delete(draw));
    if (Date.now() - SB.at > 25000) sbTick();
  }
}

export { viewGames };
