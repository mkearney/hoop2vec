/* hoop2vec · the simulated-bet record (docs/bets/). Reads bets.json, which hoop2vec/bets.py keeps on the repository's
   bets branch: the freshest copy from there, or the copy deployed with the site when that can't be reached.
   A native ES module: it shares the main app's helpers through import. */

import { $, esc } from "./js/util.js";

const LIVE = "https://raw.githubusercontent.com/mkearney/hoop2vec/bets/bets.json";
const LEAGUES = [["all", "All"], ["mens", "NCAAB"], ["womens", "NCAAW"], ["nba", "NBA"], ["wnba", "WNBA"], ["nfl", "NFL"], ["cfb", "College football"]];
const NAME = Object.fromEntries(LEAGUES);
const root = document.documentElement, app = $("#bets-app"), tip = $("#tooltip");
const SHOW = 25;   // settled bets listed in a league's group before "Show all"
let D = null, league = "all";
const opened = new Set(), showAll = new Set();   // leagues whose finished bets are expanded, and fully listed

// ---------------------------------------------------------------- theme (the same saved choice as the rest of the site)
try { const t = localStorage.getItem("hoop2vec-theme"); if (t) root.dataset.theme = t; } catch (e) { /* storage blocked */ }
$("#theme").addEventListener("click", () => {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("hoop2vec-theme", root.dataset.theme); } catch (e) { /* ignore */ }
});

// ---------------------------------------------------------------- formatting
const pct = (v, d = 1) => (v === null || v === undefined ? "" : (v * 100).toFixed(d) + "%");
const num = (v) => (Number.isInteger(v) ? String(v) : v.toFixed(1));
const day = (iso) => new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" });
const when = (iso) => new Date(iso).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const game = (r) => `${esc(r.away)} at ${esc(r.home)}`;
function pick(r, line = r.line) {
  if (r.market === "total") return `${r.side === "over" ? "Over" : "Under"} ${num(line)}`;
  const v = r.side === "home" ? line : -line;
  return `${esc(r.side === "home" ? r.home : r.away)} ${v > 0 ? "+" : v < 0 ? "−" : ""}${v === 0 ? "pick" : num(Math.abs(v))}`;
}
const payout = (o) => (o < 0 ? 100 / -o : o / 100);   // profit per unit risked, as in bets.py
const record = (x) => (x && x.n ? `${x.w}-${x.l}${x.push ? "-" + x.push : ""}` : "0-0");

// A mouse gets the tip beside the pointer. A finger would cover that, so a touch puts it well above the finger, and
// above the box it's reading from (the chart) when there's room. A touched tip stays up until the next tap or scroll.
function showTip(html, ev, box) {
  tip.innerHTML = html; tip.classList.add("show");
  const w = tip.offsetWidth, h = tip.offsetHeight;
  let left = ev.clientX + 14, top = ev.clientY + 14;
  if (ev.pointerType && ev.pointerType !== "mouse") {
    left = ev.clientX - w / 2;
    top = ev.clientY - h - 48;
    if (box) top = Math.min(top, box.getBoundingClientRect().top - h - 8);
    if (top < 8) top = ev.clientY - h - 48 >= 8 ? ev.clientY - h - 48 : ev.clientY + 48;
  }
  tip.style.left = Math.max(8, Math.min(left, innerWidth - w - 8)) + "px";
  tip.style.top = Math.max(8, Math.min(top, innerHeight - h - 8)) + "px";
}
function hideTip() {
  tip.classList.remove("show");
  app.querySelectorAll(".chart .hover").forEach((el) => { el.style.display = "none"; });
}
const leave = (e) => { if (e.pointerType === "mouse") hideTip(); };
addEventListener("scroll", hideTip, { passive: true });
document.addEventListener("pointerdown", (e) => { if (e.pointerType !== "mouse" && !e.target.closest(".chart, .bcmp-row")) hideTip(); });

// ---------------------------------------------------------------- plain-language helpers
// Every result is shown in dollars: a bet risks 1 unit, shown as $100.
const usd = (units) => { const v = Math.round(units * 100); return (v > 0 ? "+" : v < 0 ? "−" : "") + "$" + Math.abs(v).toLocaleString("en-US"); };
const upDown = (units) => { const v = Math.round(units * 100); return v > 0 ? `up $${v.toLocaleString("en-US")}` : v < 0 ? `down $${(-v).toLocaleString("en-US")}` : "even"; };
const cash = (units) => "$" + Math.round(units * 100).toLocaleString("en-US");
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const COIN = -0.0455;   // the average return of a coin flip at the usual −110 price: win $90.91 half the time, lose $100 the other half
function forecast(r) {
  if (r.market === "total") return `${num(Math.round(r.model * 10) / 10)} points`;
  const m = Math.round(Math.abs(r.model) * 10) / 10;
  return m === 0 ? "Even" : `${esc(r.model > 0 ? r.home : r.away)} by ${num(m)}`;
}

// ---------------------------------------------------------------- running total: $100 on each bet, and the sized stakes
// pts: [label, flat running units, tooltip html, sized running units], starting at $0. A bets.json saved before sized
// stakes has no fourth value, and draws the flat line alone.
function curve(el, pts) {
  if (pts.length < 2) { el.innerHTML = `<p class="note">The chart starts once a bet has settled.</p>`; return; }
  const two = pts.every((p) => p[3] !== undefined);
  const lines = two ? [[3, "sized", "Sized"], [1, "flat", "Flat"]] : [[1, "flat", ""]];   // the flat line is drawn on top
  const room = 9 + 7.2 * Math.max(...lines.map(([k]) => usd(pts[pts.length - 1][k]).length));   // space for the totals at the lines' ends
  const W = Math.max(300, Math.min(720, el.clientWidth || 720)), H = W < 500 ? 190 : 230, P = { l: 48, r: Math.max(58, room), t: 14, b: 24 };   // drawn at the card's own width, so the labels keep their size on a phone
  const ys = pts.flatMap((p) => lines.map(([k]) => p[k] * 100)).concat(0);
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = Math.max(50, (hi - lo) * 0.12); lo -= pad; hi += pad;
  const n = pts.length - 1;
  const x = (i) => P.l + (i / n) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - (v * 100 - lo) / (hi - lo)) * (H - P.t - P.b);
  const step = [50, 100, 200, 250, 500, 1000, 2000, 2500, 5000, 10000, 20000, 50000].find((s) => (hi - lo) / s <= 5) || 100000;
  let grid = "";
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) {
    grid += `<line class="${v === 0 ? "zero-line" : "grid-line"}" x1="${P.l}" x2="${W - P.r}" y1="${y(v / 100)}" y2="${y(v / 100)}"/><text x="${P.l - 6}" y="${y(v / 100) + 3.5}" text-anchor="end">${usd(v / 100)}</text>`;
  }
  const path = (k) => pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
  const ticks = [0, n].map((i) => `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : "end"}">${pts[i][0]}</text>`).join("");
  const last = pts[n];
  // Each line's name and total sit at its end. Two ends closer than a label's height are pushed apart.
  const at = lines.map(([k]) => y(last[k]));
  if (two && Math.abs(at[0] - at[1]) < 30) {
    const mid = Math.max(P.t + 15, Math.min(H - P.b - 15, (at[0] + at[1]) / 2)), up = last[3] >= last[1] ? 0 : 1;
    at[up] = mid - 15; at[1 - up] = mid + 15;
  }
  const ends = lines.map(([k, cls, name], j) => `<circle class="dot-${cls}" cx="${x(n)}" cy="${y(last[k])}" r="4"/>`
    + (name ? `<text class="end-k" x="${x(n) + 9}" y="${at[j] - 3}">${name}</text><text class="end" x="${x(n) + 9}" y="${at[j] + 10}">${usd(last[k])}</text>`
      : `<text class="end" x="${x(n) + 9}" y="${at[j] + 4}">${usd(last[k])}</text>`)).join("");
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Running total. ${usd(last[1])} with $100 on each bet${two ? `, ${usd(last[3])} with bigger bets on bigger edges` : ""}.">
      ${grid}${lines.map(([k, cls]) => `<path class="line-${cls}" d="${path(k)}"/>`).join("")}
      <line class="hover-line hover" id="hl" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      ${lines.map(([, cls]) => `<circle class="hover dot-${cls}" r="4" style="display:none"/>`).join("")}
      ${ends}${ticks}
      <rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="hz"/></svg>`;
  const svg = $("svg", el), hz = $("#hz", el), hl = $("#hl", el), dots = el.querySelectorAll("circle.hover");
  const move = (e) => {
    const b = svg.getBoundingClientRect();
    const fx = ((e.clientX - b.left) / b.width) * W;
    const i = Math.max(0, Math.min(n, Math.round(((fx - P.l) / (W - P.l - P.r)) * n)));
    hl.setAttribute("x1", x(i)); hl.setAttribute("x2", x(i)); hl.style.display = "";
    dots.forEach((d, j) => { d.setAttribute("cx", x(i)); d.setAttribute("cy", y(pts[i][lines[j][0]])); d.style.display = ""; });
    showTip(pts[i][2], e, svg);
  };
  hz.addEventListener("pointermove", move);
  hz.addEventListener("pointerdown", move);
  hz.addEventListener("pointerleave", leave);
}

// One point per bet when the page has every settled bet, otherwise one per day. Both start at $0.
function curvePoints(done, b, days) {
  const sized = Boolean(b.sized), start = ["Start", 0, "<b>Start</b><br>$0", sized ? 0 : undefined];
  const totals = (t, z) => (sized ? `Flat total ${usd(t)}<br>Sized total ${usd(z)}` : `Running total ${usd(t)}`);
  if (b.n && done.length === b.n) {
    let t = 0, z = 0;
    return [start, ...done.slice().reverse().map((r, i) => {
      t += r.units;
      if (sized) z += r.stake * r.units;
      const res = r.result === "win" ? "won" : r.result === "loss" ? "lost" : "push";
      return [`Bet ${i + 1}`, t, `<b>Bet ${i + 1}</b> · ${day(r.start)}<br>${pick(r)}, ${res} ${usd(r.units)}<br>`
        + (sized ? `Sized at ${cash(r.stake)}, ${res} ${usd(r.stake * r.units)}<br>` : "") + totals(t, z), sized ? z : undefined];
    })];
  }
  return [start, ...days.map((p) => [day(p[0] + "T12:00:00Z"), p[1], `<b>${day(p[0] + "T12:00:00Z")}</b><br>${totals(p[1], p[3])}<br>${plural(p[2], "bet")} settled that day`, p[3]])];
}

// ---------------------------------------------------------------- return per $100: our bets, every pick, and guessing
function compare(el, rows) {
  const vals = rows.map((r) => r.v * 100);
  const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals), span = hi - lo || 1;
  const zero = (-lo / span) * 100;
  el.innerHTML = rows.map((r, i) => {
    const v = r.v * 100, w = (Math.abs(v) / span) * 100, left = v >= 0 ? zero : zero - w;
    return `<div class="bcmp-row" data-i="${i}"><div class="bcmp-k">${r.label}<span>${r.sub}</span></div>
      <div class="bcmp-bar"><i class="bcmp-zero" style="left:${zero}%"></i><i class="bcmp-fill ${v < 0 ? "neg" : ""}" style="left:${left}%;width:${Math.max(w, 0.8)}%"></i></div>
      <div class="bcmp-v num">${usd(r.v)}</div></div>`;
  }).join("");
  el.querySelectorAll(".bcmp-row").forEach((row) => {
    const t = rows[+row.dataset.i].tip;
    row.addEventListener("pointermove", (e) => showTip(t, e));
    row.addEventListener("pointerdown", (e) => showTip(t, e));
    row.addEventListener("pointerleave", leave);
  });
}

// ---------------------------------------------------------------- the page
const row = (lg, market = "all") => (D.summary || []).find((r) => r.league === lg && r.market === market);
const where = () => (league === "all" ? "" : league === "nba" || league === "wnba" || league === "nfl" ? ` in the ${NAME[league]}` : league === "cfb" ? " in college football" : ` in ${NAME[league]}`);
const result = (r) => `<span class="pill ${r.result === "win" ? "good" : r.result === "loss" ? "bad" : ""}">${r.result === "win" ? "Won" : r.result === "loss" ? "Lost" : "Push"}</span>`;

function hero(b, p) {
  if (!b.n) {
    return `<div class="card bet-hero"><div class="hero-v">No bets yet</div>
      <p>No bet has settled${where()}. ${p.n ? `Our forecast has picked a side in ${plural(p.n, "game")}, but none looked good enough at the posted odds to bet.` : ""}</p></div>`;
  }
  return `<div class="card bet-hero"><div class="k">With $100 on each bet</div><div class="hero-v num">${upDown(b.units).replace(/^./, (c) => c.toUpperCase())}<span>${usd(b.roi)}/bet</span></div></div>`;
}

function render() {
  const s = row(league) || { bets: {}, picks: {} }, b = s.bets, p = s.picks;
  const open = (D.open || []).filter((r) => league === "all" || r.league === league);
  const done = (D.settled || []).filter((r) => league === "all" || r.league === league);
  const pickCell = (r) => `<td class="l"><b>${pick(r)}</b><span class="bet-sub">${game(r)}</span></td>`;
  const leagues = (rows) => LEAGUES.slice(1).map(([k]) => [k, rows.filter((r) => r.league === k)]).filter(([, rs]) => rs.length);
  const cmp = [];
  if (b.n) cmp.push({ label: "Our bets", sub: record(b), v: b.roi, tip: `<b>Our bets</b><br>Won ${record(b)} (${pct(b.win)})<br>${usd(b.units)} in all` });
  if (b.n && b.sized && b.sized.roi !== null) cmp.push({ label: "Our bets, sized", sub: `${cash(b.sized.risked / b.n)} average`, v: b.sized.roi, tip: `<b>Our bets, sized</b><br>Same bets, with more on the bigger edges<br>${cash(b.sized.risked)} risked, ${usd(b.sized.units)} in all` });
  if (p.n) cmp.push({ label: "Every pick", sub: record(p), v: p.roi, tip: `<b>Every pick</b><br>Won ${record(p)} (${pct(p.win)})<br>${usd(p.units)} in all` });
  cmp.push({ label: "Random guess", sub: "", v: COIN, tip: "<b>Random guess</b><br>A win pays $91, a loss costs $100" });
  // Upcoming bets: one table, a header row per league on the All view.
  const openRows = leagues(open).map(([k, rs]) => (league === "all" ? `<tr class="bet-grp-h"><th class="l" colspan="5">${NAME[k]}</th></tr>` : "")
    + rs.map((r) => `<tr><td class="l">${when(r.start)}</td>${pickCell(r)}<td>${pct(r.p, 0)}</td><td class="num">${usd(payout(r.odds))}</td><td>${forecast(r)}</td></tr>`).join("")).join("");
  // Finished bets: a folded group per league, its record on the fold.
  const doneGroups = leagues(done).map(([k, rs]) => {
    const tot = rs.reduce((t, r) => t + r.units, 0), full = showAll.has(k), count = (res) => rs.filter((r) => r.result === res).length;
    const rec = record({ n: rs.length, w: count("win"), l: count("loss"), push: count("push") });
    const trs = (full ? rs : rs.slice(0, SHOW)).map((r) => `<tr><td class="l">${day(r.start)}</td>${pickCell(r)}<td>${result(r)}</td><td class="num">${usd(r.units)}</td>
      <td class="l">${esc(r.away)} ${num(r.away_score)}, ${esc(r.home)} ${num(r.home_score)}</td><td>${r.close === undefined ? "" : pick(r, r.close)}</td></tr>`).join("");
    return `<details class="per bet-grp" data-lg="${k}"${opened.has(k) ? " open" : ""}>
        <summary><span class="dr-main"><b>${NAME[k]}</b><span class="small faint">${rec}</span></span>
          <span class="bet-grp-v num ${tot > 0.005 ? "up" : tot < -0.005 ? "dn" : ""}">${usd(tot)}</span><span class="chev" aria-hidden="true"></span></summary>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Date</th><th class="l nosort">Our pick</th><th class="nosort">Result</th><th class="nosort" title="Profit or loss on a $100 bet">$100 bet</th><th class="l nosort">Final</th>
          <th class="nosort" title="The same pick at the last line before the game started">Line at start</th></tr></thead><tbody>${trs}</tbody></table></div>
        ${!full && rs.length > SHOW ? `<p class="bet-more"><button data-more="${k}">Show all ${rs.length}</button></p>` : ""}</details>`;
  }).join("");
  const byLeague = LEAGUES.slice(1).map(([k, name]) => {
    const r = row(k); if (!r) return "";
    const x = r.bets, q = r.picks;
    const cell = (y) => `<td class="num">${y.n ? usd(y.units) : "None yet"}<span class="bet-sub">${y.n ? record(y) : ""}</span></td>`;
    return `<tr><td class="l">${name}</td>${cell(x)}${cell(q)}</tr>`;
  }).join("");
  app.innerHTML = `
      <div class="seg" role="group" aria-label="League">${LEAGUES.filter(([k]) => k === "all" || row(k) || (D.open || []).some((r) => r.league === k))
      .map(([k, name]) => `<button data-lg="${k}" class="${k === league ? "on" : ""}">${name}</button>`).join("")}</div>
      <div class="bet-top">${hero(b, p)}
        <div class="card"><h2>Per $100 bet</h2><div class="bcmp" id="cmp"></div></div></div>
      ${b.n ? `<div class="card section"><h2>Running total</h2><div class="chart" id="curve"></div></div>` : ""}
      ${b.clv_n ? `<div class="card section bet-clv" title="Average points the line moved toward our pick after we made it"><h2>Line movement</h2>
        <span class="num">${b.clv > 0.005 ? "+" : b.clv < -0.005 ? "−" : ""}${Math.abs(b.clv).toFixed(1)}</span></div>` : ""}
      <div class="card flush section"><div class="bet-head"><h2>Upcoming bets</h2></div>
        ${open.length ? `<div class="tbl-wrap"><table><thead><tr><th class="l nosort">Starts</th><th class="l nosort">Our pick</th>
          <th class="nosort" title="Our model's chance that the bet wins">Chance</th><th class="nosort" title="Profit on a $100 bet if it wins">$100 wins</th><th class="nosort" title="Who our forecast expects to win, and by how much">We expect</th></tr></thead><tbody>${openRows}</tbody></table></div>`
      : `<p class="bet-empty">No upcoming bets right now.</p>`}</div>
      ${league === "all" && byLeague ? `<div class="card flush section"><div class="bet-head"><h2>By league</h2></div>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">League</th><th class="nosort">Our bets</th><th class="nosort">Every pick</th></tr></thead><tbody>${byLeague}</tbody></table></div></div>` : ""}
      <div class="card flush section bet-done"><div class="bet-head"><h2>Finished bets</h2></div>
        ${doneGroups || `<p class="bet-empty">No bets have finished yet.</p>`}</div>
      <p class="note">${D.picks} picks since ${day(D.since || D.updated)}. Updated ${when(D.updated)}.</p>`;
  compare($("#cmp"), cmp);
  if (b.n) curve($("#curve"), curvePoints(done, b, (D.curves || {})[league] || []));
  app.querySelectorAll(".seg button").forEach((el) => el.addEventListener("click", () => { league = el.dataset.lg; render(); }));
  app.querySelectorAll(".bet-grp").forEach((el) => el.addEventListener("toggle", () => { opened[el.open ? "add" : "delete"](el.dataset.lg); }));
  app.querySelectorAll("[data-more]").forEach((el) => el.addEventListener("click", () => { showAll.add(el.dataset.more); render(); }));
}

let rw = 0;
addEventListener("resize", () => { clearTimeout(rw); rw = setTimeout(() => { if (D) render(); }, 150); });
const get = (url) => fetch(url, { cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))));
get(LIVE).catch(() => get("data/bets.json")).then((d) => { D = d; render(); })
  .catch(() => { app.innerHTML = `<p class="note">The record hasn't started yet. The first picks appear here once they're saved.</p>`; });
