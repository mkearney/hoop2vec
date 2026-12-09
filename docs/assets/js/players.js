// Players: the sortable, filterable table of every player.

import { $, $$, esc, isNum, fmt, etTime, sgn, pct, slugify, pctRank, heat } from "./util.js";
import { app, IS_W, IS_PRO, ESPN_ONLY, LG, PDEF } from "./league.js";
import { logo } from "./colors.js";
import { seg, onSeg } from "./controls.js";
import { get, TEAMS, teams, teamLink } from "./data.js";
import { injShort, playerLink } from "./player.js";

// ================================================================ PLAYERS
// [field, label, digits (null = text), lower is better]; the definition comes from PDEF
const pc = (k, label, dg, inv) => [k, label, dg, PDEF[k] || "", inv];
const PCOLS = {
  overview: [pc("impact", "Impact", 1), pc("value", "Value", 1), pc("o", "Off", 1), pc("d", "Def", 1), pc("mpg", "MPG", 1),
    pc("ppg", "PPG", 1), pc("rpg", "RPG", 1), pc("apg", "APG", 1), pc("usg", "Usg%", 1), pc("ts", "TS%", 1), pc("avail", "Avail", 0)],
  scoring: [pc("ppg", "PPG", 1), pc("fg_pct", "FG%", 1), pc("tpm", "3PM", 1), pc("tp_pct", "3P%", 1), pc("ft_pct", "FT%", 1),
    pc("ts", "TS%", 1), pc("efg", "eFG%", 1), pc("usg", "Usg%", 1)].concat(ESPN_ONLY ? [] : [pc("ortg", "ORtg", 1)]),
  playmaking: [pc("apg", "APG", 1), pc("tpg", "TOPG", 1), pc("ast_pct", "Ast%", 1), pc("to_pct", "TO%", 1, true),
    pc("rpg", "RPG", 1), pc("orb_pct", "OR%", 1), pc("drb_pct", "DR%", 1), pc("spg", "SPG", 1), pc("bpg", "BPG", 1), pc("stl_pct", "Stl%", 1), pc("blk_pct", "Blk%", 1)],
  profile: [pc("cls", "Yr", null), pc("ht", "Ht", null), pc("pos", "Pos", null)].concat(ESPN_ONLY ? [] : [pc("role", "Role", null), pc("rec", "Recruit", 1)]).concat([
    pc("g", "G", 0), pc("gs", "GS", 0), pc("mpg", "MPG", 1), pc("min_pct", "Min%", 1)]),
};
// Filters: the defaults show regular rotation players league-wide. A team link shows its whole roster instead.
const PF_DEF = { conf: "", team: "", q: "", pool: "rotation", gmin: 3, pos: "", cls: "" };
const PF = { sort: "impact", dir: -1, view: "overview", limit: 100, ...PF_DEF };
const POOLS = [["stars", "25+ min/game"], ["rotation", "15+ min/game"], ["regulars", "8+ min/game"], ["all", "Any minutes"]];
const inPool = (p) => PF.pool === "all" || p.mpg >= ({ stars: 25, rotation: 15, regulars: 8 }[PF.pool]);
// Positions come as G, F, and C, plus a few PG, SF, and the like; those fold into the three.
const posGrp = (p) => ({ PG: "G", SG: "G", G: "G", SF: "F", PF: "F", F: "F", C: "C" }[p.pos] || "");
// Class: Fr to Sr in college. In the pros "cls" is the season in the league (R = rookie).
const CLS = IS_PRO ? [["R", "Rookies"], ["2-4", "Years 2 to 4"], ["5+", "5+ years"]] : [["Fr", "Freshmen"], ["So", "Sophomores"], ["Jr", "Juniors"], ["Sr", "Seniors"]];
const inCls = (p) => {
  if (!PF.cls) return true;
  if (!IS_PRO || PF.cls === "R") return p.cls === PF.cls;
  const y = Number(p.cls);
  return PF.cls === "5+" ? y >= 5 : y >= 2 && y <= 4;
};
// Games cutoffs that make sense this far into the season: none above the most games anyone has played.
const gameSteps = (gmax) => [0, 3, 5, 8, 10, 15, 20, 30, 40, 50, 60, 70].filter((g) => g === 0 || g <= gmax);
const htFmt = (h) => (isNum(h) && h > 0 ? `${Math.floor(h / 12)}'${Math.round(h % 12)}"` : "");

async function viewPlayers(_, params) {
  const [d] = await Promise.all([get("players.json"), teams()]);
  if (params.has("team")) { PF.team = params.get("team"); if (PF.team) { PF.pool = "all"; PF.gmin = 0; PF.conf = ""; } }  // "?team=" clears it
  const P = d.players;
  const confs = [...new Set(P.map((p) => p.conf).filter(Boolean))].sort();
  const gmax = Math.max(0, ...P.map((p) => p.g || 0));
  const qual = P.filter((p) => p.g >= 3 && p.mpg >= 15);
  // The Value and Impact note uses live numbers from the rotation players on the two boards: where the top 10 percent
  // by Value start, and the best player whose Impact rank is far below their Value rank (they sit a lot or have missed
  // games). Impact = share of minutes x (Value - replacement), so their share comes straight back out of it.
  const repl = d.replacement;
  const byVal = qual.filter((p) => isNum(p.value) && isNum(p.impact)).sort((a, b) => b.value - a.value);
  const impRank = new Map(byVal.slice().sort((a, b) => b.impact - a.impact).map((p, i) => [p, i + 1]));
  const p90 = byVal.length >= 50 ? byVal[Math.floor(0.1 * byVal.length)].value : null;
  const gapI = byVal.slice(0, 10).findIndex((p, i) => p.value > repl && impRank.get(p) - (i + 1) >= 15);
  const gap = gapI >= 0 ? byVal[gapI] : null;
  const board = (key, title, note) => {
    const top = qual.slice().sort((a, b) => b[key] - a[key]).slice(0, 10);
    const mx = Math.max(...top.map((p) => p[key]));
    return `<div class="card"><h2>${title}</h2><p class="note" style="margin-top:-4px">${note}</p>${top.map((p, i) => `
        <div class="odds-row lb-row${p.pid ? " linkrow" : ""}"><span class="faint num">${i + 1}</span>
          <span class="teamcell" style="font-weight:500">${logo(TEAMS[p.team])}<span class="nm">${playerLink(p, "stretch")} <span class="faint small">${esc(p.team)}</span></span></span>
          <div class="pbar lb-bar"><span style="width:${(100 * Math.max(0, p[key]) / mx).toFixed(1)}%"></span></div><div class="num" style="text-align:right;font-weight:600">${sgn(p[key])}</div></div>`).join("")}</div>`;
  };
  // A team link (#/players?team=X) opens that team's list: its own heading, no league-wide boards or intro, so the
  // table is the first thing on a phone screen instead of several screens down.
  const tv = params.get("team");
  app.innerHTML = `${tv ? `
      <div class="page-head"><div><h1>${esc(tv)} players</h1>
        <p class="sub">Updated ${esc(etTime(d.updated))}. <a href="#/team/${slugify(tv)}">Team page</a> · <a href="#/players?team=">All ${LG} players</a></p></div></div>
      <div class="section controls filters">` : `
      <div class="page-head"><div><h1>Players</h1>
        <p class="sub">${P.length.toLocaleString()} ${LG} players this season · updated ${esc(etTime(d.updated))}.</p></div></div>
      <div class="card defs"><dl>
        <div class="def"><dt>Value</dt><dd>Points per 100 possessions above an average ${LG} player. 0 is average${p90 !== null ? `; the top 10 percent of rotation players are above ${sgn(p90)}` : ""}.</dd></div>
        <div class="def"><dt>Impact</dt><dd>How much a player has added to the team: Value above a replacement-level backup (${sgn(repl, 0)}), scaled by share of minutes played.</dd></div></dl>
        <details><summary>How Value and Impact work</summary>
          <p>A possession is one trip down the floor. Value comes from box-score stats, adjusted for the opponent. Until a player's minutes pile up, it leans on ${IS_PRO ? "last season and years in the league" : IS_W ? "last season and class" : "last season, class, and recruiting"}.</p>
          <p>Play every minute of every game and Impact is Value plus ${-repl}. Play half the minutes and it's half that. Missed games count as zero.</p>
          <p>So a player who sits a lot ranks higher in Value than in Impact.${gap ? ` ${esc(gap.name)} is #${gapI + 1} in Value and #${impRank.get(gap)} in Impact, after playing ${Math.round(100 * gap.impact / (gap.value - repl))} percent of the available minutes.` : ""} A starter at ${sgn(repl / 2, 0)} who plays most of every game still has a positive Impact, because the backup would be worse.</p>
        </details></div>
      <div class="grid g2">${board("value", "Best players", "Highest Value, 15+ minutes per game")}${board("impact", "Biggest impact", "Highest Impact, 15+ minutes per game")}</div>
      <div class="section controls filters">`}
        <input type="search" id="pq" placeholder="Search players or teams…" value="${esc(PF.q)}" aria-label="Search players">
        <select id="pconf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === PF.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        <select id="pteam" aria-label="Team"></select>
        <select id="ppos" aria-label="Position"><option value="">All positions</option>${[["G", "Guards"], ["F", "Forwards"], ["C", "Centers"]].map(([v, l]) => `<option value="${v}" ${v === PF.pos ? "selected" : ""}>${l}</option>`).join("")}</select>
        <select id="pcls" aria-label="${IS_PRO ? "Experience" : "Class"}"><option value="">${IS_PRO ? "Any experience" : "All classes"}</option>${CLS.map(([v, l]) => `<option value="${v}" ${v === PF.cls ? "selected" : ""}>${l}</option>`).join("")}</select>
        <select id="ppool" aria-label="Minimum minutes per game">${POOLS.map(([v, l]) => `<option value="${v}" ${v === PF.pool ? "selected" : ""}>${l}</option>`).join("")}</select>
        <select id="pgmin" aria-label="Minimum games played">${gameSteps(Math.max(gmax, PF.gmin)).map((g) => `<option value="${g}" ${g === PF.gmin ? "selected" : ""}>${g ? `${g}+ games` : "Any games"}</option>`).join("")}</select>
      </div>
      <div class="controls">${seg("pview", [["overview", "Overview"], ["scoring", "Scoring"], ["playmaking", "Playmaking & D"], ["profile", "Profile"]], PF.view)}
        <span class="fsum"><button type="button" class="chip" id="preset" hidden>Reset filters</button><span id="pcount" class="small muted"></span></span></div>
      <div class="card flush tbl-wrap"><table id="ptbl" class="ratings-table players-table"></table></div>
      <div id="pmore" style="margin-top:10px"></div>
      <p class="note">${ESPN_ONLY ? "Per-game stats and rates (usage, TS%, assist/turnover/rebound/block/steal rates) are computed from box scores." : "Per-game stats come from box scores; rates (usage, TS%, assist/turnover/rebound/block/steal rates, ORtg) from aggregated season stats."} Shading is a percentile among players in the current filter. ✚ = on an injury report.</p>`;
  // The team menu lists only the chosen conference's teams.
  const teamOpts = () => {
    const ts = [...new Set(P.filter((p) => !PF.conf || p.conf === PF.conf).map((p) => p.team))].sort();
    if (PF.team && !ts.includes(PF.team)) PF.team = "";
    $("#pteam").innerHTML = `<option value="">All teams</option>${ts.map((t) => `<option ${t === PF.team ? "selected" : ""}>${esc(t)}</option>`).join("")}`;
  };
  teamOpts();
  const redraw = () => { PF.limit = 100; drawPlayers(P); };
  const pick = (id, key, num = false) => $(id).addEventListener("change", (e) => { PF[key] = num ? Number(e.target.value) : e.target.value; redraw(); });
  $("#pq").addEventListener("input", (e) => { PF.q = e.target.value; redraw(); });
  $("#pconf").addEventListener("change", (e) => { PF.conf = e.target.value; teamOpts(); redraw(); });
  // Picking a team shows its whole roster: the minutes and games cutoffs drop to none.
  $("#pteam").addEventListener("change", (e) => {
    PF.team = e.target.value;
    if (PF.team) { PF.pool = "all"; PF.gmin = 0; $("#ppool").value = "all"; $("#pgmin").value = "0"; }
    redraw();
  });
  pick("#ppos", "pos"); pick("#pcls", "cls"); pick("#ppool", "pool"); pick("#pgmin", "gmin", true);
  $("#preset").addEventListener("click", () => {
    Object.assign(PF, PF_DEF);
    $("#pq").value = ""; [["#pconf", "conf"], ["#ppos", "pos"], ["#pcls", "cls"], ["#ppool", "pool"], ["#pgmin", "gmin"]].forEach(([id, k]) => { $(id).value = String(PF[k]); });
    // a team's own list goes back to the league-wide page
    if (location.hash.includes("team=")) { location.hash = "#/players?team="; return; }
    teamOpts(); redraw();
  });
  onSeg("pview", (v) => { PF.view = v; redraw(); });
  drawPlayers(P);
}

function drawPlayers(P) {
  const cols = PCOLS[PF.view];
  const q = PF.q.toLowerCase();
  let rows = P.filter((p) => inPool(p) && (p.g || 0) >= PF.gmin && (!PF.conf || p.conf === PF.conf) && (!PF.team || p.team === PF.team)
    && (!PF.pos || posGrp(p) === PF.pos) && inCls(p) && (!q || p.name.toLowerCase().includes(q) || p.team.toLowerCase().includes(q)));
  // A menu set away from its default is tinted, and Reset shows, so a filter that hides players is never invisible.
  const off = Object.keys(PF_DEF).filter((k) => PF[k] !== PF_DEF[k]);
  [["#pconf", "conf"], ["#pteam", "team"], ["#ppos", "pos"], ["#pcls", "cls"], ["#ppool", "pool"], ["#pgmin", "gmin"]].forEach(([id, k]) => $(id).classList.toggle("set", off.includes(k)));
  $("#preset").hidden = !off.length;
  const dist = {};
  cols.forEach(([k]) => (dist[k] = rows.map((p) => p[k]).filter(isNum)));
  const k = PF.sort, dr = PF.dir;
  rows.sort((a, b) => {
    const x = a[k], y = b[k];
    if (typeof x === "string" || typeof y === "string") return dr * String(x ?? "~").localeCompare(String(y ?? "~"));
    return dr * ((x ?? -1e9) - (y ?? -1e9));
  });
  const n = rows.length;
  const shown = rows.slice(0, PF.limit);
  const th = (key, label, cls = "", title = "") => `<th data-k="${key}" class="${cls} ${k === key ? "sorted" : ""}" title="${esc(title)}" scope="col">${label}${k === key ? (dr > 0 ? " ↑" : " ↓") : ""}</th>`;
  const head = `<thead><tr><th class="rownum nosort" title="Row number in the current sort.">#</th>${th("name", "Player", "l")}${th("team", "Team", "l")}${cols.map(([c, l, , t, inv]) => th(c, l, "", t || "")).join("")}</tr></thead>`;
  const body = shown.map((p, i) => {
    const cells = cols.map(([c, , dg, , inv]) => {
      const v = p[c];
      if (c === "ht") return `<td class="faint">${htFmt(v)}</td>`;
      if (dg === null) return `<td class="faint">${esc(v ?? "")}</td>`;
      if (c === "avail") return `<td class="num ${isNum(v) && v < 0.5 ? "neg" : "faint"}">${isNum(v) ? pct(v) : ""}</td>`;
      const txt = ["impact", "value", "o", "d"].includes(c) ? sgn(v, dg) : fmt(v, dg);
      return `<td><span class="heat num" style="${heat(pctRank(dist[c], v), inv === true)}">${isNum(v) ? txt : "–"}</span></td>`;
    }).join("");
    return `<tr><td class="rownum">${i + 1}</td><td class="l">${playerLink(p)}${p.status ? ` <span class="pill bad" title="${esc(injShort(p))}">✚</span>` : ""}<div class="small faint">${esc([p.cls, htFmt(p.ht), p.pos].filter(Boolean).join(" · "))}</div></td>
        <td class="l">${teamLink(p.team)}</td>${cells}</tr>`;
  }).join("");
  const tbl = $("#ptbl");
  tbl.innerHTML = head + `<tbody>${body || `<tr><td colspan="${cols.length + 3}" class="l faint">No players match.</td></tr>`}</tbody>`;
  $$("th[data-k]", tbl).forEach((h) => h.addEventListener("click", () => {
    const key = h.dataset.k;
    if (PF.sort === key) PF.dir *= -1;
    else { PF.sort = key; const spec = cols.find((c) => c[0] === key); PF.dir = key === "name" || key === "team" || (spec && (spec[2] === null || spec[4] === true)) ? 1 : -1; }
    drawPlayers(P);
  }));
  $("#pcount").textContent = `${n.toLocaleString()} ${n === 1 ? "player" : "players"}`;
  $("#pmore").innerHTML = n > shown.length ? `<span class="small muted">Showing ${shown.length} of ${n.toLocaleString()} players.</span> <button class="chip" id="pm1">Show 200 more</button> <button class="chip" id="pm2">Show all</button>`
    : `<span class="small muted">${n.toLocaleString()} players.</span>`;
  if (n > shown.length) {
    $("#pm1").addEventListener("click", () => { PF.limit += 200; drawPlayers(P); });
    $("#pm2").addEventListener("click", () => { PF.limit = n; drawPlayers(P); });
  }
}

export { htFmt, viewPlayers };
