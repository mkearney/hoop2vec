// Simulated bets (/bets/): what our forecasts would have won or lost against a sportsbook's lines, in both sports.
// hoop2vec/bets.py keeps the record, bets.json, on the repository's bets branch. The copy deployed with the site stands in
// when that can't be reached. One unit is $100.

import { $, esc, isNum, pct, inTZ, etTime } from "../js/util.js";
import { app } from "../js/league.js";
import { isDark } from "./colors.js";
import { tabs, duel, nums, slab, sheet, fold, say, ICON, MINUS } from "./parts.js";
import { season } from "./profile.js";
import { keep } from "./shell.js";

const FRESH = "https://raw.githubusercontent.com/mkearney/hoop2vec/bets/bets.json", LEDGER = "https://github.com/mkearney/hoop2vec/commits/bets/";
const LEAGUES = [["mens", "NCAAB"], ["womens", "NCAAW"], ["nba", "NBA"], ["wnba", "WNBA"], ["nfl", "NFL"], ["cfb", "College football"]];
const SHOW = 25;             // finished bets a league lists before "All 104 bets"
const COIN = -0.0455;        // what a coin flip makes at the usual odds: a win pays $90.91 and a loss costs $100
const FLAT = ["16181c", "3a424e"], SIZED = ["f75f11", "ff691a"];   // each line's color, by day and by night
const S = { league: "all", all: new Set() };

// ---------------------------------------------------------------- words
const usd = (units) => { const v = Math.round(units * 100); return `${v > 0 ? "+" : v < 0 ? MINUS : ""}$${Math.abs(v).toLocaleString("en-US")}`; };
const num = (v) => (Number.isInteger(v) ? String(v) : v.toFixed(1));
const tally = (x) => (x && x.n ? [x.w, x.l, ...(x.push ? [x.push] : [])].join("–") : "0–0");
const plural = (n, one) => `${n.toLocaleString("en-US")} ${one}${n === 1 ? "" : "s"}`;
const day = (iso) => inTZ(new Date(iso), { month: "short", day: "numeric" }, "toLocaleDateString");
const start = (iso) => `${inTZ(new Date(iso), { weekday: "short" }, "toLocaleDateString")} ${inTZ(new Date(iso), { hour: "numeric", minute: "2-digit" })}`;
const pays = (odds) => (odds < 0 ? 100 / -odds : odds / 100);
// "IND +7.5" or "Over 51.5". line is the home team's.
function pick(r, line = r.line) {
  if (r.market === "total") return `${r.side === "over" ? "Over" : "Under"} ${num(line)}`;
  const v = r.side === "home" ? line : -line;
  return `${esc(r.side === "home" ? r.home : r.away)} ${v > 0 ? "+" : v < 0 ? MINUS : ""}${v === 0 ? "pick" : num(Math.abs(v))}`;
}
function forecast(r) {
  const m = Math.round(Math.abs(r.model) * 10) / 10;
  return r.market === "total" ? `${num(m)} points` : m ? `${esc(r.model > 0 ? r.home : r.away)} by ${num(m)}` : "Even";
}
const did = { win: "won", loss: "lost", push: "tied the line" };

// ---------------------------------------------------------------- the running total
// One point a bet when the page has them all, and one a day when it doesn't. Both start at nothing.
function points(done, b, days) {
  const begin = { when: "Start", v: [0, 0], rank: [] };
  if (done.length !== b.n) return [begin, ...days.map(([d, flat, n, sized]) => ({ when: day(`${d}T12:00:00Z`), v: [sized, flat], rank: [], note: `${plural(n, "bet")} that day` }))];
  let flat = 0, sized = 0;
  return [begin, ...done.slice().reverse().map((r, i) => ({ when: `Bet ${i + 1}, ${day(r.start)}`, v: [(sized += r.stake * r.units), (flat += r.units)], rank: [], note: `${pick(r)} ${did[r.result]}` }))];
}

// ---------------------------------------------------------------- lists
// The pick, with its game under it. A phone has room for two numbers, and the rest is a tap away.
const slip = (r, under, cells, tip) => `<div class="slip"${say(tip)}><span><b>${pick(r)}</b><small>${under}</small></span>${cells}</div>`;
const cell = (cls, text) => `<span class="v ${cls}">${text}</span>`;
const byLeague = (rows) => LEAGUES.map(([k, name]) => [k, name, rows.filter((r) => r.league === k)]).filter(([, , rs]) => rs.length);
const heads = (label, xs) => `<div class="cols"><b>${label}</b>${xs.map(([cls, name, tip]) => `<span class="v ${cls}"${say(tip)}>${name}</span>`).join("")}</div>`;
const OPEN = [["more", "We expect", "The final margin or total points in our forecast."], ["", "$100 wins", "What a $100 bet makes if it wins, at the posted odds."], ["end", "Chance", "Our chance that the bet wins."]];
const openList = (rows, one) => `<div class="slips">${byLeague(rows).map(([, name, rs]) => heads(one ? "" : name, OPEN)
  + rs.map((r) => slip(r, `${esc(r.away)} at ${esc(r.home)}, ${start(r.start)}`, cell("more", forecast(r)) + cell("", usd(pays(r.odds))) + cell("end", `${pct(r.p)}`), `We expect ${forecast(r)}.`)).join("")).join("")}</div>`;
const DONE = [["more", "Line at start", "The same pick at the last line before the game."], ["end", "$100 bet", "What a $100 bet made or lost."]];
const doneList = (rows) => `<div class="slips">${heads("", DONE)}${rows.map((r, i) => slip(r, `${esc(r.away)} ${num(r.away_score)}, ${esc(r.home)} ${num(r.home_score)}, ${day(r.start)}`,
  cell("more", isNum(r.close) ? pick(r, r.close) : "–") + cell("end", slab(usd(r.units), 0, i, r.units > 0 ? "" : "off")), isNum(r.close) ? `The line was ${pick(r, r.close)} when the game started.` : "")).join("")}</div>`;

const HOW = [["Picks", "A sportsbook posts a point spread for each game, its guess at the final margin. Our forecast, which never sees that number, picks a side. In football we also pick over or under the total points."],
  ["Spreads", "“BOS −4.5” wins if Boston wins by 5 or more. “BOS +4.5” wins if Boston wins, or loses by 4 or fewer."],
  ["Bets", "A second, smaller model estimates each pick’s chance of winning. When that chance is high enough to make money at the posted odds, the pick becomes a bet. Every pick is still tracked."],
  ["Timing", "Picks are saved 12 hours before a basketball game and 48 hours before a football game, at the line and odds posted then. They’re never edited."],
  ["Money", "At typical odds, a $100 bet wins $91 or loses $100. So you need to win 52.4 percent of the time just to break even."],
  ["Sizes", "The flat line puts $100 on every bet. The sized line risks more when our edge is bigger. It uses the Kelly formula, which weighs the chance of winning against the odds, with a fixed $2,500 bankroll. We added it on December 25, 2026, using the chance and odds already saved with each pick."]];

// ---------------------------------------------------------------- the page
async function viewBets(_args, params) {
  let d = null;
  for (const url of [FRESH, "/bets/data/bets.json"]) {
    try { const r = await fetch(url, { cache: "no-store" }); if (r.ok) { d = await r.json(); break; } } catch (e) { /* try the next copy */ }
  }
  if (!d) return { title: "Simulated bets", html: () => `${tabs("league", [["all", "Simulated bets"]], "all")}<p class="none">The first picks show up here once they’re saved.</p>` };
  const sum = (lg) => (d.summary || []).find((r) => r.league === lg && r.market === "all") || { bets: { n: 0 }, picks: { n: 0 } };
  const there = LEAGUES.filter(([k]) => (d.summary || []).some((r) => r.league === k) || (d.open || []).some((r) => r.league === k));
  S.league = there.some(([k]) => k === params.get("league")) ? params.get("league") : "all";
  const mine = (rows) => (rows || []).filter((r) => S.league === "all" || r.league === S.league);
  let rows = [];
  const html = () => {
    const { bets: b, picks: p } = sum(S.league), one = S.league !== "all", open = mine(d.open), done = mine(d.settled), n = isDark() ? 1 : 0;
    rows = b.n ? points(done, b, (d.curves || {})[S.league] || []) : [];
    const every = ["Every pick", p.n ? usd(p.roi) : "–", p.n ? tally(p) : "", `The return per $100 if we had bet our pick in every game, not only the ones worth it at the posted odds.${p.n ? ` In all, that’s ${usd(p.units)}.` : ""}`];
    return `<h1 class="sr">Simulated bets</h1>${tabs("league", [["all", "Simulated bets"], ...there], S.league)}
      ${b.n ? `${duel({ t: { color: FLAT[n] }, name: "Flat", big: usd(b.units) }, { t: { color: SIZED[n] }, name: "Sized", big: usd(b.sized.units) }, { p: 0.5, cls: "cash" })}
        <div class="line"><b>$100 on each of ${plural(b.n, "bet")}</b><span>More on bigger edges</span></div>
        ${nums([["Record", tally(b), `${pct(b.win)} won`, "Bets won and lost. At the usual odds, you have to win 52.4 percent of the time to break even."],
          ["Per $100", usd(b.roi), `sized ${usd(b.sized.roi)}`, `What we made or lost for each $100 bet. A random guess loses about $${Math.round(-COIN * 100)}.`], every,
          ["Line moved", b.clv_n ? `${b.clv > 0.05 ? "+" : ""}${b.clv.toFixed(1)}` : "–", "points our way", "How far the betting line moved toward our pick after we made it, on average."]])}`
      : `<p class="none">No bet has finished here yet. ${p.n ? `Our forecast has picked a side in ${plural(p.n, "game")}, but none looked good enough at the posted odds to bet.` : ""}</p>${p.n ? nums([every]) : ""}`}
      <div class="both"><div>
        ${rows.length > 1 ? `<section class="sec"><h2>Running total</h2><div class="run money" style="--tc:#${SIZED[n]}"></div></section>` : ""}
        <section class="sec"><h2>Upcoming bets</h2>${open.length ? openList(open, one) : `<p class="none">None right now.</p>`}</section></div>
      <div>${one ? "" : `<section class="sec"><h2>By league</h2>${sheet(["", "Our bets", "Every pick"], there.map(([k, name]) => [name, ...[sum(k).bets, sum(k).picks].map((x) => (x.n ? `<small>${tally(x)}</small><b>${usd(x.units)}</b>` : "None yet"))]))}</section>`}
        ${done.length ? `<section class="sec"><h2>Finished bets</h2>${byLeague(done).map(([k, name, rs]) => {
    const list = doneList(S.all.has(k) ? rs : rs.slice(0, SHOW)) + (S.all.has(k) || rs.length <= SHOW ? "" : `<button class="then" data-set="all" data-v="${k}">All ${rs.length} bets${ICON.right}</button>`);
    return one ? list : `<details class="fold" data-keep="${k}"><summary><span>${name} <small>${tally(sum(k).bets)}</small></span><b>${usd(sum(k).bets.units)}</b>${ICON.down}</summary>${list}</details>`;
  }).join("")}</section>` : ""}
        <div class="last-fold">${fold("How it works", HOW.map(([k, text]) => `<h3>${k}</h3><p>${text}</p>`).join(""))}</div></div></div>
      <p class="acc">${plural(d.picks, "pick")} since ${day(d.since || d.updated)}, all saved in a <a class="link" href="${LEDGER}">ledger</a> before their games. No money is involved. The football forecasts are on <a class="link" href="https://hike2vec.com/">hike2vec</a>. Updated ${esc(etTime(String(d.updated).replace("T", " ").slice(0, 16)))}.</p>`;
  };
  return {
    title: "Simulated bets", html,
    after() { season($(".run", app), { names: ["Sized", "Flat"], rows, base: "$0", show: usd, ticks: [[0, "Start"]] }); },
    set: { league(v) { S.league = v; keep({ league: v === "all" ? "" : v }); return "fade"; }, all(v) { S.all.add(v); return ""; } },
  };
}

export { viewBets };
