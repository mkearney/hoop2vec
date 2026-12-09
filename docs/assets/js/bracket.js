// The tournament bracket, picked by the model, with an upset mode.

import { $, esc, isNum, fmt, pct, slugify } from "./util.js";
import { app, ROUND_NAMES } from "./league.js";
import { logo } from "./colors.js";
import { seg, onSeg } from "./controls.js";
import { get, teams, teamLink } from "./data.js";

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
  const modes = [["pool", "Pool-optimal"], ["likely", "Most likely"], ...(hasUpsets ? [["upset", "Upsets"]] : [])];
  const note = bracketMode === "upset" ? upsetNote(U) :
    `Pool-optimal picks the likeliest champion, then the likeliest team to reach each game given those picks${isNum(ep.pool) ? ` (expected ${fmt(ep.pool, 1)} points in a 1-2-4-8-16-32 pool` : ""}${isNum(ep.likely) ? `; most likely: ${fmt(ep.likely, 1)})` : isNum(ep.pool) ? ")" : ""}. Most likely takes the favorite in every game.${hasUpsets ? " Upsets picks as many upsets per round as past tournaments had, then lets the model choose which ones." : ""}`;
  app.innerHTML = `
      <div class="page-head"><div><h1>${b.projected ? "Projected " : ""}${b.season} NCAA Tournament</h1>
        <p class="sub">${b.field_size}-team field. Every game is priced by the game model, with each team's travel to the real venue. Advancement odds are exact: win probabilities are carried through the bracket, with no simulation noise.</p></div>
        ${seg("mode", modes, bracketMode)}</div>
      ${b.projected ? `<div class="notice">${esc(b.note)} The official bracket replaces this automatically after Selection Sunday.</div>` : ""}
      <p class="note" style="margin-top:-6px">${note}</p>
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
// Round by round, past tournaments set how many upsets to pick and the model picks which games. An upset is a win
// by a team seeded at least upsets.upset_gap lines worse. The count is a quantile of the number of upsets past rates
// predict for that round's matchups (hoop2vec/upsets.py fits those rates); the upset level picks the quantile.
// Version 1 takes the k underdogs the model rates best; later versions draw k with chances proportional to the
// product of their odds, which is the model's own distribution given exactly k upsets.
const UPSET_LEVELS = [["Chalky", 0.1, "About 1 in 10 years have this few upsets."], ["Calm", 0.3, "About 3 in 10 years have this few."],
  ["Typical", 0.5, "A median year."], ["Wild", 0.75, "About 1 in 4 years have more."], ["Madness", 0.95, "About 1 in 20 years have more."]];
const leafTeams = (n) => (n.children ? [...leafTeams(n.children[0]), ...leafTeams(n.children[1])] : n.team ? [n.team] : []);
function bracketModel(b) {
  const U = b.upsets, gap = U.upset_gap || 2, seed = {}, info = new Map(), dist = new Map(), expected = [0, 0, 0, 0, 0, 0, 0];
  const prob = (n, a, c) => {   // P(a beats c) if they meet at node n
    const x = info.get(n.slot);
    if (!x) return 0.5;
    if (x.li.has(a) && x.ri.has(c)) return x.p[x.li.get(a) * x.nr + x.ri.get(c)] / 1e4;
    if (x.li.has(c) && x.ri.has(a)) return 1 - x.p[x.li.get(c) * x.nr + x.ri.get(a)] / 1e4;
    return 0.5;
  };
  // P(each team wins each game), bottom up (the same numbers as the advancement table), and the model's expected
  // upsets per round: every matchup a game could have, weighted by its chance
  (function rec(n) {
    if (!n.children) { if (n.team) seed[n.team] = n.seed; return n.team ? { [n.team]: 1 } : {}; }
    const A = rec(n.children[0]), B = rec(n.children[1]);
    const L = leafTeams(n.children[0]), R = leafTeams(n.children[1]);
    info.set(n.slot, { li: new Map(L.map((t, i) => [t, i])), ri: new Map(R.map((t, i) => [t, i])), nr: R.length, p: b.pairs[n.slot] || [] });
    if (!L.length || !R.length) { const d = { ...A, ...B }; dist.set(n.slot, d); return d; }
    const d = {};
    for (const a in A) for (const c in B) {
      const p = prob(n, a, c), w = A[a] * B[c];
      d[a] = (d[a] || 0) + w * p; d[c] = (d[c] || 0) + w * (1 - p);
      if (n.round >= 1 && Math.abs(seed[a] - seed[c]) >= gap) expected[n.round] += w * (seed[a] > seed[c] ? p : 1 - p);
    }
    dist.set(n.slot, d);
    return d;
  })(b.pool);
  return { prob, dist, seed, expected };
}
const histUpset = (U, hi, lo) => 1 / (1 + Math.exp(U.strength[lo - 1] - U.strength[hi - 1]));
function countQuantile(ps, q) {   // smallest k with P(at most k upsets) >= q, games independent
  let f = [1];
  for (const p of ps) { const g = new Array(f.length + 1).fill(0); f.forEach((v, k) => { g[k] += v * (1 - p); g[k + 1] += v * p; }); f = g; }
  let c = 0;
  for (let k = 0; k < f.length; k++) { c += f[k]; if (c >= q - 1e-9) return k; }
  return f.length - 1;
}
function drawK(w, k, rand) {   // k of the items, P(set) proportional to the product of their weights
  const n = w.length, E = Array.from({ length: n + 1 }, () => new Array(k + 1).fill(0));
  E[n][0] = 1;
  for (let i = n - 1; i >= 0; i--) for (let j = 0; j <= k; j++) E[i][j] = E[i + 1][j] + (j ? w[i] * E[i + 1][j - 1] : 0);
  const out = [];
  for (let i = 0, j = k; i < n && j > 0; i++) if (rand() * E[i][j] < w[i] * E[i + 1][j - 1]) { out.push(i); j--; }
  return out;
}
function seededRand(seed) {   // mulberry32: each version is the same draw every time
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function upsetBracket(b, M, q, version) {
  const U = b.upsets, gap = U.upset_gap || 2, tree = structuredClone(b.pool), rand = seededRand(version * 7919 + Math.round(q * 100));
  const byRound = [[], [], [], [], [], [], []];
  (function rec(n) { if (!n.children) { n.pick = n.team; return; } n.children.forEach(rec); byRound[n.round].push(n); })(tree);
  for (const nodes of byRound) {
    const elig = [];
    for (const n of nodes) {
      const [a, c] = n.children.map((x) => x.pick);
      n.upset = false;
      if (!a || !c) { n.pick = a || c; n.pick_prob = a || c ? 1 : null; continue; }
      const p = M.prob(n, a, c), sa = M.seed[a], sc = M.seed[c];
      if (n.round >= 1 && sa && sc && Math.abs(sa - sc) >= gap) {
        const dogIsA = sa > sc;
        elig.push({ n, fav: dogIsA ? c : a, dog: dogIsA ? a : c, pd: dogIsA ? p : 1 - p, ph: histUpset(U, Math.min(sa, sc), Math.max(sa, sc)) });
      } else {   // same or neighboring seed lines: the model's favorite, or a draw by its odds in versions 2 and up
        const aWins = version === 1 ? p >= 0.5 : rand() < p;
        n.pick = aWins ? a : c; n.pick_prob = aWins ? p : 1 - p;
      }
    }
    if (!elig.length) continue;
    const k = countQuantile(elig.map((e) => e.ph), q);
    const chosen = new Set(version === 1 ? elig.map((_, i) => i).sort((i, j) => elig[j].pd - elig[i].pd).slice(0, k)
      : drawK(elig.map((e) => e.pd / (1 - e.pd)), k, rand));
    elig.forEach((e, i) => {
      const up = chosen.has(i);
      e.n.upset = up; e.n.pick = up ? e.dog : e.fav; e.n.pick_prob = up ? e.pd : 1 - e.pd;
    });
  }
  return tree;
}
const upsetNote = (U) => `Upsets picks a bracket round by round. An upset is a win by a team seeded ${U.upset_gap} or more lines worse. Past tournaments set how many to pick, and the model picks which games. The upset level sets how wild a year to plan for. Version 1 takes the model's favorite underdogs; the others draw them at random, weighted by the model's odds.`;
function upsetSummary(b, M, tree) {
  const U = b.upsets, picked = [0, 0, 0, 0, 0, 0, 0], list = [];
  const score = (t) => {   // expected points in a 1-2-4-8-16-32 pool: each pick's chance to win that game
    let s = 0;
    (function f(n) { if (!n.children) return; n.children.forEach(f); if (n.round >= 1 && n.pick) s += 2 ** (n.round - 1) * ((M.dist.get(n.slot) || {})[n.pick] || 0); })(t);
    return s;
  };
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
  const o = U.opening_winners;
  const rows = [1, 2, 3, 4, 5, 6].map((r) => `<tr><td class="l">${ROUND_NAMES[r]}</td><td class="num">${fmt((U.rounds[String(r)] || {}).mean, 1)}</td><td class="num">${fmt(M.expected[r], 1)}</td><td class="num" style="font-weight:600">${picked[r]}</td></tr>`).join("");
  const short = ["", "R64", "R32", "S16", "E8", "F4", "Final"];
  return `<div class="card flush"><div style="padding:16px 20px 6px"><h2>Upsets by round</h2>
        <p class="note" style="margin-top:-4px">Past: average per tournament since ${U.seasons[0]}. Model: what the game model expects in this bracket, over every way it could play out.${b.projected ? " This projected field is seeded by the model's own ratings, so the model sees fewer upsets than past years had." : ""}</p></div>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Round</th><th class="nosort">Past</th><th class="nosort">Model</th><th class="nosort">Picked</th></tr></thead><tbody>${rows}</tbody></table></div>
        <p class="note" style="padding:0 20px 14px">Expected score in a 1-2-4-8-16-32 pool: ${fmt(score(tree), 1)}, against ${fmt(score(b.pool), 1)} for the pool-optimal bracket.${o && o.games ? ` Opening Round games pair teams on the same seed line, so none count. Past Opening Round winners won ${o.won} of ${o.games} next games as underdogs, close to the ${fmt(o.expected, 1)} their seed lines predict. So the rates carry over to the ${b.field_size}-team field.` : ""}</p></div>
      <div class="card"><h2>Upset picks</h2>${list.length ? list.map((x) => `<div class="up-row"><span class="faint small">${short[x.r]}</span><span class="ellip"><span class="faint">${M.seed[x.w]}</span> <a href="#/team/${slugify(x.w)}">${esc(x.w)}</a> over <span class="faint">${M.seed[x.l]}</span> ${esc(x.l)}</span><span class="num muted" title="The model's chance for this upset, if the game happens">${pct(x.p)}</span></div>`).join("") : `<p class="muted">No upsets at this level.</p>`}</div>`;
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
