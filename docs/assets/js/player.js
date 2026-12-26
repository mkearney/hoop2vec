// A player's own page: shot chart, profile, and career table.

import { $, esc, isNum, fmt, sgn, ord, slugify, dayKey, pctRank } from "./util.js";
import { app, IS_PRO, ESPN_ONLY, LG, GAME_MIN, PDEF, seasonLabel, href } from "./league.js";
import { logo, tcOf } from "./colors.js";
import { seg, onSeg } from "./controls.js";
import { floorRow } from "./court.js";
import { shotChart } from "./shots.js";
import { get, TEAMS, teams, teamLink } from "./data.js";
import { htFmt } from "./players.js";

// ================================================================ PLAYER PAGES (career + shot chart)
const playerHref = (team, pid) => href("player", slugify(team), pid);
// Injury labels: "Out (Hip)" plus, on team rosters, the feed's news line (inj_note) and estimated return (inj_ret).
// Data published before those fields carried the whole news line in the label ("Out (Landale (hip) is out…)"):
// that gets split the same way, with the body part pulled from the first parentheses.
const injParts = (p) => {
  const s = String(p.status || ""), i = s.indexOf(" (");
  let part = i < 0 ? "" : s.slice(i + 2).replace(/\)$/, ""), note = p.inj_note || "";
  if (part.length > 30) { note = note || part; const m = /\(([^()]{1,30})\)/.exec(part); part = m ? m[1] : ""; }
  return { label: i < 0 ? s : s.slice(0, i), part: part.toLowerCase(), note, ret: p.inj_ret };
};
const injShort = (p) => { const x = injParts(p); return x.label + (x.part ? ` · ${x.part}` : ""); };   // "Out · hip"
const injPill = (p) => `<span class="pill bad" title="${esc(injParts(p).note || injShort(p))}">✚ ${esc(injShort(p))}</span>`;
const injNote = (p) => {
  const x = injParts(p), back = x.ret && x.ret >= dayKey(new Date()) ? `Est. return ${new Date(x.ret + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" })}. ` : "";
  return back || x.note ? `<div class="inj-note" title="Tap to show all">${esc(back)}${esc(x.note)}</div>` : "";
};
document.addEventListener("click", (e) => { const n = e.target.closest(".inj-note"); if (n) n.classList.toggle("open"); });
// cls "stretch": the link covers its whole .linkrow, so a tap anywhere on a leaderboard row opens the player
const playerLink = (p, cls = "") => (p.pid ? `<a href="${playerHref(p.team, p.pid)}" class="plink ${cls}"><b>${esc(p.name)}</b></a>` : `<b>${esc(p.name)}</b>`);
function careerTable(rows) {
  if (!rows || !rows.length) return `<p class="muted">No season lines yet.</p>`;
  const valLab = "Value";
  const cols = [["g", "G", 0, PDEF.g], ["mpg", "MPG", 1, PDEF.mpg], ["ppg", "PTS", 1, PDEF.ppg], ["rpg", "REB", 1, PDEF.rpg], ["apg", "AST", 1, PDEF.apg],
    ["spg", "STL", 1, PDEF.spg], ["bpg", "BLK", 1, PDEF.bpg], ["tp", "3P%", 1, PDEF.tp_pct],
    ["ft", "FT%", 1, PDEF.ft_pct], ["ts", "TS%", 1, PDEF.ts]]
    .concat(ESPN_ONLY ? [] : [["usg", "Usg%", 1, PDEF.usg]])
    .concat([["val", valLab, 1, ESPN_ONLY ? `The season's Value before it's pulled toward the prior: points per 100 possessions compared with an average ${LG} player.`
      : "The season's Value: points per 100 possessions compared with an average D-I player. Box plus/minus before 2014–15."]])
    .concat(rows.some((r) => isNum(r.wpa)) ? [["wpa", "WPA", 2, PDEF.wpa]] : []);
  const body = rows.slice().reverse().map((r) => `<tr><td class="l">${seasonLabel(r.season)}</td>
      <td class="l">${TEAMS[r.team] ? teamLink(r.team) : esc(r.team || "")}</td>${IS_PRO ? "" : `<td class="faint">${esc(r.cls || "")}</td>`}
      ${cols.map(([k, , d]) => `<td class="num">${k === "val" || k === "wpa" ? sgn(r[k], d) : fmt(r[k], d)}</td>`).join("")}</tr>`).join("");
  // career per-game averages, weighted by games (minutes for MPG-weighted rates)
  const G = rows.reduce((s, r) => s + (r.g || 0), 0);
  const wavg = (k, w = (r) => r.g || 0) => { let n = 0, d = 0; rows.forEach((r) => { if (isNum(r[k])) { n += w(r) * r[k]; d += w(r); } }); return d ? n / d : null; };
  const sum = (k) => rows.reduce((s, r) => s + (isNum(r[k]) ? r[k] : 0), 0);
  const totals = rows.length > 1 ? `<tr class="total"><td class="l"><b>Career</b></td><td class="l faint small">${rows.length} seasons</td>${IS_PRO ? "" : "<td></td>"}
      ${cols.map(([k, , d]) => `<td class="num">${k === "g" ? G : ["fg", "tp", "ft", "ts", "usg"].includes(k) ? "" : k === "wpa" ? sgn(sum(k), d) : k === "val" ? sgn(wavg(k, (r) => (r.g || 0) * (r.mpg || 0)), d) : fmt(wavg(k), d)}</td>`).join("")}</tr>` : "";
  return `<div class="tbl-wrap"><table class="career"><thead><tr><th class="l nosort">Season</th><th class="l nosort">Team</th>${IS_PRO ? "" : `<th class="nosort">Yr</th>`}${cols.map(([, l, , t]) => `<th class="nosort" title="${esc(t || "")}">${l}</th>`).join("")}</tr></thead><tbody>${body}${totals}</tbody></table></div>`;
}
// The profile: where the player ranks among the league's rotation players (15+ minutes a game), one floor row each.
// [field, label, digits, signed]
const PROFILE = [["value", "Value", 1, true], ["impact", "Impact", 1, true], ["wpa", "WPA", 2, true], ["wpa_g", `WPA per ${GAME_MIN}`, 1, true], ["ppg", "Points", 1], ["ts", "True shooting", 1], ["usg", "Usage", 1],
  ["ast_pct", "Assist rate", 1], ["orb_pct", "Off. rebounds", 1], ["drb_pct", "Def. rebounds", 1], ["stl_pct", "Steals", 1], ["blk_pct", "Blocks", 1]];
function profile(p, all) {
  const pool = all.filter((x) => x.mpg >= 15);
  return PROFILE.filter(([k]) => isNum(p[k])).map(([k, lab, dg, signed]) => {
    const r = pctRank(pool.map((x) => x[k]).filter(isNum), p[k]);
    const tip = `${ord(100 * r)} percentile among ${LG} players with 15+ minutes a game. ${PDEF[k] || ""}`;
    return floorRow(lab, r, signed ? sgn(p[k], dg) : fmt(p[k], dg), tip);
  }).join("");
}
async function viewPlayer(slug, params, pidArg) {
  const [d] = await Promise.all([get("players.json"), teams()]);
  const pid = Number(pidArg);
  const p = d.players.find((x) => x.pid === pid && slugify(x.team) === slug) || d.players.find((x) => x.pid === pid);
  const [shard, lg] = await Promise.all([get(`players/${slug}.json`, true), get("shots_league.json", true)]);
  const rec = (shard && shard.players[String(pid)]) || { career: [], zones: {}, shots: {} };
  if (!p && !rec.career.length) { app.innerHTML = `<div class="card">Player not found. <a href="${href("players")}">All players</a></div>`; return; }
  const name = p ? p.name : `Player ${pid}`, team = p ? p.team : (shard && shard.team);
  document.title = [name, team, "hoop2vec"].filter(Boolean).join(" · ");
  const t = TEAMS[team];
  const line = p ? [["PTS", p.ppg], ["REB", p.rpg], ["AST", p.apg], ["MIN", p.mpg]].map(([k, v]) => `<div><b class="num">${fmt(v)}</b><span>${k}</span></div>`).join("") : "";
  // pros: the postseason's own career lines and shots, for a player who's been in one
  const post = rec.post || { career: [], zones: {}, shots: {} };
  const seasonsOf = (r) => [...new Set([...Object.keys(r.zones || {}), ...Object.keys(r.shots || {})])].map(Number);
  const charts = [...seasonsOf(rec).map((s) => [s, rec]), ...seasonsOf(post).map((s) => [s, post])].sort((a, b) => b[0] - a[0]);   // a season, then its playoffs
  let chart = charts.find(([s, r]) => s === Number(params.get("season")) && r === rec) || charts.find(([, r]) => r === rec) || charts[0];
  let mode = params.get("view") === "zones" ? "zones" : "loc";
  const bio = p ? [p.pos, htFmt(p.ht), IS_PRO ? (p.cls ? (p.cls === "R" ? "Rookie" : `Year ${p.cls}`) : "") : p.cls, p.role, p.conf].filter(Boolean) : [];
  const prof = p ? profile(p, d.players) : "";
  app.innerHTML = `<div class="wood player-page" data-tc="${esc(tcOf(t))}">
      <div class="card team-card">
        <div class="team-hero">${logo(t, "lg")}<div class="meta"><h1>${esc(name)}</h1>
          <div class="badges">${team ? `<a class="pill acc" href="${href("team", slugify(team))}">${esc(team)}</a>` : ""}${bio.map((b) => `<span class="pill">${esc(b)}</span>`).join("")}${p && p.status ? injPill(p) : ""}</div></div>
          ${line ? `<div class="hero-line" title="Per game, ${esc(String(p.g))} games">${line}</div>` : ""}</div>
      </div>
      <div class="section grid g2 top">
        <div class="card"><div class="chart-head"><h2>Shot chart</h2><div class="controls">
          ${charts.length ? `<select id="shseason" aria-label="Season">${charts.map((c, i) => `<option value="${i}" ${c === chart ? "selected" : ""}>${seasonLabel(c[0])}${c[1] === post ? " postseason" : ""}</option>`).join("")}</select>` : ""}
          <span id="shmode"></span></div></div>
          <div id="shchart"></div><p class="note" id="shnote"></p></div>
        ${prof ? `<div class="card"><h2>Profile</h2><div class="fr-list">${prof}</div></div>` : ""}
      </div>
      <div class="section card flush"><div class="chart-head" style="padding:16px 20px 6px"><h2>Career</h2>${post.career.length ? seg("cphase", [["reg", "Regular season"], ["post", "Postseason"]], "reg") : ""}</div>
        <div id="career">${careerTable(rec.career)}</div></div></div>`;
  if (post.career.length) onSeg("cphase", (v) => { $("#career").innerHTML = careerTable((v === "post" ? post : rec).career); });
  const draw = () => {
    const [season, from] = chart || [];
    const has = from && from.shots && from.shots[season];
    if (!has && mode === "loc") mode = "zones";
    $("#shmode").innerHTML = has ? seg("shm", [["loc", "Shots"], ["zones", "Zones"]], mode) : "";
    if (has) onSeg("shm", (v) => { mode = v; draw(); });
    $("#shchart").innerHTML = chart ? shotChart(String(season), mode, from, lg) : `<p class="muted">No play-by-play shots yet.</p>`;
    const L = lg && lg.seasons[String(season)];
    $("#shnote").innerHTML = !chart ? "" : `<span class="shot-key" title="FG% from each zone against the ${LG} average there. Full color is 10 points."><span><i style="background:var(--heat-pos)"></i>Above ${LG} avg</span><span><i style="background:var(--heat-neg)"></i>Below</span></span>`
      + (L && L.scheme !== "full" ? ` The play-by-play didn't record ${L.scheme === "coarse" ? "shot distances or locations" : "court locations"} this season, so zones are broader.` : "")
      + (!has && L && L.scheme === "full" ? " Exact spots weren't kept for this season, so the chart shows zones." : "");
  };
  draw();
  const sel = $("#shseason");
  if (sel) sel.addEventListener("change", () => { chart = charts[Number(sel.value)]; mode = "loc"; draw(); });
}

export { playerHref, injShort, injPill, injNote, playerLink, viewPlayer };
