// The basketball box score: what its columns are, and each player's numbers from the feed. box.js draws it.

import { isNum } from "./util.js";
import { LEAGUE, PDEF } from "./league.js";
import { get, playerHref } from "./data.js";
import { col } from "./table.js";
import { plain } from "./box.js";
import { plusMinus } from "./floor.js";

const n = (k, label, tip, up = 0, more = {}) => col(k, label, 0, up, tip, more);
// made and attempted, sorted by how many went in
const shots = (k, label, tip) => n(`${k}m`, label, tip, 0, { show: (r) => `${r[`${k}m`]}–${r[`${k}a`]}` });
const COLS = [n("pts", "Pts", "Points.", 1), n("min", "Min", "Minutes played."), n("reb", "Reb", "Rebounds.", 1), n("ast", "Ast", "Assists: passes that led straight to a basket.", 1),
  shots("fg", "FG", "Field goals made and attempted."), shots("tp", "3P", "Three-pointers made and attempted."), shots("ft", "FT", "Free throws made and attempted."),
  n("stl", "Stl", "Steals.", 1), n("blk", "Blk", "Blocks.", 1), n("to", "TO", "Turnovers."), n("pf", "PF", "Personal fouls."),
  n("pm", "+/−", "Plus-minus: how much the team outscored the other one by with the player on the floor.", 1, { sign: true }),
  n("ts", "TS%", PDEF.ts, 1), n("usg", "Usage", PDEF.usg), n("orb", "OR", "Offensive rebounds.", 1), n("drb", "DR", "Defensive rebounds.", 1)];

const FEED = { min: "minutes", pts: "points", reb: "rebounds", ast: "assists", stl: "steals", blk: "blocks", to: "turnovers", pf: "fouls", pm: "plusMinus", orb: "offensiveRebounds", drb: "defensiveRebounds" };
const PAIRS = { fg: "fieldGoalsMade-fieldGoalsAttempted", tp: "threePointFieldGoalsMade-threePointFieldGoalsAttempted", ft: "freeThrowsMade-freeThrowsAttempted" };
function read(keys, stats) {
  const v = Object.fromEntries(keys.map((k, i) => [k, stats[i]])), r = {}, num = (s) => (/\d/.test(s ?? "") ? parseFloat(s) : null);
  for (const [k, name] of Object.entries(FEED)) r[k] = num(v[name]);
  for (const [k, name] of Object.entries(PAIRS)) [r[`${k}m`], r[`${k}a`]] = String(v[name] || "").split("-").map((s) => num(s) || 0);
  r.shots = r.fga + 0.44 * r.fta;   // free throws come in pairs, threes, and ones, so 0.44 of them ends a play
  r.ts = r.shots ? (50 * r.pts) / r.shots : null;
  r.plays = r.shots + (r.to || 0);
  return r;
}

// Who has a page on the site, and its address. The men's data has ids of its own, so those go by name.
let pages = null;
const load = async () => {
  const d = await get("players.json", true), byName = LEAGUE === "mens";
  pages = new Map((d ? d.players : []).filter((p) => p.pid).map((p) => [byName ? `${p.team}|${plain(p.name)}` : String(p.pid), playerHref(p.team, p.pid)]));
};
const pageOf = (t, who) => (pages && t.site && pages.get(LEAGUE === "mens" ? `${t.site.team}|${plain(who.displayName)}` : String(who.id))) || "";

function tables(G) {
  const teams = (G.box.players || []).map((b) => ({ t: G.T[String((b.team || {}).id)], s: (b.statistics || [])[0] })).filter(({ t, s }) => t && s && s.keys);
  const out = teams.map(({ t, s }) => {
    const all = (s.athletes || []).filter((a) => a.athlete), rows = all.filter((a) => a.stats && a.stats.length).map((a) => ({ id: String(a.athlete.id), name: a.athlete.displayName || a.athlete.shortName || "", href: pageOf(t, a.athlete), starter: !!a.starter, ...read(s.keys, a.stats) }))
      .filter((r) => r.starter || r.min || r.pts || r.plays || r.reb || r.ast || r.pf);
    const total = (s.totals || []).length ? read(s.keys, s.totals) : null, floor = rows.reduce((x, r) => x + (r.min || 0), 0) / 5;   // floor: the minutes there were to play
    if (total) { total.pm = null; for (const r of rows) r.usg = r.min && total.plays ? (100 * r.plays * floor) / (r.min * total.plays) : null; }
    const played = new Set(rows.map((r) => r.id));
    return { kind: "all", team: t, rows, main: "pts", total, out: G.state === "post" ? all.filter((a) => !played.has(String(a.athlete.id))).map((a) => a.athlete.displayName) : [] };
  }).filter((x) => x.rows.length);
  // college feeds have no plus-minus
  if (out.length === 2 && !out.some((x) => x.rows.some((r) => isNum(r.pm)))) {
    const who = new Map(out.flatMap((x) => x.rows.map((r) => [r.id, { team: x.team.id, min: r.min || 0, starter: r.starter }]))), pm = plusMinus(G.plays, who, G.home.id, G.away.id);
    if (pm) for (const x of out) for (const r of x.rows) r.pm = pm.get(r.id);
  }
  const some = out.some((x) => x.rows.some((r) => isNum(r.pm))), cols = COLS.filter((c) => c.k !== "pm" || some);
  return out.map((x) => ({ ...x, cols }));
}

const box = { tables, load };
export { box };
