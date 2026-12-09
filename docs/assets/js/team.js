// A team's own page.

import { $, esc, isNum, fmt, sgn, pct, ord, slugify, Phi, pctRank } from "./util.js";
import { app, IS_W, IS_PRO, LG, PDEF, TOPN, seasonLabel, BLOCKS } from "./league.js";
import { logo, tcOf } from "./colors.js";
import { showTip, hideTip } from "./tooltip.js";
import { get, locWord, teams, availChip, teamLink, LAB_ICON, labHref, STYLE, style, identities, arch } from "./data.js";
import { injPill, injNote, playerLink } from "./player.js";
import { LIVE_ON } from "./live.js";

// ================================================================ TEAM
function lineChart(el, pts, color, label) {
  if (pts.length < 2) { el.innerHTML = `<p class="faint small">Not enough games yet.</p>`; return; }
  const W = 560, H = 210, P = { l: 34, r: 14, t: 14, b: 24 };
  const ys = pts.map((p) => p.y);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = Math.max(2, (hi - lo) * 0.15); lo -= pad; hi += pad;
  const x = (i) => P.l + (i / (pts.length - 1)) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.y).toFixed(1)}`).join("");
  let grid = "";
  for (let i = 0; i <= 4; i++) {
    const v = lo + ((hi - lo) * i) / 4;
    grid += `<line class="grid-line" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${P.l - 6}" y="${y(v) + 3}" text-anchor="end">${v.toFixed(0)}</text>`;
  }
  const labels = [0, Math.floor(pts.length / 2), pts.length - 1].map((i) => `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${pts[i].x.slice(5)}</text>`).join("");
  const last = pts[pts.length - 1];
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">
      ${grid}<path d="${path}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <line class="hover-line" id="hl" x1="0" x2="0" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      <circle id="hd" r="4" fill="${color}" stroke="var(--surface)" stroke-width="2" style="display:none"/>
      <circle cx="${x(pts.length - 1)}" cy="${y(last.y)}" r="4" fill="${color}" stroke="var(--surface)" stroke-width="2"/>${labels}
      <text x="${x(pts.length - 1) - 8}" y="${y(last.y) - 9}" text-anchor="end" style="fill:var(--text);font-weight:600">${last.y.toFixed(1)} · #${last.r}</text>
      <rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="hz"/></svg>`;
  const svg = $("svg", el), hz = $("#hz", el), hl = $("#hl", el), hd = $("#hd", el);
  hz.addEventListener("mousemove", (e) => {
    const b = svg.getBoundingClientRect();
    const fx = ((e.clientX - b.left) / b.width) * W;
    const i = Math.max(0, Math.min(pts.length - 1, Math.round(((fx - P.l) / (W - P.l - P.r)) * (pts.length - 1))));
    hl.setAttribute("x1", x(i)); hl.setAttribute("x2", x(i)); hl.style.display = "";
    hd.setAttribute("cx", x(i)); hd.setAttribute("cy", y(pts[i].y)); hd.style.display = "";
    showTip(`<b>${pts[i].x}</b><br>${esc(label)}: ${pts[i].y.toFixed(1)}<br>Rank #${pts[i].r}`, e);
  });
  hz.addEventListener("mouseleave", () => { hl.style.display = hd.style.display = "none"; hideTip(); });
}

// legend drawn with the same marks the sliders use
const sliderKey = (recent) => `<div class="slider-key"><span><i class="k-pt"></i>season</span>${recent ? `<span><i class="k-pt r"></i>last ~8 games</span>` : ""}<span><i class="k-band"></i>uncertainty</span><span><i class="k-sig">★</i>signature trait</span></div>`;
function slider(f, score, sd, p, strong, score2, cls2 = "b") {
  const lo = Phi(score - sd) * 100, hi = Phi(score + sd) * 100;
  const extra = isNum(score2) ? `<span class="pt ${cls2}" style="left:${(Phi(score2) * 100).toFixed(1)}%"></span>` : "";
  return `<div class="slider${strong ? " strong" : ""}"><div class="lab"><b>${esc(f.name)}</b><span class="pct num">${ord(p * 100)} pct</span></div>
      <div class="track"><span class="mid"></span>${sd ? `<span class="band" style="left:${lo.toFixed(1)}%;width:${Math.max(hi - lo, 1).toFixed(1)}%"></span>` : ""}<span class="pt" style="left:${(Phi(score) * 100).toFixed(1)}%"></span>${extra}</div>
      <div class="poles"><span>${esc(f.low)}</span><span>${esc(f.high)}</span></div></div>`;
}
function idCard(card, b, lab) {
  const B = card.blocks[b], a = arch(b, B.primary), a2 = arch(b, B.secondary), p1 = B.members[B.primary], p2 = B.members[B.secondary];
  return `<div class="id-card" style="--c:${b === "offense" ? "var(--hot)" : b === "defense" ? "var(--accent)" : "var(--text-3)"}"><div class="kind">${lab} identity</div><div class="arch">${esc(a.name)}</div>
      <div class="small muted">${Math.round(p1 * 100)}% match${p2 > 0.12 ? ` · also <b>${esc(a2.name)}</b> (${Math.round(p2 * 100)}%)` : ""}</div>
      <div class="memb"><i style="width:${p1 * 100}%"></i><i style="width:${p2 * 100}%"></i></div><p class="desc">${esc(a.desc)}</p></div>`;
}

async function viewTeam(slug, params) {
  const T = await teams();
  await style();
  const name = Object.keys(T).find((n) => slugify(n) === slug);
  if (!name) { app.innerHTML = `<div class="card">Team not found. <a href="#/ratings">All teams</a></div>`; return; }
  const t = T[name];
  const seasons = await get("seasons.json", true);
  const idSeason = Number(params.get("season")) || (seasons && seasons.current);
  const [d, ids] = await Promise.all([get(`teams/${slug}.json`), identities(idSeason)]);
  const card = ids && t.espn_id ? ids.byId[String(t.espn_id)] : null;
  const all = Object.values(T);
  const injChip = availChip(t);
  const stat = (k, v, r) => `<div class="tile"><span class="k">${k}</span><span class="v num">${v}</span><span class="r">${r}</span></div>`;
  const tiles = [
    stat("Power", sgn(t.power), `#${t.rank} · per 100 vs avg ${LG}`), stat("Adj. offense", fmt(t.eff_o), `#${t.eff_o_rank}`),
    stat("Adj. defense", fmt(t.eff_d), `#${t.eff_d_rank}`), stat("Tempo", fmt(t.adjt), `#${t.adjt_rank}`),
    stat("Dynamic rating", sgn(t.k_em), `#${t.k_em_rank} · ±${fmt(t.k_sd)}`), stat("Roster strength", fmt(t.roster), `#${t.roster_rank}`),
    stat("Win vs avg team", pct(t.win_vs_avg), "neutral floor"), stat(`Win vs top ${TOPN}`, pct(t.win_vs_top25), "neutral floor"),
  ].join("");
  const profile = [
    ["Shooting (eFG%)", "efg_o", false, "efg_d", true], ["Turnovers", "tov_o", true, "tov_d", false],
    ["Off. rebounding", "orb_o", false, "orb_d", true], ["Free-throw rate", "ftr_o", false, "ftr_d", true],
    ["3PA rate", "tpar_o", null, "tpar_d", null], ["3P%", "tp_o", false, "tp_d", true], ["2P%", "twop_o", false, "twop_d", true],
    ["Assist rate", "ast_o", false, "ast_d", true], ["Blocks", "blk_o", true, "blk_d", false], ["Steals", "stl_o", true, "stl_d", false],
  ];
  const bar = (key, inv) => {
    const vals = all.map((x) => x[key]).filter(isNum);
    const p = pctRank(vals, t[key]);
    if (p === null) return `<div></div><div></div>`;
    const shown = inv === null ? p : inv ? 1 - p : p;
    const col = inv === null ? "var(--text-3)" : shown >= 0.5 ? "var(--heat-pos)" : "var(--heat-neg)";
    return `<div class="pct-track" title="${ord(shown * 100)} percentile"><span style="width:${Math.max(3, shown * 100)}%;background:${col}"></span></div><div class="small muted num" style="text-align:right">${fmt(t[key])}</div>`;
  };
  const profileHtml = `<div class="profile-row profile-head"><span></span><span>Offense</span><span></span><span>Defense</span><span></span></div>` +
    profile.map(([lab, ko, io, kd, id]) => `<div class="profile-row"><span class="lab">${lab}</span>${bar(ko, io)}${bar(kd, id)}</div>`).join("");

  const sched = d.schedule.map((g) => {
    const opp = T[g.opp];
    // a game to come: the win chance opens it in the Matchup Lab, this team as Team A
    const type = g.type === "post" ? "ncaa" : g.type === "conftourney" && !IS_PRO ? "conf" : "reg";
    // a finished game with a live page links to it: win probability through the game and every play
    const score = LIVE_ON && g.id ? `<a class="num" href="#/game/${esc(g.id)}" title="Open the game: win probability and every play">${g.pts}-${g.opp_pts}</a>` : `${g.pts}-${g.opp_pts}`;
    const res = g.played ? `<span class="${g.pts > g.opp_pts ? "pos" : "neg"}"><b>${g.pts > g.opp_pts ? "W" : "L"}</b> ${score}</span>`
      : !isNum(g.p) ? "" : opp ? `<a class="lab-link" href="${labHref(name, g.opp, g.loc, type)}" title="Open this game in the Matchup Lab" aria-label="${esc(`${pct(g.p)} to win. Open this game in the Matchup Lab.`)}">${pct(g.p)}${LAB_ICON}</a>`
      : `<span class="muted">${pct(g.p)}</span>`;
    const pre = g.played && isNum(g.p) ? `<span class="faint small">pre-game ${pct(g.p)}</span>` : isNum(g.margin) && !g.played ? `<span class="faint small">${sgn(g.margin)}</span>` : "";
    return `<tr><td class="l faint">${g.date.slice(5)}</td><td class="l faint">${locWord(g.loc)}</td><td class="l">${opp ? teamLink(g.opp, opp) : esc(g.opp)}</td><td>${res}</td><td class="hide-sm">${pre}</td></tr>`;
  }).join("");
  const roster = d.roster.map((p) => `<tr><td class="l wrap">${playerLink({ name: p.player, pid: p.pid, team: name })}${p.status ? `<div class="small">${injPill(p)}</div>${injNote(p)}` : ""}</td>
      <td class="faint hide-xs">${esc(p.cls || "")}</td><td class="faint hide-sm">${p.inches ? `${Math.floor(p.inches / 12)}'${Math.round(p.inches % 12)}"` : ""}</td>
      <td class="num">${fmt(p.mpg)}</td><td class="num"><b>${sgn(p.value)}</b></td><td class="num hide-sm">${sgn(p.o)}</td><td class="num hide-sm">${sgn(p.d)}</td>
      <td class="num">${isNum(p.avail) ? pct(p.avail) : ""}</td></tr>`).join("");

  let identityHtml = "", styleHtml = "";
  if (card && STYLE) {
    const strong = new Set((card.traits || []).map((x) => x.block + ":" + x.idx));
    const seasonSel = seasons ? `<select id="idseason" aria-label="Identity season">${seasons.seasons.slice().reverse().map((s) => `<option value="${s}" ${s === idSeason ? "selected" : ""}>${seasonLabel(s)}</option>`).join("")}</select>` : "";
    identityHtml = `<div class="section card"><div class="section-head"><h2 style="margin:0">Identity <span class="conf-badge conf-${card.confidence.level}" title="${esc(card.confidence.notes.join(" · "))}">${card.confidence.level} confidence</span></h2>${seasonSel}</div>
        <p class="headline" style="margin-top:0">${esc(card.headline)}</p>
        <div class="identity">${BLOCKS.map(([b, lab]) => idCard(card, b, lab)).join("")}</div></div>
        <div class="section grid g2">
          <div class="card"><h2>Strengths</h2><ul class="clean plus">${card.strengths.map((s) => `<li>${esc(s)}</li>`).join("") || "<li class='empty muted'>Nothing stands out yet.</li>"}</ul></div>
          <div class="card"><h2>Vulnerabilities</h2><ul class="clean minus">${card.weaknesses.map((s) => `<li>${esc(s)}</li>`).join("") || "<li class='empty muted'>No clear weak spots yet.</li>"}</ul></div></div>
        <div class="section grid g2">
          <div class="card"><h2>Matchup notes</h2><h3 style="margin-top:6px">Likely to like facing</h3><ul class="clean arrow">${card.matchups.favorable.map((s) => `<li>${esc(s)}</li>`).join("") || "<li class='empty muted'>–</li>"}</ul>
            <h3 style="margin-top:14px">Watch out for</h3><ul class="clean arrow">${card.matchups.risky.map((s) => `<li>${esc(s)}</li>`).join("") || "<li class='empty muted'>–</li>"}</ul>
            <p class="note">Descriptive notes from the style profile. The Matchup Lab shows what the game model actually prices in.</p></div>
          <div class="card"><h2>Recent changes &amp; context</h2><ul class="clean warn">${card.changes.map((s) => `<li>${esc(s)}</li>`).join("") || "<li class='empty muted'>No significant style shift in recent games.</li>"}</ul>
            <ul class="clean arrow" style="margin-top:10px">${card.context.map((s) => `<li>${esc(s)}</li>`).join("")}</ul></div></div>`;
    styleHtml = `<div class="section grid g3">${BLOCKS.map(([b, lab]) => `<div class="card"><h2>${lab} dimensions</h2><p class="note" style="margin-top:-4px">Percentile vs all team-seasons.</p>${sliderKey(card.recent)}<div class="sliders">${STYLE.blocks[b].factors.map((f, i) => slider(f, card.blocks[b].scores[i], card.blocks[b].sd[i], card.blocks[b].pct[i], strong.has(b + ":" + i), card.recent ? card.recent[b][i] : null, "r")).join("")}</div></div>`).join("")}</div>
        <div class="section card"><h2>Supporting evidence</h2><p class="note" style="margin-top:-4px">Opponent- and venue-adjusted play-by-play stats behind the identity, vs the ${LG} average that season.</p>
          <div class="tbl-wrap"><table class="evidence"><thead><tr><th class="l nosort">Stat</th><th class="nosort">${esc(t.abbr || name)}</th><th class="nosort">${LG} avg</th><th class="l nosort">Percentile</th></tr></thead><tbody>${(card.evidence || []).map((e) => `<tr><td class="l">${esc(e.label)}</td><td class="num">${esc(e.value)}</td><td class="num faint">${esc(e.avg)}</td><td class="l"><span class="minibar"><i style="width:${e.pct}%"></i></span> <span class="small faint num">${ord(e.pct)}</span></td></tr>`).join("")}</tbody></table></div></div>`;
  } else if (ids) {
    identityHtml = `<div class="section card"><h2>Identity</h2><p class="muted">No style profile for this season (needs enough play-by-play games).</p></div>`;
  }

  app.innerHTML = `
      <div class="card team-card" data-tc="${esc(tcOf(t))}">
        <div class="team-hero">${logo(t, "lg")}<div class="meta"><h1>${esc(name)}</h1>
          <div class="badges"><span class="pill acc">#${t.rank} Power</span><span class="pill">${esc(t.conf || "")}</span><span class="pill">${t.wins}-${t.losses}</span>${injChip}
          ${card ? BLOCKS.map(([b, , ]) => `<span class="tag ${b === "offense" ? "o" : b === "defense" ? "d" : ""}">${esc(arch(b, card.blocks[b].primary).name)}</span>`).join("") : ""}</div></div>
          <a class="lab-a" href="#/matchup?a=${encodeURIComponent(name)}">${LAB_ICON}Open in Matchup Lab →</a></div>
      </div>
      <div class="section tiles">${tiles}</div>
      ${identityHtml}
      <div class="section grid g2 top">
        <div class="card"><h2>Rating through the season</h2><p class="note" style="margin-top:-4px">Adjusted efficiency margin (AdjEM) before each game day.</p><div class="chart" id="hist" data-tc="${esc(tcOf(t))}"></div></div>
        <div class="card"><h2>Four factors &amp; style, percentile</h2>${profileHtml}<p class="note">Bars are percentiles among ${LG} teams (longer = better; gray = no better/worse direction).</p></div>
      </div>
      ${styleHtml}
      <div class="section grid g2 top">
        <div class="card flush"><div style="padding:16px 20px 6px"><h2>Roster &amp; availability <a class="small" style="font-weight:500" href="#/players?team=${encodeURIComponent(name)}">all stats →</a></h2><p class="note" style="margin-top:-4px">Value = points per 100 possessions above an average ${LG} player (box score + prior). Avail = chance the player plays next game (${IS_W ? "recent missed games, overrides" : "injury reports, recent missed games"}).</p></div>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Player</th>${[["cls", "Yr", "hide-xs"], ["ht", "Ht", "hide-sm"], ["mpg", "MPG"], ["value", "Value"], ["o", "Off", "hide-sm"], ["d", "Def", "hide-sm"], ["avail", "Avail"]].map(([k, l, c]) => `<th class="nosort ${c || ""}" title="${esc(PDEF[k])}">${l}</th>`).join("")}</tr></thead><tbody>${roster}</tbody></table></div></div>
        <div class="card flush"><div style="padding:16px 20px 6px"><h2>Schedule</h2>${d.schedule.some((g) => !g.played) ? `<p class="note" style="margin-top:-4px">Win chance for games to come. Each one opens that game in the Matchup Lab.</p>` : ""}</div>
          <div class="tbl-wrap"><table><tbody>${sched}</tbody></table></div></div>
      </div>`;
  const pts = (d.history || []).filter((h) => isNum(h.adjem)).map((h) => ({ x: h.date, y: h.adjem, r: h.rank }));
  lineChart($("#hist"), pts, "var(--tc, var(--accent))", "AdjEM");
  const sel = $("#idseason");
  if (sel) sel.addEventListener("change", () => { location.hash = `#/team/${slug}?season=${sel.value}`; });
}

export { slider, viewTeam };
