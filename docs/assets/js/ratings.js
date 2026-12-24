// Teams: the main table of every team and its ratings (the route and data keep the name "ratings").

import { $, $$, esc, isNum, fmt, stamp, sgn, art, pctRank, heat } from "./util.js";
import { app, IS_PRO, LG, GAME_MIN, LEAGUE, seasonLabel, href } from "./league.js";
import { seg, onSeg } from "./controls.js";
import { RATINGS, teams, teamLink, STYLE, style, arch } from "./data.js";

// ================================================================ TEAMS
// the college top 25 page, made for a phone screenshot (site.py top25_page); on a phone just its share icon
const T25_LINK = `<a class="pill t25-link" href="top25/" title="The top 25 on one screen, for a screenshot"><svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><path d="M8 10V1.9M5.3 4.5 8 1.8l2.7 2.7M5.6 6.6H4.3a1 1 0 0 0-1 1v5.7a1 1 0 0 0 1 1h7.4a1 1 0 0 0 1-1V7.6a1 1 0 0 0-1-1h-1.3" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg><span>Top 25</span></a>`;
// men's only: Power next to other sites' ratings (compare.js)
const CMP_LINK = `<a class="pill t25-link" href="${href("compare")}" title="Power next to other sites' ratings"><svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><path d="M2 4h12M2 8h12M2 12h12" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" opacity=".45"/><circle cx="6" cy="4" r="1.9" fill="currentColor"/><circle cx="10.5" cy="8" r="1.9" fill="currentColor"/><circle cx="4.5" cy="12" r="1.9" fill="currentColor"/></svg><span>Compare</span></a>`;
const VIEWS = {
  core: [
    ["power", "Power", 1, false, `How many points per 100 possessions this team would beat an average ${LG} team by on a neutral floor. 0 is average.`],
    ["k_em", "Dynamic", 1, false, "A rating that updates after every game and starts each season from the roster. Offense minus defense, in points per 100 possessions.", true],
    ["eff_o", "AdjO", 1, false, "Adjusted offense: points scored per 100 possessions against an average defense."],
    ["eff_d", "AdjD", 1, true, "Adjusted defense: points allowed per 100 possessions against an average offense. Lower is better."],
    ["adjem", "AdjEM", 1, false, "Adjusted efficiency margin: AdjO minus AdjD, or how many points per 100 possessions this team would beat an average team by."],
    ["adjt", "Tempo", 1, null, `Possessions per ${GAME_MIN} minutes against an average opponent.`, true],
    ["roster", "Roster", 1, false, `Strength from the players alone: each player's Value times the player's share of minutes, added up. Points per 100 possessions.`, true],
    ["injury_pts", "Inj", 1, false, "Points the next game's forecast gains or loses from who's expected to play, compared with recent games. Negative means a regular is likely out."],
    ["sos", "SOS", 1, false, `Strength of schedule: the average Power of the opponents faced. 0 is an average ${LG} schedule.`, true],
  ],
  offense: [
    ["efg_o", "eFG%", 1, false, "Effective field goal percentage: shooting accuracy, with a made three counted as one and a half makes."],
    ["tov_o", "TO%", 1, true, "Turnover rate: the share of possessions that end in a turnover. Lower is better."],
    ["orb_o", "OR%", 1, false, "Offensive rebound rate: the share of its own misses the team gets back."],
    ["ftr_o", "FTR", 1, false, "Free throw rate: free throw attempts per 100 shots from the field."],
    ["tpar_o", "3PA%", 1, null, "Share of shots taken from three."], ["tp_o", "3P%", 1, false, "Three-point percentage."],
    ["twop_o", "2P%", 1, false, "Two-point percentage."], ["ast_o", "Ast%", 1, false, "Share of made baskets that came off an assist."],
  ],
  defense: [
    ["efg_d", "eFG%", 1, true, "Opponents' effective field goal percentage, with a made three counted as one and a half makes. Lower is better."],
    ["tov_d", "TO%", 1, false, "Share of opponents' possessions that end in a turnover. Higher is better."],
    ["orb_d", "OR%", 1, true, "Share of their own misses that opponents get back. Lower is better."],
    ["ftr_d", "FTR", 1, true, "Opponents' free throw attempts per 100 shots from the field. Lower is better."],
    ["tpar_d", "3PA%", 1, null, "Share of opponents' shots taken from three."], ["tp_d", "3P%", 1, true, "Opponents' three-point percentage."],
    ["blk_d", "Blk%", 1, false, "Block rate: the share of opponents' two-point shots the team blocks."],
    ["stl_d", "Stl%", 1, false, "Steal rate: steals per 100 opponent possessions."],
  ],
  roster: [
    ["roster", "Roster", 1, false, `Strength from the players alone: each player's Value times the player's share of minutes, added up. Points per 100 possessions.`],
    ["star", "Best player", 1, false, "Value of the team's best regular, a player who's on the floor for at least a quarter of the game."],
    ["height", "Height", 1, false, "Average height in inches, weighted by minutes."],
    ["experience", "Exp.", 2, false, IS_PRO ? "Average years in the league, weighted by minutes." : "Average class, weighted by minutes: 1 is all freshmen and 4 is all seniors."],
    ["continuity", "Continuity", 2, false, "Share of minutes, from 0 to 1, played by players who were on the team last season."],
    ["bench", "Bench min", 2, null, "Share of minutes, from 0 to 1, that go to players outside the top five."],
    ["elo", "Elo", 0, false, "Elo rating: it rises with wins and falls with losses, more when the result is a surprise."],
    ["form", "Form", 1, false, "Last five games: how much better or worse the team played than its ratings expected, in points per 100 possessions."],
  ],
};
const R = { sort: "rank", dir: 1, view: "core", conf: "", q: "" };

async function viewRatings() {
  await teams();
  await style();
  const r = RATINGS;
  const confs = [...new Set(r.teams.map((t) => t.conf).filter(Boolean))].sort();
  const views = [["core", "Ratings"], ["offense", "Offense"], ["defense", "Defense"], ["roster", "Roster"]];
  if (STYLE) views.push(["identity", "Identity"]);
  app.innerHTML = `
      <div class="page-head"><div class="title-row">
        <h1>Teams</h1>${stamp([seasonLabel(r.season)], r.updated)}
      </div>${IS_PRO ? "" : T25_LINK}${LEAGUE === "mens" ? CMP_LINK : ""}${art("vector")}</div>
      <div class="controls">
        <input type="search" id="q" placeholder="Search teams…" value="${esc(R.q)}" aria-label="Search teams">
        <select id="conf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === R.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        ${seg("view", views, R.view)}
      </div>
      <div class="card flush tbl-wrap"><table id="tbl" class="ratings-table stick2"></table></div>`;
  $("#q").addEventListener("input", (e) => { R.q = e.target.value; drawRatings(); });
  $("#conf").addEventListener("change", (e) => { R.conf = e.target.value; drawRatings(); });
  onSeg("view", (v) => { R.view = v; if (!["rank", "team", "conf", "wins"].includes(R.sort)) { R.sort = "rank"; R.dir = 1; } drawRatings(); });
  drawRatings();
}

function drawRatings() {
  const all = RATINGS.teams;
  const idView = R.view === "identity";
  const cols = idView ? [] : VIEWS[R.view];
  const dist = {};
  cols.forEach(([k]) => (dist[k] = all.map((t) => t[k]).filter(isNum)));
  const q = R.q.toLowerCase();
  let rows = all.filter((t) => (!R.conf || t.conf === R.conf) && (!q || t.team.toLowerCase().includes(q) || (t.location || "").toLowerCase().includes(q)));
  const key = R.sort, d = R.dir;
  const val = (t) => (key.startsWith("arch_") ? (arch({ arch_o: "offense", arch_d: "defense", arch_r: "roster" }[key], (t.arch || {})[key.slice(5)]) || {}).name : t[key]);
  rows = rows.slice().sort((a, b) => {
    const x = val(a), y = val(b);
    if (typeof x === "string" || typeof y === "string") return d * String(x ?? "~").localeCompare(String(y ?? "~"));
    return d * ((x ?? -1e9) - (y ?? -1e9));
  });
  const th = (k, label, cls = "", title = "") => `<th data-k="${k}" class="${cls} ${key === k ? "sorted" : ""}" title="${esc(title)}" scope="col">${label}${key === k ? (d > 0 ? " ↑" : " ↓") : ""}</th>`;
  const extra = idView ? th("arch_o", "Offense identity", "l", "The offense style this team plays most like, from its stats. The Styles tab describes each one.") + th("arch_d", "Defense identity", "l", "The defense style this team plays most like, from its stats.") + th("arch_r", "Personnel", "l hide-sm", "How the roster is built: who gets the shots, how deep the rotation goes, and how big the lineup is.") :
    cols.map(([k, lab, , , title, low]) => th(k, lab, low ? "lowprio" : "", title || "")).join("");
  const head = `<thead><tr>${th("rank", "#", "rankcol", "Rank by Power.")}${th("team", "Team", "l")}${th("conf", "Conf", "l hide-sm", "Conference.")}${th("wins", "W-L", "", "Wins and losses.")}${idView ? th("power", "Power", "", VIEWS.core[0][4]) : ""}${extra}</tr></thead>`;
  const body = rows.map((t) => {
    let mv = "";
    if (isNum(t.rank_prev) && t.rank_prev !== t.rank) {
      const ch = t.rank_prev - t.rank;
      mv = `<span class="mv ${ch > 0 ? "up" : "dn"}" title="Power rank change since yesterday">${ch > 0 ? "▲" : "▼"}${Math.abs(ch)}</span>`;
    }
    let cells;
    if (idView) {
      const a = t.arch || {};
      const tag = (b, i, c) => { const x = arch(b, i); return x ? `<span class="tag ${c}">${esc(x.name)}</span>` : `<span class="faint">–</span>`; };
      cells = `<td><b>${sgn(t.power)}</b></td><td class="l">${tag("offense", a.o, "o")}</td><td class="l">${tag("defense", a.d, "d")}</td><td class="l hide-sm">${tag("roster", a.r, "")}</td>`;
    } else {
      cells = cols.map(([k, , dg, inv, , low]) => {
        const v = t[k];
        const p = pctRank(dist[k], v);
        const rk = t[k + "_rank"] ? `<span class="rk">${t[k + "_rank"]}</span>` : "";
        const txt = k === "injury_pts" ? (Math.abs(v || 0) < 0.05 ? "<span class='faint'>–</span>" : `<span class="${v < 0 ? "neg" : "pos"}">${sgn(v)}</span>`)
          : k === "power" ? `<b>${sgn(v)}</b>` : fmt(v, dg);
        const st = k === "power" || k === "injury_pts" || inv === null ? "" : heat(p, inv);
        return `<td class="${low ? "lowprio" : ""}"><span class="heat" style="${st}">${txt}</span>${rk}</td>`;
      }).join("");
    }
    return `<tr><td class="rankcol">${t.rank}${mv}</td><td class="l">${teamLink(t.team, t)}</td><td class="l hide-sm faint conf">${esc(t.conf || "")}</td><td class="faint">${t.wins}-${t.losses}</td>${cells}</tr>`;
  }).join("");
  const tbl = $("#tbl");
  tbl.innerHTML = head + `<tbody>${body}</tbody>`;
  $$("th", tbl).forEach((h) => h.addEventListener("click", () => {
    const k = h.dataset.k;
    if (R.sort === k) R.dir *= -1;
    else { R.sort = k; R.dir = ["rank", "team", "conf", "eff_d"].includes(k) || k.startsWith("arch_") || (cols.find((c) => c[0] === k) || [])[3] === true ? 1 : -1; }
    drawRatings();
  }));
}

export { viewRatings };
