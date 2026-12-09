// The Matchup Lab: any two teams, anywhere.

import { $, esc, isNum, fmt, sgn, pct, ord, slugify, art, pctRank } from "./util.js";
import { app, LEAGUE, IS_PRO, BLOCKS } from "./league.js";
import { logo, tcPair } from "./colors.js";
import { combo } from "./controls.js";
import { teams, availChip, STYLE, style, identities, arch } from "./data.js";
import { slider } from "./team.js";
import { MODEL, VEC, loadModel, predict } from "./model.js";

// ================================================================ MATCHUP LAB

async function viewMatchup(_, params) {
  await loadModel();
  const T = await teams();
  await style();
  const ids = await identities();
  const names = Object.keys(VEC.teams).filter((n) => T[n]).sort((a, b) => T[a].rank - T[b].rank);
  const st = { a: params.get("a") && T[params.get("a")] ? params.get("a") : names[0], b: params.get("b") && T[params.get("b")] ? params.get("b") : names[1],
    site: params.get("site") || (IS_PRO ? "a" : "neutral"), type: params.get("type") || (IS_PRO ? "reg" : "ncaa") };
  if (st.a === st.b) st.b = names.find((n) => n !== st.a);
  app.innerHTML = `
      <div class="page-head"><div><h1>Matchup Lab</h1><p class="sub">Any two teams, any site. The full game model runs in your browser, including travel to the venue, injuries, and style.</p></div>${art("neural")}</div>
      <div class="card">
        <div class="lab-pick"><div><label>Team A</label><div id="ca"></div></div><div class="vs-mid">vs</div><div><label>Team B</label><div id="cb"></div></div></div>
        <div class="controls" style="margin:12px 0 0">
          <select id="site" aria-label="Site"><option value="neutral">Neutral site (no travel)</option><option value="a">Team A home</option><option value="b">Team B home</option>
            ${VEC.venues.map((v, i) => `<option value="v${i}">${esc(v.group)}: ${esc(v.city)}</option>`).join("")}</select>
          <select id="gtype" aria-label="Game type">${IS_PRO ? `<option value="reg">Regular season</option><option value="ncaa">Playoffs</option>${LEAGUE === "nba" ? `<option value="conf">Play-in</option>` : ""}`
            : `<option value="ncaa">NCAA tournament</option><option value="reg">Regular season</option><option value="conf">Conference tournament</option>`}</select>
          <button class="icon-btn" id="swap" title="Swap teams" style="width:auto;padding:0 12px">⇄ swap</button>
        </div>
      </div>
      <div id="mres" class="section"></div>`;
  $("#site").value = st.site; $("#gtype").value = st.type;
  const go = () => {
    st.site = $("#site").value; st.type = $("#gtype").value;
    history.replaceState(null, "", `#/matchup?a=${encodeURIComponent(st.a)}&b=${encodeURIComponent(st.b)}&site=${st.site}&type=${st.type}`);
    renderMatchup(st, T, ids);
  };
  combo($("#ca"), names, st.a, (n) => { if (n === st.b) return false; st.a = n; go(); });
  combo($("#cb"), names, st.b, (n) => { if (n === st.a) return false; st.b = n; go(); });
  $("#site").addEventListener("change", go); $("#gtype").addEventListener("change", go);
  $("#swap").addEventListener("click", () => { [st.a, st.b] = [st.b, st.a]; const s = $("#site").value; if (s === "a" || s === "b") $("#site").value = s === "a" ? "b" : "a"; viewMatchupKeep(st); });
  go();
}
function viewMatchupKeep(st) { location.hash = `#/matchup?a=${encodeURIComponent(st.a)}&b=${encodeURIComponent(st.b)}&site=${$("#site").value}&type=${$("#gtype").value}`; }

function renderMatchup(st, T, ids) {
  const A = st.a, B = st.b, ta = T[A], tb = T[B];
  const opts = { loc: st.site === "a" ? 1 : st.site === "b" ? -1 : 0, type: st.type, venue: st.site.startsWith("v") ? VEC.venues[+st.site.slice(1)] : null };
  const r = predict(A, B, opts);
  const neutral = predict(A, B, { loc: 0, type: st.type, venue: null });
  const reg = predict(A, B, { loc: 0, type: "reg", venue: null });
  const gap = ((ta.power ?? 0) - (tb.power ?? 0)) * r.poss / 100;
  const edge = reg.mu - gap;
  const all = Object.values(T);
  const P = (k, v) => pctRank(all.map((t) => t[k]).filter(isNum), v);
  // the four factors, in order of how much of a team's efficiency margin each explains (shooting most, free throws least)
  const duels = [["Shooting", "efg_o", 1, "efg_d", 1], ["Turnovers", "tov_o", -1, "tov_d", -1],
    ["Offensive rebounding", "orb_o", 1, "orb_d", 1], ["Free throws", "ftr_o", 1, "ftr_d", 1]];
  // rank among every team with the stat, 1st = best; better = higher when the sign is positive
  const rankOf = (k, v, sign) => 1 + all.map((t) => t[k]).filter((x) => isNum(x) && sign * (x - v) > 0).length;
  const duel = (off, def) => duels.map(([lab, ko, so, kd, sd]) => ({ lab,
    po: so > 0 ? P(ko, off[ko]) : 1 - P(ko, off[ko]), pd: sd > 0 ? 1 - P(kd, def[kd]) : P(kd, def[kd]),
    ro: rankOf(ko, off[ko], so), rd: rankOf(kd, def[kd], -sd) }));
  const nTeams = all.filter((t) => isNum(t.efg_o)).length;
  // oc, dc: the offense's and the defense's team colors
  const duelHtml = (off, def, on, dn, oc, dc) => duel(off, def).map((d) => `<div class="duel">
      <div class="duel-h">${esc(d.lab)}</div>
      <div class="duel-b"><div><b>${esc(on)}</b> <span class="muted">${ord(d.ro)}</span></div>
      <div class="cmp" title="each side's bar is longer the better that team ranks"><span style="width:${d.po * 50}%;background:${oc}"></span><span style="width:${(1 - d.po) * 50 + (1 - d.pd) * 50}%"></span><span style="width:${d.pd * 50}%;background:${dc}"></span></div>
      <div class="r"><span class="muted">${ord(d.rd)}</span> <b>${esc(dn)}</b></div></div></div>`).join("");
  // decomposition of the blended margin: (1-w) x linear parts + w x network margin
  const w = MODEL.w_net;
  const comps = [["Team strength (ratings)", r.parts.ratings], ["Site, travel & rest", r.parts.site],
    ["Injuries & availability", r.parts.injuries], ["Matchup network adjustment", w * (r.muN - r.muL)]];
  const mx = Math.max(4, ...comps.map((c) => Math.abs(c[1])), Math.abs(r.mu));
  const bdRow = (lab, v, bold) => `<div class="bd-row"><span class="${bold ? "" : "muted"}">${bold ? `<b>${esc(lab)}</b>` : esc(lab)}</span><div class="bd-bar"><span class="zero"></span><i style="${v >= 0 ? `left:50%;width:${(Math.abs(v) / mx) * 50}%` : `right:50%;width:${(Math.abs(v) / mx) * 50}%`};background:${v >= 0 ? "var(--ta, var(--accent))" : "var(--tb, var(--hot))"}"></i></div><span class="num" style="text-align:right">${bold ? `<b>${sgn(v)}</b>` : sgn(v)}</span></div>`;
  const inj = availChip;
  const ca = ids && ta.espn_id ? ids.byId[String(ta.espn_id)] : null, cb = ids && tb.espn_id ? ids.byId[String(tb.espn_id)] : null;
  let styleCmp = "";
  if (STYLE && ca && cb) {
    styleCmp = `<div class="section grid g3">${BLOCKS.map(([bk, lab]) => `<div class="card"><h2>${lab}</h2>
        <p class="note" style="margin-top:-4px"><span style="color:var(--ta, var(--accent))">●</span> ${esc(A)}: <b>${esc(arch(bk, ca.blocks[bk].primary).name)}</b><br><span style="color:var(--tb, var(--hot))">●</span> ${esc(B)}: <b>${esc(arch(bk, cb.blocks[bk].primary).name)}</b></p>
        <div class="sliders">${STYLE.blocks[bk].factors.map((f, i) => slider(f, ca.blocks[bk].scores[i], 0, ca.blocks[bk].pct[i], false, cb.blocks[bk].scores[i], "b")).join("")}</div></div>`).join("")}</div>
        <p class="note">Style identities describe how teams play, with strength removed. The network learns matchup effects from game results. Across a decade of games they're real but small (see Method).</p>`;
  }
  $("#mres").dataset.tc = tcPair(ta, tb, st.site === "a" ? "1" : st.site === "b" ? "2" : "");
  $("#mres").innerHTML = `
      <div class="card">
        <div class="versus"><a href="#/team/${slugify(A)}" class="side teamcell">${logo(ta, "md")}<div><h2>${esc(A)}</h2><div class="small muted">#${ta.rank} · ${esc(ta.conf || "")} · ${inj(ta)}</div></div></a>
          <div class="score"><b class="num">${Math.round(r.ptsA)}</b><span class="faint small">projected</span><b class="num">${Math.round(r.ptsB)}</b></div>
          <a href="#/team/${slugify(B)}" class="side right teamcell"><div><h2>${esc(B)}</h2><div class="small muted">#${tb.rank} · ${esc(tb.conf || "")} · ${inj(tb)}</div></div>${logo(tb, "md")}</a></div>
        <div class="split" style="margin-top:14px" role="img" aria-label="Win probability ${esc(A)} ${pct(r.p, 1)}, ${esc(B)} ${pct(1 - r.p, 1)}"><div style="width:${(r.p * 100).toFixed(1)}%">${pct(r.p, 1)}</div><div style="width:${(100 - r.p * 100).toFixed(1)}%">${pct(1 - r.p, 1)}</div></div>
        <div class="tiles" style="margin-top:14px">
          <div class="tile"><span class="k">Predicted margin</span><span class="v num">${sgn(r.mu)}</span><span class="r">${esc(A)} view · ±${fmt(r.sigma)} (1σ)</span></div>
          <div class="tile"><span class="k">Power gap</span><span class="v num">${sgn(gap)}</span><span class="r">at ~${Math.round(r.poss)} possessions</span></div>
          <div class="tile"><span class="k">Matchup effect</span><span class="v num">${sgn(edge)}</span><span class="r">${Math.abs(edge) < 0.3 ? "about even" : `helps ${esc(edge > 0 ? A : B)}`}</span></div>
          <div class="tile"><span class="k">Site effect</span><span class="v num">${sgn(r.mu - neutral.mu)}</span><span class="r">home court / travel</span></div>
          <div class="tile"><span class="k">Network vs linear</span><span class="v num">${sgn(r.muN - r.muL)}</span><span class="r">model disagreement</span></div>
        </div>
      </div>
      <div class="section grid g2">
        <div class="card"><h2>How the forecast is built</h2><p class="note" style="margin-top:-4px">The linear game model's terms, plus the matchup network's adjustment (its ${Math.round(w * 100)}% share of the gap between the two models). Positive = helps ${esc(A)}.</p>
          <div class="breakdown">${comps.map(([l, v]) => bdRow(l, v)).join("")}${bdRow("Predicted margin", r.mu, true)}</div>
          <p class="note">Matchup effect = how these two teams' styles fit together, in points: the neutral-floor margin minus the Power gap. It's already in the predicted margin.</p></div>
        <div class="card"><h2>${esc(A)} offense vs ${esc(B)} defense</h2><p class="note" style="margin-top:-4px">The four stats that explain most of the gap between good and bad teams. Numbers are ranks among all ${nTeams} teams, where 1st is best. A longer bar means a better rank.</p>${duelHtml(ta, tb, A, B, "var(--ta, var(--accent))", "var(--tb, var(--hot))")}<h2 style="margin-top:16px">${esc(B)} offense vs ${esc(A)} defense</h2>${duelHtml(tb, ta, B, A, "var(--tb, var(--hot))", "var(--ta, var(--accent))")}
          <p class="note">Shooting is effective field-goal percentage, where a three counts as one and a half makes. Turnovers are per possession. Offensive rebounding is the share of misses the offense gets back. Free throws are attempts per shot. The forecast already includes all four. This card shows how each team gets there.</p></div>
      </div>
      ${IS_PRO ? seriesHtml(A, B, st.type) : ""}
      ${styleCmp}`;
}

// best-of-N series from the two home/away game probabilities and the league's home pattern
function seriesProb(ph, pa, n, sites, wa = 0, wb = 0) {
  const need = Math.floor(n / 2) + 1, memo = {};
  const f = (a, b) => {
    if (a >= need) return 1;
    if (b >= need) return 0;
    const k = a + "," + b;
    if (!(k in memo)) { const p = sites[a + b] ? ph : pa; memo[k] = p * f(a + 1, b) + (1 - p) * f(a, b + 1); }
    return memo[k];
  };
  return f(wa, wb);
}
function seriesHtml(A, B, type) {
  const fmtc = (VEC.playoff_format || {}), lens = [...new Set(fmtc.rounds || [7])].sort((x, y) => x - y);
  const pat = (n) => ((fmtc.patterns || {})[n] || [1, 1, 0, 0, 1, 0, 1].slice(0, n));
  const t = type === "reg" ? "ncaa" : type;
  const aHome = predict(A, B, { loc: 1, type: t, venue: null }).p, aAway = predict(A, B, { loc: -1, type: t, venue: null }).p;
  const rows = lens.map((n) => {
    const pA = seriesProb(aHome, aAway, n, pat(n)), pB = 1 - seriesProb(1 - aAway, 1 - aHome, n, pat(n));
    return `<tr><td class="l">Best of ${n}</td><td class="num"><b>${pct(pA, 1)}</b></td><td class="num"><b>${pct(pB, 1)}</b></td></tr>`;
  }).join("");
  // the games the team with home court hosts: "1, 2, 5, and 7"
  const hosts = (n) => { const g = pat(n).map((x, i) => (x ? i + 1 : 0)).filter(Boolean); return g.length > 2 ? `${g.slice(0, -1).join(", ")}, and ${g.at(-1)}` : g.join(" and "); };
  const say = (p) => pct(p, 0).replace("%", " percent");
  return `<div class="section card"><h2>Playoff series</h2><p class="note" style="margin-top:-4px">How often the ${esc(A)} win a playoff series against the ${esc(B)}.</p>
      <table class="series"><thead><tr><th class="l nosort">${esc(A)} win</th><th class="nosort">With home court</th><th class="nosort">Without</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="note">In a single playoff game, the ${esc(A)} win ${say(aHome)} of the time at home and ${say(aAway)} on the road. The series odds account for where each game is played. With home court, a team hosts ${lens.map((n) => `games ${hosts(n)} of a best-of-${n}`).join("; ")}.</p></div>`;
}

export { viewMatchup };
