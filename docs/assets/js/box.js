// A game's box score, as both sites draw it: each team's players in tables that sort, with the team's totals under them.
// Each site's boxscore.js reads its feed and hands over the tables.

import { $, esc } from "./util.js";
import { logo } from "./colors.js";
import { curly, words } from "./parts.js";
import { table, settle, sortBy } from "./table.js";
import { room, wide } from "./shell.js";

const GAP = 56;   // between two teams side by side
// a player's name, for matching two lists that spell it differently: "Kevin Coleman Jr." and "Kevin Coleman"
const plain = (name) => String(name || "").toLowerCase().replace(/\s+(?:jr|sr|ii|iii|iv|v)\.?$/, "").replace(/[^a-z]/g, "");

// site: { tables(G, part): [{ kind: tables of one kind sort together, team, title, rows: [{ id, name, href, and the numbers }],
//   cols, main, total: the team's own row, out: who didn't play }], parts: [[value, label]] when there's more than one set of
//   them, twoUp: they're narrow enough for the teams to go side by side on a computer }
function boxScore(site, params) {
  const parts = site.parts || [["", ""]], asked = params.get("part") || "", S = { part: parts.some(([v]) => v === asked) ? asked : "", sorts: {} };
  // how each kind of table is sorted, in the address: "rush.epa_catch.long-", with a minus when it's turned around
  for (const x of (params.get("sort") || "").split("_")) { const m = /^(\w+)\.(\w*)(-?)$/.exec(x); if (m) S.sorts[m[1]] = { sort: m[2], flip: !!m[3] }; }
  const state = (kind) => (S.sorts[kind] ||= { sort: "", flip: false });
  let mains = {};
  const html = (G) => {
    const all = site.tables(G, S.part), two = site.twoUp && wide.matches && room() >= 860;
    mains = Object.fromEntries(all.map((x) => [x.kind, x.main]));
    const one = (x) => {
      const same = all.filter((y) => y.kind === x.kind), rows = same.flatMap((y) => y.rows);   // both teams' columns line up, and what stands out does among both
      const drawn = table({ id: `${x.team.id}-${x.kind}`, kind: x.kind, rows: x.rows, all: rows, sized: [...same.map((y) => y.total).filter(Boolean), ...rows], cols: x.cols, main: x.main, state: state(x.kind),
        first: x.title ? `<b>${esc(x.title)}</b>` : "", foot: x.total, plain: true, slim: two, have: two ? (room() - GAP) / 2 : room(), who: (r) => ({ id: `${x.kind}-${r.id}`, href: r.href, team: x.team, name: r.name, bare: true }) });
      return `${drawn}${x.out && x.out.length ? `<p class="acc">Didn’t play: ${x.out.map((n) => esc(curly(n))).join(", ")}</p>` : ""}`;
    };
    const team = (t) => { const mine = all.filter((x) => x.team === t); return mine.length ? `<section class="sec"><h2>${logo(t)}${esc(t.nick)}</h2>${mine.map(one).join("")}</section>` : ""; };
    const body = [G.away, G.home].map(team).join("");
    return `${site.parts ? `<div class="filters">${words("part", parts, S.part)}</div>` : ""}<div class="boxes${two ? " two" : ""}">${body || `<p class="none">No numbers yet.</p>`}</div>`;
  };
  return {
    html, after: () => { if ($(".boxes")) settle(); },
    choices: () => ({ part: S.part, sort: Object.entries(S.sorts).filter(([, s]) => s.sort || s.flip).map(([k, s]) => `${k}.${s.sort}${s.flip ? "-" : ""}`).join("_") }),
    set: { part(v) { S.part = v; return "fade"; }, sort(v) { const [kind, k] = v.split("."); sortBy(state(kind), k, mains[kind]); return "stay"; } },
  };
}

export { boxScore, plain };
