// Loading the league's data files, and the team data most pages need.

import { slugify } from "./util.js";
import { cache, BASE, href } from "./league.js";

// ---------------------------------------------------------------- utils
// conference names as fans say them. The men's data has Torvik's codes ("B10", "Slnd") and the women's ESPN's
// ("BIG10", "LAND"); both become the same short names. Display only: the data and models keep their codes.
const CONF_NAME = { A10: "A-10", ATL10: "A-10", ASun: "ASUN", AE: "America East", AEAST: "America East", Amer: "American", B12: "Big 12", BIG12: "Big 12", BE: "Big East", BIGE: "Big East", BSKY: "Big Sky", BSky: "Big Sky", BSOU: "Big South", BSth: "Big South", B10: "Big Ten", BIG10: "Big Ten", BIGW: "Big West", BW: "Big West", CUSA: "C-USA", USA: "C-USA", COL: "CAA", HOR: "Horizon", Horz: "Horizon", IVY: "Ivy", METRO: "MAAC", MIDAM: "MAC", MWC: "Mountain West", MWEST: "Mountain West", NEAST: "NEC", PAC12: "Pac-12", pac12: "Pac-12", PAT: "Patriot", Pat: "Patriot", SC: "SoCon", SOUTH: "SoCon", LAND: "Southland", Slnd: "Southland", SUMM: "Summit", Sum: "Summit", BELT: "Sun Belt", SB: "Sun Belt" };
function confNames(d) {
  const fix = (o) => { if (o && CONF_NAME[o.conf]) o.conf = CONF_NAME[o.conf]; };
  if (d && typeof d === "object") {
    ["teams", "players"].forEach((k) => { if (Array.isArray(d[k])) d[k].forEach(fix); });
    if (d.conf && typeof d.conf === "object") for (const t in d.conf) d.conf[t] = CONF_NAME[d.conf[t]] || d.conf[t];
  }
  return d;
}
// Fetches a file. The page head asks for the first view's files before the modules load (window.EARLY, hoop2vec/site.py
// START_JS), and the first request for each takes that answer.
async function grab(url) {
  const early = window.EARLY && window.EARLY[url];
  if (early) delete window.EARLY[url];
  return (early && (await early)) || fetch(url, { cache: "no-cache" });
}
// A league's file, or the site's own when the name starts with a slash. One asked for twice while it loads is fetched once.
const loading = {};
async function load(name) {
  const r = await grab(name[0] === "/" ? name : `${BASE}data/${name}`);
  if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
  return (cache[name] = confNames(await r.json()));
}
async function get(name, optional = false) {
  if (name in cache) return cache[name];
  try {
    return await (loading[name] ||= load(name).finally(() => delete loading[name]));
  } catch (e) {
    if (!optional) throw e;
    if (/HTTP 404/.test(e.message)) cache[name] = null;   // there isn't one. After any other failure it's asked for again.
    return null;
  }
}
// ---------------------------------------------------------------- shared data
let TEAMS = {}, BY_ESPN = {}, RATINGS = null;
async function teams() {
  if (RATINGS) return TEAMS;
  RATINGS = await get("ratings.json");
  RATINGS.teams.forEach((t) => { TEAMS[t.team] = t; if (t.espn_id) BY_ESPN[t.espn_id] = t; });
  return TEAMS;
}
// loc: 1 = Team A at home, -1 = Team B at home, 0 = neutral. type: the Matchups page's game type (reg, ncaa, conf)
const labHref = (a, b, loc, type = "reg") => `${href("matchup")}?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}&site=${loc > 0 ? "a" : loc < 0 ? "b" : "neutral"}&type=${type}`;
let STYLE = null;
async function style() {
  if (STYLE) return STYLE;
  return (STYLE = await get("style.json", true));
}
async function identities(season) {
  const S = await get("seasons.json", true);
  const s = season || (S && S.current);
  if (!s) return null;
  const d = await get(`season_${s}.json`, true);
  if (d && !d.byId) d.byId = Object.fromEntries(d.teams.map((t) => [String(t.id), t]));
  return d;
}
// A team's styles: the scales where it's in the top or bottom 20 percent, up to two a side, strongest first, each
// [scale, 1 for the high end or 0 for the low one]. hoop2vec/style/names.py has the same rule, for ratings.json.
const STRONG = 0.3, MOST = 2, BALANCED = "Balanced";
const leans = (b, pct) => pct.map((p, i) => [i, p - 0.5]).filter(([i, d]) => STYLE.blocks[b].factors[i].clear !== false && Math.abs(d) >= STRONG).sort((x, y) => Math.abs(y[1]) - Math.abs(x[1])).slice(0, MOST).map(([i, d]) => [i, d > 0 ? 1 : 0]);
const styleWords = (b, xs) => (xs.length ? xs.map(([i, high]) => STYLE.blocks[b].factors[i][high ? "high" : "low"]) : [BALANCED]);
const inLine = (words) => words.map((w, i) => (i ? w[0].toLowerCase() + w.slice(1) : w)).join(", ");

// ---------------------------------------------------------------- players
const playerHref = (team, pid) => href("player", slugify(team), pid);
// A label from the injury report, like "Out (Hip)", in parts. A team's file also has the news behind it (inj_note) and when
// the player should be back (inj_ret). Some labels hold the news instead, and that gets split the same way.
function injury(p) {
  const s = String(p.status || ""), i = s.indexOf(" (");
  let part = i < 0 ? "" : s.slice(i + 2).replace(/\)$/, ""), note = p.inj_note || "";
  if (part.length > 30) { note = note || part; const m = /\(([^()]{1,30})\)/.exec(part); part = m ? m[1] : ""; }
  const kind = (i < 0 ? s : s.slice(0, i)).toLowerCase().replaceAll("-", " ");
  return { kind, part: part.toLowerCase(), note, back: p.inj_ret || "", maybe: !/^out/.test(kind) };
}
const injuryText = (p) => { const x = injury(p); return `${x.kind[0].toUpperCase()}${x.kind.slice(1)}${x.part ? `, ${x.part}` : ""}`; };

export { grab, get, TEAMS, BY_ESPN, RATINGS, teams, labHref, STYLE, style, identities, BALANCED, leans, styleWords, inLine, playerHref, injury, injuryText };
