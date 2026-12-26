// Home, which both sites share: the best game of the day, three more, and the top five in every league. Each site's
// home.js hands it one league's games. The top fives come from home.json, which the build writes for all of them.

import { $, esc, inTZ, dayKey, boardDay } from "../js/util.js";
import { app, href } from "../js/league.js";
import { SB, sbTick } from "../js/scoreboard.js";
import { logo, teamVars, css } from "./colors.js";
import { pull } from "./board.js";
import { ICON, say, curly, signed, slab, feature, gameList, fitNames, fitSides } from "./parts.js";
import { named } from "./shell.js";

const at = (g) => { const t = Date.parse(g.start); return isNaN(t) ? Infinity : t; };
const day = (g) => (at(g) === Infinity ? String(g.raw.date || "9999").slice(0, 10) : dayKey(new Date(at(g))));
// "Today 8:00 PM", "Sun 1:00 PM", "Jan 10 1:00 PM"
function when(g) {
  if (at(g) === Infinity) return "Time not set";
  const d = new Date(at(g)), key = day(g), today = boardDay(), word = (opts) => inTZ(d, opts, "toLocaleDateString");
  const name = key === today ? "Today" : key === dayKey(new Date(Date.parse(`${today}T12:00:00Z`) + 864e5)) ? "Tomorrow" : d - Date.now() < 6 * 864e5 ? word({ weekday: "short" }) : word({ month: "short", day: "numeric" });
  return `${name} ${inTZ(d, { hour: "numeric", minute: "2-digit" })}`;
}
// The first day with a game left, its best game first. The days after it fill in when it has fewer than four.
function front(games) {
  const left = games.filter((g) => g.state === "in" || (g.state === "pre" && at(g) > Date.now() - 5 * 3600e3));   // a game that never started is off
  left.sort((x, y) => (day(x) < day(y) ? -1 : day(x) > day(y) ? 1 : pull(x) - pull(y)));
  const best = left.find((g) => g.href);
  return { best, more: left.filter((g) => g !== best).slice(0, 3).sort((x, y) => at(x) - at(y)) };
}

// title: the words at the top. games(): the league's games in the shape parts.js lists, as of now. columns and line(g):
// as on the Games page. record(t): a team's record. tip: what Power means.
async function homePage({ title, games, columns, line, record, tip }) {
  const d = await fetch("/home.json", { cache: "no-cache" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const now = () => {
    const { best, more } = front(games()), label = (g) => (g.state === "in" ? `<span class="on-air">Live</span>` : esc(when(g)));
    return best ? `${feature(best, best.state === "in" ? esc(best.clock) : esc(when(best)), line(best)[1])}
      <div class="trio">${more.map((g) => gameList(columns, [[label(g), [g]]])).join("")}</div>
      <a class="then" href="${href("games")}">All games${ICON.right}</a>` : "";
  };
  const five = ({ league, top }) => `<section class="sec"><div class="hd"><h2><a href="/${league}/">${esc(named(league))}${ICON.right}</a></h2><span${say(tip)}>Power</span></div>
    <table class="tbl plain five"><colgroup><col><col><col></colgroup><tbody>${top.map((t, i) => `<tr data-row="${esc(t.slug)}" style="${css(teamVars(t))}"><td class="k">${t.rank}</td>
      <td class="l"><a class="who" href="/${league}/team/${esc(t.slug)}/">${logo(t)}<span class="nm">${esc(curly(t.team))}</span><small>${record(t)}</small></a></td><td class="sl">${slab(signed(t.power), t.power / top[0].power, i)}</td></tr>`).join("")}</tbody></table></section>`;
  let shown = "";
  const news = () => { const next = now(), el = $(".now", app); if (!el || next === shown) return; document.documentElement.classList.add("still"); shown = next; el.innerHTML = next; fitNames(); fitSides(); };
  SB.subs.add(news);
  if (Date.now() - SB.at > 25000) sbTick();
  return {
    html: () => `<h1 class="lede">${esc(title)}</h1><div class="now">${(shown = now())}</div><div class="fives">${d ? d.leagues.map(five).join("") : ""}</div>`,
    after() { fitNames(); },
    leave() { SB.subs.delete(news); },
  };
}

export { homePage };
