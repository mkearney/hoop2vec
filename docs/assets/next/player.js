// A player's own page: Impact on the team's colors, where the shots come from, where the player ranks, and every season.

import { esc, isNum, fmt, sgn, ord, slugify, pctRank } from "../js/util.js";
import { IS_PRO, ESPN_ONLY, LG, GAME_MIN, PDEF, seasonLabel, href } from "../js/league.js";
import { get, teams, TEAMS } from "../js/data.js";
import { strip as court } from "../js/court.js";
import { FEW, shotChart } from "../js/shots.js";
import { teamVars, css, TRAIL } from "./colors.js";
import { lead, pick, words, strip, hurt } from "./parts.js";
import { facts, key, ledger, slides } from "./profile.js";
import { textOf } from "./table.js";
import { keep } from "./shell.js";

const playerHref = (team, pid) => href("player", slugify(team), pid);
const feet = (v) => `${Math.floor(Math.round(v) / 12)}'${Math.round(v) % 12}"`;

// ---------------------------------------------------------------- injuries
// A label from the injury report, like "Out (Hip)", in parts. A team's file also has the news behind it (inj_note) and when
// the player should be back (inj_ret). Some labels hold the news instead, and that gets split the same way.
function injury(p) {
  const s = String(p.status || ""), i = s.indexOf(" (");
  let part = i < 0 ? "" : s.slice(i + 2).replace(/\)$/, ""), note = p.inj_note || "";
  if (part.length > 30) { note = note || part; const m = /\(([^()]{1,30})\)/.exec(part); part = m ? m[1] : ""; }
  const kind = (i < 0 ? s : s.slice(0, i)).toLowerCase().replaceAll("-", " ");
  return { kind, part: part.toLowerCase(), note, back: p.inj_ret || "", maybe: !/^out/.test(kind) };
}
const injuryText = (p) => { const x = injury(p); return `${x.kind[0].toUpperCase()}${x.kind.slice(1)}${x.part ? `, ${x.part}` : ""}`; };

// ---------------------------------------------------------------- where the player ranks
// One strip of court for each number, further for a better one, among everyone who plays 15 minutes a game.
// [field, name, digits, whether it counts from zero]
const PROFILE = [["value", "Value", 1, 1], ["wpa", "WPA", 2, 1], ["wpa_g", `WPA per ${GAME_MIN} minutes`, 1, 1], ["ts", "True shooting", 1], ["usg", "Usage", 1],
  ["ast_pct", "Assist rate", 1], ["orb_pct", "Offensive rebounds", 1], ["drb_pct", "Defensive rebounds", 1], ["stl_pct", "Steals", 1], ["blk_pct", "Blocks", 1]];
const place = (pool, p, k) => { const xs = pool.map((x) => x[k]).filter(isNum); return { p: Math.min(1, pctRank(xs, p[k])), at: ord(Math.min(xs.length, 1 + xs.filter((v) => v > p[k]).length)) }; };
const profile = (p, pool) => PROFILE.filter(([k]) => isNum(p[k])).map(([k, label, d, plus]) => { const x = place(pool, p, k); return strip(label, court(0, 1.5 + 91 * x.p), x.at, PDEF[k], (plus ? sgn : fmt)(p[k], d)); }).join("");

// ---------------------------------------------------------------- every season
// [field, name, digits, tip, how a career adds up: "sum", "g" (by games), "min" (by minutes), or nothing]
const COLS = [["ppg", "Pts", 1, PDEF.ppg, "g"], ["rpg", "Reb", 1, PDEF.rpg, "g"], ["apg", "Ast", 1, PDEF.apg, "g"],
  ["val", "Value", 1, ESPN_ONLY ? `The season’s Value before it’s pulled toward the prior: points per 100 possessions compared with an average ${LG} player.` : "The season’s Value: points per 100 possessions compared with an average D-I player. Box plus/minus before 2014–15.", "min"],
  ["wpa", "WPA", 2, PDEF.wpa, "sum"], ["g", "Games", 0, PDEF.g, "sum"], ["mpg", "Min", 1, PDEF.mpg, "g"], ["ts", "TS%", 1, PDEF.ts], ["tp", "3P%", 1, PDEF.tp_pct, "g"], ["ft", "FT%", 1, PDEF.ft_pct], ...(ESPN_ONLY ? [] : [["usg", "Usage", 1, PDEF.usg]]), ["spg", "Stl", 1, PDEF.spg, "g"], ["bpg", "Blk", 1, PDEF.bpg, "g"]];
function career(rows) {
  if (!rows || !rows.length) return `<p class="none">No seasons yet.</p>`;
  const cols = COLS.filter(([k]) => k !== "wpa" || rows.some((r) => isNum(r.wpa))), show = (k, v, d) => textOf({ k, d, sign: k === "val" || k === "wpa" }, { [k]: v });
  const add = ([k, , d, , by]) => {
    const xs = rows.filter((r) => isNum(r[k])), w = (r) => (r.g || 0) * (by === "min" ? r.mpg || 0 : 1), all = xs.reduce((t, r) => t + w(r), 0);
    return !by || !xs.length ? "" : show(k, by === "sum" ? xs.reduce((t, r) => t + r[k], 0) : all ? xs.reduce((t, r) => t + w(r) * r[k], 0) / all : null, d);
  };
  const line = (r) => ({ season: seasonLabel(r.season), t: TEAMS[r.team], name: r.team || "", href: TEAMS[r.team] ? href("team", slugify(r.team)) : "", cells: [...(IS_PRO ? [] : [esc(r.cls || "–")]), ...cols.map(([k, , d]) => show(k, r[k], d))] });
  return ledger([...(IS_PRO ? [] : [["Class", PDEF.cls]]), ...cols.map(([, name, , tip]) => [name, tip])], rows.slice().reverse().map(line), rows.length > 1 ? [...(IS_PRO ? [] : [""]), ...cols.map(add)] : null);
}

// ---------------------------------------------------------------- the page
// what the player does, from the style role in the data or the listed position
const DOES = { "Scoring PG": "scoring point guard", "Pure PG": "pure point guard", "Combo G": "combo guard", "Wing G": "wing guard", "Wing F": "wing forward", "Stretch 4": "stretch four", "PF/C": "big", PG: "point guard", SG: "shooting guard", G: "guard", SF: "small forward", PF: "power forward", F: "forward", C: "center" };
const YEAR = { R: "rookie", Fr: "freshman", So: "sophomore", Jr: "junior", Sr: "senior" };
async function viewPlayer([slug, id], params) {
  const [d] = await Promise.all([get("players.json"), teams()]), pid = Number(id), p = d.players.find((x) => x.pid === pid && slugify(x.team) === slug) || d.players.find((x) => x.pid === pid);
  const [file, lg] = await Promise.all([get(`players/${slug}.json`, true), get("shots_league.json", true)]), none = { career: [], zones: {}, shots: {} };
  const rec = (file && file.players[String(pid)]) || none, post = rec.post || none;   // the pros' playoffs have their own seasons and shots
  if (!p && !rec.career.length) return { title: "Player not found", html: () => `<h1 class="sr">Player not found</h1><p class="none">There’s no player at this address. <a class="link" href="${href("players")}">All players</a></p>` };
  const name = p ? p.name : `Player ${pid}`, team = p ? p.team : file.team, t = TEAMS[team], last = rec.career[rec.career.length - 1] || {};
  // each season with shots, then its playoffs
  const seasons = (r) => [...new Set([...Object.keys(r.zones || {}), ...Object.keys(r.shots || {})])].map(Number);
  const charts = [...seasons(rec).map((s) => [s, rec]), ...seasons(post).map((s) => [s, post])].sort((a, b) => b[0] - a[0]), nameOf = ([s, r]) => `${s}${r === post ? "p" : ""}`;
  const usual = charts.find((c) => c[1] === rec) || charts[0], asked = charts.find((c) => nameOf(c) === params.get("season")) || usual;
  const S = { season: asked ? nameOf(asked) : "", chart: params.get("view") === "zones" ? "zones" : "loc", phase: params.get("phase") === "post" && post.career.length ? "post" : "" };

  const shots = () => {
    const at = charts.find((c) => nameOf(c) === S.season);
    if (!at) return `<section class="sec"><h2>Shot chart</h2><p class="none">No shots in the play-by-play yet.</p></section>`;
    const [s, from] = at, spots = from.shots && from.shots[s], L = lg && lg.seasons[String(s)], mode = spots ? S.chart : "zones";
    const broad = L && L.scheme !== "full" ? `The play-by-play didn’t record ${L.scheme === "coarse" ? "shot distances or locations" : "court locations"} this season, so the zones are broader.` : !spots && L ? "Exact spots weren’t kept for this season, so the chart shows zones." : "";
    const chart = shotChart(String(s), mode, from, lg, false, 0);
    return `<section class="sec shots"><div class="hd"><h2 class="sr">Shot chart</h2><div class="picks">${charts.length > 1 ? pick("season", charts.map((c) => [nameOf(c), `${seasonLabel(c[0])}${c[1] === post ? " playoffs" : ""}`]), S.season, "Season") : ""}${spots ? words("chart", [["loc", "Shots"], ["zones", "Zones"]], mode) : ""}</div></div>
      ${chart}${key("Better than average there", "Worse", chart.includes(FEW) && "Too few to say")}${broad ? `<p class="acc">${broad}</p>` : ""}</section>`;
  };
  const html = () => {
    const at = t ? `<a href="${href("team", slugify(team))}">${esc(team)}</a>` : esc(team || ""), who = p ? [DOES[p.role] || DOES[p.pos], p.ht ? feet(p.ht) : "", YEAR[p.cls] || (p.cls ? `${ord(Number(p.cls))} year` : "")] : [], n = d.players.filter((x) => isNum(x.impact)).length;
    const pool = d.players.filter((x) => x.mpg >= 15), rank = p ? profile(p, pool) : "", stat = (label, k) => [label, fmt(p[k]), isNum(p[k]) ? place(pool, p, k).at : "", PDEF[k]], x = p && p.status ? injury(p) : null;
    return `<div class="open"><div><div>${lead(t, { name, sub: [at, ...who.filter(Boolean).map(esc)].join(", "), num: sgn(p ? p.impact : last.val), cap: p ? `Impact${isNum(p.impact_rank) ? `, ${ord(p.impact_rank)} of ${n.toLocaleString()}` : ""}` : `Value in ${seasonLabel(last.season)}` })}
      ${x ? `<div class="line"><b>${hurt(x.maybe)} ${esc(injuryText(p))}</b></div>` : ""}
      ${p ? facts([stat("Points", "ppg"), stat("Rebounds", "rpg"), stat("Assists", "apg"), ["Minutes", fmt(p.mpg), `${p.g} games`, PDEF.mpg]]) : ""}</div>
        ${rank ? `<section class="sec"><div class="hd"><h2>Ranks</h2><span>${p.mpg >= 15 ? "Among" : "Against"} ${pool.length.toLocaleString()} players with 15+ minutes</span></div><div class="strips wood two-up" style="${css(teamVars(t, TRAIL))}">${rank}</div></section>` : ""}</div>
      <div>${shots()}</div></div>
      <section class="sec"><div class="hd"><h2>Career</h2>${post.career.length ? words("phase", [["", "Regular season"], ["post", "Playoffs"]], S.phase) : ""}</div>${career((S.phase ? post : rec).career)}</section>`;
  };
  const set = (k) => (v) => { S[k] = v; keep({ season: usual && S.season === nameOf(usual) ? "" : S.season, view: S.chart === "zones" ? "zones" : "", phase: S.phase }); return ""; };
  return { title: [name, team].filter(Boolean).join(", "), html, after: slides, set: { season: set("season"), chart: set("chart"), phase: set("phase") } };
}

export { viewPlayer, playerHref, injury, injuryText };
