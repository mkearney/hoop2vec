// Styles: the map of team identities, and the style guide.

import { $, $$, esc, ord, slugify, art } from "./util.js";
import { app, LG, seasonLabel, BLOCKS } from "./league.js";
import { showTip, hideTip } from "./tooltip.js";
import { get, BY_ESPN, teams, STYLE, style, identities, arch } from "./data.js";

// ================================================================ STYLES (map) & GUIDE
async function viewStyles(_, params) {
  await style();
  await teams();
  if (!STYLE) { app.innerHTML = `<div class="card">Style identities are not available yet.</div>`; return; }
  const seasons = await get("seasons.json");
  const s = Number(params.get("season")) || seasons.current;
  const d = await identities(s);
  const M = (b) => STYLE.blocks[b];
  app.innerHTML = `
      <section class="hero"><div>${art("latent", "hero-spot")}<h1>How every team plays, separate from how good it is</h1>
          <p>Each ${LG} team gets an offensive, defensive, and personnel identity from play-by-play: shot locations, ball movement, pace, pressure, rebounding, and roster build. Team strength is removed first, so a style says nothing about how good a team is. <a href="#/guide">Style guide →</a></p></div>
        <div class="kpis"><div class="tile"><span class="v">${d.teams.length}</span><span class="k">teams profiled</span></div><div class="tile"><span class="v">${M("offense").factors.length + M("defense").factors.length + M("roster").factors.length}</span><span class="k">style dimensions</span></div><div class="tile"><span class="v">${M("offense").archetypes.length + M("defense").archetypes.length + M("roster").archetypes.length}</span><span class="k">archetypes</span></div></div></section>
      <section class="section card"><div class="section-head"><h2 style="margin:0">Style map</h2>
          <select id="season" aria-label="Season">${seasons.seasons.slice().reverse().map((x) => `<option value="${x}" ${x === s ? "selected" : ""}>${seasonLabel(x)}</option>`).join("")}</select></div>
        <div class="controls"><label class="small faint" for="mx">X</label><select id="mx"></select><label class="small faint" for="my">Y</label><select id="my"></select><input type="search" id="mq" placeholder="Find a team…" style="flex:1;min-width:140px" aria-label="Find a team"></div>
        <div class="controls"><span class="small faint">Highlight an archetype:</span><div class="chips" id="mchips"></div></div>
        <div class="map-wrap" id="map"></div>
        <p class="note">Each dot is a team. Hover for details; click to open its page.</p></section>
      <section class="section grid g3" id="archsum"></section>`;
  const opts = [];
  BLOCKS.forEach(([b, lab]) => M(b).factors.forEach((f, i) => opts.push([`${b}:${i}`, `${lab}: ${f.name}`])));
  const optHtml = opts.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join("");
  $("#mx").innerHTML = optHtml; $("#my").innerHTML = optHtml; $("#mx").value = "offense:0"; $("#my").value = "defense:0";
  let hl = null;
  const chips = [];
  BLOCKS.forEach(([b, lab]) => M(b).archetypes.forEach((a, i) => chips.push([`${b}:${i}`, a.name, lab])));
  $("#mchips").innerHTML = chips.map(([k, n, l]) => `<button class="chip" data-k="${k}" title="${l}">${esc(n)}</button>`).join("");
  $("#mchips").addEventListener("click", (e) => { const c = e.target.closest(".chip"); if (!c) return; hl = hl === c.dataset.k ? null : c.dataset.k; $$("#mchips .chip").forEach((x) => x.classList.toggle("on", x.dataset.k === hl)); draw(); });
  const draw = () => styleMap($("#map"), d, $("#mx").value, $("#my").value, hl, $("#mq").value.trim().toLowerCase(), s);
  ["mx", "my"].forEach((id) => $("#" + id).addEventListener("change", draw)); $("#mq").addEventListener("input", draw);
  $("#season").addEventListener("change", (e) => { location.hash = `#/styles?season=${e.target.value}`; });
  draw();
  const ro = new ResizeObserver(() => { if (!document.body.contains(ro.el)) return ro.disconnect(); draw(); });
  ro.el = $("#map"); ro.observe(ro.el);
  $("#archsum").innerHTML = BLOCKS.map(([b, lab]) => {
    const counts = M(b).archetypes.map((a, i) => [a, d.teams.filter((t) => t.blocks[b].primary === i)]);
    return `<div class="card"><h2>${lab} archetypes</h2><ul class="clean arrow">${counts.map(([a, ts]) => {
      const top = ts.sort((x, y) => y.blocks[b].members[a.idx] - x.blocks[b].members[a.idx]).slice(0, 3);
      return `<li><b>${esc(a.name)}</b> <span class="faint small">${ts.length} teams</span><br><span class="small muted">${top.map((t) => idLink(t, s)).join(", ")}</span></li>`;
    }).join("")}</ul></div>`;
  }).join("");
}
function idLink(card, season) {
  const t = BY_ESPN[String(card.id)];
  const nm = card.short || card.name;
  if (!t) return esc(nm);
  return `<a href="#/team/${slugify(t.team)}${season ? `?season=${season}` : ""}">${esc(nm)}</a>`;
}
function styleMap(el, d, xk, yk, hl, q, season) {
  const [xb, xi] = xk.split(":"), [yb, yi] = yk.split(":");
  const W = el.clientWidth || 800, H = Math.max(320, Math.min(560, W * 0.62)), m = { l: 18, r: 18, t: 22, b: 30 };
  const ts = d.teams;
  const xs = ts.map((t) => t.blocks[xb].scores[xi]), ys = ts.map((t) => t.blocks[yb].scores[yi]);
  const lim = Math.max(2.5, ...xs.map(Math.abs), ...ys.map(Math.abs)) * 1.05;
  const sx = (v) => m.l + ((v + lim) / (2 * lim)) * (W - m.l - m.r), sy = (v) => H - m.b - ((v + lim) / (2 * lim)) * (H - m.t - m.b);
  const fx = STYLE.blocks[xb].factors[xi], fy = STYLE.blocks[yb].factors[yi];
  const [hb, hi] = hl ? hl.split(":") : [null, null];
  let dots = "", labels = "";
  const order = ts.map((t, i) => i).sort((a, b) => (hb && ts[a].blocks[hb].primary == hi) - (hb && ts[b].blocks[hb].primary == hi));
  for (const i of order) {
    const t = ts[i], isH = hb && t.blocks[hb].primary == hi, isQ = q && ((t.name || "").toLowerCase().includes(q) || (t.abbr || "").toLowerCase() === q);
    dots += `<circle class="dotm${isH ? " hl" : ""}${isQ ? " sel" : ""}" data-i="${i}" cx="${sx(xs[i]).toFixed(1)}" cy="${sy(ys[i]).toFixed(1)}" r="${isQ ? 7 : isH ? 5.5 : 4.5}"/>`;
    if (isQ) labels += `<text x="${sx(xs[i]) + 9}" y="${sy(ys[i]) + 4}" style="font-size:12px;font-weight:600;fill:var(--text)">${esc(t.short || t.name)}</text>`;
  }
  el.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="Teams by ${esc(fx.name)} and ${esc(fy.name)}">
      <g class="axis"><line x1="${sx(0)}" x2="${sx(0)}" y1="${m.t}" y2="${H - m.b}"/><line x1="${m.l}" x2="${W - m.r}" y1="${sy(0)}" y2="${sy(0)}"/></g>
      <text x="${m.l}" y="${H - 8}" style="font-size:12px">← ${esc(fx.low)}</text><text x="${W - m.r}" y="${H - 8}" text-anchor="end" style="font-size:12px">${esc(fx.high)} →</text>
      <text x="${sx(0) + 6}" y="${m.t - 6}" style="font-size:12px">↑ ${esc(fy.high)}</text><text x="${sx(0) + 6}" y="${H - m.b - 6}" style="font-size:12px">↓ ${esc(fy.low)}</text>${dots}${labels}</svg>`;
  const svg = $("svg", el);
  svg.addEventListener("mousemove", (e) => {
    const c = e.target.closest("circle"); if (!c) return hideTip();
    const t = ts[c.dataset.i];
    showTip(`<b>${esc(t.name)}</b> · ${esc(t.conf || "")}<br>O: ${esc(arch("offense", t.blocks.offense.primary).name)}<br>D: ${esc(arch("defense", t.blocks.defense.primary).name)}<br>${esc(fx.name)}: ${ord(t.blocks[xb].pct[xi] * 100)} pct<br>${esc(fy.name)}: ${ord(t.blocks[yb].pct[yi] * 100)} pct`, e);
  });
  svg.addEventListener("mouseleave", hideTip);
  svg.addEventListener("click", (e) => { const c = e.target.closest("circle"); if (!c) return; const t = BY_ESPN[String(ts[c.dataset.i].id)]; if (t) location.hash = `#/team/${slugify(t.team)}?season=${season}`; });
}
async function viewGuide() {
  await style();
  await teams();
  if (!STYLE) { app.innerHTML = `<div class="card">Style identities are not available yet.</div>`; return; }
  const d = await identities();
  const lead = (b, i, dir) => d.teams.slice().sort((x, y) => dir * (y.blocks[b].scores[i] - x.blocks[b].scores[i])).slice(0, 4).map((t) => idLink(t)).join(", ");
  app.innerHTML = `<div class="page-head"><div><h1>Style guide</h1><p class="sub">Every dimension comes from a factor analysis of ${STYLE.n_train.toLocaleString()} team-seasons (${STYLE.train_seasons[0]}–${STYLE.train_seasons[STYLE.train_seasons.length - 1]}), with team strength removed, then named by hand. Factor analysis finds the few patterns that explain most of the stats. Archetypes are soft clusters (a Gaussian mixture), so a team can partly belong to more than one.</p></div>${art("latent")}</div>
      ${BLOCKS.map(([b, lab]) => `<section class="section"><h2>${lab} dimensions</h2><div class="grid g3">${STYLE.blocks[b].factors.map((f, i) => `<div class="card factor-card">
          <h2 style="font-size:16px">${esc(f.name)}</h2><p class="small muted" style="margin:2px 0 6px">${esc(f.desc)}</p><div class="poles2"><span>← ${esc(f.low)}</span><span>${esc(f.high)} →</span></div>
          <div class="loads">${f.loadings.slice(0, 6).map((l) => `<div class="load"><span>${esc(l.label)}</span><span class="bar"><i style="${l.w >= 0 ? `left:50%;width:${Math.min(50, Math.abs(l.w) * 50)}%;background:var(--accent)` : `right:50%;width:${Math.min(50, Math.abs(l.w) * 50)}%;background:var(--hot)`}"></i></span></div>`).join("")}</div>
          <div class="examples"><b>Most:</b> ${lead(b, i, 1)}<br><b>Least:</b> ${lead(b, i, -1)}</div></div>`).join("")}</div>
        <h2 style="margin-top:20px">${lab} archetypes</h2><div class="grid g3">${STYLE.blocks[b].archetypes.map((a, i) => {
        const mem = d.teams.filter((t) => t.blocks[b].primary === i).sort((x, y) => y.blocks[b].members[i] - x.blocks[b].members[i]);
        return `<div class="card"><h2 style="font-size:16px">${esc(a.name)}</h2><p class="small muted" style="margin:2px 0 8px">${esc(a.desc)}</p><div class="chips">${a.signature.map((s) => `<span class="tag">${esc(s)}</span>`).join("")}</div>
            <div class="examples"><b>${mem.length} teams this season</b>${mem.length ? ": " + mem.slice(0, 6).map((t) => idLink(t)).join(", ") : ""}</div>${a.history ? `<div class="examples"><b>Historical examples:</b> ${esc(a.history)}</div>` : ""}</div>`;
      }).join("")}</div></section>`).join("")}`;
}

export { viewStyles, viewGuide };
