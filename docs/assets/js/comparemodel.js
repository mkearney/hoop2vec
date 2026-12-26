// Other sites' team ratings (compare.json, from hoop2vec/compare.py) on Power's scale, for the men's comparison.
//
// Each site rates teams on its own scale (points per 100 possessions, per 70, per game), and the scales differ in shape
// as well as size: one site spreads its top ten far apart, another bunches them. So the page places every site by rank
// on Power's scale: a site's 5th-best team sits at Power's 5th-best value. Two sites that agree on a rank share a spot,
// and the axis reads in Power's points. (Matching each site's average and spread instead put Power below every other
// site on most top-25 teams that all of them ranked the same, because Power bunches the top more than they do.) The
// average across sites (Power included) sets the order. Spread is the widest gap between two sites on one team.
// A site that publishes only its top N (COOPER's free top 25) is placed by rank among all D-I teams, so its 5th-best
// team still sits at Power's 5th-best value, and teams outside its list get no dot.

import { isNum } from "./util.js";
import { RATINGS } from "./data.js";

const SHORT = { power: "h2v", kenpom: "KP", trank: "TRK", bpi: "BPI", haslam: "HAS", tr: "TMR", cooper: "COOP" };
const mean = (a) => a.reduce((s, x) => s + x, 0) / a.length;
function build(cmp) {
  const all = RATINGS.teams.filter((t) => isNum(t.power));
  const sites = [{ key: "power", name: "hoop2vec" }, ...cmp.sites];
  const raw = (t, k) => (k === "power" ? t.power : ((cmp.teams[t.team] || {})[k]));
  // Power's values best to worst; a site's k-th best team of n sits where Power's team at the same share of the list does
  const pw = all.map((t) => t.power).sort((a, b) => b - a);
  const atShare = (q) => { const i = q * (pw.length - 1), j = Math.floor(i); return pw[j] + (i - j) * ((pw[j + 1] ?? pw[j]) - pw[j]); };
  const place = {}, rank = {};
  sites.forEach(({ key, top }) => {
    const order = all.filter((t) => isNum(raw(t, key))).sort((a, b) => raw(b, key) - raw(a, key));
    const n = top ? all.length : order.length;   // a top-N site's k-th team is k-th of every team
    rank[key] = Object.fromEntries(order.map((t, i) => [t.team, i + 1]));
    place[key] = Object.fromEntries(order.map((t, i) => [t.team, key === "power" ? t.power : atShare(i / Math.max(1, n - 1))]));
  });
  const rows = all.map((t) => {
    const by = {};
    sites.forEach(({ key }) => { const x = raw(t, key); if (isNum(x)) by[key] = { raw: x, v: place[key][t.team], rank: rank[key][t.team] }; });
    const vs = Object.values(by).map((b) => b.v);
    return { t, by, avg: mean(vs), lo: Math.min(...vs), hi: Math.max(...vs), spread: Math.max(...vs) - Math.min(...vs) };
  });
  rows.sort((a, b) => b.avg - a.avg).forEach((r, i) => (r.rank = i + 1));
  return { sites, rows };
}

export { SHORT, build };
