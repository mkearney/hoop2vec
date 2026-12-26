// Loading the league's data files, and the team data most pages need.

import { esc, sgn, slugify } from "./util.js";
import { cache, BLOCKS, BASE, href } from "./league.js";
import { logo } from "./colors.js";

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
// A file asked for twice while it loads is fetched once. The page head starts the first view's files before the modules
// load (window.EARLY, hoop2vec/site.py early_data), and the first get() of each takes that response.
const loading = {};
async function load(name) {
  const early = window.EARLY && window.EARLY[name];
  if (early) delete window.EARLY[name];
  const r = (early && (await early)) || (await fetch(`${BASE}data/${name}`, { cache: "no-cache" }));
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
const locWord = (l) => (l > 0 ? "vs" : l < 0 ? "@" : "N");
// ---------------------------------------------------------------- shared data
let TEAMS = {}, BY_ESPN = {}, RATINGS = null;
async function teams() {
  if (RATINGS) return TEAMS;
  RATINGS = await get("ratings.json");
  RATINGS.teams.forEach((t) => { TEAMS[t.team] = t; if (t.espn_id) BY_ESPN[t.espn_id] = t; });
  return TEAMS;
}
// availability vs usual participation, in points per game: negative = injuries/absences, positive = players back
const availChip = (t) => Math.abs(t.injury_pts || 0) < 0.1 ? `<span class="pill">usual lineup</span>`
  : t.injury_pts < 0 ? `<span class="pill bad" title="Players out vs their usual participation">✚ injuries ${sgn(t.injury_pts)} pts</span>`
    : `<span class="pill good" title="Players back who missed earlier games">↑ returning ${sgn(t.injury_pts)} pts</span>`;
const teamLink = (name, t = TEAMS[name]) => `<a href="${href("team", slugify(name))}" class="teamcell" title="${esc(name)}">${logo(t)}<span class="nm">${esc(name)}</span></a>`;
// the Matchups page's symbol, a flask: on every link into Matchups, so a win chance with a flask reads as "open in Matchups"
const LAB_ICON = `<svg class="lab-ico" viewBox="0 0 16 16" aria-hidden="true"><path class="liq" d="M4.4 9.4h7.2l1.5 2.9a1.1 1.1 0 0 1-1 1.6H3.9a1.1 1.1 0 0 1-1-1.6z"/><path d="M5.8 1.9h4.4M6.7 1.9v4.2l-3.9 6.3a1.1 1.1 0 0 0 1 1.6h8.4a1.1 1.1 0 0 0 1-1.6L9.3 6.1V1.9"/></svg>`;
// loc: 1 = Team A at home, -1 = Team B at home, 0 = neutral. type: the Matchups page's game type (reg, ncaa, conf)
const labHref = (a, b, loc, type = "reg") => `${href("matchup")}?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}&site=${loc > 0 ? "a" : loc < 0 ? "b" : "neutral"}&type=${type}`;
let STYLE = null;
async function style() {
  if (STYLE) return STYLE;
  STYLE = await get("style.json", true);
  if (STYLE) BLOCKS.forEach(([b]) => STYLE.blocks[b].archetypes.forEach((a, i) => (a.idx = i)));
  return STYLE;
}
async function identities(season) {
  const S = await get("seasons.json", true);
  const s = season || (S && S.current);
  if (!s) return null;
  const d = await get(`season_${s}.json`, true);
  if (d && !d.byId) d.byId = Object.fromEntries(d.teams.map((t) => [String(t.id), t]));
  return d;
}
const arch = (b, i) => (STYLE && i !== null && i !== undefined ? STYLE.blocks[b].archetypes[i] : null);

export { get, locWord, TEAMS, BY_ESPN, RATINGS, teams, availChip, teamLink, LAB_ICON, labHref, STYLE, style,
  identities, arch };
