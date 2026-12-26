// Matchups: any two teams, anywhere, with what moves the forecast.

import { esc, isNum, fmt, sgn, pct, ord, slugify, pctRank } from "../js/util.js";
import { LEAGUE, IS_PRO, BLOCKS, app } from "../js/league.js";
import { get, teams, TEAMS, STYLE, style, identities, arch } from "../js/data.js";
import { MODEL, VEC, loadModel, predict } from "../js/model.js";
import { strip as court, floor } from "../js/court.js";
import { teamShotChart } from "../js/shots.js";
import { logo, logoUrl, trailVars, gameVars, css } from "./colors.js";
import { versus, pick, words, strip, tape, whole, spread } from "./parts.js";
import { redraw, find, keep } from "./shell.js";

const clamp1 = (v) => Math.max(-1, Math.min(1, v));
const short = (t) => t.abbr || t.team;
const favored = (a, b, m) => (Math.abs(m) < 0.05 ? "Even" : `${esc(short(m > 0 ? a : b))} ${spread(m)}`);

// ---------------------------------------------------------------- the strips
// The ball rolls from half court toward the team each part favors. Numbers stay in the hover text.
const lane = (label, f, tip) => strip(label, court(47, 47 - f * 42, f > 0.04 ? "a" : f < -0.04 ? "b" : ""), null, tip);
// the parts of the forecast margin, (1 - w) x the linear parts + w x the network's
function forecastStrips(a, b, r) {
  const parts = [["Team strength", r.parts.ratings, "Ratings from every game this season"], ["Site and travel", r.parts.site, "Home court, travel, and rest"],
    ["Injuries", r.parts.injuries, "Players out, or back, compared with each team’s usual lineup"], ["Matchup", MODEL.w_net * (r.muN - r.muL), "How the neural network’s read of these two styles moves the line"]];
  return parts.map(([label, v, why]) => lane(label, Math.abs(v) < 0.3 ? 0 : clamp1(v / 10), `${why}. ${Math.abs(v) < 0.05 ? "No edge" : `${(v > 0 ? a : b).team} +${fmt(Math.abs(v))} points`}.`)).join("");
}
// Each factor counts both ends of the floor: one team's offense against the other's defense, and the other way.
// [name, offense stat, 1 if higher is better, defense stat, the same]
const FACTORS = [["Scoring", "eff_o", 1, "eff_d", -1], ["Three-point shooting", "tp_o", 1, "tp_d", -1], ["Inside scoring", "twop_o", 1, "twop_d", -1],
  ["Turnovers", "tov_o", -1, "tov_d", 1], ["Offensive rebounding", "orb_o", 1, "orb_d", -1], ["Free throws", "ftr_o", 1, "ftr_d", -1]];
const rankOf = (k, v, s) => 1 + Object.values(TEAMS).filter((t) => isNum(t[k]) && s * (t[k] - v) > 0).length;
function floorStrips(a, b) {
  const all = Object.values(TEAMS), n = all.length;
  const good = (k, v, s) => { const p = pctRank(all.map((t) => t[k]).filter(isNum), v); return s > 0 ? p : 1 - p; };
  return FACTORS.map(([label, ko, so, kd, sd]) => {
    const edge = (o, d) => good(ko, o[ko], so) - good(kd, d[kd], sd), f = (edge(a, b) - edge(b, a)) / 2;   // over 0 favors a
    const line = (o, d) => `${o.team} offense ${ord(rankOf(ko, o[ko], so))}, ${d.team} defense ${ord(rankOf(kd, d[kd], sd))}`;
    return lane(label, Math.abs(f) < 0.06 ? 0 : clamp1(f * 2.4), `${line(a, b)}. ${line(b, a)}. Ranks of ${n}.`);
  }).join("");
}

// ---------------------------------------------------------------- the tape
const SEASON = [["Offense", "eff_o", 1, 1, "Points per 100 possessions, adjusted for opponents"], ["Defense", "eff_d", 1, -1, "Points allowed per 100 possessions, adjusted for opponents"],
  ["Tempo", "adjt", 1, 0, "Possessions a game"], ["Shooting", "efg_o", 1, 1, "Effective field goal percentage: a made three counts as one and a half"], ["Turnovers", "tov_o", 1, -1, "Turnovers per 100 plays"],
  ["Rebounds", "orb_o", 1, 1, "Share of its own misses the team gets back"], ["Free throws", "ftr_o", 1, 1, "Free throws taken per 100 shots"], ["Injuries", "injury_pts", 1, 1, "Points a game from players out, or back"],
  ["Star", "star", 1, 1, "The best player’s Value"], ["Bench", "bench", 2, 1, "Share of the minutes that go to the bench"]];
function seasonTape(a, b) {
  const rows = SEASON.filter(([, k]) => isNum(a[k]) && isNum(b[k])).map(([label, k, d, s, tip]) => {
    const f = k === "injury_pts" ? sgn : fmt, x = k === "bench" ? 100 : 1, dd = k === "bench" ? 0 : d, gap = s * (a[k] - b[k]);
    return [label, f(x * a[k], dd), f(x * b[k], dd), Math.abs(gap) < 1e-9 ? "" : gap > 0 ? "a" : "b", tip];
  });
  const record = (t) => `${t.wins}–${t.losses}`, by = a.rank < b.rank ? "a" : "b";
  return tape([["Power rank", ord(a.rank), ord(b.rank), by, "Our ranking of every team in the league"], ["Record", record(a), record(b), ""], ...rows]);
}
// the team styles that differ most, or all of them, each as a word at either end
const pole = (f, p) => (p < 0.34 ? f.low : p > 0.66 ? f.high : "Middle");
function styleTape(ca, cb, all) {
  let rows = BLOCKS.flatMap(([k]) => STYLE.blocks[k].factors.map((f, i) => ({ f, a: ca.blocks[k].pct[i], b: cb.blocks[k].pct[i] })));
  if (!all) rows = rows.sort((x, y) => Math.abs(y.a - y.b) - Math.abs(x.a - x.b)).slice(0, 5);
  return tape([["Roster", ...[ca, cb].map((c) => esc(arch("roster", c.blocks.roster.primary).name)), ""], ...rows.map(({ f, a, b }) => [f.name, esc(pole(f, a)), esc(pole(f, b)), "", f.desc])]);
}

// ---------------------------------------------------------------- a playoff series
// best of n, from the chances in one home and one road game and the league's order of home games
function seriesProb(ph, pa, n, sites) {
  const need = Math.floor(n / 2) + 1, memo = {};
  const f = (a, b) => {
    if (a >= need) return 1;
    if (b >= need) return 0;
    const k = `${a},${b}`;
    if (!(k in memo)) { const p = sites[a + b] ? ph : pa; memo[k] = p * f(a + 1, b) + (1 - p) * f(a, b + 1); }
    return memo[k];
  };
  return f(0, 0);
}
function series(A, B, type) {
  const plan = VEC.playoff_format || {}, lengths = [...new Set(plan.rounds || [7])].sort((x, y) => x - y);
  const homes = (n) => (plan.patterns || {})[n] || [1, 1, 0, 0, 1, 0, 1].slice(0, n), t = type === "reg" ? "ncaa" : type;
  const home = predict(A, B, { loc: 1, type: t, venue: null }).p, road = predict(A, B, { loc: -1, type: t, venue: null }).p;
  const row = (label, x, y) => `<tr><td class="l">${label}</td><td>${pct(x)}</td><td>${pct(y)}</td></tr>`;
  return `<section class="sec"><h2>In the playoffs</h2><table class="tbl plain three"><thead><tr><th class="l">${esc(A)} win</th><th>Home court</th><th>Without it</th></tr></thead><tbody>
    ${row("One game", home, road)}${lengths.filter((n) => n > 1).map((n) => row(`Best of ${n}`, seriesProb(home, road, n, homes(n)), 1 - seriesProb(1 - road, 1 - home, n, homes(n)))).join("")}</tbody></table></section>`;
}

// ---------------------------------------------------------------- the page
const S = { chart: "loc", styles: false };
// the game on the schedule between these two at this site, if there is one, so this page and Games show the same forecast
const onSchedule = (games, st) => (games ? games.upcoming : []).find((x) => st.type === "reg" && x.loc !== 0 && ((x.team_a === st.a && x.team_b === st.b && st.site === (x.loc > 0 ? "a" : "b")) || (x.team_a === st.b && x.team_b === st.a && st.site === (x.loc > 0 ? "b" : "a"))));
function forecast(st, games) {
  const r = predict(st.a, st.b, { loc: st.site === "a" ? 1 : st.site === "b" ? -1 : 0, type: st.type, venue: st.site.startsWith("v") ? VEC.venues[+st.site.slice(1)] : null });
  const x = onSchedule(games, st), same = x && x.team_a === st.a;
  return x ? { ...r, p: same ? x.p_a : 1 - x.p_a, mu: same ? x.margin : -x.margin, ptsA: same ? x.pts_a : x.pts_b, ptsB: same ? x.pts_b : x.pts_a } : r;
}

async function viewMatchup(args, params) {
  const [T] = await Promise.all([teams(), loadModel(), style()]);
  const names = Object.keys(VEC.teams).filter((n) => T[n]).sort((x, y) => T[x].rank - T[y].rank), of = (k) => (names.includes(params.get(k)) ? params.get(k) : null);
  const st = { a: of("a") || names.find((n) => n !== of("b")), site: params.get("site") || (IS_PRO ? "b" : "neutral"), type: params.get("type") || (IS_PRO ? "reg" : "ncaa") };
  st.b = of("b") && of("b") !== st.a ? of("b") : names.find((n) => n !== st.a);
  if (st.site.startsWith("v") && !VEC.venues[+st.site.slice(1)]) st.site = "neutral";
  let more = {};   // both teams' files and styles, which land after the forecast is up
  const [games, ids, lg] = await Promise.all([get("games.json", true), identities(), get("shots_league.json", true)]);
  const load = async () => {
    const { a, b } = st, [fa, fb] = await Promise.all([a, b].map((n) => get(`teams/${slugify(n)}.json`, true)));
    if (st.a === a && st.b === b) more = { a, b, fa, fb };
  };
  await load();
  const card = (t) => (ids && t.espn_id ? ids.byId[String(t.espn_id)] : null);
  const html = () => {
    const a = T[st.a], b = T[st.b], r = forecast(st, games), home = st.site === "a" ? "a" : st.site === "b" ? "b" : "", ca = card(a), cb = card(b);
    const venues = [...new Set(VEC.venues.map((v) => v.group))].map((g) => ({ label: g, opts: VEC.venues.map((v, i) => [`v${i}`, v.city, v.city.split(",")[0], v.group]).filter((o) => o[3] === g) }));
    const sites = [["b", `At ${st.b}`, `At ${short(b)}`], ["a", `At ${st.a}`, `At ${short(a)}`], ["neutral", "Neutral site", "Neutral"], ...venues];
    const types = IS_PRO ? [["reg", "Regular season"], ["ncaa", "Playoffs"], ...(LEAGUE === "nba" ? [["conf", "Play-in"]] : [])] : [["ncaa", "NCAA tournament"], ["reg", "Regular season"], ["conf", "Conference tournament", "Conf. tournament"]];
    const side = (t, n, p, pts) => ({ t, name: n, num: Math.round(pts), p });
    // 30 teams fit the phone's own list; 365 need the search box
    const menu = (k) => (IS_PRO ? `<select class="tap ${k}" data-set="${k}" aria-label="${k === "a" ? "First" : "Second"} team">${names.slice().sort().map((n) => `<option${n === st[k] ? " selected" : ""}>${esc(n)}</option>`).join("")}</select>`
      : `<button class="tap ${k}" data-team="${k}" aria-label="${k === "a" ? "First" : "Second"} team: ${esc(st[k])}. Change it."></button>`);
    const has = lg && more.a === st.a && more.b === st.b && more.fa && more.fb && more.fa.shots && more.fb.shots && lg.seasons[String(lg.season)];
    const chart = (shots, t, end) => `<figure><figcaption>${logo(t)}${esc(short(t))} ${end === "o" ? "offense" : "defense"}</figcaption>${teamShotChart(shots[end] || [], String(lg.season), S.chart, lg, end === "d", 0)}</figure>`;
    return `<h1 class="sr">Matchups</h1><div style="${css(trailVars(a, b, home))}"><div class="open late">
      <div><div><div class="hold">${versus(side(a, st.a, r.p, r.ptsA), side(b, st.b, 1 - r.p, r.ptsB), { home, menus: true })}${menu("a")}${menu("b")}</div>
      <div class="line"><b>${favored(a, b, r.mu)}</b><span>${pick("site", sites, st.site, "Where they play")}${pick("type", types, st.type, "Kind of game")}</span></div></div>
        <section class="sec first"><h2>This season</h2>${seasonTape(a, b)}</section>
        ${IS_PRO ? series(st.a, st.b, st.type) : ""}
        ${STYLE && ca && cb ? `<section class="sec"><div class="hd"><h2>Styles</h2>${words("styles", [["0", "Biggest gaps"], ["1", "All"]], S.styles ? "1" : "0")}</div>${styleTape(ca, cb, S.styles)}</section>` : ""}</div>
      <div><div class="wood" style="${css(gameVars(a, b, home))}">${floor(clamp1(-r.mu / 10), logoUrl(a), logoUrl(b))}</div>
        <div class="strips wood">${forecastStrips(a, b, r)}</div>
        <section class="sec"><h2>On the floor</h2><div class="strips wood">${floorStrips(a, b)}</div></section></div></div>
      ${has ? `<section class="sec"><div class="hd"><h2>Shots</h2>${words("chart", [["loc", "Shots"], ["zones", "Zones"]], S.chart)}</div><div class="courts">${chart(more.fa.shots, a, "o")}${chart(more.fb.shots, b, "d")}${chart(more.fb.shots, b, "o")}${chart(more.fa.shots, a, "d")}</div></section>` : ""}</div>`;
  };
  const moved = () => { keep(st); return "roll"; };
  // picking the other side's team trades places
  const team = (k) => (n) => {
    const other = k === "a" ? "b" : "a";
    if (st[other] === n) { [st.a, st.b] = [st.b, st.a]; if (/^[ab]$/.test(st.site)) st.site = st.site === "a" ? "b" : "a"; } else st[k] = n;
    load().then(() => redraw());
    return moved();
  };
  const page = { title: "Matchups", html, set: { a: team("a"), b: team("b"), site(v) { st.site = v; return moved(); }, type(v) { st.type = v; return moved(); }, chart(v) { S.chart = v; return ""; }, styles(v) { S.styles = v === "1"; return ""; } } };
  const ask = (e) => { const x = e.target.closest("[data-team]"); if (x) find((n) => { page.set[x.dataset.team](n); redraw("roll"); }); };
  app.addEventListener("click", ask);
  page.leave = () => app.removeEventListener("click", ask);
  return page;
}

// ---------------------------------------------------------------- the panel beside the list of games on a wide screen
function gamePanel(g) {
  const side = (k) => ({ t: g[k].t, name: g[k].name, num: g[k].pts, p: k === "a" ? g.p : 1 - g.p, has: g[k].has });
  const known = MODEL && g.state === "pre" && VEC.teams[g.a.name] && VEC.teams[g.b.name];
  const f = g.pre >= 0.5 ? g.a : g.b, before = `${esc(short(f.t))} ${isNum(g.m) ? spread(g.m) : ""}, ${whole(Math.max(g.pre, 1 - g.pre))}% before the game`;
  const strips = known ? `<div class="wood" style="${css(gameVars(g.a.t, g.b.t, g.home))}">${floor(clamp1(-g.m / 10), logoUrl(g.a.t), logoUrl(g.b.t))}</div><div class="strips wood">${forecastStrips(g.a.t, g.b.t, predict(g.a.name, g.b.name, { loc: g.home ? -1 : 0, type: "reg", venue: null }))}</div>` : "";
  return `<div style="${css(trailVars(g.a.t, g.b.t, g.home))}">${versus(side("a"), side("b"), { home: g.home, state: g.state })}
    <div class="line"><b>${g.state === "pre" ? favored(g.a.t, g.b.t, g.m) : g.state === "in" ? esc(g.clock) : "Final"}</b><span>${g.state !== "pre" ? before : g.home ? `at ${esc(g.b.name)}` : esc(g.tag || "Neutral site")}</span></div>${strips}</div>`;
}

export { viewMatchup, gamePanel };
