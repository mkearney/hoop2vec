// How the bracket gets picked when the reader asks for upsets, and what a set of picks is worth. No page here, only the
// math: bracket.js draws it.
//
// Round by round, past tournaments set how many upsets to pick and the model picks which games. An upset is a win
// by a team seeded at least upsets.upset_gap lines worse. The count is a quantile of the number of upsets past rates
// predict for that round's matchups (hoop2vec/upsets.py fits those rates); the upset level picks the quantile.
// Version 1 takes the k underdogs the model rates best; later versions draw k with chances proportional to the
// product of their odds, which is the model's own distribution given exactly k upsets.
// A game that's been played (b.results) keeps its winner in every version, and the count is only for the games left.
const UPSET_LEVELS = [["Chalky", 0.1, "About 1 in 10 years have this few upsets."], ["Calm", 0.3, "About 3 in 10 years have this few."],
  ["Typical", 0.5, "A median year."], ["Wild", 0.75, "About 1 in 4 years have more."], ["Madness", 0.95, "About 1 in 20 years have more."]];
const leafTeams = (n) => (n.children ? [...leafTeams(n.children[0]), ...leafTeams(n.children[1])] : n.team ? [n.team] : []);
function bracketModel(b) {
  const U = b.upsets, gap = U.upset_gap || 2, won = b.results || {}, live = b.live || {}, seed = {}, info = new Map(), dist = new Map(), expected = [0, 0, 0, 0, 0, 0, 0];
  const prob = (n, a, c) => {   // P(a beats c) if they meet at node n
    const x = info.get(n.slot), now = live[n.slot];   // now: that game is on (bracketlive.js)
    if (now && (a === now.team || c === now.team)) return a === now.team ? now.p : 1 - now.p;
    if (!x) return 0.5;
    if (x.li.has(a) && x.ri.has(c)) return x.p[x.li.get(a) * x.nr + x.ri.get(c)] / 1e4;
    if (x.li.has(c) && x.ri.has(a)) return 1 - x.p[x.li.get(c) * x.nr + x.ri.get(a)] / 1e4;
    return 0.5;
  };
  // P(each team wins each game), bottom up (the same numbers as the advancement table), and the model's expected
  // upsets per round: every matchup a game could have, weighted by its chance
  (function rec(n) {
    if (!n.children) { if (n.team) seed[n.team] = n.seed; return n.team ? { [n.team]: 1 } : {}; }
    const A = rec(n.children[0]), B = rec(n.children[1]);
    const L = leafTeams(n.children[0]), R = leafTeams(n.children[1]);
    info.set(n.slot, { li: new Map(L.map((t, i) => [t, i])), ri: new Map(R.map((t, i) => [t, i])), nr: R.length, p: b.pairs[n.slot] || [] });
    if (!L.length || !R.length) { const d = { ...A, ...B }; dist.set(n.slot, d); return d; }
    const d = {}, w1 = won[n.slot];
    if (w1) {   // already played: its winner is certain, and so is whether it was an upset
      for (const t of [...L, ...R]) d[t] = t === w1 ? 1 : 0;
      const from = L.includes(w1) ? B : A, l1 = Object.keys(from).find((t) => from[t] === 1);
      if (n.round >= 1 && seed[w1] - seed[l1] >= gap) expected[n.round] += 1;
      dist.set(n.slot, d);
      return d;
    }
    for (const a in A) for (const c in B) {
      const p = prob(n, a, c), w = A[a] * B[c];
      d[a] = (d[a] || 0) + w * p; d[c] = (d[c] || 0) + w * (1 - p);
      if (n.round >= 1 && Math.abs(seed[a] - seed[c]) >= gap) expected[n.round] += w * (seed[a] > seed[c] ? p : 1 - p);
    }
    dist.set(n.slot, d);
    return d;
  })(b.pool);
  return { prob, dist, seed, expected, won };
}
const histUpset = (U, hi, lo) => 1 / (1 + Math.exp(U.strength[lo - 1] - U.strength[hi - 1]));
function countQuantile(ps, q) {   // smallest k with P(at most k upsets) >= q, games independent
  let f = [1];
  for (const p of ps) { const g = new Array(f.length + 1).fill(0); f.forEach((v, k) => { g[k] += v * (1 - p); g[k + 1] += v * p; }); f = g; }
  let c = 0;
  for (let k = 0; k < f.length; k++) { c += f[k]; if (c >= q - 1e-9) return k; }
  return f.length - 1;
}
function drawK(w, k, rand) {   // k of the items, P(set) proportional to the product of their weights
  const n = w.length, E = Array.from({ length: n + 1 }, () => new Array(k + 1).fill(0));
  E[n][0] = 1;
  for (let i = n - 1; i >= 0; i--) for (let j = 0; j <= k; j++) E[i][j] = E[i + 1][j] + (j ? w[i] * E[i + 1][j - 1] : 0);
  const out = [];
  for (let i = 0, j = k; i < n && j > 0; i++) if (rand() * E[i][j] < w[i] * E[i + 1][j - 1]) { out.push(i); j--; }
  return out;
}
function seededRand(seed) {   // mulberry32: each version is the same draw every time
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function upsetBracket(b, M, q, version) {
  const U = b.upsets, gap = U.upset_gap || 2, tree = structuredClone(b.pool), rand = seededRand(version * 7919 + Math.round(q * 100));
  const byRound = [[], [], [], [], [], [], []];
  (function rec(n) { if (!n.children) { n.pick = n.team; return; } n.children.forEach(rec); byRound[n.round].push(n); })(tree);
  for (const nodes of byRound) {
    const elig = [];
    for (const n of nodes) {
      const [a, c] = n.children.map((x) => x.pick);
      n.upset = false;
      if (M.won[n.slot]) { n.pick = M.won[n.slot]; n.pick_prob = 1; continue; }
      if (!a || !c) { n.pick = a || c; n.pick_prob = a || c ? 1 : null; continue; }
      const p = M.prob(n, a, c), sa = M.seed[a], sc = M.seed[c];
      if (n.round >= 1 && sa && sc && Math.abs(sa - sc) >= gap) {
        const dogIsA = sa > sc;
        elig.push({ n, fav: dogIsA ? c : a, dog: dogIsA ? a : c, pd: dogIsA ? p : 1 - p, ph: histUpset(U, Math.min(sa, sc), Math.max(sa, sc)) });
      } else {   // same or neighboring seed lines: the model's favorite, or a draw by its odds in versions 2 and up
        const aWins = version === 1 ? p >= 0.5 : rand() < p;
        n.pick = aWins ? a : c; n.pick_prob = aWins ? p : 1 - p;
      }
    }
    if (!elig.length) continue;
    const k = countQuantile(elig.map((e) => e.ph), q);
    const chosen = new Set(version === 1 ? elig.map((_, i) => i).sort((i, j) => elig[j].pd - elig[i].pd).slice(0, k)
      : drawK(elig.map((e) => e.pd / (1 - e.pd)), k, rand));
    elig.forEach((e, i) => {
      const up = chosen.has(i);
      e.n.upset = up; e.n.pick = up ? e.dog : e.fav; e.n.pick_prob = up ? e.pd : 1 - e.pd;
    });
  }
  return tree;
}
// expected points in a pool that pays 1, 2, 4, 8, 16, and 32 a game, round by round: each pick's chance to win that game
function poolScore(M, tree) {
  let s = 0;
  (function f(n) { if (!n.children) return; n.children.forEach(f); if (n.round >= 1 && n.pick) s += 2 ** (n.round - 1) * ((M.dist.get(n.slot) || {})[n.pick] || 0); })(tree);
  return s;
}

export { UPSET_LEVELS, bracketModel, upsetBracket, poolScore };
