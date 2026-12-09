// Games: the day-by-day board of forecasts and results.

import { $, $$, esc, isNum, fmt, pct, slugify, art, inTZ, timeFmt, dayKey, gameDay, boardDay,
  onLeave } from "./util.js";
import { app, LEAGUE, IS_PRO, LG } from "./league.js";
import { logo, tcPair } from "./colors.js";
import { seg, onSeg } from "./controls.js";
import { get, teams, LAB_ICON, labHref } from "./data.js";
import { LIVE_ON, isOT, liveModel, aIsHome } from "./live.js";
import { qName, qOf, BALL } from "./game.js";
import { SB, boardWP, boardFor, sbTick } from "./scoreboard.js";

// ================================================================ GAMES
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
    const row = (t, team, s, o, p) => `<div class="g-team${s.score > o.score ? " fav" : ""}">${logo(team)}<a href="#/team/${slugify(t)}">${esc(t)}${b.poss === s.id && !/HALFTIME|END_PERIOD/.test(b.name || "") ? `<span class="sr"> has the ball</span>${BALL}` : ""}</a><span class="small faint">${isNum(p) ? `${pct(p)} to win` : ""}</span><b class="num">${s.score}</b></div>`;
    const pa = isNum(wa) ? wa : x.p_a;
    return `<div class="game live"><div class="g-meta small faint"><span class="ellip">${x.loc === 0 ? `neutral${x.city ? " · " + esc(x.city) : ""}` : `at ${esc(x.loc > 0 ? x.team_a : x.team_b)}`}</span><span class="live-pill"><i></i>${esc(clk)}</span></div>
        ${row(x.team_a, ta, sa, sb, wa)}${row(x.team_b, tb, sb, sa, isNum(wa) ? 1 - wa : null)}
        <div class="prob${isNum(w) ? "" : " stale"}" data-tc="${esc(tcPair(ta, tb, x.loc > 0 ? "1" : x.loc < 0 ? "2" : ""))}"><i style="width:${pa * 100}%"></i><i style="width:${(1 - pa) * 100}%"></i></div>
        <div class="g-foot small"><span class="muted">Win probability after every play</span><a class="lab-a stretch" href="#/game/${esc(b.id)}">Follow live →</a></div></div>`;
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
    const edgeT = x.edge > 0 ? x.team_a : x.team_b;
    const site = x.loc === 0 ? `neutral${x.city ? " · " + esc(x.city) : ""}` : `at ${esc(x.loc > 0 ? x.team_a : x.team_b)}`;
    const when = timeFmt(x.start);
    const row = (t, team, isA) => {
      const won = fin && (isA ? wonA : !wonA);
      const cls = fin ? (won ? "won" : "lost") : (isA === favA ? "fav" : "");
      return `<div class="g-team ${cls}">${logo(team)}<a href="#/team/${slugify(t)}">${esc(t)}</a><span class="faint small">${won ? `<span class="win-check" title="Winner">✓</span> ` : ""}#${team ? team.rank : "–"}</span><b class="num">${fin ? (isA ? x.pts_a : x.pts_b) : fmt(isA ? x.pts_a : x.pts_b, 0)}</b></div>`;
    };
    const pill = fin ? `<span class="pill final-pill">Final</span>` : feat ? `<span class="pill acc" title="Both teams are in the top ${topN} by Power">Top ${topN} matchup</span>` : "";
    const foot = fin
      ? `<span>Pre-game: <b>${esc(favA ? x.team_a : x.team_b)}</b> ${pct(Math.max(x.p_a, 1 - x.p_a))} · <span class="${ok ? "pos" : "neg"}">${ok ? "✓ called it" : "✗ missed"}</span></span>`
      : `<span><b>${esc(favA ? x.team_a : x.team_b)}</b> ${pct(Math.max(x.p_a, 1 - x.p_a))} · by ${fmt(Math.abs(x.margin))}</span>
          ${isNum(x.edge) && Math.abs(x.edge) >= 0.75 ? `<span class="pill edge" title="How these two teams match up, beyond the gap in their Power ratings, is worth ${fmt(Math.abs(x.edge))} points to ${esc(edgeT)}. It's already in the forecast.">Matchup helps ${esc(edgeT)} by ${fmt(Math.abs(x.edge))}</span>` : ""}`;
    return `<div class="game${feat ? " featured" : ""}${fin ? " final" : ""}"><div class="g-meta small faint"><span class="ellip">${when ? `<span class="g-time">${esc(when)}</span> · ` : ""}${site}</span>${pill}</div>
        ${row(x.team_a, ta, true)}${row(x.team_b, tb, false)}
        <div class="prob" role="img" aria-label="${fin ? "Pre-game: " : ""}${esc(x.team_a)} ${pct(x.p_a)}" data-tc="${esc(tcPair(ta, tb, x.loc > 0 ? "1" : x.loc < 0 ? "2" : ""))}"><i style="width:${x.p_a * 100}%"></i><i style="width:${(1 - x.p_a) * 100}%"></i></div>
        <div class="g-foot small">${foot}
          ${fin && gid ? `<a class="lab-a stretch" href="#/game/${esc(gid)}">Recap →</a>` : `<a class="lab-a" href="${labHref(x.team_a, x.team_b, x.loc)}">${LAB_ICON}Lab →</a>`}</div></div>`;
  };
  const recent = g.recent.slice(-200).reverse();
  const resRow = (x) => {
    const favA = x.p_a >= 0.5, wonA = x.pts_a > x.pts_b, ok = favA === wonA;
    return `<div class="res-row"><span class="faint">${x.date.slice(5)}</span><span class="ellip ${wonA ? "" : "faint"}">${wonA ? "<b>" : ""}${esc(x.team_a)}${wonA ? "</b>" : ""}</span>
        ${LIVE_ON && x.id ? `<a class="sc num" href="#/game/${esc(x.id)}" title="Open the game: win probability and every play">${x.pts_a}-${x.pts_b}</a>` : `<span class="sc num">${x.pts_a}-${x.pts_b}</span>`}<span class="ellip r ${wonA ? "faint" : ""}">${!wonA ? "<b>" : ""}${x.loc === 0 ? "" : x.loc < 0 ? "@ " : "vs "}${esc(x.team_b)}${!wonA ? "</b>" : ""}</span>
        <span class="r pre small ${ok ? "pos" : "neg"}">${ok ? "✓" : "✗"} pre ${pct(Math.max(x.p_a, 1 - x.p_a))}</span></div>`;
  };
  const tzName = (inTZ(new Date(), { timeZoneName: "short" }).split(" ").pop() || "").replace(/[^A-Za-z0-9+\-:]/g, "");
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
    const nf = ys.filter(featured).length, nd = ys.filter((x) => x.final).length;
    return `<h2 class="day">${dayLong(d)} <span class="faint small">${ys.length} games${nd ? ` · ${nd} final` : ""}${nf ? ` · ${nf} featured` : ""}</span></h2><div class="games">${sortDay(ys).map(card).join("")}</div>`;
  };
  app.innerHTML = `
      <div class="page-head"><div><h1>Games</h1><p class="sub">Forecasts for the next week of ${LG} games, and how this season's pre-game forecasts have done. The model never trains on the current season, so these results are out of sample.</p></div>${art("arc")}</div>
      ${acc ? `<div class="tiles">
        <div class="tile"><span class="k">Games this season</span><span class="v num">${acc.n.toLocaleString()}</span></div>
        <div class="tile"><span class="k">Winners called</span><span class="v num">${pct(acc.accuracy, 1)}</span></div>
        <div class="tile"><span class="k">Avg margin error</span><span class="v num">${fmt(acc.mae)}</span><span class="r">points</span></div>
        <div class="tile"><span class="k">Log loss</span><span class="v num">${fmt(acc.log_loss, 3)}</span>${isNum(acc.market_log_loss) ? `<span class="r">betting line ${fmt(acc.market_log_loss, 3)} on ${acc.market_n} games (model ${fmt(acc.model_log_loss_on_market_games, 3)})</span>` : ""}</div></div>` : ""}
      <div class="section-head" style="margin-top:20px"><h2 style="margin:0">Schedule</h2><input type="search" id="gq" placeholder="Find a team…" aria-label="Find a team" value="${esc(GV.q)}"></div>
      ${PICK ? `<div class="controls">${seg("gtop", [["1", `Top ${topN}`], ["0", "All games"]], GV.top ? "1" : "0")}
        <select id="gconf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === GV.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></div>` : ""}
      <div id="gdays" class="days" role="group" aria-label="Day"></div>
      <p class="note">${PICK ? `Top ${topN} shows games with a team in the top ${topN} by Power, plus tournament games. A conference shows every game its teams play. ` : ""}Tip-off times are in your time zone${tzName ? ` (${esc(tzName)})` : ""}. Today's finals stay here with the score until the day is over.</p>
      <div id="up"></div>
      <h2 class="day" style="margin-top:28px">Recent results</h2>
      <div id="res"></div>`;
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
        : all.length ? `<p class="faint" style="margin-top:16px">No games for these filters on ${dayLong(GV.day)}. There are ${all.length} in all.</p>` : "";
    }
    $("#up").innerHTML = html || `<p class="faint">No ${LG} games scheduled in the next week${q ? " for that team" : ""}.</p>`;
  };
  const drawRes = () => {
    const q = query();
    const rs = recent.filter((x) => (q ? hit(x, q) : keep(x)));
    $("#res").innerHTML = `<div class="card flush">${rs.slice(0, GV.nres).map(resRow).join("") || `<p class="faint" style="padding:16px">No games yet${rs.length === recent.length ? "" : " for these filters"}.</p>`}</div>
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
