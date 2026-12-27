// Simulated bets (/bets/): what our forecasts would have won or lost against a sportsbook's lines, in both sports.
// hoop2vec/bets.py keeps the record, bets.json, on the repository's bets branch. The copy deployed with the site stands in
// when that can't be reached. One unit is $100.

import { $, esc, isNum, pct, inTZ, etTime } from "../js/util.js";
import { app } from "../js/league.js";
import { isDark } from "./colors.js";
import { title, pick, sheet, fold, say, MINUS } from "./parts.js";
import { facts, season } from "./profile.js";
import { keep, newest } from "./shell.js";

const FRESH = "https://raw.githubusercontent.com/mkearney/hoop2vec/bets/bets.json", LEDGER = "https://github.com/mkearney/hoop2vec/commits/bets/";
const LEAGUES = [["nba", "NBA"], ["wnba", "WNBA"], ["mens", "Men’s college"], ["womens", "Women’s college"], ["nfl", "NFL"], ["cfb", "College football"]];
const SHOW = 25;             // finished bets listed before "All 104 bets"
const COIN = -0.0455;        // what a coin flip makes at the usual odds: a win pays $90.91 and a loss costs $100
const SIZED = ["f75f11", "ff691a"];   // its line's color, by day and by night
const S = { league: "", all: false };

// ---------------------------------------------------------------- words
const usd = (units) => { const v = Math.round(units * 100); return `${v > 0 ? "+" : v < 0 ? MINUS : ""}$${Math.abs(v).toLocaleString("en-US")}`; };
const num = (v) => (Number.isInteger(v) ? String(v) : v.toFixed(1));
const tally = (x) => (x && x.n ? [x.w, x.l, ...(x.push ? [x.push] : [])].join("–") : "0–0");
const plural = (n, one) => `${n.toLocaleString("en-US")} ${one}${n === 1 ? "" : "s"}`;
const day = (iso) => inTZ(new Date(iso), { month: "short", day: "numeric" }, "toLocaleDateString");
const start = (iso) => `${inTZ(new Date(iso), { weekday: "short" }, "toLocaleDateString")} ${inTZ(new Date(iso), { hour: "numeric", minute: "2-digit" })}`;
const pays = (odds) => (odds < 0 ? 100 / -odds : odds / 100);
// the line for the side we picked, "+7.5" or "51.5". line is the home team's.
function lineOf(r, line) {
  const v = r.side === "home" ? line : -line;
  return r.market === "total" ? num(line) : v === 0 ? "pick" : `${v > 0 ? "+" : MINUS}${num(Math.abs(v))}`;
}
// "IND +7.5" or "Over 51.5"
const side = (r, line = r.line) => `${r.market === "total" ? (r.side === "over" ? "Over" : "Under") : esc(r.side === "home" ? r.home : r.away)} ${lineOf(r, line)}`;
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
  return [begin, ...done.slice().reverse().map((r, i) => ({ when: `Bet ${i + 1}, ${day(r.start)}`, v: [(sized += r.stake * r.units), (flat += r.units)], rank: [], note: `${side(r)} ${did[r.result]}` }))];
}

// ---------------------------------------------------------------- lists
// The pick, with its game under it, and its numbers. A phone has room for two of them, and the rest is a tap away.
const named = (k) => LEAGUES.find((x) => x[0] === k)[1];
const byLeague = (rows) => LEAGUES.map(([k, name]) => [name, rows.filter((r) => r.league === k)]).filter(([, rs]) => rs.length);
// cols: [name, tip, needs room]. groups: [name, rows]. row(r): { under: the game, cells, lost, tip }
const slips = (cols, groups, row) => `<table class="tbl plain slips"><colgroup><col>${cols.map(([, , wide]) => `<col${wide ? ` class="more"` : ""}>`).join("")}</colgroup>${groups.map(([name, rs]) => `<tbody><tr class="cols"><th scope="col" class="l">${name || `<span class="sr">Bet</span>`}</th>${
  cols.map(([label, tip, wide]) => `<th scope="col"${wide ? ` class="more"` : ""}><span${say(tip)}>${label}</span></th>`).join("")}</tr>${rs.map((r) => { const x = row(r); return `<tr${x.lost ? ` class="lost"` : ""}${say(x.tip)}><td class="l"><b>${side(r)}</b><small>${x.under}</small></td>${
    x.cells.map((c, i) => `<td${cols[i][2] ? ` class="more"` : i === x.cells.length - 1 ? ` class="main"` : ""}>${c}</td>`).join("")}</tr>`; }).join("")}</tbody>`).join("")}</table>`;
const openList = (rows, one) => slips([["We expect", "The final margin or total points in our forecast.", true], ["$100 wins", "What a $100 bet makes if it wins, at the posted odds."], ["Chance", "Our chance that the bet wins."]],
  one ? [["", rows]] : byLeague(rows), (r) => ({ under: `${esc(r.away)} at ${esc(r.home)}, ${start(r.start)}`, cells: [forecast(r), usd(pays(r.odds)), pct(r.p)], tip: `We expect ${forecast(r)}.` }));
const doneList = (rows, one) => slips([["Line at start", "The same pick at the last line before the game.", true], ["$100 bet", "What a $100 bet made or lost."]], [["", rows]], (r) => ({ lost: r.units <= 0,
  under: `${one ? "" : `${named(r.league)}, `}${esc(r.away)} ${num(r.away_score)}, ${esc(r.home)} ${num(r.home_score)}, ${day(r.start)}`, cells: [isNum(r.close) ? lineOf(r, r.close) : "–", usd(r.units)], tip: isNum(r.close) ? `The line was ${side(r, r.close)} when the game started.` : "" }));

const HOW = [["Picks", "A sportsbook posts a point spread for each game, its guess at the final margin. Our forecast, which never sees that number, picks a side. In football we also pick over or under the total points."],
  ["Spreads", "“BOS −4.5” wins if Boston wins by 5 or more. “BOS +4.5” wins if Boston wins, or loses by 4 or fewer."],
  ["Bets", "A second, smaller model estimates each pick’s chance of winning. When that chance is high enough to make money at the posted odds, the pick becomes a bet. Every pick is still tracked."],
  ["Timing", "Picks are saved 12 hours before a basketball game and 48 hours before a football game, at the line and odds posted then. They’re never edited."],
  ["Money", "At typical odds, a $100 bet wins $91 or loses $100. So you need to win 52.4 percent of the time just to break even."],
  ["Sizes", "The flat line puts $100 on every bet. The sized line risks more when our edge is bigger. It uses the Kelly formula, which weighs the chance of winning against the odds, with a fixed $2,500 bankroll. We added it on December 25, 2026, using the chance and odds already saved with each pick."]];

// ---------------------------------------------------------------- the page
async function viewBets(_args, params) {
  const d = await newest(FRESH, "/bets/data/bets.json");
  if (!d) return { title: "Simulated bets", html: () => `${title("Simulated bets")}<p class="none">The first picks show up here once they’re saved.</p>` };
  const sum = (lg) => (d.summary || []).find((r) => r.league === lg && r.market === "all") || { bets: { n: 0 }, picks: { n: 0 } };
  const there = LEAGUES.filter(([k]) => (d.summary || []).some((r) => r.league === k) || (d.open || []).some((r) => r.league === k));
  Object.assign(S, { league: there.some(([k]) => k === params.get("league")) ? params.get("league") : "", all: params.has("all") });
  const mine = (rows) => (rows || []).filter((r) => !S.league || r.league === S.league);
  let rows = [];
  const html = () => {
    const { bets: b, picks: p } = sum(S.league || "all"), one = !!S.league, open = mine(d.open), done = mine(d.settled);
    rows = b.n ? points(done, b, (d.curves || {})[S.league || "all"] || []) : [];
    const chart = rows.length > 1;
    const every = ["Every pick", p.n ? usd(p.roi) : "–", p.n ? tally(p) : "", `The return per $100 if we had bet our pick in every game, not only the ones worth it at the posted odds.${p.n ? ` In all, that’s ${usd(p.units)}.` : ""}`];
    return `${title("Simulated bets")}<div class="filters">${pick("league", [["", "All leagues"], ...there], S.league, "League")}</div>
      <div class="open pic late"><div><div>${b.n ? `<div class="line"><b>${plural(b.n, "bet")}</b><span>$100 on each, or more on bigger edges</span></div>
        ${facts([...(chart ? [] : [["Flat", usd(b.units)], ["Sized", usd(b.sized.units)]]), ["Record", tally(b), `${pct(b.win)} won`, "Bets won and lost. At the usual odds, you have to win 52.4 percent of the time to break even."],
          ["Per $100", usd(b.roi), `sized ${usd(b.sized.roi)}`, `What we made or lost for each $100 bet. A random guess loses about $${Math.round(-COIN * 100)}.`], every,
          ["Line moved", b.clv_n ? `${b.clv > 0.05 ? "+" : ""}${b.clv.toFixed(1)}` : "–", "points our way", "How far the betting line moved toward our pick after we made it, on average."]])}`
      : `<p class="none">No bet has finished here yet. ${p.n ? `Our forecast has picked a side in ${plural(p.n, "game")}, but none looked good enough at the posted odds to bet.` : ""}</p>${p.n ? facts([every]) : ""}`}</div>
        ${one ? "" : `<section class="sec"><h2>By league</h2>${sheet(["", "Our bets", "Every pick"], there.map(([k, name]) => [`<a href="/bets/?league=${k}">${name}</a>`, ...[sum(k).bets, sum(k).picks].map((x) => (x.n ? `<small>${tally(x)}</small><b>${usd(x.units)}</b>` : "None yet"))]))}</section>`}
        ${done.length ? `<section class="sec"><h2>Finished bets</h2>${doneList(S.all ? done : done.slice(0, SHOW), one)}${S.all || done.length <= SHOW ? "" : `<button class="then" data-set="all" data-v="1">All ${done.length} bets</button>`}</section>` : ""}
        <div class="last-fold">${fold("How it works", HOW.map(([k, text]) => `<h3>${k}</h3><p>${text}</p>`).join(""))}</div></div>
      <div>${chart ? `<div class="run money" style="--tc:#${SIZED[isDark() ? 1 : 0]}"></div>` : ""}
        <section class="sec"><h2>Upcoming bets</h2>${open.length ? openList(open, one) : `<p class="none">None right now.</p>`}</section></div></div>
      <p class="acc">${plural(d.picks, "pick")} since ${day(d.since || d.updated)}, all saved in a <a class="link" href="${LEDGER}">ledger</a> before their games. No money is involved. The football forecasts are on <a class="link" href="https://hike2vec.com/">hike2vec</a>. Updated ${esc(etTime(String(d.updated).replace("T", " ").slice(0, 16)))}.</p>`;
  };
  return {
    title: "Simulated bets", html,
    after() { season($(".run", app), { names: ["Sized", "Flat"], rows, base: "$0", show: usd, ticks: [[0, "Start"]] }); },
    set: { league(v) { Object.assign(S, { league: v, all: false }); keep({ league: v }); return "fade"; }, all() { S.all = true; keep({ league: S.league, all: true }); return ""; } },
  };
}

export { viewBets };
