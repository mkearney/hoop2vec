// Pro prospects: college players' chances of being drafted, and how they'd play in the pros.

import { $, $$, esc, isNum, fmt, sgn, pct, ord, pctRank, heat } from "./util.js";
import { app, IS_W, PRO, RATE_SRC, seasonLabel } from "./league.js";
import { seg, onSeg } from "./controls.js";
import { get, TEAMS, teams } from "./data.js";
import { playerCell } from "./players.js";
import { floorRow } from "./court.js";
import { tcOf } from "./colors.js";

// ================================================================ PRO (NBA / WNBA) PROSPECTS
const MONTH = IS_W ? "April" : "June";
let XV = {};
function prospectViews(d) {
  const T = d.thresholds || [5, 14, 30, 60], sw = d.success_ws, st = d.star_ws, w = d.window;
  const tierLab = IS_W ? ["Top " + T[0], "1st round", "Top " + T[2], "Drafted"] : ["Top 5", "Lottery", "1st round", "Drafted"];
  const tierKey = T.map((t) => "p" + t);
  const yrs = `the first ${w} ${PRO} seasons`;
  XV = {
    draft: tierKey.map((k, i) => [k, tierLab[i], "pct", i === 3 ? `P(drafted at all this ${MONTH})` : `P(picked in the top ${T[i]} this ${MONTH})`]).concat([
      ["p_success", `${PRO} success`, "pct", `P(${sw}+ Win Shares in ${yrs})`], ["bpm", "BPM", 1, `Box plus/minus this season (${RATE_SRC})`],
      ["pts", "PTS", 1], ["reb", "REB", 1], ["ast", "AST", 1]]),
    success: [["p_success", `${PRO} success`, "pct", `P(${sw}+ Win Shares in ${yrs}): an established rotation player`],
      ["p_star", "Star start", "pct", `P(${st}+ Win Shares in ${yrs})`], ["exp_ws", "Exp. WS", 1, `Expected Win Shares, first ${w} ${PRO} seasons`],
      [tierKey[1], tierLab[1], "pct"]],
    stats: [["cls", "Yr", null], ["ht", "Ht", null]].concat(IS_W ? [] : [["age", "Age", 1, "Age on draft day"]]).concat([["role", "Role", null], ["mpg", "MPG", 1], ["pts", "PTS", 1], ["reb", "REB", 1], ["ast", "AST", 1], ["stl", "STL", 1], ["blk", "BLK", 1],
      ["bpm", "BPM", 1], ["obpm", "OBPM", 1], ["dbpm", "DBPM", 1], ["usg", "Usg%", 1], ["ts", "TS%", 1], ["ast_pct", "Ast%", 1],
      ["to_pct", "TO%", 1, "", true], ["blk_pct", "Blk%", 1], ["stl_pct", "Stl%", 1], ["tp_pct", "3P%", 1], ["tpa", "3PA", 1]]).concat(IS_W ? [] : [["rec", "Recruit", 1]]),
  };
  return { T, tierKey, tierLab };
}
// a short position from the style role ("Scoring PG" is PG, "Wing F" is F); the role itself is in the hover and the Stats view
const POS = { "Scoring PG": "PG", "Pure PG": "PG", "Combo G": "G", "Wing G": "G", "Wing F": "F", "Stretch 4": "F", "PF/C": "F/C", C: "C" };
const posOf = (p) => POS[p.role] || p.role || "";
// heights sort by inches, not as text ("6-10" after "6-9")
const CLS_N = { Fr: 1, So: 2, Jr: 3, Sr: 4 };
const inches = (h) => { const m = /^(\d+)-(\d+)/.exec(h || ""); return m ? 12 * +m[1] + +m[2] : null; };
const XF = { sort: "board", dir: 1, view: "draft", q: "", cls: "", conf: "", limit: 60 };
const XOPEN = new Set();
const NBA_DIM = [["usg_pct", "Usage"], ["ts_pct", "True shooting"], ["tpar", "3PA rate"], ["ftr", "FT rate"], ["ast_pct", "Assist%"],
  ["tov_pct", "Turnover%"], ["orb_pct", "Off. reb%"]].concat(IS_W ? [["trb_pct", "Total reb%"], ["stl_pct", "Steal%"], ["blk_pct", "Block%"], ["ws_per_40", "WS / 40"]]
  : [["drb_pct", "Def. reb%"], ["stl_pct", "Steal%"], ["blk_pct", "Block%"], ["bpm", "BPM"]]);
let XD = { window: 4, first: 2009, last: 2026 };
const statLine = (l) => !l ? "" : `${fmt(l.pts)} pts · ${fmt(l.trb)} reb · ${fmt(l.ast)} ast${isNum(l.fg3_pct) && l.fg3a >= 0.5 ? ` · ${(100 * l.fg3_pct).toFixed(0)}% 3P` : ""}`;
function prospectDetail(p) {
  const w = XD.window, r = p.rate || {};
  // turnovers flip to ball security, so the ball nearer the rim is always the better end
  const prof = NBA_DIM.map(([k, lab]) => {
    let v = p.proj_pct ? p.proj_pct[k] : null;
    if (k === "tov_pct" && isNum(v)) { v = 1 - v; lab = "Ball security"; }
    return floorRow(lab, v, isNum(v) ? ord(100 * v) : "");
  }).join("");
  // how much of the first seasons a comp's Win Shares cover, when it's not all of them
  const span = (c) => (c.seasons >= w ? "" : c.done ? `${c.seasons} of ${w} yrs` : `${c.seasons} ${c.seasons === 1 ? "season" : "seasons"}`);
  const col = (p.college || []).map((c) => `<tr title="${esc(`${c.pos || ""} · ${statLine(c.line)} · similarity ${c.sim}`)}"><td class="l"><b>${esc(c.name)}</b><div class="small faint">${esc(c.team)}, ${seasonLabel(c.season)}</div></td>
      <td class="num">${c.pick ? "#" + c.pick : `<span class="faint">–</span>`}</td><td class="num"><b>${fmt(c.ws, 1)}</b>${span(c) ? `<div class="small faint">${span(c)}</div>` : ""}</td></tr>`).join("");
  const imp = IS_W ? "ws_per_40" : "bpm";
  const yrs = (c) => { const [a, b] = c.years.split("–"); return a === b ? a : c.years; };
  const sty = (p.style || []).map((c) => `<tr title="${esc(statLine(c.line))}"><td class="l"><b>${esc(c.name)}</b><div class="small faint">${esc(c.pos || "")} · ${esc(yrs(c))}</div></td><td class="num">${IS_W ? fmt(c[imp], 3) : sgn(c[imp])}</td></tr>`).join("");
  return `<div class="grid xdet wood" data-tc="${esc(tcOf(TEAMS[p.team]))}">
      <div><h3 class="def" title="What the player's college game translates to in the first ${PRO} seasons, as a percentile among ${PRO} players (${IS_W ? "1,000" : "2,000"}+ minutes). The further the ball rolls, the higher.">Projected ${PRO} profile</h3><div class="fr-list">${prof}</div>
        <div class="xd-rate" title="The ${r.n || 25} most similar finished college careers at this stage"><div><b class="num">${pct(r.nba)}</b><span>reached the ${PRO}</span></div><div><b class="num">${pct(r.success)}</b><span>became rotation players</span></div></div></div>
      <div><h3 class="def" title="Past college players at the same stage whose game projected most like this player's. Win Shares over the first ${w} ${PRO} seasons.">College comps</h3>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Player</th><th class="nosort">Pick</th><th class="nosort">${PRO} WS</th></tr></thead><tbody>${col || `<tr><td class="faint l" colspan="3">No comps.</td></tr>`}</tbody></table></div></div>
      <div><h3 class="def" title="Established ${PRO} players (${IS_W ? "2,000" : "5,000"}+ minutes, internationals included) whose style is closest to this player's projected one: usage, shot mix, rebounding, passing, and defense. Style, not quality.">Plays like</h3>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">${PRO} player</th><th class="nosort">${IS_W ? "WS/40" : "BPM"}</th></tr></thead><tbody>${sty}</tbody></table></div></div></div>`;
}

async function viewProspects() {
  const [d] = await Promise.all([get("prospects.json"), teams()]);
  const P = d.players;
  const { tierKey, tierLab } = prospectViews(d);
  // projected draft order = expected draft value (same as prospects.py draft_value): each tier's probability times
  // the average value of its picks on a steep pick-value curve, so the likeliest high picks come first
  const T = d.thresholds || [5, 14, 30, 60], vs = (4 * T[T.length - 1]) / 60, val = (k) => 1 / (1 + (k - 1) / vs);
  const tierVal = T.map((t, i) => { const lo = i ? T[i - 1] : 0; let a = 0; for (let k = lo + 1; k <= t; k++) a += val(k); return a / (t - lo); });
  P.forEach((p) => { if (!isNum(p.draft_value)) p.draft_value = T.reduce((s, t, i) => s + (p["p" + t] - (i ? p["p" + T[i - 1]] : 0)) * tierVal[i], 0); });
  P.slice().sort((a, b) => b.draft_value - a.draft_value).forEach((p, i) => { p.board = i + 1; });
  XD = { window: d.window, first: d.pro_first || 2009, last: d.pro_last || 2026 };
  const confs = [...new Set(P.map((p) => p.conf).filter(Boolean))].sort();
  const bt = d.backtest;
  app.innerHTML = `
      <div class="page-head"><div><h1>${d.draft_year} ${PRO} Prospects</h1></div></div>
      <div class="controls">
        <input type="search" id="xq" placeholder="Search prospects or teams…" value="${esc(XF.q)}" aria-label="Search prospects">
        <select id="xcls" aria-label="Class"><option value="">All classes</option>${["Fr", "So", "Jr", "Sr"].map((c) => `<option ${c === XF.cls ? "selected" : ""}>${c}</option>`).join("")}</select>
        <select id="xconf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === XF.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        ${seg("xview", [["draft", "Draft"], ["success", `${PRO} success`], ["stats", "Stats"]], XF.view)}
      </div>
      <div class="card flush tbl-wrap"><table id="xtbl" class="ratings-table players-table stick2"></table></div>
      <div id="xmore" style="margin-top:10px"></div>
      ${prospectMethod(d, bt)}`;
  const redraw = () => { XF.limit = 60; drawProspects(P); };
  $("#xq").addEventListener("input", (e) => { XF.q = e.target.value; redraw(); });
  $("#xcls").addEventListener("change", (e) => { XF.cls = e.target.value; redraw(); });
  $("#xconf").addEventListener("change", (e) => { XF.conf = e.target.value; redraw(); });
  onSeg("xview", (v) => { XF.view = v; XF.sort = v === "success" ? "p_success" : "board"; XF.dir = v === "success" ? -1 : 1; redraw(); });
  drawProspects(P);
}

function drawProspects(P) {
  const cols = XV[XF.view];
  const q = XF.q.toLowerCase();
  let rows = P.filter((p) => (!XF.cls || p.cls === XF.cls) && (!XF.conf || p.conf === XF.conf) && (!q || p.name.toLowerCase().includes(q) || p.team.toLowerCase().includes(q)));
  const dist = {};
  cols.forEach(([k]) => (dist[k] = rows.map((p) => p[k]).filter(isNum)));
  const k = XF.sort, dr = XF.dir;
  const val = (p) => (k === "ht" ? inches(p.ht) : k === "cls" ? CLS_N[p.cls] : k === "pos" ? posOf(p) : p[k]);
  rows.sort((a, b) => {
    const x = val(a), y = val(b);
    if (x == null || y == null) return (x == null) - (y == null);  // missing values sort last either way
    if (typeof x === "string" || typeof y === "string") return dr * String(x ?? "~").localeCompare(String(y ?? "~"));
    return dr * ((x ?? -1e9) - (y ?? -1e9));
  });
  const n = rows.length, shown = rows.slice(0, XF.limit);
  const th = (key, label, title = "", cls = "") => `<th data-k="${key}" class="${cls} ${k === key ? "sorted" : ""}" title="${esc(title)}" scope="col">${label}${k === key ? (dr > 0 ? " ↑" : " ↓") : ""}</th>`;
  const head = `<thead><tr>${th("board", "#", `Projected draft order among college players.${IS_W ? "" : " International and G League prospects push real picks later."}`, "rankcol")}${th("name", "Player", "", "l")}${th("pos", "Pos", "", "l")}${cols.map(([c, l, , t]) => th(c, l, t || "", c === "role" ? "l" : "")).join("")}</tr></thead>`;
  const ncol = cols.length + 3;
  const body = shown.map((p) => {
    const cells = cols.map(([c, , f, , inv]) => {
      const v = p[c];
      if (f === null) return `<td class="${c === "role" ? "l " : ""}faint">${esc(v ?? "")}</td>`;
      if (f === "pct") return `<td><span class="heat num" style="background:color-mix(in srgb, var(--accent) ${Math.round(Math.min(1, v || 0) * 40)}%, transparent)">${v < 0.005 ? "<1%" : pct(v)}</span></td>`;
      return `<td><span class="heat num" style="${heat(pctRank(dist[c], v), inv === true)}">${fmt(v, f)}</span></td>`;
    }).join("");
    // the name opens the player page; the rest of the row, or the arrow, opens the comps below it
    const open = XOPEN.has(p.pid);
    return `<tr class="xrow" data-pid="${p.pid}" title="Click for ${PRO} comps. The name opens the player's stats page."><td class="rankcol">${p.board}</td><td class="l"><span class="pcell">${playerCell(p)}<button type="button" class="xtog" aria-expanded="${open}" aria-label="${open ? "Hide" : "Show"} ${PRO} comps for ${esc(p.name)}">${open ? "▾" : "▸"}</button></span></td>
        <td class="l faint" title="${esc(p.role || "")}">${esc(posOf(p))}</td>${cells}</tr>`
      + (XOPEN.has(p.pid) ? `<tr class="xdetail"><td colspan="${ncol}" class="l" style="white-space:normal;background:var(--surface-2)">${prospectDetail(p)}</td></tr>` : "");
  }).join("");
  const tbl = $("#xtbl");
  tbl.innerHTML = head + `<tbody>${body || `<tr><td class="l faint" colspan="${ncol}">No prospects match.</td></tr>`}</tbody>`;
  $$("tr.xrow", tbl).forEach((tr) => tr.addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    const id = +tr.dataset.pid, kb = !!e.target.closest(".xtog");
    if (XOPEN.has(id)) XOPEN.delete(id); else XOPEN.add(id);
    drawProspects(P);
    // the table is redrawn, so put keyboard focus back on the same arrow
    if (kb) { const b = $$("tr.xrow", tbl).find((r) => +r.dataset.pid === id); if (b) $(".xtog", b).focus(); }
  }));
  $$("th[data-k]", tbl).forEach((h) => h.addEventListener("click", () => {
    const key = h.dataset.k;
    if (XF.sort === key) XF.dir *= -1;
    else { XF.sort = key; const spec = cols.find((c) => c[0] === key); XF.dir = ["board", "name", "pos", "age"].includes(key) || (spec && (spec[2] === null || spec[4] === true)) ? 1 : -1; }
    drawProspects(P);
  }));
  $("#xmore").innerHTML = n > shown.length ? `<button class="chip" id="xm1">Show 100 more</button> <button class="chip" id="xm2">Show all ${n}</button>` : "";
  if (n > shown.length) {
    $("#xm1").addEventListener("click", () => { XF.limit += 100; drawProspects(P); });
    $("#xm2").addEventListener("click", () => { XF.limit = n; drawProspects(P); });
  }
}

function prospectMethod(d, bt) {
  if (!bt) return "";
  const D = bt.draft, S = bt.success;
  const T = d.thresholds || [5, 14, 30, 60], w = S.window;
  const slotT = IS_W ? `Top ${T[0]} (AUC)` : "Lottery picks (AUC)", t1 = IS_W ? "First-round" : "Actual";
  const yrs = `${w}-yr`;
  const row = (lab, a, b, c, best) => `<tr><td class="l">${lab}</td><td class="num ${best === 0 ? "best" : ""}">${a}</td><td class="num ${best === 1 ? "best" : ""}">${b}</td>${c !== undefined ? `<td class="num ${best === 2 ? "best" : ""}">${c}</td>` : ""}</tr>`;
  const slots = Object.entries(d.by_slot).map(([k, v]) => `<tr><td class="l">Picks ${k}</td><td class="num">${v.n}</td><td class="num">${pct(v.success)}</td><td class="num">${pct(v.star)}</td><td class="num">${fmt(v.median_ws)}</td></tr>`).join("");
  return `<details class="section fold">
      <summary>How the prospect models work</summary>
      <div class="grid g2">
        <div class="card"><h2>Draft model</h2>
          <p class="small muted">Two models give each player the chance of being picked in the top ${T.slice(0, 3).join(", ")}, or ${T[3]} that ${MONTH}, and we average them. One is gradient boosting, which builds a model out of 100 small decision trees. The other is a logistic regression, which adds up weighted stats. The chances are then scaled to add up to the usual number of college picks. The board orders players by expected draft value, which weights high picks most. Each draft from ${D.years[0]} to ${D.years[1]} was predicted by models trained only on earlier drafts.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Test</th><th class="nosort">Model</th><th class="nosort">Baseline</th></tr></thead><tbody>
            ${row("Who gets drafted (AUC)", fmt(D.model.auc_drafted, 3), fmt(D.baseline.auc_drafted, 3), undefined, D.model.auc_drafted >= D.baseline.auc_drafted ? 0 : 1)}
            ${row(slotT, fmt(D.model.auc_lottery, 3), fmt(D.baseline.auc_lottery, 3), undefined, D.model.auc_lottery >= D.baseline.auc_lottery ? 0 : 1)}
            ${row("Draft order of picked players (Spearman)", fmt(D.model.spearman_pick, 2), fmt(D.baseline.spearman_pick, 2), undefined, D.model.spearman_pick >= D.baseline.spearman_pick ? 0 : 1)}
            ${row(IS_W ? `Actual draftees in the top ${T[1]} (avg)` : "Actual draftees in the top 30 (avg)", fmt(D.model.top30_hits, 1), fmt(D.baseline.top30_hits, 1), undefined, D.model.top30_hits >= D.baseline.top30_hits ? 0 : 1)}
          </tbody></table></div><p class="note">Baseline: a logistic model on ${IS_W ? "class, BPM, and height (recruiting and birth-date data aren't available for women's college players)" : "recruiting score, BPM, and age"}.</p></div>
        <div class="card"><h2>${PRO} success model</h2>
          <p class="small muted">Regularized logistic and Poisson regressions on the same stats. Regularized means the weights are pulled toward zero, so the model doesn't chase noise. Success means ${S.success_ws}+ Win Shares in the first ${S.window} ${PRO} seasons ${IS_W ? "(the rookie season starts a month after the draft)" : "after college"}, and a "star start" is ${S.star_ws}+. ${PRO} careers are matched to college players by draft pick, then by name${IS_W ? " and timing" : ", timing, and birthday"}. A player who never reaches the ${PRO} counts as zero. Backtest: classes ${S.years[0]}–${S.years[1]}, each predicted at its final college season by a model trained on earlier classes.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Test</th><th class="nosort">Model</th><th class="nosort">Baseline</th><th class="nosort">Draft slot</th></tr></thead><tbody>
            ${row("All players: log loss ↓", fmt(S.model.ll_all, 4), fmt(S.baseline.ll_all, 4), "–", S.model.ll_all <= S.baseline.ll_all ? 0 : 1)}
            ${row("Drafted players: success (AUC)", fmt(S.model.auc_drafted, 3), fmt(S.baseline.auc_drafted, 3), fmt(S.draft_slot.auc_drafted, 3), [S.model.auc_drafted, S.baseline.auc_drafted, S.draft_slot.auc_drafted].indexOf(Math.max(S.model.auc_drafted, S.baseline.auc_drafted, S.draft_slot.auc_drafted)))}
            ${row(`Drafted players: ${yrs} Win Shares (Spearman)`, fmt(S.model.spearman_ws_drafted, 2), "–", fmt(S.draft_slot.spearman_ws_drafted, 2), S.model.spearman_ws_drafted >= S.draft_slot.spearman_ws_drafted ? 0 : 2)}
          </tbody></table></div>
          <p class="note">${S.draft_slot.auc_drafted > S.model.auc_drafted ? `Draft position still predicts ${PRO} success better (AUC ${fmt(S.draft_slot.auc_drafted, 3)} vs ${fmt(S.model.auc_drafted, 3)}). Teams see workouts, medicals, and context that box scores don't` : `The model ranks drafted players' ${PRO} success at least as well as draft position (AUC ${fmt(S.model.auc_drafted, 3)} vs ${fmt(S.draft_slot.auc_drafted, 3)}), though with few classes the gap is noisy`}. AUC is the chance a random success is ranked above a random miss. Model and slot together score ${fmt(S.combined.auc_drafted, 3)}.</p></div>
      </div>
      <div class="section grid g2">
        <div class="card"><h2>Out of sample: the ${D.last_draft.year} draft</h2><p class="note" style="margin-top:-4px">The model's pre-draft college board (trained only on earlier drafts) vs where players actually went.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="nosort">Board</th><th class="l nosort">Player</th><th class="l nosort">Team</th><th class="nosort">P(${IS_W ? "top " + T[1] : "1st rd"})</th><th class="nosort">Actual pick</th></tr></thead><tbody>
          ${D.last_draft.board.map((r) => `<tr><td class="num">${r.rank}</td><td class="l">${esc(r.name)}</td><td class="l faint">${esc(r.team)}</td><td class="num">${pct(r.p30 ?? r["p" + T[1]])}</td><td class="num ${r.pick == null ? "faint" : r.pick <= T[1] * (IS_W ? 1 : 30 / 14) ? "pos" : ""}">${r.pick == null ? "undrafted / returned" : "#" + r.pick}</td></tr>`).join("")}</tbody></table></div></div>
        <div class="card"><h2>Out of sample: the ${S.last_class.year} class, ${S.window} years on</h2><p class="note" style="margin-top:-4px">The success model's top 20 at draft time (trained on earlier classes) and what happened.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="nosort">#</th><th class="l nosort">Player</th><th class="nosort">P(success)</th><th class="nosort">Pick</th><th class="nosort">${yrs} WS</th></tr></thead><tbody>
          ${S.last_class.board.map((r) => `<tr><td class="num">${r.rank}</td><td class="l">${esc(r.name)} <span class="faint small">${esc(r.team)}</span></td><td class="num">${pct(r.p_success)}</td><td class="num">${r.pick == null ? "undrafted" : "#" + r.pick}</td><td class="num ${r.success ? "pos" : "faint"}">${fmt(r.ws, 1)}</td></tr>`).join("")}</tbody></table></div></div>
      </div>
      ${bt.comps ? `<div class="section card"><h2>How the ${PRO} comps work</h2>
        <p class="small muted">A translation model (multi-output ridge regression) learns how a college profile turns into a ${PRO} profile over a player's first ${S.window} seasons. It's trained on ${bt.comps.n_players.toLocaleString()} college players who reached the ${PRO}, ${bt.comps.classes[0]}–${bt.comps.classes[1]}. College comps are past college players at the same stage (same class${IS_W ? "" : ", age within 1.5 years"}) whose projected ${PRO} profile and height are closest. "Plays like" comps are established ${PRO} players whose actual style is closest to the projection, leaving out level (${IS_W ? "WS/40" : "BPM"}). Every rate is measured against its own season, so a 2010 player and a 2026 player compare fairly. To validate, each held-out class's five comps, chosen from earlier classes, predict the player's real ${PRO} profile. R² is the share of the variation explained (1 = all of it). ${(() => { const m = (o) => Object.values(o).reduce((a, b) => a + b, 0) / Object.keys(o).length, l = m(bt.comps.learned), r = m(bt.comps.raw);
        return `Learned comps ${l > r + 0.01 ? "beat" : l < r - 0.01 ? "trail" : "are about as good as"} comps picked on raw college stats on average (R² ${fmt(l, 2)} vs ${fmt(r, 2)})${l <= r + 0.01 ? ", but they add the projected pro profile that raw stats can't" : ""}.`; })()}${bt.comps.plays_like ? ` For "plays like," a held-out player's own ${PRO} career ranks in the top 25 of the ${bt.comps.plays_like.pool.toLocaleString()} established pros ${pct(bt.comps.plays_like.top25)} of the time (top 5: ${pct(bt.comps.plays_like.top5)}).` : ""}</p>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">${PRO} dimension</th>${Object.keys(bt.comps.translation_r2).map((k) => `<th class="nosort">${esc(bt.comps.labels[k] || k)}</th>`).join("")}</tr></thead><tbody>
          <tr><td class="l">Translation model R²</td>${Object.values(bt.comps.translation_r2).map((v) => `<td class="num">${fmt(v, 2)}</td>`).join("")}</tr>
          <tr><td class="l">Learned comps R²</td>${Object.values(bt.comps.learned).map((v) => `<td class="num">${fmt(v, 2)}</td>`).join("")}</tr>
          <tr><td class="l">Raw-stat comps R²</td>${Object.values(bt.comps.raw).map((v) => `<td class="num">${fmt(v, 2)}</td>`).join("")}</tr></tbody></table></div>
        <p class="note">Out-of-sample. Rebounding, blocks, assists, and 3-point volume carry over from college. Efficiency and overall impact (true shooting, ${IS_W ? "WS/40" : "BPM"}) are much harder to see coming.</p></div>` : ""}
      <div class="section grid g3">
        <div class="card"><h2>Calibration</h2><p class="note" style="margin-top:-4px">Out-of-sample P(success) vs what happened (before the small Platt correction the live model applies).</p>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Bin</th><th class="nosort">Players</th><th class="nosort">Pred.</th><th class="nosort">Obs.</th></tr></thead><tbody>
          ${S.calibration.map((c) => `<tr><td class="l">${Math.round(100 * c.lo)}–${Math.round(100 * c.hi)}%</td><td class="num">${c.n.toLocaleString()}</td><td class="num">${pct(c.pred, 1)}</td><td class="num">${pct(c.obs, 1)}</td></tr>`).join("")}</tbody></table></div></div>
        <div class="card"><h2>What drives ${PRO} success</h2><p class="note" style="margin-top:-4px">Weights in the success model, in log-odds per standard deviation. Stats that measure the same thing are added up.</p>
          <ul class="clean plus">${d.drivers.up.map((x) => `<li>${esc(x.f)} <span class="faint num">${sgn(x.w, 2)}</span></li>`).join("")}</ul>
          <ul class="clean minus" style="margin-top:8px">${d.drivers.down.map((x) => `<li>${esc(x.f)} <span class="faint num">${sgn(x.w, 2)}</span></li>`).join("")}</ul>
          <p class="note">${IS_W ? "Class stands in for age: the same production as a freshman or sophomore is worth far more than as a senior." : "Youth matters most: the same production at 19 is worth far more than at 23."}</p></div>
        <div class="card"><h2>History by draft slot</h2><p class="note" style="margin-top:-4px">College players drafted ${d.train.success_classes[0]}–${d.train.success_classes[1]}.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Slot</th><th class="nosort">n</th><th class="nosort">Success</th><th class="nosort">Star</th><th class="nosort">Med. WS</th></tr></thead><tbody>${slots}</tbody></table></div></div>
      </div></details>`;
}

export { viewProspects };
