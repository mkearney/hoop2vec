// What happened in a game, in words and numbers: the names of its periods, its biggest swings, and the team box score.

import { isNum, ord } from "./util.js";
import { REG, HALVES, isOT, isFT, isOther } from "./live.js";

const dpct = (d) => (!isNum(d) ? "" : Math.abs(d) < 0.005 ? "0%" : `${d > 0 ? "+" : "−"}${Math.round(Math.abs(d) * 100)}%`);
const otName = (q) => (q === REG + 1 ? "OT" : `${q - REG}OT`);
const qName = (q) => (isOT(q) ? otName(q) : HALVES ? `${q}H` : ord(q));
const qLong = (q) => (isOT(q) ? (q === REG + 1 ? "Overtime" : otName(q)) : `${ord(q)} ${HALVES ? "half" : "quarter"}`);
const qOf = (q) => (isOT(q) ? (q === REG + 1 ? "overtime" : otName(q)) : `${ord(q)}${HALVES ? " half" : ""}`);   // "the 1st", "the 1st half"

// The biggest swings: single moments and runs, whichever moved win probability the most, none overlapping, so a run
// counts once instead of as three separate threes. A run is up to four minutes of game clock in which the team it
// helped scored at least twice, outscored the other team, and lost no more than 10 points of win probability on any
// one moment (late in a close game every basket is its own swing). Its change is the sum of its moments' changes, so
// not the jumps at period breaks.
const SWING_S = 240, SWING_BACK = 0.1;
function swingsOf(G, n = 5) {
  const pts = G.points.filter((x) => !x.end && !x.now);
  const cum = [];
  pts.forEach((x, k) => { cum[k] = (k ? cum[k - 1] : 0) + (k ? x.dwp || 0 : 0); });
  const scores = (x, side) => (side > 0 ? x.hs - x.plays[0].hs0 : x.as - x.plays[0].as0) > 0;   // that side scored here
  const taken = [], out = [];
  while (out.length < n) {
    let best = null;
    for (let i = 0; i < pts.length; i++) {
      let hi = 0, lo = 0, hn = 0, an = 0;   // the worst moment each way so far, and each side's scoring moments
      for (let j = i + 1; j < pts.length && pts[j].t - pts[i].t <= SWING_S; j++) {
        const x = pts[j];
        if (x.plays.length) { hi = Math.max(hi, x.dwp || 0); lo = Math.min(lo, x.dwp || 0); hn += scores(x, 1); an += scores(x, -1); }
        if (!x.plays.length || taken.some(([a, b]) => i < b && j > a)) continue;
        const d = cum[j] - cum[i], net = (x.hs - pts[i].hs) - (x.as - pts[i].as);
        if (j > i + 1 && (Math.sign(net) !== Math.sign(d) || (d > 0 ? hn < 2 || lo < -SWING_BACK : an < 2 || hi > SWING_BACK))) continue;
        if (!best || Math.abs(d) > Math.abs(best.d)) best = { i, j, d };
      }
    }
    if (!best || Math.abs(best.d) < 0.005) break;
    while (best.j > best.i + 1 && !pts[best.i + 1].dwp) best.i++;   // start at the first moment that moved anything
    taken.push([best.i, best.j]);
    out.push({ ...best, from: pts[best.i], moments: pts.slice(best.i + 1, best.j + 1) });
  }
  return out;
}
const nameIn = (text) => (/^(.+?) (?:makes|misses) /.exec(text) || [])[1] || "";
// one moment's plays in a line: the shot and its free throw read as one play
function momentText(x) {
  const real = x.plays.filter((p) => !isOther(p));
  const fts = real.filter(isFT), shot = real.find((p) => p.scoring && !isFT(p));
  if (!shot && !fts.length) return real.slice(-3).map((p) => p.text).join(". ") || (x.play || {}).text || "";   // a stop: the miss and the rebound
  if (!fts.length || (!shot && fts.length === 1)) return (shot || fts[0]).text;
  const made = fts.filter((p) => p.scoring).length;
  if (shot && fts.length === 1) return `${shot.text}, ${made ? "and the free throw" : "but misses the free throw"}`;
  const who = nameIn(fts[0].text);
  const ftT = made === 0 ? `misses ${fts.length === 2 ? "both" : `all ${fts.length}`} free throws` : `makes ${made} of ${fts.length} free throws`;
  return shot ? `${shot.text}, then ${who === nameIn(shot.text) ? "" : `${who} `}${ftT}` : `${who} ${ftT}`;
}

// each team's numbers from the feed's box score, by name
function boxTeams(G) {
  const out = {};
  for (const t of G.box.teams || []) {
    const s = {};
    for (const x of t.statistics || []) s[x.name] = x.displayValue;
    out[String((t.team || {}).id)] = s;
  }
  return out;
}

export { dpct, otName, qName, qLong, qOf, swingsOf, nameIn, momentText, boxTeams };
