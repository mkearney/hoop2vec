// The tournament bracket, picked by the model, with an upset mode.

import { $, esc, isNum, fmt, pct, slugify } from "./util.js";
import { app, ROUND_NAMES, href } from "./league.js";
import { logo } from "./colors.js";
import { seg, onSeg } from "./controls.js";
import { get, teams, teamLink } from "./data.js";
import { UPSET_LEVELS, bracketModel, upsetBracket, poolScore } from "./bracketmodel.js";

// ================================================================ BRACKET
let bracketMode = "pool", upsetLevel = 2, upsetVersion = 1;
async function viewBracket() {
  const b = await get("bracket.json");
  const T = await teams();
  const hasUpsets = !!(b.pairs && b.upsets && b.upsets.strength);
  if (bracketMode === "upset" && !hasUpsets) bracketMode = "pool";
  const adv = b.advancement;
  const ep = b.expected_points || {};
  const U = b.upsets, M = hasUpsets ? bracketModel(b) : null;
  const modes = [["pool", "Pool-optimal", `The likeliest champion, then the likeliest team to reach each game given those picks.${isNum(ep.pool) ? ` Expected ${fmt(ep.pool, 1)} points in a 1-2-4-8-16-32 pool.` : ""}`],
    ["likely", "Most likely", `The favorite in every game.${isNum(ep.likely) ? ` Expected ${fmt(ep.likely, 1)} points in a 1-2-4-8-16-32 pool.` : ""}`],
    ...(hasUpsets ? [["upset", "Upsets", upsetNote(U)]] : [])];
  app.innerHTML = `
      <div class="page-head"><div><h1>${b.projected ? `<span class="def" title="${esc(b.note)}">Projected</span> ` : ""}${b.season} NCAA Tournament</h1></div>
        ${seg("mode", modes, bracketMode)}</div>
      ${bracketMode === "upset" ? `<div class="upctl">
        <label><span class="muted">Upset level</span> <input type="range" id="uplevel" min="0" max="${UPSET_LEVELS.length - 1}" step="1" value="${upsetLevel}" aria-label="Upset level"> <b id="uplabel"></b> <span class="faint small" id="updesc"></span></label>
        <div><span class="muted">Version</span> ${seg("upver", [1, 2, 3, 4, 5].map((v) => [String(v), String(v)]), String(upsetVersion))}</div></div>
        <div class="grid g2 top" id="upsum" style="margin:14px 0 4px"></div>` : ""}
      <div id="bk"></div>
      <div class="section-head" style="margin-top:8px"><h2 style="margin:0">Advancement odds</h2><input type="search" id="bq" placeholder="Filter…" aria-label="Filter teams"></div>
      <div class="card flush tbl-wrap"><table id="advt"></table></div>`;
  const draw = () => {
    let tree = b[bracketMode];
    if (bracketMode === "upset") {
      const [name, q, desc] = UPSET_LEVELS[upsetLevel];
      $("#uplabel").textContent = name;
      $("#updesc").textContent = desc;
      tree = upsetBracket(b, M, q, upsetVersion);
      $("#upsum").innerHTML = upsetSummary(b, M, tree);
    }
    $("#bk").innerHTML = bracketHtml(b, tree, T);
  };
  draw();
  const drawAdv = () => {
    const q = ($("#bq").value || "").toLowerCase();
    const rows = adv.filter((a) => !q || a.team.toLowerCase().includes(q));
    const cell = (a, k) => `<td><span class="heat num" style="background:color-mix(in srgb, var(--accent) ${Math.round(Math.min(1, a[k] * (k === "champ" ? 4 : k === "final" ? 3 : k === "f4" ? 2 : 1)) * 30)}%, transparent)">${a[k] < 0.001 ? "<span class='faint'>&lt;0.1%</span>" : pct(a[k], 1)}</span></td>`;
    $("#advt").innerHTML = `<thead><tr><th class="l nosort">Team</th><th class="nosort">Seed</th><th class="l hide-sm nosort">Region</th>${[["R32", "the round of 32"], ["S16", "the Sweet 16"], ["E8", "the Elite Eight"], ["F4", "the Final Four"], ["Final", "the title game"], ["Champ", ""]].map(([h, r]) => `<th class="nosort" title="${r ? `Chance to reach ${r}.` : "Chance to win the title."}">${h}</th>`).join("")}</tr></thead>
        <tbody>${rows.map((a) => `<tr><td class="l">${teamLink(a.team, T[a.team])}${a.main < 0.999 ? ` <span class="pill">opening rd ${pct(a.main)}</span>` : ""}</td><td class="faint">${a.seed ?? ""}</td><td class="l faint hide-sm">${esc(a.region || "")}</td>${["r32", "s16", "e8", "f4", "final", "champ"].map((k) => cell(a, k)).join("")}</tr>`).join("")}</tbody>`;
  };
  $("#bq").addEventListener("input", drawAdv);
  drawAdv();
  onSeg("mode", (v) => { bracketMode = v; viewBracket(); });
  if (bracketMode === "upset") {
    $("#uplevel").addEventListener("input", (e) => { upsetLevel = +e.target.value; draw(); });
    onSeg("upver", (v) => { upsetVersion = +v; draw(); });
  }
}
function bracketHtml(b, tree, T) {
  const adv = b.advancement;
  const regionsByName = {};
  (function collect(n) { if (!n) return; if (n.round === 4 && n.region) regionsByName[n.region] = n; (n.children || []).forEach(collect); })(tree);
  const ff = tree.children;
  const champ = tree.pick ? T[tree.pick] : null;
  const opening = [];
  (function findOpen(n) { if (!n) return; if (n.round === 0 && n.children) opening.push(n); (n.children || []).forEach(findOpen); })(tree);
  return `
      <div class="grid g3" style="margin:14px 0 22px">
        <div class="card champ-card"><h3>Champion pick</h3>${champ ? logo(champ, "lg") : ""}<div style="font-size:22px;font-weight:800;margin-top:6px">${esc(tree.pick || "–")}</div>
          <div class="muted">${tree.pick ? pct((adv.find((a) => a.team === tree.pick) || {}).champ, 1) + " to win it all" : ""}</div></div>
        <div class="card" style="grid-column: span 2"><h3>Title odds</h3>${adv.slice(0, 8).map((a) => `
          <div class="odds-row">${teamLink(a.team, T[a.team])}<div class="pbar"><span style="width:${(100 * a.champ / adv[0].champ).toFixed(1)}%"></span></div><div class="num" style="text-align:right;font-weight:600">${pct(a.champ, 1)}</div></div>`).join("")}</div>
      </div>
      <h2>Final Four · ${esc((ff[0] && ff[0].site) || "")}</h2>
      <div class="ff" style="margin-bottom:24px">${matchCard(ff[0], T, "National semifinal")}${matchCard(tree, T, "Championship")}${matchCard(ff[1], T, "National semifinal")}</div>
      ${opening.length ? `<h2>Opening Round</h2><div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;margin-bottom:24px">${opening.map((n) => matchCard(n, T)).join("")}</div>` : ""}
      ${b.regions.map((r) => regionHtml(regionsByName[r], r, T)).join("")}`;
}

// ---------------------------------------------------------------- upset mode
const upsetNote = (U) => `An upset is a win by a team seeded ${U.upset_gap} or more lines worse. Past tournaments set how many per round; the model picks which games. Version 1 takes the model's favorite underdogs; the others draw at random, weighted by the model's odds.`;
function upsetSummary(b, M, tree) {
  const U = b.upsets, picked = [0, 0, 0, 0, 0, 0, 0], list = [];
  (function rec(n) {
    if (!n.children) return;
    n.children.forEach(rec);
    if (n.upset) {
      picked[n.round]++;
      const loser = n.children.map((x) => x.pick).find((t) => t !== n.pick);
      list.push({ r: n.round, w: n.pick, l: loser, p: n.pick_prob });
    }
  })(tree);
  list.sort((x, y) => x.r - y.r || y.p - x.p);
  const rows = [1, 2, 3, 4, 5, 6].map((r) => `<tr><td class="l">${ROUND_NAMES[r]}</td><td class="num">${fmt((U.rounds[String(r)] || {}).mean, 1)}</td><td class="num">${fmt(M.expected[r], 1)}</td><td class="num" style="font-weight:600">${picked[r]}</td></tr>`).join("");
  const short = ["", "R64", "R32", "S16", "E8", "F4", "Final"];
  return `<div class="card flush"><div style="padding:16px 20px 6px"><h2>Upsets by round</h2></div>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Round</th><th class="nosort" title="Average per tournament since ${U.seasons[0]}">Past</th><th class="nosort" title="What the game model expects in this bracket">Model</th><th class="nosort">Picked</th></tr></thead><tbody>${rows}</tbody></table></div>
        <p class="note" style="padding:0 20px 14px">Pool score ${fmt(poolScore(M, tree), 1)} <span class="faint">vs ${fmt(poolScore(M, b.pool), 1)} pool-optimal</span></p></div>
      <div class="card"><h2>Upset picks</h2>${list.length ? list.map((x) => `<div class="up-row"><span class="faint small">${short[x.r]}</span><span class="ellip"><span class="faint">${M.seed[x.w]}</span> <a href="${href("team", slugify(x.w))}">${esc(x.w)}</a> over <span class="faint">${M.seed[x.l]}</span> ${esc(x.l)}</span><span class="num muted" title="The model's chance for this upset, if the game happens">${pct(x.p)}</span></div>`).join("") : `<p class="muted">No upsets at this level.</p>`}</div>`;
}
function matchCard(n, T, title = "") {
  if (!n) return "";
  const ents = (n.children || []).map((c) => c.pick || c.team);
  const top = Object.fromEntries(n.top || []);
  const seedOf = (c) => { let s = null; (function f(x) { if (!x || s) return; if (x.team === c) s = x.seed; (x.children || []).forEach(f); })(n); return s; };
  const row = (t) => t ? `<div class="row ${n.pick === t ? (n.upset ? "w upset" : "w") : ""}"><span class="seed">${seedOf(t) ?? ""}</span>${logo(T[t])}<span class="ellip">${esc(t)}</span><span class="p">${top[t] != null ? pct(top[t]) : ""}</span></div>` : `<div class="row"><span></span><span></span><span class="faint">TBD</span><span></span></div>`;
  return `<div class="mu">${title ? `<div class="site" style="border-top:0;border-bottom:1px solid var(--border)">${title}</div>` : ""}${row(ents[0])}${row(ents[1])}${n.site || n.upset ? `<div class="site">${esc(n.site || "")}${n.upset ? `${n.site ? " · " : ""}upset` : ""}${n.pick_prob ? ` · pick ${pct(n.pick_prob)}` : ""}</div>` : ""}</div>`;
}
function regionHtml(rootNode, name, T) {
  if (!rootNode) return "";
  const ordered = { 1: [], 2: [], 3: [], 4: [] };
  (function walk(n) { if (!n || !n.children) return; walk(n.children[0]); if (n.round >= 1) ordered[n.round].push(n); walk(n.children[1]); })(rootNode);
  const winner = rootNode.pick;
  return `<div class="region"><div class="region-title"><h2 style="margin:0">${esc(name)}</h2><span class="faint small">${esc((ordered[3][0] && ordered[3][0].site) || "")}</span></div>
      <div class="bracket-scroll"><div class="rounds rounds-head">${[1, 2, 3, 4].map((r) => `<h4>${ROUND_NAMES[r]}</h4>`).join("")}<h4>Regional champion</h4></div>
      <div class="rounds">${[1, 2, 3, 4].map((r) => `<div class="round-col">${ordered[r].map((n) => matchCard(n, T)).join("")}</div>`).join("")}
        <div class="round-col"><div class="mu"><div class="row w"><span></span>${logo(T[winner])}<span class="ellip">${esc(winner || "")}</span><span></span></div></div></div></div></div></div>`;
}

export { viewBracket };
