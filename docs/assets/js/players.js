// Players: the sortable, filterable table of every player.

import { $, $$, esc, isNum, fmt, etTime, stamp, sgn, pct, slugify, pctRank, heat, go } from "./util.js";
import { app, IS_PRO, ESPN_ONLY, LG, PDEF, href } from "./league.js";
import { seg, onSeg } from "./controls.js";
import { get, teams, TEAMS } from "./data.js";
import { logo } from "./colors.js";
import { injShort, playerHref } from "./player.js";

// ================================================================ PLAYERS
// [field, label, digits (null = text), lower is better]; the definition comes from PDEF
const pc = (k, label, dg, inv) => [k, label, dg, PDEF[k] || "", inv];
const PCOLS = {
  overview: [pc("impact", "Impact", 1), pc("wpa", "WPA", 2), pc("value", "Value", 1), pc("o", "Off", 1), pc("d", "Def", 1), pc("mpg", "MPG", 1),
    pc("ppg", "PPG", 1), pc("rpg", "RPG", 1), pc("apg", "APG", 1), pc("usg", "Usg%", 1), pc("ts", "TS%", 1), pc("avail", "Avail", 0)],
  scoring: [pc("ppg", "PPG", 1), pc("fg_pct", "FG%", 1), pc("tpm", "3PM", 1), pc("tp_pct", "3P%", 1), pc("ft_pct", "FT%", 1),
    pc("ts", "TS%", 1), pc("efg", "eFG%", 1), pc("usg", "Usg%", 1)].concat(ESPN_ONLY ? [] : [pc("ortg", "ORtg", 1)]),
  playmaking: [pc("apg", "APG", 1), pc("tpg", "TOPG", 1), pc("ast_pct", "Ast%", 1), pc("to_pct", "TO%", 1, true),
    pc("rpg", "RPG", 1), pc("orb_pct", "OR%", 1), pc("drb_pct", "DR%", 1), pc("spg", "SPG", 1), pc("bpg", "BPG", 1), pc("stl_pct", "Stl%", 1), pc("blk_pct", "Blk%", 1)],
  profile: [pc("team", "Team", null), pc("cls", "Yr", null), pc("ht", "Ht", null)].concat(ESPN_ONLY ? [] : [pc("role", "Role", null)])
    .concat(IS_PRO ? [] : [pc("rec", "Recruit", 1)]).concat([pc("g", "G", 0), pc("gs", "GS", 0), pc("mpg", "MPG", 1), pc("min_pct", "Min%", 1)]),
};
// Filters: the defaults show regular rotation players league-wide. A team link shows its whole roster instead.
const PF_DEF = { conf: "", team: "", q: "", pool: "rotation", gmin: 3, pos: "", cls: "" };
const PF = { sort: "impact", dir: -1, view: "overview", limit: 100, phase: "reg", ...PF_DEF };
// Pros: the regular season, or the playoffs once somebody has been in them ("post", the same stats). A few playoff
// games are all anyone gets, so there the games cutoff starts at none.
const PHASES = [["reg", "Regular season"], ["post", "Postseason"]];
const defaults = () => ({ ...PF_DEF, gmin: PF.phase === "post" ? 0 : PF_DEF.gmin });
const WHO = ["pid", "name", "team", "conf", "cls", "ht", "pos", "role", "rec", "avail", "status"];
const inPhase = (P) => (PF.phase === "post" ? P.filter((p) => p.post).map((p) => ({ ...Object.fromEntries(WHO.map((k) => [k, p[k]])), ...p.post }))
  : P.filter((p) => p.g > 0 || !p.post));
const POST_DEF = { value: `${PDEF.value} It starts from the player's regular-season Value, so a few games only move it so far.`,
  wpa: PDEF.wpa.replace("over the season", "over the playoffs") };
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

// the lead cell, like a team's on the Teams page: the team's logo, then the player's name, one link to the player
const playerCell = (p) => {
  const inner = `${logo(TEAMS[p.team]).replace("<img ", `<img title="${esc(p.team)}" `)}<span class="nm">${esc(p.name)}</span>`;
  return p.pid ? `<a href="${playerHref(p.team, p.pid)}" class="teamcell">${inner}</a>` : `<span class="teamcell">${inner}</span>`;
};

async function viewPlayers(_, params) {
  const [d] = await Promise.all([get("players.json"), teams()]);
  if (params.has("team")) { PF.team = params.get("team"); if (PF.team) { PF.pool = "all"; PF.gmin = 0; PF.conf = ""; } }  // "?team=" clears it
  const P = d.players, hasPost = P.some((p) => p.post);
  if (!hasPost && PF.phase === "post") Object.assign(PF, { phase: "reg", gmin: PF.team ? 0 : PF_DEF.gmin });
  const confs = [...new Set(P.map((p) => p.conf).filter(Boolean))].sort();
  const gameOpts = () => {
    const gmax = Math.max(0, ...inPhase(P).map((p) => p.g || 0));
    return gameSteps(Math.max(gmax, PF.gmin)).map((g) => `<option value="${g}" ${g === PF.gmin ? "selected" : ""}>${g ? `${g}+ games` : "Any games"}</option>`).join("");
  };
  // A team link (/mens/players/?team=X) opens that team's list under its own heading.
  const tv = params.get("team");
  app.innerHTML = `${tv ? `
      <div class="page-head"><div><h1>${esc(tv)} players</h1>
        <p class="sub">Updated ${esc(etTime(d.updated))}. <a href="${href("team", slugify(tv))}">Team page</a> · <a href="${href("players")}">All ${LG} players</a></p></div></div>
      <div class="controls filters">` : `
      <div class="page-head"><div class="title-row"><h1>Players</h1>${stamp([], d.updated)}</div></div>
      <div class="controls filters">`}
        <input type="search" id="pq" placeholder="Search players or teams…" value="${esc(PF.q)}" aria-label="Search players">
        <div class="fsel"><select id="pconf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === PF.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        <select id="pteam" aria-label="Team"></select>
        <select id="ppos" aria-label="Position"><option value="">All positions</option>${["G", "F", "C"].map((v) => `<option ${v === PF.pos ? "selected" : ""}>${v}</option>`).join("")}</select>
        <select id="pcls" aria-label="${IS_PRO ? "Experience" : "Class"}"><option value="">${IS_PRO ? "Any experience" : "All classes"}</option>${CLS.map(([v, l]) => `<option value="${v}" ${v === PF.cls ? "selected" : ""}>${l}</option>`).join("")}</select>
        <select id="ppool" aria-label="Minimum minutes per game">${POOLS.map(([v, l]) => `<option value="${v}" ${v === PF.pool ? "selected" : ""}>${l}</option>`).join("")}</select>
        <select id="pgmin" aria-label="Minimum games played">${gameOpts()}</select></div>
      </div>
      <div class="controls">${seg("pview", [["overview", "Overview"], ["scoring", "Scoring"], ["playmaking", "Playmaking & D"], ["profile", "Profile"]], PF.view)}${hasPost ? seg("pphase", PHASES, PF.phase) : ""}
        <span class="fsum"><button type="button" class="chip" id="preset" hidden>Reset filters</button><span id="pcount" class="small muted"></span></span></div>
      <div class="card flush tbl-wrap"><table id="ptbl" class="ratings-table players-table stick2"></table></div>
      <div id="pmore" style="margin-top:10px"></div>`;
  // The team menu lists only the chosen conference's teams.
  const teamOpts = () => {
    const ts = [...new Set(P.filter((p) => !PF.conf || p.conf === PF.conf).map((p) => p.team))].sort();
    if (PF.team && !ts.includes(PF.team)) PF.team = "";
    $("#pteam").innerHTML = `<option value="">All teams</option>${ts.map((t) => `<option ${t === PF.team ? "selected" : ""}>${esc(t)}</option>`).join("")}`;
  };
  teamOpts();
  const redraw = () => { PF.limit = 100; drawPlayers(inPhase(P)); };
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
    Object.assign(PF, defaults());
    $("#pq").value = ""; [["#pconf", "conf"], ["#ppos", "pos"], ["#pcls", "cls"], ["#ppool", "pool"], ["#pgmin", "gmin"]].forEach(([id, k]) => { $(id).value = String(PF[k]); });
    // a team's own list goes back to the league-wide page
    if (new URLSearchParams(location.search).get("team")) { go(href("players")); return; }
    teamOpts(); redraw();
  });
  onSeg("pview", (v) => { PF.view = v; redraw(); });
  if (hasPost) onSeg("pphase", (v) => { PF.phase = v; PF.gmin = PF.team ? 0 : defaults().gmin; $("#pgmin").innerHTML = gameOpts(); redraw(); });
  drawPlayers(inPhase(P));
}

function drawPlayers(P) {
  const cols = PCOLS[PF.view].filter(([c]) => c !== "wpa" || P.some((p) => isNum(p.wpa)));   // none before a season's first games
  const q = PF.q.toLowerCase();
  let rows = P.filter((p) => inPool(p) && (p.g || 0) >= PF.gmin && (!PF.conf || p.conf === PF.conf) && (!PF.team || p.team === PF.team)
    && (!PF.pos || posGrp(p) === PF.pos) && inCls(p) && (!q || p.name.toLowerCase().includes(q) || p.team.toLowerCase().includes(q)));
  // A menu set away from its default is tinted, and Reset shows, so a filter that hides players is never invisible.
  const def = defaults(), off = Object.keys(def).filter((k) => PF[k] !== def[k]);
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
  const head = `<thead><tr><th class="rownum nosort">#</th>${th("name", "Player", "l")}${th("pos", "Pos", "l")}${cols.map(([c, l, , t]) => th(c, l, "", (PF.phase === "post" && POST_DEF[c]) || t || "")).join("")}</tr></thead>`;
  const body = shown.map((p, i) => {
    const cells = cols.map(([c, , dg, , inv]) => {
      const v = p[c];
      if (c === "ht") return `<td class="faint">${htFmt(v)}</td>`;
      if (c === "team") return `<td class="l faint">${esc(v)}</td>`;
      if (dg === null) return `<td class="faint">${esc(v ?? "")}</td>`;
      if (c === "avail") return `<td class="num ${isNum(v) && v < 0.5 ? "neg" : "faint"}">${isNum(v) ? pct(v) : ""}</td>`;
      const txt = ["impact", "wpa", "value", "o", "d"].includes(c) ? sgn(v, dg) : fmt(v, dg);
      return `<td><span class="heat num" style="${heat(pctRank(dist[c], v), inv === true)}">${isNum(v) ? txt : "–"}</span></td>`;
    }).join("");
    return `<tr><td class="rownum">${i + 1}</td><td class="l"><span class="pcell">${playerCell(p)}${p.status ? `<span class="pill bad" title="${esc(injShort(p))}">✚</span>` : ""}</span></td>
        <td class="l faint">${esc(p.pos || "")}</td>${cells}</tr>`;
  }).join("");
  const tbl = $("#ptbl");
  tbl.innerHTML = head + `<tbody>${body || `<tr><td colspan="${cols.length + 3}" class="l faint">No players match.</td></tr>`}</tbody>`;
  $$("th[data-k]", tbl).forEach((h) => h.addEventListener("click", () => {
    const key = h.dataset.k;
    if (PF.sort === key) PF.dir *= -1;
    else { PF.sort = key; const spec = cols.find((c) => c[0] === key); PF.dir = ["name", "team", "pos"].includes(key) || (spec && (spec[2] === null || spec[4] === true)) ? 1 : -1; }
    drawPlayers(P);
  }));
  $("#pcount").textContent = `${n.toLocaleString()} ${n === 1 ? "player" : "players"}`;
  $("#pmore").innerHTML = n > shown.length ? `<button class="chip" id="pm1">Show 200 more</button> <button class="chip" id="pm2">Show all ${n.toLocaleString()}</button>` : "";
  if (n > shown.length) {
    $("#pm1").addEventListener("click", () => { PF.limit += 200; drawPlayers(P); });
    $("#pm2").addEventListener("click", () => { PF.limit = n; drawPlayers(P); });
  }
}

export { htFmt, playerCell, viewPlayers };
