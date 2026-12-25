// The game model, run in the browser: a small neural net on the two teams' vectors.

import { Phi } from "./util.js";
import { get, TEAMS, RATINGS } from "./data.js";

// ================================================================ GAME MODEL (in the browser)
let MODEL = null, VEC = null;
async function loadModel() { [MODEL, VEC] = await Promise.all([get("model.json"), get("vectors.json")]); }
const gelu = (x) => 0.5 * x * (1 + Math.tanh(0.7978845608028654 * (x + 0.044715 * x * x * x)));
const softplus = (x) => (x > 20 ? x : Math.log1p(Math.exp(x)));
function dense(W, b, x, act) {
  const out = new Array(W.length);
  for (let i = 0; i < W.length; i++) { let s = b[i]; const w = W[i]; for (let j = 0; j < x.length; j++) s += w[j] * x[j]; out[i] = act ? act(s) : s; }
  return out;
}
function netForward(net, xa, xb, ctx) {
  const enc = (x) => dense(net.enc1[0], net.enc1[1], dense(net.enc0[0], net.enc0[1], x, gelu), gelu);
  const ea = enc(xa), eb = enc(xb);
  const prod = ea.map((v, i) => v * eb[i]);
  const ctxS = ctx.slice(); ctxS[0] = -ctxS[0];
  const pair = (u, v, c) => dense(net.pair1[0], net.pair1[1], dense(net.pair0[0], net.pair0[1], [...u, ...v, ...prod, ...c], gelu))[0];
  let mu = pair(ea, eb, ctx) - pair(eb, ea, ctxS) + net.hca * ctx[0];
  for (let j = 0; j < xa.length; j++) mu += net.skip[j] * (xa[j] - xb[j]);
  const sym = [...ea.map((v, i) => v + eb[i]), ...prod, ...ctx.slice(1)];
  const s = dense(net.sig1[0], net.sig1[1], dense(net.sig0[0], net.sig0[1], sym, gelu))[0];
  return [mu, 6 + softplus(s + 4)];
}
function km(a, b) {
  if (!a || !b || a[0] == null || b[0] == null) return null;
  const R = 6371, r = Math.PI / 180, dl = (b[0] - a[0]) * r, dn = (b[1] - a[1]) * r;
  const h = Math.sin(dl / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dn / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}
// opts: {loc: 1 (A home) | -1 (B home) | 0, venue: {lat, lon} | null, type: "reg" | "conf" | "ncaa"}
function predict(A, B, opts) {
  const F = MODEL.features, iRest = F.indexOf("rest"), iB2b = F.indexOf("b2b"), iDist = F.indexOf("dist");
  const z = (i, v) => Math.max(-5, Math.min(5, (v - MODEL.norm.mean[i]) / MODEL.norm.std[i]));
  const dist = (name) => {
    if (opts.loc !== 0) { const home = opts.loc > 0 ? A : B; return name === home ? 0 : (km(VEC.loc[home], VEC.loc[name]) ?? 800); }
    return opts.venue ? (km([opts.venue.lat, opts.venue.lon], VEC.loc[name]) ?? 800) : 800;
  };
  const build = (name) => {
    const x = VEC.teams[name].slice(); x[iRest] = z(iRest, 4); x[iDist] = z(iDist, Math.log1p(dist(name)));
    if (iB2b >= 0) x[iB2b] = z(iB2b, 0);  // both teams rested, as rest: 4 above
    return x;
  };
  const xa = build(A), xb = build(B);
  const same = VEC.conf[A] && VEC.conf[A] === VEC.conf[B] ? 1 : 0;
  const ncaa = opts.type === "ncaa" ? 1 : 0;
  const ctx = [opts.loc, opts.loc === 0 ? 1 : 0, ncaa, opts.type === "conf" ? 1 : 0, ncaa, same, (ncaa ? (VEC.post_day ?? 138) : VEC.day) / 100];
  const mus = [], sg2 = [];
  for (const net of MODEL.nets) { const [m, s] = netForward(net, xa, xb, ctx); mus.push(m); sg2.push(s * s); }
  const muN = mus.reduce((a, b) => a + b, 0) / mus.length;
  const sgN = Math.sqrt(sg2.reduce((a, b) => a + b, 0) / sg2.length + mus.reduce((a, b) => a + (b - muN) ** 2, 0) / mus.length);
  // linear game model (dynamic + snapshot ratings, site, travel, availability)
  const ra = VEC.raw[A], rb = VEC.raw[B], L = MODEL.linear;
  const [pLo, pHi] = MODEL.poss_range || [55, 85];
  const poss = Math.max(pLo, Math.min(pHi, MODEL.mu_t + ra.k_t + rb.k_t));
  const x = {
    k_margin: ((ra.k_o - ra.k_d) - (rb.k_o - rb.k_d)) * poss / 100, r_margin: ((ra.adjem ?? 0) - (rb.adjem ?? 0)) * poss / 100,
    loc: opts.loc, travel: Math.log1p(dist(B)) - Math.log1p(dist(A)), rest: 0, avail: ((ra.avail ?? 0) - (rb.avail ?? 0)) * poss / 100,
    lineup: ((ra.lineup ?? 0) - (rb.lineup ?? 0)) * poss / 100,
  };
  x.lineup_late = x.lineup * Math.max(0, Math.min(1, Math.min(ra.games ?? 0, rb.games ?? 0) / 60));  // linear.SEASON_IN
  const parts = { ratings: 0, site: 0, injuries: 0 };
  let muL = L.icpt || 0;
  L.cols.forEach((c, i) => {
    const v = L.coef[i] * (x[c] ?? 0); muL += v;
    if (c === "k_margin" || c === "r_margin" || c.startsWith("lineup")) parts.ratings += v; else if (c === "avail") parts.injuries += v; else parts.site += v;
  });
  const sgL = L.s0 * Math.sqrt(poss / 68);
  const w = MODEL.w_net;
  let mu = w * muN + (1 - w) * muL;
  // lopsided-game correction (women's college; predict.margin_adjust): folded into the ratings and site parts
  const C = MODEL.margin_cal;
  if (C) {
    const nc = TEAMS[A] && TEAMS[B] && TEAMS[A].conf === TEAMS[B].conf ? 0 : 1, q = mu * Math.abs(mu) / 30;
    const dR = (C.mu - 1) * mu + C.q_nonconf * q * nc + C.q_conf * q * (1 - nc), dS = C.loc * opts.loc;
    parts.ratings += dR; parts.site += dS; mu += dR + dS;
  }
  const sigma = Math.sqrt(w * sgN ** 2 + (1 - w) * sgL ** 2 + w * (1 - w) * (muN - muL) ** 2);
  // projected score from adjusted efficiencies and tempo
  const ta = TEAMS[A], tb = TEAMS[B];
  const lg = RATINGS.league_eff || 105;
  const tempo = ((ta.adjt || 68) + (tb.adjt || 68)) / 2;
  const total = ((ta.eff_o + tb.eff_d - lg) + (tb.eff_o + ta.eff_d - lg)) * tempo / 100;
  // sigma is the spread of the final margin; the win chance uses it times the backtest's scale (women's college ~0.9)
  return { mu, sigma, p: Phi(mu / (sigma * (MODEL.win_scale || 1))), muN, muL, parts, poss, ptsA: total / 2 + mu / 2, ptsB: total / 2 - mu / 2 };
}

export { MODEL, VEC, loadModel, predict };
