// A team's own page.

import { $, esc, isNum, fmt, sgn, pct, ord, slugify, pctRank } from "./util.js";
import { app, IS_PRO, PDEF, TOPN, GAME_MIN, BLOCKS, href } from "./league.js";
import { logo, tcOf } from "./colors.js";
import { showTip, hideTip } from "./tooltip.js";
import { get, locWord, teams, availChip, teamLink, LAB_ICON, labHref, STYLE, style, identities, arch } from "./data.js";
import { floorRow } from "./court.js";
import { seg, onSeg } from "./controls.js";
import { injPill, injNote, playerLink } from "./player.js";
import { teamShotChart } from "./shots.js";
import { LIVE_ON } from "./live.js";

// ================================================================ TEAM
// Power (the number the page leads with; saved daily since Dec 2026) in the team color, AdjEM for the whole season
// as a thinner gray line. Both share the dates in d.history, so a day with only one of them leaves a gap in the other.
function ratingChart(el, hist, color) {
  const rows = hist.filter((h) => isNum(h.adjem) || isNum(h.power));
  const S = [
    { k: "power", rk: "power_rank", label: "Power", stroke: color, w: 2.5 },
    { k: "adjem", rk: "rank", label: "AdjEM", stroke: "var(--text-3)", w: 1.5 },
  ].filter((s) => rows.some((h) => isNum(h[s.k])));
  if (rows.length < 2 || !S.length) { el.innerHTML = `<p class="faint small">Not enough games yet.</p>`; return; }
  const W = 560, H = 210, P = { l: 34, r: 66, t: 14, b: 24 };
  const ys = rows.flatMap((h) => S.map((s) => h[s.k]).filter(isNum));
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = Math.max(2, (hi - lo) * 0.15); lo -= pad; hi += pad;
  const x = (i) => P.l + (i / (rows.length - 1)) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  let grid = "";
  for (let i = 0; i <= 4; i++) {
    const v = lo + ((hi - lo) * i) / 4;
    grid += `<line class="grid-line" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${P.l - 6}" y="${y(v) + 3}" text-anchor="end">${v.toFixed(0)}</text>`;
  }
  const labels = [0, Math.floor(rows.length / 2), rows.length - 1].map((i) => `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${rows[i].date.slice(5)}</text>`).join("");
  // the end of each line: a dot, and its value in the right margin, nudged apart when the two ends are close
  const ends = S.map((s) => { const i = rows.map((h) => isNum(h[s.k])).lastIndexOf(true); return { s, i, v: rows[i][s.k], r: rows[i][s.rk] }; });
  ends.forEach((e) => (e.ty = y(e.v) + 4));
  if (ends.length === 2 && Math.abs(ends[0].ty - ends[1].ty) < 14) {
    const [a, b] = ends[0].v >= ends[1].v ? ends : [ends[1], ends[0]];
    const mid = (a.ty + b.ty) / 2; a.ty = mid - 7; b.ty = mid + 7;
  }
  const lines = S.slice().reverse().map((s) => {
    let d = "", on = false;
    rows.forEach((h, i) => { if (isNum(h[s.k])) { d += `${on ? "L" : "M"}${x(i).toFixed(1)},${y(h[s.k]).toFixed(1)}`; on = true; } else on = false; });
    return `<path d="${d}" fill="none" stroke="${s.stroke}" stroke-width="${s.w}" stroke-linejoin="round" stroke-linecap="round"/>`;
  }).join("");
  const marks = ends.map((e) => {
    const main = e.s.k === "power" || S.length === 1;
    return `<circle cx="${x(e.i)}" cy="${y(e.v)}" r="${main ? 4 : 3}" fill="${e.s.stroke}" stroke="var(--surface)" stroke-width="2"/>
      <text x="${x(rows.length - 1) + 9}" y="${e.ty}" style="${main ? "fill:var(--text);font-weight:600" : ""}">${e.v.toFixed(1)}${isNum(e.r) ? ` · #${e.r}` : ""}</text>`;
  }).join("");
  el.innerHTML = `${S.length > 1 ? `<div class="slider-key">${S.map((s) => `<span><i class="k-line" style="background:${s.stroke};height:${s.w}px"></i>${s.label}</span>`).join("")}</div>` : ""}
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(S.map((s) => s.label).join(" and "))} through the season">
      ${grid}${lines}
      <line class="hover-line" id="hl" x1="0" x2="0" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      ${marks}${labels}
      <rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="hz"/></svg>`;
  const svg = $("svg", el), hz = $("#hz", el), hl = $("#hl", el);
  hz.addEventListener("mousemove", (e) => {
    const b = svg.getBoundingClientRect();
    const fx = ((e.clientX - b.left) / b.width) * W;
    const i = Math.max(0, Math.min(rows.length - 1, Math.round(((fx - P.l) / (W - P.l - P.r)) * (rows.length - 1))));
    hl.setAttribute("x1", x(i)); hl.setAttribute("x2", x(i)); hl.style.display = "";
    const h = rows[i];
    showTip(`<b>${h.date}</b>${S.filter((s) => isNum(h[s.k])).map((s) => `<br>${s.label}: ${h[s.k].toFixed(1)}${isNum(h[s.rk]) ? ` (#${h[s.rk]})` : ""}`).join("")}`, e);
  });
  hz.addEventListener("mouseleave", () => { hl.style.display = "none"; hideTip(); });
}

// The four factors and the rest, one strip of court each. The ball rolls from the left baseline, further for a better
// rank. so: 1 when a higher number is better, -1 when lower is.
const PROFILE = {
  offense: [["Scoring", "eff_o", 1], ["Three-point shooting", "tp_o", 1], ["Inside scoring", "twop_o", 1], ["Turnovers", "tov_o", -1],
    ["Offensive rebounding", "orb_o", 1], ["Free throws", "ftr_o", 1]],
  defense: [["Scoring", "eff_d", -1], ["Three-point shooting", "tp_d", -1], ["Inside scoring", "twop_d", -1], ["Turnovers", "tov_d", 1],
    ["Offensive rebounding", "orb_d", -1], ["Free throws", "ftr_d", -1]],
};
function endCard(t, all, side, shots) {
  const n = all.length;
  const rows = PROFILE[side].map(([lab, k, s]) => {
    if (!isNum(t[k])) return "";
    const vals = all.map((x) => x[k]).filter(isNum), p = pctRank(vals, t[k]);
    const rank = 1 + vals.filter((x) => s * (x - t[k]) > 0).length;
    return floorRow(lab, s > 0 ? p : 1 - p, `#${rank}`, `${fmt(t[k])}, ${ord(rank)} of ${n}`);
  }).join("");
  // the shot chart, drawn after the page lands (the Shots / Zones toggle redraws both)
  const head = `<div class="chart-head"><h2>${side === "offense" ? "Offense" : "Defense"}</h2>${shots && side === "offense" ? `<div class="controls"><span id="shmode"></span></div>` : ""}</div>`;
  const chart = shots ? `<div id="sh-${side}"></div><p class="note">${SHOT_KEY}</p>` : "";
  return `<div class="card end-card">${head}${chart}<div class="wood end-rows">${rows}</div></div>`;
}

// blue is good at both ends: the team shoots better than average, or its opponents shoot worse
const SHOT_KEY = `<span class="shot-key" title="FG% from each zone against the league average there. On defense, the opponents' FG%. Full color is 10 points."><span><i style="background:var(--heat-pos)"></i>Better than avg</span><span><i style="background:var(--heat-neg)"></i>Worse</span></span>`;

async function viewTeam(slug, params) {
  const T = await teams();
  await style();
  const name = Object.keys(T).find((n) => slugify(n) === slug);
  if (!name) { app.innerHTML = `<div class="card">Team not found. <a href="${href("ratings")}">All teams</a></div>`; return; }
  const t = T[name];
  const seasons = await get("seasons.json", true);
  const idSeason = Number(params.get("season")) || (seasons && seasons.current);
  const [d, ids] = await Promise.all([get(`teams/${slug}.json`), identities(idSeason)]);
  const card = ids && t.espn_id ? ids.byId[String(t.espn_id)] : null;
  const all = Object.values(T);
  const injChip = availChip(t);
  const stat = (k, v, r, tip = "") => `<div class="tile"${tip ? ` title="${esc(tip)}"` : ""}><span class="k">${k}</span><span class="v num">${v}</span><span class="r">${r}</span></div>`;
  const tiles = [
    stat("Power", sgn(t.power), `#${t.rank}`, "Points per 100 possessions better than an average team"), stat("Offense", fmt(t.eff_o), `#${t.eff_o_rank}`, "Points per 100 possessions, adjusted for opponents"),
    stat("Defense", fmt(t.eff_d), `#${t.eff_d_rank}`, "Points per 100 possessions allowed, adjusted for opponents"), stat("Tempo", fmt(t.adjt), `#${t.adjt_rank}`, `Possessions per ${GAME_MIN} minutes`),
    stat("Roster", fmt(t.roster), `#${t.roster_rank}`, "Strength from the players alone, in points per 100 possessions"), stat(`Win vs top ${TOPN}`, pct(t.win_vs_top25), "", `Chance to beat an average top-${TOPN} team on a neutral floor`),
  ].join("");

  const lg = d.shots ? await get("shots_league.json", true) : null;
  const shots = d.shots && lg && lg.seasons[String(lg.season)] ? d.shots : null;
  const ends = `<div class="section grid g2 top">${endCard(t, all, "offense", shots)}${endCard(t, all, "defense", shots)}</div>`;

  const sched = d.schedule.map((g) => {
    const opp = T[g.opp];
    // a game to come: the win chance opens it in Matchups, this team as Team A
    const type = g.type === "post" ? "ncaa" : g.type === "conftourney" && !IS_PRO ? "conf" : "reg";
    // a finished game with a live page links to it: win probability through the game and every play
    const score = LIVE_ON && g.id ? `<a class="num" href="${href("game", esc(g.id))}" title="Open the game: win probability and every play">${g.pts}-${g.opp_pts}</a>` : `${g.pts}-${g.opp_pts}`;
    const res = g.played ? `<span class="${g.pts > g.opp_pts ? "pos" : "neg"}"><b>${g.pts > g.opp_pts ? "W" : "L"}</b> ${score}</span>`
      : !isNum(g.p) ? "" : opp ? `<a class="lab-link" href="${labHref(name, g.opp, g.loc, type)}" title="Open this game in Matchups" aria-label="${esc(`${pct(g.p)} to win. Open this game in Matchups.`)}">${pct(g.p)}${LAB_ICON}</a>`
      : `<span class="muted">${pct(g.p)}</span>`;
    const pre = g.played && isNum(g.p) ? `<span class="faint small">pre-game ${pct(g.p)}</span>` : isNum(g.margin) && !g.played ? `<span class="faint small" title="Forecast spread: −7 means this team by 7">${sgn(-g.margin)}</span>` : "";
    return `<tr><td class="l faint">${g.date.slice(5)}</td><td class="l faint">${locWord(g.loc)}</td><td class="l">${opp ? teamLink(g.opp, opp) : esc(g.opp)}</td><td>${res}</td><td class="hide-sm">${pre}</td></tr>`;
  }).join("");
  const roster = d.roster.map((p) => `<tr><td class="l wrap">${playerLink({ name: p.player, pid: p.pid, team: name })}${p.status ? `<div class="small">${injPill(p)}</div>${injNote(p)}` : ""}</td>
      <td class="faint hide-xs">${esc(p.cls || "")}</td><td class="faint hide-sm">${p.inches ? `${Math.floor(p.inches / 12)}'${Math.round(p.inches % 12)}"` : ""}</td>
      <td class="num">${fmt(p.mpg)}</td><td class="num"><b>${sgn(p.value)}</b></td><td class="num hide-sm">${sgn(p.o)}</td><td class="num hide-sm">${sgn(p.d)}</td>
      <td class="num">${isNum(p.avail) ? pct(p.avail) : ""}</td></tr>`).join("");

  // the team's style, as tags under the name; the description is the hover text
  const tags = card && STYLE ? BLOCKS.map(([b]) => { const a = arch(b, card.blocks[b].primary);
    return `<span class="tag ${b === "offense" ? "o" : b === "defense" ? "d" : ""}" title="${esc(a.desc)}">${esc(a.name)}</span>`; }).join("") : "";

  app.innerHTML = `
      <div class="card team-card" data-tc="${esc(tcOf(t))}">
        <div class="team-hero">${logo(t, "lg")}<div class="meta"><h1>${esc(name)}</h1>
          <div class="badges"><span class="pill acc">#${t.rank} Power</span><span class="pill">${esc(t.conf || "")}</span><span class="pill">${t.wins}-${t.losses}</span>${injChip}${tags}</div></div>
          <a class="lab-a" href="${href("matchup")}?a=${encodeURIComponent(name)}">${LAB_ICON}Open in Matchups →</a></div>
      </div>
      <div class="section tiles">${tiles}</div>
      <div data-tc="${esc(tcOf(t))}">${ends}</div>
      <div class="section grid g2 top">
        <div class="card"><h2>${(d.history || []).some((h) => isNum(h.power)) ? "Power and AdjEM" : "AdjEM"} through the season</h2><div class="chart" id="hist" data-tc="${esc(tcOf(t))}"></div></div>
        <div class="card flush"><div style="padding:16px 20px 6px"><h2>Schedule</h2></div>
          <div class="tbl-wrap"><table><tbody>${sched}</tbody></table></div></div>
      </div>
      <div class="section card flush"><div style="padding:16px 20px 6px"><h2>Roster <a class="small" style="font-weight:500" href="${href("players")}?team=${encodeURIComponent(name)}">all stats →</a></h2></div>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Player</th>${[["cls", "Yr", "hide-xs"], ["ht", "Ht", "hide-sm"], ["mpg", "MPG"], ["value", "Value"], ["o", "Off", "hide-sm"], ["d", "Def", "hide-sm"], ["avail", "Avail"]].map(([k, l, c]) => `<th class="nosort ${c || ""}" title="${esc(PDEF[k])}">${l}</th>`).join("")}</tr></thead><tbody>${roster}</tbody></table></div></div>`;
  ratingChart($("#hist"), d.history || [], "var(--tc, var(--accent))");
  if (shots) {
    let mode = "loc";
    const draw = () => {
      $("#shmode").innerHTML = seg("shm", [["loc", "Shots"], ["zones", "Zones"]], mode);
      onSeg("shm", (v) => { mode = v; draw(); });
      $("#sh-offense").innerHTML = teamShotChart(shots.o || [], String(lg.season), mode, lg);
      $("#sh-defense").innerHTML = teamShotChart(shots.d || [], String(lg.season), mode, lg, true);
    };
    draw();
  }
}

export { viewTeam };
