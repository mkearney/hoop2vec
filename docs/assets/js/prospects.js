// Pro prospects: college players' chances of being drafted, and how they'd play in the pros.

import { $, $$, esc, isNum, fmt, sgn, pct, ord, pctRank, heat } from "./util.js";
import { app, IS_W, PRO, RATE_SRC, seasonLabel } from "./league.js";
import { logo } from "./colors.js";
import { seg, onSeg } from "./controls.js";
import { get, TEAMS, teams, teamLink } from "./data.js";
import { htFmt } from "./players.js";
import { playerHref, playerLink } from "./player.js";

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
      [tierKey[1], tierLab[1], "pct"], ["rate", "Comp hit rate", "rate", `Of the 25 most similar finished college careers at the same stage: share that became ${PRO} rotation players`],
      ["college", `Closest ${PRO} comps`, "comps", `College players with the most similar projected ${PRO} profile at the same stage (click a row for details)`]],
    stats: [["mpg", "MPG", 1], ["pts", "PTS", 1], ["reb", "REB", 1], ["ast", "AST", 1], ["stl", "STL", 1], ["blk", "BLK", 1],
      ["bpm", "BPM", 1], ["obpm", "OBPM", 1], ["dbpm", "DBPM", 1], ["usg", "Usg%", 1], ["ts", "TS%", 1], ["ast_pct", "Ast%", 1],
      ["to_pct", "TO%", 1, "", true], ["blk_pct", "Blk%", 1], ["stl_pct", "Stl%", 1], ["tp_pct", "3P%", 1], ["tpa", "3PA", 1]].concat(IS_W ? [["ht", "Ht", 0, "Height (inches)"]] : [["rec", "Recruit", 1]]),
  };
  return { T, tierKey, tierLab };
}
const XF = { sort: "board", dir: 1, view: "draft", q: "", cls: "", conf: "", limit: 60 };
const XOPEN = new Set();
const NBA_DIM = [["usg_pct", "Usage"], ["ts_pct", "True shooting"], ["tpar", "3PA rate"], ["ftr", "FT rate"], ["ast_pct", "Assist%"],
  ["tov_pct", "Turnover%"], ["orb_pct", "Off. reb%"]].concat(IS_W ? [["trb_pct", "Total reb%"], ["stl_pct", "Steal%"], ["blk_pct", "Block%"], ["ws_per_40", "WS / 40"]]
  : [["drb_pct", "Def. reb%"], ["stl_pct", "Steal%"], ["blk_pct", "Block%"], ["bpm", "BPM"]]);
let XD = { window: 4, first: 2009, last: 2026 };
const statLine = (l) => !l ? "" : `${fmt(l.pts)} pts · ${fmt(l.trb)} reb · ${fmt(l.ast)} ast${isNum(l.fg3_pct) && l.fg3a >= 0.5 ? ` · ${(100 * l.fg3_pct).toFixed(0)}% 3P` : ""}`;
function prospectDetail(p) {
  const w = XD.window, wy = `first ${w} yrs`;
  const prof = NBA_DIM.map(([k, lab]) => {
    const v = p.proj_pct ? p.proj_pct[k] : null;
    return `<div class="profile-row" style="grid-template-columns:110px minmax(0,1fr) 40px"><span class="lab">${lab}</span><div class="pct-track"><span style="width:${Math.max(3, 100 * (v ?? 0))}%;background:var(--accent)"></span></div><span class="small faint num" style="text-align:right">${v == null ? "" : ord(100 * v)}</span></div>`;
  }).join("");
  const r = p.rate || {};
  const col = (p.college || []).map((c) => `<tr><td class="l"><b>${esc(c.name)}</b><div class="small faint">${esc(c.cls || "")} at ${esc(c.team)}, ${seasonLabel(c.season)} · similarity ${c.sim}</div></td>
      <td class="num">${c.pick ? "#" + c.pick : "undrafted"}</td><td class="l small">${esc(c.pos || "")} · ${statLine(c.line)}</td><td class="num"><b>${fmt(c.ws, 1)}</b><div class="small faint">${c.seasons >= w ? wy : c.done ? `${c.seasons} of first ${w} yrs` : c.seasons + (c.seasons === 1 ? " season" : " seasons") + " so far"}</div></td></tr>`).join("");
  const imp = IS_W ? "ws_per_40" : "bpm";
  const sty = (p.style || []).map((c) => `<tr><td class="l"><b>${esc(c.name)}</b><div class="small faint">${esc(c.pos || "")} · ${esc(c.years.split("–")[0] === c.years.split("–")[1] ? c.years.split("–")[0] : c.years)}</div></td><td class="l small">${statLine(c.line)}</td><td class="num">${IS_W ? fmt(c[imp], 3) : sgn(c[imp])}</td></tr>`).join("");
  return `${p.pid ? `<p class="xd-link" style="margin:6px 2px 0"><a href="${playerHref(p.team, p.pid)}">${esc(p.name)}: shot chart and career stats →</a></p>` : ""}<div class="grid xdet" style="padding:6px 2px">
      <div><h3>Projected ${PRO} profile</h3><p class="note" style="margin:-2px 0 8px">What the player's college game translates to in the first ${PRO} seasons, as a percentile among ${PRO} players (${IS_W ? "1,000" : "2,000"}+ minutes).</p>${prof}
        <p class="note">Comp hit rate: of the ${r.n || 25} most similar finished college careers at this stage, ${pct(r.nba)} reached the ${PRO} and ${pct(r.success)} became rotation players.</p></div>
      <div><h3>College comps → what they became</h3><p class="note" style="margin:-2px 0 8px">Past college players at the same stage whose game projected most like this player's, each season measured against that year's D-I average. ${PRO} line = first ${w} ${PRO} seasons.</p>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Player</th><th class="nosort">Pick</th><th class="l nosort">${PRO}</th><th class="nosort">WS</th></tr></thead><tbody>${col || `<tr><td class="faint l" colspan="4">No comps.</td></tr>`}</tbody></table></div></div>
      <div><h3>Plays like</h3><p class="note" style="margin:-2px 0 8px">Established ${PRO} players (${IS_W ? "2,000" : "5,000"}+ minutes, internationals included) whose style is closest to this player's projected one: usage, shot mix, rebounding, passing, and defense. It matches how the player plays, not how good the player will be. Line = career average in ${XD.first}–${XD.last}.</p>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">${PRO} player</th><th class="l nosort">Line</th><th class="nosort">${IS_W ? "WS/40" : "BPM"}</th></tr></thead><tbody>${sty}</tbody></table></div></div></div>`;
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
  // each board is ranked by the number it shows (ties: overall draft score)
  const board = (key, title, note, head, fmtv) => `<div class="card"><h2>${title}</h2><p class="note" style="margin-top:-4px">${note}</p>
        <div class="odds-row lb-row pros-head"><span class="span">${head}</span></div>${P.slice().sort((a, b) => b[key] - a[key] || b.draft_score - a.draft_score).slice(0, 10).map((p, i) => `
        <div class="odds-row lb-row linkrow"><span class="faint num">${i + 1}</span>
          <span class="teamcell" style="font-weight:500">${logo(TEAMS[p.team])}<span class="nm lb-nm">${playerLink(p, "stretch")}<span class="faint small">${esc(p.cls || "")} · ${esc(p.team)}</span></span></span>
          <div class="pbar lb-bar"><span style="width:${(100 * p[key] / Math.max(...P.map((x) => x[key]))).toFixed(1)}%"></span></div><div class="num" style="text-align:right;font-weight:600">${fmtv(p)}</div></div>`).join("")}</div>`;
  // projected draft order, with the three tier probabilities that explain it
  const tiers = [0, 1, 2];
  const draftBoard = () => `<div class="card"><h2>Projected draft order</h2><p class="note" style="margin-top:-4px">College players ranked by where they're likeliest to be picked this ${MONTH}, weighting high picks most. Columns: chance of going in each range.</p>
        <div class="odds-row db-row db-head pros-head"><span></span><span></span>${tiers.map((i) => `<span class="num">${tierLab[i].replace("1st round", "1st rd")}</span>`).join("")}</div>
        ${P.slice().sort((a, b) => a.board - b.board).slice(0, 10).map((p) => `
        <div class="odds-row db-row linkrow"><span class="faint num">${p.board}</span>
          <span class="teamcell" style="font-weight:500">${logo(TEAMS[p.team])}<span class="nm lb-nm">${playerLink(p, "stretch")}<span class="faint small">${esc(p.cls || "")} · ${esc(p.team)}</span></span></span>
          ${tiers.map((i) => `<span class="num db-p${i === 0 ? " lead" : ""}">${pct(p[tierKey[i]])}</span>`).join("")}</div>`).join("")}</div>`;
  const bt = d.backtest;
  app.innerHTML = `
      <div class="page-head"><div><h1>${d.draft_year} ${PRO} Prospects</h1>
        <p class="sub">Two models, built on every D-I player-season since ${d.train ? d.train.first || (IS_W ? 2019 : 2008) : IS_W ? 2019 : 2008}. The draft model predicts where college players get picked this ${MONTH}. The success model predicts whether a player becomes a ${PRO} rotation player, meaning ${d.success_ws}+ Win Shares in the first ${d.window} seasons. Win Shares estimate how many wins a player added. Both are trained only on finished seasons and tested on drafts and careers they never saw. ${IS_W ? "College players only. The WNBA has just 36 picks and 144 roster spots, so even good college players often don't stick. The women's history is also shorter (box scores since 2019), so these models are less sure than the men's." : "College players only, so international and G League prospects push real picks later than board slots. Early in the season, ratings lean on last season and recruiting."}</p></div></div>
      <div class="grid g2 pros-pair">${draftBoard()}
        ${board("p_success", `Best ${PRO} bets`, `College players likeliest to become established ${PRO} rotation players: ${d.success_ws}+ Win Shares in the first ${d.window} ${PRO} seasons.`,
              `Chance of ${d.success_ws}+ Win Shares in ${d.window} seasons`, (p) => pct(p.p_success))}</div>
      <div class="section controls">
        <input type="search" id="xq" placeholder="Search prospects or teams…" style="width:230px" value="${esc(XF.q)}" aria-label="Search prospects">
        <select id="xcls" aria-label="Class"><option value="">All classes</option>${["Fr", "So", "Jr", "Sr"].map((c) => `<option ${c === XF.cls ? "selected" : ""}>${c}</option>`).join("")}</select>
        <select id="xconf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === XF.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        ${seg("xview", [["draft", "Draft"], ["success", `${PRO} success`], ["stats", "Stats"]], XF.view)}
      </div>
      <div class="card flush tbl-wrap"><table id="xtbl" class="ratings-table"></table></div>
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
  rows.sort((a, b) => {
    const x = a[k], y = b[k];
    if (typeof x === "string" || typeof y === "string") return dr * String(x ?? "~").localeCompare(String(y ?? "~"));
    return dr * ((x ?? -1e9) - (y ?? -1e9));
  });
  const n = rows.length, shown = rows.slice(0, XF.limit);
  const th = (key, label, title = "", cls = "") => `<th data-k="${key}" class="${cls} ${k === key ? "sorted" : ""}" title="${esc(title)}" scope="col">${label}${k === key ? (dr > 0 ? " ↑" : " ↓") : ""}</th>`;
  const head = `<thead><tr>${th("board", "Board", "Projected order among college players (draft model)", "rankcol")}${th("name", "Player", "", "l")}${th("team", "Team", "", "l")}${IS_W ? "" : th("age", "Age", "Age on draft day")}${cols.map(([c, l, , t]) => c === "comps" ? `<th class="l nosort" title="${esc(t)}">${l}</th>` : th(c, l, t || "")).join("")}</tr></thead>`;
  const ncol = cols.length + (IS_W ? 3 : 4);
  const body = shown.map((p) => {
    const cells = cols.map(([c, , f, , inv]) => {
      const v = p[c];
      if (c === "comps") return `<td class="l small wrap" style="min-width:220px">${(v || []).slice(0, 3).map((x) => esc(x.name)).join(", ")}</td>`;
      if (f === "rate") return `<td class="num">${v && isNum(v.success) ? pct(v.success) : "–"}</td>`;
      if (f === "pct") return `<td><span class="heat num" style="background:color-mix(in srgb, var(--accent) ${Math.round(Math.min(1, v || 0) * 40)}%, transparent)">${v < 0.005 ? "<1%" : pct(v)}</span></td>`;
      return `<td><span class="heat num" style="${heat(pctRank(dist[c], v), inv === true)}">${fmt(v, f)}</span></td>`;
    }).join("");
    // the name opens the player page; the rest of the row, or the arrow, opens the comps below it
    const open = XOPEN.has(p.pid);
    return `<tr class="xrow" data-pid="${p.pid}" title="Click for ${PRO} comps. The name opens the player's stats page."><td class="rankcol">${p.board}</td><td class="l">${playerLink(p)}<button type="button" class="xtog" aria-expanded="${open}" aria-label="${open ? "Hide" : "Show"} ${PRO} comps for ${esc(p.name)}">${open ? "▾" : "▸"}</button><div class="small faint">${esc([p.cls, typeof p.ht === "number" ? htFmt(p.ht) : p.ht, p.role].filter(Boolean).join(" · "))}</div></td>
        <td class="l">${TEAMS[p.team] ? teamLink(p.team) : esc(p.team)}</td>${IS_W ? "" : `<td class="num">${fmt(p.age, 1)}</td>`}${cells}</tr>`
      + (XOPEN.has(p.pid) ? `<tr class="xdetail"><td colspan="${ncol}" class="l" style="white-space:normal;background:var(--surface-2)">${prospectDetail(p)}</td></tr>` : "");
  }).join("");
  const tbl = $("#xtbl");
  tbl.innerHTML = head + `<tbody>${body || `<tr><td class="l faint" colspan="9">No prospects match.</td></tr>`}</tbody>`;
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
    else { XF.sort = key; const spec = cols.find((c) => c[0] === key); XF.dir = ["board", "name", "team", "age"].includes(key) || (spec && spec[4] === true) ? 1 : -1; }
    drawProspects(P);
  }));
  $("#xmore").innerHTML = n > shown.length ? `<span class="small muted">Showing ${shown.length} of ${n} prospects.</span> <button class="chip" id="xm1">Show 100 more</button> <button class="chip" id="xm2">Show all</button>` : `<span class="small muted">${n} prospects.</span>`;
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
  return `<div class="section prose" style="max-width:none">
      <h2>How the prospect models work</h2>
      <div class="grid g2">
        <div class="card"><h2>Draft model</h2>
          <p class="small muted">Gradient-boosted classifiers give each player-season the chance of being picked in the top ${T.slice(0, 3).join(", ")}, or ${T[3]} that ${MONTH}. Gradient boosting builds one model out of hundreds of small decision trees. Labels are ${IS_W ? "WNBA draft records, matched to college players by name, timing, and school" : "each player's recorded draft pick"}, counted only on a player's final college season. The board orders players by expected draft value, which weights high picks most. Backtest: drafts ${D.years[0]}–${D.years[1]}, each predicted by a model trained only on earlier drafts.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Test</th><th class="nosort">Model</th><th class="nosort">Baseline</th></tr></thead><tbody>
            ${row("Who gets drafted (AUC)", fmt(D.model.auc_drafted, 3), fmt(D.baseline.auc_drafted, 3), undefined, D.model.auc_drafted >= D.baseline.auc_drafted ? 0 : 1)}
            ${row(slotT, fmt(D.model.auc_lottery, 3), fmt(D.baseline.auc_lottery, 3), undefined, D.model.auc_lottery >= D.baseline.auc_lottery ? 0 : 1)}
            ${row("Draft order of picked players (Spearman)", fmt(D.model.spearman_pick, 2), fmt(D.baseline.spearman_pick, 2), undefined, D.model.spearman_pick >= D.baseline.spearman_pick ? 0 : 1)}
            ${row(IS_W ? `Actual draftees in the top ${T[1]} (avg)` : "Actual draftees in the top 30 (avg)", fmt(D.model.top30_hits, 1), fmt(D.baseline.top30_hits, 1), undefined, D.model.top30_hits >= D.baseline.top30_hits ? 0 : 1)}
          </tbody></table></div><p class="note">Baseline: a logistic model on ${IS_W ? "class, BPM, and height (recruiting and birth-date data aren't available for women's college players)" : "recruiting score, BPM, and age"}.</p></div>
        <div class="card"><h2>${PRO} success model</h2>
          <p class="small muted">Regularized logistic and Poisson models on about 70 college features. Regularized means the weights are pulled toward zero, so the model doesn't chase noise. Success means ${S.success_ws}+ Win Shares in the first ${S.window} ${PRO} seasons ${IS_W ? "(the rookie season starts a month after the draft)" : "after college"}, and a "star start" is ${S.star_ws}+. ${PRO} careers are matched to college players by ${IS_W ? "draft records, then name and timing" : "name, timing, and age"}. A player who never reaches the ${PRO} counts as zero. Backtest: classes ${S.years[0]}–${S.years[1]}, each predicted at its final college season by a model trained on earlier classes.</p>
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
        <div class="card"><h2>What drives ${PRO} success</h2><p class="note" style="margin-top:-4px">Standardized weights in the success model (log-odds per SD).</p>
          <ul class="clean plus">${d.drivers.up.map((x) => `<li>${esc(x.f)} <span class="faint num">${sgn(x.w, 2)}</span></li>`).join("")}</ul>
          <ul class="clean minus" style="margin-top:8px">${d.drivers.down.map((x) => `<li>${esc(x.f)} <span class="faint num">${sgn(x.w, 2)}</span></li>`).join("")}</ul>
          <p class="note">${IS_W ? "Class stands in for age: the same production as a freshman or sophomore is worth far more than as a senior." : "Youth matters most: the same production at 19 is worth far more than at 23."}</p></div>
        <div class="card"><h2>History by draft slot</h2><p class="note" style="margin-top:-4px">College players drafted ${d.train.success_classes[0]}–${d.train.success_classes[1]}.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Slot</th><th class="nosort">n</th><th class="nosort">Success</th><th class="nosort">Star</th><th class="nosort">Med. WS</th></tr></thead><tbody>${slots}</tbody></table></div></div>
      </div></div>`;
}

export { viewProspects };
