// Styles: this site's side of stylespage.js.

import { LG, IS_PRO, BLOCKS, seasonLabel, href } from "../js/league.js";
import { get, teams, BY_ESPN, STYLE, style, identities } from "../js/data.js";
import * as page from "./stylespage.js";
import { maybe } from "./shell.js";

const FULL = { E: "East", W: "West" };
const model = () => Object.fromEntries(BLOCKS.map(([side]) => [side, {
  scales: STYLE.blocks[side].factors.map((f) => ({ name: f.name, what: f.desc, low: f.low, high: f.high, parts: f.loadings.slice(0, 6).map((l) => [l.label, l.w]) })),
  styles: STYLE.blocks[side].archetypes.map((a) => ({ name: a.name, what: a.desc, tags: a.signature, before: a.history })),
}]));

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
          on: Object.fromEntries(Object.entries(c.blocks).map(([side, b]) => [side, { at: b.scores, style: b.primary, fit: b.members[b.primary] }])) };
      });
      return of;
    },
    how: `<p>Each scale is a mix of stats from the play-by-play, compared with ${IS_PRO ? `every ${LG} team` : "all of Division I"}. The weights go from −1 to 1. The further one is from zero, the more that stat counts, and a minus means less of it.</p>`,
  }, params, guide);
}
const viewStyles = (_, params) => open(params, false), viewGuide = (_, params) => open(params, true);

export { viewStyles, viewGuide };
