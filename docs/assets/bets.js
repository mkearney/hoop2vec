/* hoop2vec · the simulated-bet record (docs/bets/). Reads bets.json, which hoop2vec/bets.py keeps on the repository's
   bets branch: the freshest copy from there, or the copy deployed with the site when that can't be reached. */
(function () {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const LIVE = "https://raw.githubusercontent.com/mkearney/hoop2vec/bets/bets.json";
  const LEAGUES = [["all", "All"], ["mens", "Men's college"], ["womens", "Women's college"], ["nba", "NBA"], ["wnba", "WNBA"], ["nfl", "NFL"], ["cfb", "College football"]];
  const NAME = Object.fromEntries(LEAGUES);
  const root = document.documentElement, app = $("#bets-app"), tip = $("#tooltip");
  const SHOW = 25;   // settled bets listed before "Show all"
  let D = null, league = "all", all = false;

  // ---------------------------------------------------------------- theme (the same saved choice as the rest of the site)
  try { const t = localStorage.getItem("hoop2vec-theme"); if (t) root.dataset.theme = t; } catch (e) { /* storage blocked */ }
  $("#theme").addEventListener("click", () => {
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("hoop2vec-theme", root.dataset.theme); } catch (e) { /* ignore */ }
  });

  // ---------------------------------------------------------------- formatting
  const sgn = (v, d = 2) => (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d);
  const pct = (v, d = 1) => (v === null || v === undefined ? "" : (v * 100).toFixed(d) + "%");
  const price = (o) => (o > 0 ? "+" : "−") + Math.abs(Math.round(o));
  const num = (v) => (Number.isInteger(v) ? String(v) : v.toFixed(1));
  const day = (iso) => new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
  const when = (iso) => new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const game = (r) => `${esc(r.away)} at ${esc(r.home)}`;
  function pick(r, line = r.line) {
    if (r.market === "total") return `${r.side === "over" ? "Over" : "Under"} ${num(line)}`;
    const v = r.side === "home" ? line : -line;
    return `${esc(r.side === "home" ? r.home : r.away)} ${v > 0 ? "+" : v < 0 ? "−" : ""}${v === 0 ? "pick" : num(Math.abs(v))}`;
  }
  const record = (x) => (x && x.n ? `${x.w}-${x.l}${x.push ? "-" + x.push : ""}` : "0-0");

  function showTip(html, ev) {
    tip.innerHTML = html; tip.classList.add("show");
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.max(8, Math.min(ev.clientX + 14, innerWidth - w - 8)) + "px";
    tip.style.top = Math.max(8, Math.min(ev.clientY + 14, innerHeight - h - 8)) + "px";
  }
  const hideTip = () => tip.classList.remove("show");

  // ---------------------------------------------------------------- running units (one series: a line, its end labeled)
  function curve(el, pts) {
    if (pts.length < 2) { el.innerHTML = `<p class="note">The chart starts once bets have settled on two different days.</p>`; return; }
    const W = Math.max(300, Math.min(720, el.clientWidth || 720)), H = W < 500 ? 190 : 230, P = { l: 34, r: 58, t: 14, b: 24 };   // drawn at the card's own width, so the labels keep their size on a phone
    const ys = pts.map((p) => p[1]).concat(0);
    let lo = Math.min(...ys), hi = Math.max(...ys);
    const pad = Math.max(1, (hi - lo) * 0.12); lo -= pad; hi += pad;
    const x = (i) => P.l + (i / (pts.length - 1)) * (W - P.l - P.r);
    const y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
    const step = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((s) => (hi - lo) / s <= 5) || 1000;
    let grid = "";
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
      grid += `<line class="${v === 0 ? "zero-line" : "grid-line"}" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${P.l - 6}" y="${y(v) + 3.5}" text-anchor="end">${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v)}</text>`;
    }
    const path = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
    const ticks = [0, Math.floor((pts.length - 1) / 2), pts.length - 1].filter((v, i, a) => a.indexOf(v) === i)
      .map((i) => `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === pts.length - 1 ? "end" : "middle"}">${day(pts[i][0] + "T12:00:00Z")}</text>`).join("");
    const last = pts[pts.length - 1], n = pts.length - 1;
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Units won or lost on settled bets, added up by day. Now ${sgn(last[1])} units.">
      ${grid}<path d="${path}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <line class="hover-line" id="hl" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      <circle id="hd" r="4" fill="var(--accent)" stroke="var(--surface)" stroke-width="2" style="display:none"/>
      <circle cx="${x(n)}" cy="${y(last[1])}" r="4" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
      <text class="end" x="${x(n) + 9}" y="${y(last[1]) + 4}">${sgn(last[1])}</text>${ticks}
      <rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="hz"/></svg>`;
    const svg = $("svg", el), hz = $("#hz", el), hl = $("#hl", el), hd = $("#hd", el);
    const move = (e) => {
      const b = svg.getBoundingClientRect();
      const fx = ((e.clientX - b.left) / b.width) * W;
      const i = Math.max(0, Math.min(n, Math.round(((fx - P.l) / (W - P.l - P.r)) * n)));
      hl.setAttribute("x1", x(i)); hl.setAttribute("x2", x(i)); hl.style.display = "";
      hd.setAttribute("cx", x(i)); hd.setAttribute("cy", y(pts[i][1])); hd.style.display = "";
      showTip(`<b>${day(pts[i][0] + "T12:00:00Z")}</b><br>${sgn(pts[i][1])} units so far<br>${pts[i][2]} bet${pts[i][2] === 1 ? "" : "s"} settled that day`, e);
    };
    hz.addEventListener("pointermove", move);
    hz.addEventListener("pointerdown", move);
    hz.addEventListener("pointerleave", () => { hl.style.display = hd.style.display = "none"; hideTip(); });
  }

  // ---------------------------------------------------------------- the page
  const row = (lg, market = "all") => (D.summary || []).find((r) => r.league === lg && r.market === market);
  const tile = (label, value, sub) => `<div class="card bet-tile"><div class="k">${label}</div><div class="v num">${value}</div><div class="s">${sub}</div></div>`;

  function render() {
    const s = row(league) || { bets: {}, picks: {} }, b = s.bets, p = s.picks;
    const open = (D.open || []).filter((r) => league === "all" || r.league === league);
    const done = (D.settled || []).filter((r) => league === "all" || r.league === league);
    const pts = (D.curves || {})[league] || [];
    const lg = (r) => (league === "all" ? `<td class="l muted">${esc(NAME[r.league] || r.league)}</td>` : "");
    const lgHead = league === "all" ? `<th class="l nosort">League</th>` : "";
    const tiles = [
      tile("Bets", record(b), b.n ? `${pct(b.win)} won, ${sgn(b.units)} units` : "None settled yet"),
      tile("Return per bet", b.n ? sgn(b.roi * 100, 1) + "%" : "–", "A coin flip at the usual price loses 4.5%"),
      tile("Every pick", record(p), p.n ? `${pct(p.win)} won, ${sgn(p.roi * 100, 1)}% per pick` : "None settled yet"),
      tile("Line moved our way", b.clv_n ? pct(b.clv_beat, 0) : "–", b.clv_n ? `${sgn(b.clv)} points on average, ${b.clv_n} bets` : "Needs a closing line"),
    ].join("");
    const openRows = open.map((r) => `<tr><td class="l">${when(r.start)}</td>${lg(r)}<td class="l">${game(r)}</td><td class="l"><b>${pick(r)}</b></td>
      <td>${price(r.odds)}</td><td>${num(r.model)}</td><td>${pct(r.p)}</td></tr>`).join("");
    const doneRows = (all ? done : done.slice(0, SHOW)).map((r) => `<tr><td class="l">${day(r.start)}</td>${lg(r)}<td class="l">${game(r)}</td><td class="l"><b>${pick(r)}</b></td>
      <td>${price(r.odds)}</td><td>${r.close === undefined ? "" : pick(r, r.close)}</td><td>${num(r.away_score)}-${num(r.home_score)}</td>
      <td><span class="pill ${r.result === "win" ? "good" : r.result === "loss" ? "bad" : ""}">${r.result === "win" ? "Won" : r.result === "loss" ? "Lost" : "Push"}</span></td><td class="num">${sgn(r.units)}</td></tr>`).join("");
    const byLeague = LEAGUES.slice(1).map(([k, name]) => {
      const r = row(k); if (!r) return "";
      const x = r.bets, q = r.picks;
      return `<tr><td class="l">${name}</td><td>${record(x)}</td><td>${x.n ? sgn(x.units) : ""}</td><td>${x.n ? sgn(x.roi * 100, 1) + "%" : ""}</td>
        <td>${x.clv_n ? sgn(x.clv) : ""}</td><td>${record(q)}</td><td>${q.n ? pct(q.win) : ""}</td><td>${q.n ? sgn(q.roi * 100, 1) + "%" : ""}</td></tr>`;
    }).join("");
    app.innerHTML = `
      <div class="seg" role="group" aria-label="League">${LEAGUES.filter(([k]) => k === "all" || row(k) || (D.open || []).some((r) => r.league === k))
        .map(([k, name]) => `<button data-lg="${k}" class="${k === league ? "on" : ""}">${name}</button>`).join("")}</div>
      <div class="bet-tiles">${tiles}</div>
      <div class="card section"><h2>Units won or lost</h2><p class="note" style="margin-top:-4px">Settled bets, one unit risked on each, added up by day.</p><div class="chart" id="curve"></div></div>
      <div class="card flush section"><div class="bet-head"><h2>Open bets</h2><p class="note">Saved before the game. They never change.</p></div>
        ${open.length ? `<div class="tbl-wrap"><table><thead><tr><th class="l nosort">Starts</th>${lgHead}<th class="l nosort">Game</th><th class="l nosort">Bet</th><th class="nosort">Price</th>
          <th class="nosort" title="Our forecast: the home team's margin for a spread, total points for a total">Our number</th><th class="nosort" title="The edge model's chance that the bet wins">Chance</th></tr></thead><tbody>${openRows}</tbody></table></div>`
        : `<p class="bet-empty">No open bets right now.</p>`}</div>
      ${league === "all" && byLeague ? `<div class="card flush section"><div class="bet-head"><h2>By league</h2><p class="note">Bets are the picks the edge model expects to make money. Every pick is our side of every line.</p></div>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">League</th><th class="nosort">Bets</th><th class="nosort">Units</th><th class="nosort">Return</th>
          <th class="nosort" title="Points the line moved toward our side by the start, on average">Line move</th><th class="nosort">Every pick</th><th class="nosort">Won</th><th class="nosort">Return</th></tr></thead><tbody>${byLeague}</tbody></table></div></div>` : ""}
      <div class="card flush section"><div class="bet-head"><h2>Settled bets</h2><p class="note">Newest first. The full record is in the ledger linked below.</p></div>
        ${done.length ? `<div class="tbl-wrap"><table><thead><tr><th class="l nosort">Date</th>${lgHead}<th class="l nosort">Game</th><th class="l nosort">Bet</th><th class="nosort">Price</th>
          <th class="nosort" title="The same bet at the last line before the game started">At the close</th><th class="nosort" title="Away score, then home score">Score</th><th class="nosort">Result</th><th class="nosort">Units</th></tr></thead><tbody>${doneRows}</tbody></table></div>${!all && done.length > SHOW ? `<p class="bet-more"><button id="more">Show all ${done.length}</button></p>` : ""}`
        : `<p class="bet-empty">Nothing has settled yet.</p>`}</div>
      <p class="note">${D.picks} picks since ${day(D.since || D.updated)}. Updated ${when(D.updated)}.</p>`;
    curve($("#curve"), pts);
    app.querySelectorAll(".seg button").forEach((el) => el.addEventListener("click", () => { league = el.dataset.lg; all = false; render(); }));
    const more = $("#more"); if (more) more.addEventListener("click", () => { all = true; render(); });
  }

  let rw = 0;
  addEventListener("resize", () => { clearTimeout(rw); rw = setTimeout(() => { if (D) render(); }, 150); });
  const get = (url) => fetch(url, { cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))));
  get(LIVE).catch(() => get("data/bets.json")).then((d) => { D = d; render(); })
    .catch(() => { app.innerHTML = `<p class="note">The record hasn't started yet. The first picks appear here once they're saved.</p>`; });
})();
