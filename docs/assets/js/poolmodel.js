// The chance that a reader's bracket wins its pool. No page here: fill.js shows it.
//
// The other entries are strangers. Each is a whole bracket drawn so that, over many of them, every team is picked to win
// each round as often as people really pick it (bracket.json's public.shares). The tournament is played out thousands of
// times with the model's chances, and in each one the reader's points are set against all of the strangers' at once. How
// many of them finish ahead or level gives the chance of winning a pool of any size, with a tie split evenly.
import { POINTS } from "./fillmodel.js";

const TOURNAMENTS = 3000, STRANGERS = 2000, TOP = 192;
function mulberry(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// F: fillModel(b, M). shares: { line: [how often it's picked to win a game in rounds 1 to 6] }
function poolModel(F, M, shares, { tournaments = TOURNAMENTS, strangers = STRANGERS, seed = 7 } = {}) {
  const games = F.all, n = games.length, keys = Object.keys(F.lines), at = Object.fromEntries(keys.map((k, i) => [k, i])), slot = new Map(games.map((g, j) => [g.slot, j]));
  // the two sides of each game: a game before it, or a line of the bracket
  const from = games.map((g) => g.children.map((x, i) => (slot.has(x.slot) && x.children && x.round > 0 ? { game: slot.get(x.slot) } : { line: at[F.under(g)[i][0]] })));
  const lines = games.map((g) => F.under(g).flat().map((k) => at[k])), pts = games.map((g) => POINTS[g.round]);

  // ---------------------------------------------------------------- the strangers
  // From the title game down: a stranger's champion, then who that team beats, and so on. On the side a pick comes from it
  // has already won. The other side's winner is drawn from how much more often each team is picked to get this far than to
  // win the next game too, which leaves every team's share in every round as it was.
  const pick = Array.from({ length: n }, () => new Uint8Array(strangers)), rand = mulberry(seed), share = (l, r) => (shares[keys[l]] || [])[r - 1] || 0;
  const cum = (j, w) => { let s = 0; return lines[j].map((l) => (s += Math.max(w(l), 1e-9))); };
  const alone = games.map((g, j) => cum(j, (l) => share(l, g.round) - (g.round < 6 ? share(l, g.round + 1) : 0)));
  const draw = (j) => { const c = alone[j], u = rand() * c[c.length - 1]; let i = 0; while (c[i] < u && i < c.length - 1) i++; return lines[j][i]; };
  for (let o = 0; o < strangers; o++) {
    (function down(j, w) {
      pick[j][o] = w;
      from[j].forEach((side) => { if ("game" in side) down(side.game, lines[side.game].includes(w) ? w : draw(side.game)); });
    })(n - 1, draw(n - 1));
  }

  // ---------------------------------------------------------------- the tournaments
  const result = Array.from({ length: n }, () => new Uint8Array(tournaments)), level = new Uint16Array(tournaments * (TOP + 2));   // level: how many strangers have fewer points than this
  const names = keys.map((k) => F.lines[k].teams), won = games.map((g) => (g.slot in F.won ? at[F.won[g.slot]] : -1)), luck = mulberry(seed + 1);
  const sure = new Uint8Array(strangers);   // points from games that have been played
  won.forEach((w, j) => { if (w >= 0) for (let o = 0; o < strangers; o++) if (pick[j][o] === w) sure[o] += pts[j]; });
  const open = won.map((w, j) => (w < 0 ? j : -1)).filter((j) => j >= 0), chance = games.map(() => new Map());
  const beats = (j, x, a, y, c) => { const k = (((x * 64 + y) * 4 + a) * 4) + c, m = chance[j]; let p = m.get(k); if (p === undefined) m.set(k, (p = M.prob(games[j], names[x][a].name, names[y][c].name))); return p; };
  const total = new Uint8Array(strangers), who = new Uint8Array(64);
  function play(s) {
    // The same luck every time, whatever has been played, so a number only moves for a reason.
    for (let l = 0; l < names.length; l++) { const u = luck(); who[l] = names[l].length > 1 && u > names[l][0].p ? 1 : 0; }
    for (let j = 0; j < n; j++) {
      const u = luck(); if (won[j] >= 0) { result[j][s] = won[j]; continue; }
      const [x, y] = from[j].map((side) => ("game" in side ? result[side.game][s] : side.line));
      result[j][s] = u < beats(j, x, who[x], y, who[y]) ? x : y;
    }
    total.set(sure);
    for (const j of open) { const w = result[j][s], p = pick[j], v = pts[j]; for (let o = 0; o < strangers; o++) if (p[o] === w) total[o] += v; }
    const base = s * (TOP + 2);
    for (let o = 0; o < strangers; o++) level[base + total[o] + 1]++;
    for (let i = 1; i < TOP + 2; i++) level[base + i] += level[base + i - 1];
  }
  // The tournaments take a moment, so they're played a few at a time. on(): whether they're still wanted.
  let done = 0;
  const run = (count = tournaments) => { for (const end = Math.min(tournaments, done + count); done < end; done++) play(done); return done === tournaments; };
  const ready = (on = () => true) => new Promise((resolve) => {
    (function some() { const stop = performance.now() + 12; while (!run(20) && performance.now() < stop); if (done === tournaments) resolve(true); else if (on()) setTimeout(some); else resolve(false); })();
  });

  // The chance these picks win a pool with this many entries, theirs included. With others = size - 1, below = the share of
  // strangers with fewer points, and tied = the share level: the chance nobody is ahead, split with whoever is level.
  function odds(picks, size) {
    const mine = games.map((g) => (picks[g.slot] ? at[picks[g.slot]] : 255));
    let sum = 0;
    for (let s = 0; s < done; s++) {
      let m = 0; for (let j = 0; j < n; j++) if (result[j][s] === mine[j]) m += pts[j];
      const below = level[s * (TOP + 2) + m] / strangers, tied = level[s * (TOP + 2) + m + 1] / strangers - below;
      sum += tied > 0 ? ((below + tied) ** size - below ** size) / (size * tied) : below ** (size - 1);
    }
    return done ? sum / done : null;
  }
  return { ready, run, odds, pick, result, games, keys };
}

// The chance that each of these brackets wins, against each other. model: poolModel's, with its tournaments played. A tie is
// split. It works through the tournaments a few at a time, and stops when nobody wants it anymore (on).
async function groupOdds(model, brackets, on = () => true) {
  const { games, keys, result } = model, n = brackets.length, runs = result[0].length, at = Object.fromEntries(keys.map((k, i) => [k, i])), wins = new Float64Array(n), total = new Uint8Array(n);
  const picked = games.map((g) => Uint8Array.from(brackets, (p) => (p[g.slot] ? at[p[g.slot]] : 255))), pts = games.map((g) => POINTS[g.round]);
  for (let s = 0, stop = performance.now() + 12; s < runs; s++) {
    total.fill(0);
    for (let j = 0; j < games.length; j++) { const w = result[j][s], p = picked[j], v = pts[j]; for (let i = 0; i < n; i++) if (p[i] === w) total[i] += v; }
    let top = 0, tied = 0;
    for (let i = 0; i < n; i++) if (total[i] > top) { top = total[i]; tied = 1; } else if (total[i] === top) tied++;
    for (let i = 0; i < n; i++) if (total[i] === top) wins[i] += 1 / tied;
    if (performance.now() > stop) { await new Promise((r) => setTimeout(r)); if (!on()) return null; stop = performance.now() + 12; }
  }
  return [...wins].map((w) => w / runs);
}

export { poolModel, groupOdds };
