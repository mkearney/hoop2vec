// The top 25 (/<league>/top25/): the best college teams on one phone screen, made for a screenshot. Both sites share
// it. It's a page of its own, outside the app, and always light. style.css divides the screen between the 25 rows.

import { $, $$, esc, isNum } from "./util.js";
import { logo } from "./colors.js";
import { curly, signed, fitNames } from "./parts.js";

const main = $("#t25");
// "2026-12-13 04:14 UTC" is Dec 12, 2026 in Eastern time, which the site goes by
const day = (s) => {
  const d = new Date(`${String(s).slice(0, 16).replace(" ", "T")}Z`);
  return isNaN(d) ? "" : d.toLocaleDateString("en-US", { timeZone: "America/Detroit", month: "short", day: "numeric", year: "numeric" });
};
const record = (t) => (isNum(t.wins) ? [t.wins, t.losses] : [t.w, t.l, ...(t.t ? [t.t] : [])]).join("–");
const moved = (t) => {
  const by = isNum(t.rank_prev) ? t.rank_prev - t.rank : 0;
  return by ? `<em class="${by > 0 ? "up" : "dn"}">${by > 0 ? "▲" : "▼"}${Math.abs(by)}</em>` : "";
};

const r = await Object.values(window.EARLY)[0].then((x) => (x && x.ok ? x.json() : null)).catch(() => null);   // the ratings, which the page head asked for (site.py)
if (r) {
  const top = r.teams.slice().sort((a, b) => a.rank - b.rank).slice(0, 25);
  const row = (t) => `<li><i>${t.rank}</i><a class="who" href="../team/${esc(t.slug)}/">${logo(t)}<span class="nm">${esc(curly(t.team))}</span>${moved(t)}</a>
    <span>${record(t)}</span><b>${signed(t.power)}</b></li>`;
  $("ol", main).innerHTML = top.map(row).join("");
  $("header span", main).textContent = day(r.updated);
  const fit = () => fitNames($$(".who", main));
  fit();
  addEventListener("resize", fit);
  document.fonts.ready.then(fit);
}
main.dataset.view = "top25";
