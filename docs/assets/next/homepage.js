// Home, which both sites share: the best game of the day, three more, and the top five in every league. Each site's
// home.js hands it one league's games. The top fives come from home.json, which the build writes for all of them.

import { $, esc, inTZ, dayKey, boardDay } from "../js/util.js";
import { LEAGUE, app, href } from "../js/league.js";
import { SB, sbTick } from "../js/scoreboard.js";
import { logo, teamVars, css } from "./colors.js";
import { pull } from "./board.js";
import { ICON, say, curly, signed, slab, gameList, fitNames } from "./parts.js";
import { named } from "./shell.js";

const at = (g) => { const t = Date.parse(g.start); return isNaN(t) ? Infinity : t; };
const day = (g) => (at(g) === Infinity ? String(g.raw.date || "9999").slice(0, 10) : dayKey(new Date(at(g))));
// "today", "tomorrow", "Sunday", "Jan 10"
function date(g) {
  const d = new Date(`${day(g)}T12:00:00Z`), today = Date.parse(`${boardDay()}T12:00:00Z`), away = Math.round((d - today) / 864e5);
  return away <= 0 ? "today" : away === 1 ? "tomorrow" : d.toLocaleDateString("en-US", { timeZone: "UTC", ...(away < 7 ? { weekday: "long" } : { month: "short", day: "numeric" }) });
}
const time = (g) => (at(g) === Infinity ? "Time not set" : inTZ(new Date(at(g)), { hour: "numeric", minute: "2-digit" }));
// The four best games on the first day that has one left, in the order they start. The days after it fill in when it has
// fewer.
function front(games) {
  const left = games.filter((g) => g.state === "in" || (g.state === "pre" && at(g) > Date.now() - 5 * 3600e3));   // a game that never started is off
  left.sort((x, y) => (day(x) < day(y) ? -1 : day(x) > day(y) ? 1 : pull(x) - pull(y)));
  return left.slice(0, 4).sort((x, y) => (y.state === "in") - (x.state === "in") || at(x) - at(y));
}

// title: what the page is, for a screen reader. games(): the league's games in the shape parts.js lists, as of now.
// columns: as on the Games page. record(t): a team's record. tip: what Power means.
async function homePage({ title, games, columns, record, tip }) {
  const d = await fetch("/home.json", { cache: "no-cache" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  // the day goes in the heading when it's the same for every game, and beside each time when it isn't
  const now = () => {
    const best = front(games()), groups = new Map(), one = new Set(best.map(day)).size === 1, cap = (s) => s[0].toUpperCase() + s.slice(1);
    for (const g of best) { const label = g.state === "in" ? `<span class="on-air">Live</span>` : esc(one ? time(g) : `${cap(date(g))} ${time(g)}`); if (!groups.has(label)) groups.set(label, []); groups.get(label).push(g); }
    return groups.size ? `<div class="hd"><h2><a href="${href("games")}">${esc(`${named(LEAGUE)} games${one ? ` ${date(best[0])}` : ""}`)}${ICON.right}</a></h2></div>${gameList(columns, [...groups])}` : "";
  };
  const five = ({ league, top }) => `<section class="sec"><div class="hd"><h2><a href="/${league}/">${esc(named(league))}${ICON.right}</a></h2><span${say(tip)}>Power</span></div>
    <table class="tbl plain five"><colgroup><col><col><col></colgroup><tbody>${top.map((t) => `<tr data-row="${esc(t.slug)}" style="${css(teamVars(t))}"><td class="k">${t.rank}</td>
      <td class="l"><a class="who" href="/${league}/team/${esc(t.slug)}/">${logo(t)}<span class="nm">${esc(curly(t.team))}</span><small>${record(t)}</small></a></td><td class="sl">${slab(signed(t.power), t.power / top[0].power)}</td></tr>`).join("")}</tbody></table></section>`;
  let shown = "";
  const news = () => { const next = now(), el = $(".now", app); if (!el || next === shown) return; shown = next; el.innerHTML = next; fitNames(); };
  SB.subs.add(news);
  if (Date.now() - SB.at > 25000) sbTick();
  return {
    html: () => `<h1 class="sr">${esc(title)}</h1><div class="front"><div class="now">${(shown = now())}</div><div class="fives">${d ? d.leagues.map(five).join("") : ""}</div></div>`,
    after() { fitNames(); },
    leave() { SB.subs.delete(news); },
  };
}

export { homePage };
