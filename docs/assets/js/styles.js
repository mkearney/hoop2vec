// Styles: this site's side of stylespage.js.

import { LG, IS_PRO, BLOCKS, seasonLabel, href } from "./league.js";
import { get, teams, BY_ESPN, STYLE, style, identities, BALANCED, leans } from "./data.js";
import * as page from "./stylespage.js";
import { maybe } from "./shell.js";

const FULL = { E: "East", W: "West" };
// both ends of every scale a team can be known for
const ends = (side) => STYLE.blocks[side].factors.flatMap((f, i) => (f.clear === false ? [] : [[i, 1], [i, 0]]));
const model = () => Object.fromEntries(BLOCKS.map(([side]) => [side, {
  scales: STYLE.blocks[side].factors.map((f) => ({ name: f.name, what: f.desc, low: f.low, high: f.high, parts: f.loadings.slice(0, 6).map((l) => [l.label, l.w]) })),
  styles: [...ends(side).map(([i, high]) => { const f = STYLE.blocks[side].factors[i]; return { name: high ? f.high : f.low, tags: [f.desc] }; }), { name: BALANCED, tags: ["Nothing in the top or bottom 20 percent."] }],
}]));
// where a team's styles are in that list, and how far out it is on each
const kinds = (side, pct) => {
  const xs = leans(side, pct), all = ends(side);
  return xs.length ? { style: xs.map(([i, high]) => all.findIndex(([j, h]) => j === i && h === high)), fit: xs.map(([i]) => Math.abs(pct[i] - 0.5)) } : { style: [all.length], fit: [0] };
};

async function open(params, guide) {
  const [seasons] = await Promise.all([get("seasons.json"), maybe("style.json").then(style), teams()]);
  if (!STYLE) return { title: "Styles", html: () => `<h1 class="sr">Styles</h1><p class="none">The style models for this league haven’t run yet.</p>` };
  let of = [];   // the season's teams
  const confs = () => [...new Set(of.map((t) => t.conf).filter(Boolean))].sort().map((c) => [c, FULL[c] || c]);
  return page.viewStyles({
    sides: BLOCKS.map(([side, name]) => [side, name]), model: model(), current: seasons.current, usual: IS_PRO ? "" : "top",
    seasons: seasons.seasons.slice().reverse().map((s) => [s, seasonLabel(s)]),
    groups: () => [...(IS_PRO ? [] : [["top", "Top 25"]]), ["", IS_PRO ? "All teams" : "All of Division I"], ...confs()],
    within: (t, group) => (group === "top" ? t.rank <= 25 : !group || t.conf === group),
    async load(season) {
      const d = await identities(season), now = season === seasons.current;
      // this season's ranks are the site's own, and an old season's come with its styles
      of = d.teams.map((c) => {
        const t = BY_ESPN[String(c.id)];
        return { id: c.id, t: t || c, name: c.short || c.name, href: t ? `${href("team", t.slug)}${now ? "" : `?season=${season}`}` : "", conf: now && t ? t.conf : c.conf, rank: now && t ? t.rank : c.rank,
          on: Object.fromEntries(Object.entries(c.blocks).map(([side, b]) => [side, { at: b.scores, ...kinds(side, b.pct) }])) };
      });
      return of;
    },
    how: `<p>A team’s styles are the scales where it’s in the top or bottom 20 percent, up to two a side. They leave out how good the team is.</p><p>Each scale is a mix of stats from the play-by-play, compared with ${IS_PRO ? `every ${LG} team` : "all of Division I"}. The weights go from −1 to 1. The further one is from zero, the more that stat counts, and a minus means less of it.</p>`,
  }, params, guide);
}
const viewStyles = (_, params) => open(params, false), viewGuide = (_, params) => open(params, true);

export { viewStyles, viewGuide };
