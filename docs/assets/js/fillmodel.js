// A reader's own bracket: which picks can stand, what they're worth, and where they're kept. No page here: fill.js draws it.
//
// A pick is a line of the bracket ("South|12"), not a team, because an opening round game can leave two teams on one line
// when picks are made. Whichever of them wins is the pick. picks: { game's slot: line }.
import { bracketModel } from "./bracketmodel.js";

const games = (n) => (n.children ? [...n.children.flatMap(games), n] : []);
const isLine = (n) => !n.children || n.round === 0;   // a team's line, or the opening round game that leads to it
const POINTS = [0, 1, 2, 4, 8, 16, 32], LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";   // a letter for each line of the bracket

function fillModel(b, M = bracketModel(b)) {
  const lines = {}, under = new Map(), all = games(b.pool).filter((n) => n.round > 0).sort((x, y) => x.round - y.round), played = b.results || {}, live = b.live || {};
  (function rec(n) {
    if (isLine(n)) {
      const from = n.children ? n.children.filter((x) => x.team) : n.team ? [n] : [];
      if (!from.length) return under.set(n, []) && [];
      const k = `${n.region}|${from[0].seed}`, dist = n.children && M.dist.get(n.slot);
      lines[k] = { k, seed: from[0].seed, teams: from.map((x) => ({ name: x.team, p: dist ? dist[x.team] : 1 })).filter((t) => t.p > 0).sort((x, y) => y.p - x.p) };   // only the winner, once an opening round game is over
      under.set(n, [k]);
      return [k];
    }
    const ks = n.children.flatMap(rec);
    under.set(n, ks);
    return ks;
  })(b.pool);
  const lineOf = (team) => Object.values(lines).find((x) => x.teams.some((t) => t.name === team));
  const won = Object.fromEntries(all.filter((n) => played[n.slot]).map((n) => [n.slot, (lineOf(played[n.slot]) || {}).k]));   // the line that won each game that's been played
  const reach = (n, k) => lines[k].teams.reduce((s, t) => s + ((M.dist.get(n.slot) || {})[t.name] || 0), 0);   // a line's chance to win a game, from here
  // a line's chance against another, if they meet in this game
  const beats = (n, k, j) => lines[k].teams.reduce((s, x) => s + lines[j].teams.reduce((r, y) => r + x.p * y.p * M.prob(n, x.name, y.name), 0), 0);
  // The two lines in a game: the reader's picks, or who really got there when a game was played without a pick.
  const sides = (n, picks) => n.children.map((x) => (isLine(x) ? under.get(x)[0] : picks[x.slot] || won[x.slot]) || null);
  // drops the picks that can't happen, such as a team that isn't picked to win the game before
  function clean(picks) {
    const out = {};
    for (const n of all) { const k = picks[n.slot]; if (k && sides(n, out).includes(k)) out[n.slot] = k; }
    return out;
  }
  const locked = (n, picks) => !!(won[n.slot] || (live[n.slot] && picks[n.slot]));   // a pick stands once its game is on
  const choose = (picks, slot, k) => { const n = all.find((x) => x.slot === slot); return !n || locked(n, picks) || !sides(n, picks).includes(k) ? picks : clean({ ...picks, [slot]: k }); };
  // the better chance in every game that has no pick and hasn't been played
  function rest(picks) {
    const out = { ...picks };
    for (const n of all) {
      if (out[n.slot] || won[n.slot]) continue;
      const [x, y] = sides(n, out);
      if (x || y) out[n.slot] = !y || (x && beats(n, x, y) >= 0.5) ? x : y;
    }
    return out;
  }
  // points: from games that have been played. expected: those and what the rest can expect. most: if every pick left is right.
  function worth(picks) {
    let points = 0, expected = 0, most = 0, upsets = 0, count = 0;
    for (const n of all) {
      const k = picks[n.slot]; if (!k) continue;
      const p = reach(n, k), pts = POINTS[n.round], other = sides(n, picks).find((x) => x !== k);
      count++; expected += pts * p;
      if (won[n.slot] === k) points += pts;
      if (p > 0) most += pts;
      if (other && lines[k].seed - lines[other].seed >= ((b.upsets || {}).upset_gap || 2)) upsets++;
    }
    return { points, expected, most, upsets, count };
  }
  const open = (picks, round) => all.filter((n) => (!round || n.round === round) && !picks[n.slot] && !won[n.slot]).length;   // games still to pick
  // the picks as a tree like the ones in bracket.json, for a bracket with no games left to pick
  function tree(picks) {
    const name = (k) => lines[k].teams[0].name;
    return (function rec(n) {
      if (isLine(n)) return n.children ? { ...n, pick: name(under.get(n)[0]) } : n;
      return { ...n, children: n.children.map(rec), pick: name(picks[n.slot] || won[n.slot]) };
    })(b.pool);
  }
  // What's saved: the picks, with the teams each picked line had. A line whose teams have changed loses its picks, so a new
  // projection never moves a pick to another team. Picks on a projected field don't carry over to the real one.
  // code: the same picks as a letter for each game, for the groups that download everyone's (challenge.js).
  const order = Object.keys(lines).sort(), slots = all.map((n) => n.slot).sort();
  const save = (picks) => ({ projected: !!b.projected, picks, code: slots.map((s) => LETTERS[order.indexOf(picks[s])] || "-").join(""), teams: Object.fromEntries([...new Set(Object.values(picks))].map((k) => [k, lines[k].teams.map((t) => t.name)])) });
  function load(saved) {
    if (saved && typeof saved.code === "string" && !saved.picks) return b.projected ? {} : clean(Object.fromEntries(slots.map((s, i) => [s, order[LETTERS.indexOf(saved.code[i])]]).filter(([, k]) => k)));
    if (!saved || !saved.picks || !saved.teams || saved.projected !== !!b.projected) return {};
    const same = (k) => lines[k] && lines[k].teams.every((t) => (saved.teams[k] || []).includes(t.name));   // one of two teams can be gone after the opening round
    return clean(Object.fromEntries(Object.entries(saved.picks).filter(([, k]) => same(k))));
  }
  return { all, lines, won, live, locked, under: (n) => n.children.map((x) => under.get(x)), sides, reach, beats, clean, choose, rest, worth, open, tree, save, load };
}

// A group's brackets, best first. entries: { points, most, total (a guess at the title game's points), out (nothing to score) }.
// scored: the title game's real points, once it's over. The closest guess breaks a tie then, and a tie that's left is a shared place.
// guest: our own bracket, which is listed by its points but doesn't take a place.
function ranked(entries, scored) {
  const off = (e) => (!scored ? 0 : e.total ? Math.abs(e.total - scored) : Infinity), name = (e) => String(e.name).toLowerCase();
  const best = entries.map((e) => ({ ...e, off: off(e) })).sort((x, y) => !!x.out - !!y.out || y.points - x.points || (x.off === y.off ? 0 : x.off - y.off) || y.most - x.most || (name(x) < name(y) ? -1 : 1));
  best.filter((e) => !e.guest).forEach((e, i, all) => { const up = all[i - 1]; e.place = e.out ? null : up && up.points === e.points && up.off === e.off ? up.place : i + 1; });
  return best;
}

export { fillModel, ranked, POINTS };
