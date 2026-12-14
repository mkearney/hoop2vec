/* hoop2vec · the simulated-bet record (docs/bets/). Reads bets.json, which hoop2vec/bets.py keeps on the repository's
   bets branch: the freshest copy from there, or the copy deployed with the site when that can't be reached.
   A native ES module: it shares the main app's helpers through import. */

import { $, esc } from "./js/util.js";

const LIVE = "https://raw.githubusercontent.com/mkearney/hoop2vec/bets/bets.json";
const LEAGUES = [["all", "All"], ["mens", "Men's college"], ["womens", "Women's college"], ["nba", "NBA"], ["wnba", "WNBA"], ["nfl", "NFL"], ["cfb", "College football"]];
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
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const COIN = -0.0455;   // the average return of a coin flip at the usual −110 price: win $90.91 half the time, lose $100 the other half
// The chance a fair coin wins at least w of n tries.
function coinTail(w, n) {
  let lg = [0]; for (let i = 1; i <= n; i++) lg[i] = lg[i - 1] + Math.log(i);
  let p = 0; for (let k = w; k <= n; k++) p += Math.exp(lg[n] - lg[k] - lg[n - k] - n * Math.LN2);
  return Math.min(1, p);
}
function luck(b) {
  const n = b.w + b.l;
  if (!n) return "";
  const few = `${plural(b.n, "bet")} is too few to tell skill from luck.`;
  if (b.w <= b.l) return few;
  const p = coinTail(b.w, n);
  if (p >= 0.5) return `${few} A coin flip would do at least this well more often than not.`;
  const odds = p >= 0.05 ? `about 1 time in ${Math.round(1 / p)}` : `less than 1 time in ${p >= 0.01 ? 20 : 100}`;
  return `${p >= 0.05 ? few + " " : ""}A coin flip would go ${b.w}-${b.l} or better ${odds}.`;
}
function forecast(r) {
  if (r.market === "total") return `${num(Math.round(r.model * 10) / 10)} points`;
  const m = Math.round(Math.abs(r.model) * 10) / 10;
  return m === 0 ? "Even" : `${esc(r.model > 0 ? r.home : r.away)} by ${num(m)}`;
}

// ---------------------------------------------------------------- running total (one series: a line from $0, its end labeled)
// pts: [label, running units, tooltip html], starting at [Start, 0].
function curve(el, pts) {
  if (pts.length < 2) { el.innerHTML = `<p class="note">The chart starts once a bet has settled.</p>`; return; }
  const W = Math.max(300, Math.min(720, el.clientWidth || 720)), H = W < 500 ? 190 : 230, P = { l: 48, r: 58, t: 14, b: 24 };   // drawn at the card's own width, so the labels keep their size on a phone
  const ys = pts.map((p) => p[1] * 100).concat(0);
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
  const path = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
  const ticks = [0, n].map((i) => `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : "end"}">${pts[i][0]}</text>`).join("");
  const last = pts[n];
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Running total with $100 on each bet. Now ${usd(last[1])}.">
      ${grid}<path d="${path}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <line class="hover-line hover" id="hl" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      <circle class="hover" id="hd" r="4" fill="var(--accent)" stroke="var(--surface)" stroke-width="2" style="display:none"/>
      <circle cx="${x(n)}" cy="${y(last[1])}" r="4" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
      <text class="end" x="${x(n) + 9}" y="${y(last[1]) + 4}">${usd(last[1])}</text>${ticks}
      <rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="hz"/></svg>`;
  const svg = $("svg", el), hz = $("#hz", el), hl = $("#hl", el), hd = $("#hd", el);
  const move = (e) => {
    const b = svg.getBoundingClientRect();
    const fx = ((e.clientX - b.left) / b.width) * W;
    const i = Math.max(0, Math.min(n, Math.round(((fx - P.l) / (W - P.l - P.r)) * n)));
    hl.setAttribute("x1", x(i)); hl.setAttribute("x2", x(i)); hl.style.display = "";
    hd.setAttribute("cx", x(i)); hd.setAttribute("cy", y(pts[i][1])); hd.style.display = "";
    showTip(pts[i][2], e, svg);
  };
  hz.addEventListener("pointermove", move);
  hz.addEventListener("pointerdown", move);
  hz.addEventListener("pointerleave", leave);
}

// One point per bet when the page has every settled bet, otherwise one per day. Both start at $0.
function curvePoints(done, b, days) {
  const start = ["Start", 0, "<b>Start</b><br>$0"];
  if (b.n && done.length === b.n) {
    let t = 0;
    return [start, ...done.slice().reverse().map((r, i) => {
      t += r.units;
      const res = r.result === "win" ? "won" : r.result === "loss" ? "lost" : "push";
      return [`Bet ${i + 1}`, t, `<b>Bet ${i + 1}</b> · ${day(r.start)}<br>${pick(r)}, ${res} ${usd(r.units)}<br>Running total ${usd(t)}`];
    })];
  }
  return [start, ...days.map((p) => [day(p[0] + "T12:00:00Z"), p[1], `<b>${day(p[0] + "T12:00:00Z")}</b><br>Running total ${usd(p[1])}<br>${plural(p[2], "bet")} settled that day`])];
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
const where = () => (league === "all" ? "" : league === "nba" || league === "wnba" || league === "nfl" ? ` in the ${NAME[league]}` : ` in ${NAME[league].toLowerCase()}`);
const result = (r) => `<span class="pill ${r.result === "win" ? "good" : r.result === "loss" ? "bad" : ""}">${r.result === "win" ? "Won" : r.result === "loss" ? "Lost" : "Push"}</span>`;

function hero(b, p) {
  if (!b.n) {
    return `<div class="card bet-hero"><div class="hero-v">No bets yet</div>
      <p>No bet has settled${where()}. ${p.n ? `Our forecast has picked a side in ${plural(p.n, "game")}, but none looked good enough at the posted odds to bet.` : ""}</p></div>`;
  }
  return `<div class="card bet-hero"><div class="k">With $100 on each bet</div><div class="hero-v num">${upDown(b.units).replace(/^./, (c) => c.toUpperCase())}</div>
    <p>Our ${plural(b.n, "bet")}${where()} went ${record(b)}. That's about $${Math.abs(Math.round(b.roi * 100))} ${b.roi >= 0 ? "profit" : "lost"} per bet. ${luck(b)}</p></div>`;
}

function render() {
  const s = row(league) || { bets: {}, picks: {} }, b = s.bets, p = s.picks;
  const open = (D.open || []).filter((r) => league === "all" || r.league === league);
  const done = (D.settled || []).filter((r) => league === "all" || r.league === league);
  const pickCell = (r) => `<td class="l"><b>${pick(r)}</b><span class="bet-sub">${game(r)}</span></td>`;
  const leagues = (rows) => LEAGUES.slice(1).map(([k]) => [k, rows.filter((r) => r.league === k)]).filter(([, rs]) => rs.length);
  const cmp = [];
  if (b.n) cmp.push({ label: "Our bets", sub: `${record(b)} in ${plural(b.n, "game")}`, v: b.roi, tip: `<b>Our bets</b><br>Won ${record(b)} (${pct(b.win)})<br>${usd(b.units)} in all` });
  if (p.n) cmp.push({ label: "Every pick", sub: `${record(p)} in ${plural(p.n, "game")}`, v: p.roi, tip: `<b>Every pick</b><br>Won ${record(p)} (${pct(p.win)})<br>${usd(p.units)} in all` });
  cmp.push({ label: "Random guess", sub: "Wins half the time", v: COIN, tip: "<b>Random guess</b><br>A win pays $91, a loss costs $100" });
  const moved = b.clv_n ? Math.round(b.clv_beat * b.clv_n) : 0;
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
        <summary><span class="dr-main"><b>${NAME[k]}</b><span class="small faint">${plural(rs.length, "bet")} · ${rec}</span></span>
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
      ${b.clv_n ? `<div class="card section"><h2>Line movement</h2>
        <p>The betting line moved toward our pick in ${moved} of the ${plural(b.clv_n, "bet")} we could check. On average it moved ${num(Math.round(Math.abs(b.clv) * 100) / 100)} points ${b.clv >= 0 ? "our way" : "against us"}.</p></div>` : ""}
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
