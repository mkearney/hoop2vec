// Plus-minus from the play-by-play, for the college games whose box scores don't have it: who was on the floor for each
// play. hoop2vec/floor.py (lineups) works out the same lineups for win probability added.
//
// The feed lists substitutions during a period but not the changes made between periods. So each period's starting five is
// worked out from the plays that follow: anyone who does something, or is taken out, before going in was already on the
// floor. Whoever that leaves open is filled from the players who finished the last period and the box score's minutes.

import { isNum } from "./util.js";
import { QLEN, OTLEN, isOT } from "./live.js";

// who goes in and who comes out, or nothing when the play isn't a substitution
function subOf(p) {
  if (p.typ !== "Substitution") return null;
  if (p.low.includes("enters the game for")) return [p.pids.slice(0, 1), p.pids.slice(1, 2)];
  if (/subbing in| enters/.test(p.low)) return [p.pids.slice(0, 1), []];
  if (/subbing out| goes to the bench/.test(p.low)) return [[], p.pids.slice(0, 1)];
  return [[], []];
}
// plays that can name a player who's on the bench
const fromBench = (p) => /technical|eject|challenge|review|delay/.test(`${p.typ.toLowerCase()} ${p.low}`);

// plays: G.plays. who: a Map of each player's { team, min, starter }. Gives a Map of each player's plus-minus, or nothing when
// the plays don't say enough to go by: no substitutions, or too many plays without five on each side.
function plusMinus(plays, who, hid, aid) {
  const sides = [hid, aid], teamOf = (x) => (who.get(x) || {}).team, out = new Map([...who.keys()].map((x) => [x, 0]));
  const sec = new Map(), last = {}, starters = {}, periods = new Map();
  for (const t of sides) last[t] = starters[t] = [...who.keys()].filter((x) => teamOf(x) === t && who.get(x).starter);
  for (const p of plays) if (p.q >= 1) periods.set(p.q, [...(periods.get(p.q) || []), p]);
  if (![...periods.values()].some((ps) => ps.some((p) => p.typ === "Substitution"))) return null;
  const add = (x, s) => sec.set(x, (sec.get(x) || 0) + s), owed = (x) => 60 * who.get(x).min - (sec.get(x) || 0);
  let points = 0, sure = 0;
  for (const q of [...periods.keys()].sort((a, b) => a - b)) {
    const ps = periods.get(q), on = {};
    for (const t of sides) {
      const seen = [], came = new Set(), was = (x) => { if (teamOf(x) === t && !came.has(x) && !seen.includes(x)) seen.push(x); };
      for (const p of ps) {
        const s = subOf(p);
        if (s) { s[1].forEach(was); s[0].forEach((x) => { if (teamOf(x) === t) came.add(x); }); } else if (!fromBench(p)) p.pids.forEach(was);
      }
      const five = q === 1 && starters[t].length === 5 ? starters[t].slice() : seen.slice(0, 5), open = (x) => !five.includes(x) && !came.has(x);
      if (five.length < 5) {
        const pool = last[t].filter(open);
        pool.push(...[...who.keys()].filter((x) => teamOf(x) === t && open(x) && !pool.includes(x) && owed(x) > 60).sort((a, b) => owed(b) - owed(a)));
        five.push(...pool.slice(0, 5 - five.length));
      }
      on[t] = new Set(five);
    }
    let prev = isOT(q) ? OTLEN : QLEN;
    for (const p of ps) {
      const c = Math.min(isNum(p.clock) ? p.clock : prev, prev), s = subOf(p);
      for (const t of sides) on[t].forEach((x) => add(x, prev - c));
      prev = c;
      if (s) {
        s[1].forEach((x) => { if (on[teamOf(x)]) on[teamOf(x)].delete(x); });
        s[0].forEach((x) => { if (on[teamOf(x)]) on[teamOf(x)].add(x); });
      } else if (!fromBench(p)) p.pids.forEach((x) => { const five = on[teamOf(x)]; if (five && five.size < 5) five.add(x); });   // playing, so the feed left out an entry
      const d = (p.hs1 - p.hs0) - (p.as1 - p.as0);
      if (!d) continue;
      points++;
      if (sides.every((t) => on[t].size === 5)) sure++;
      on[hid].forEach((x) => out.set(x, out.get(x) + d)); on[aid].forEach((x) => out.set(x, out.get(x) - d));
    }
    for (const t of sides) { on[t].forEach((x) => add(x, prev)); last[t] = [...on[t]]; }
  }
  return points && sure / points >= 0.95 ? out : null;
}

export { plusMinus };
