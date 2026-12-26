// The top 25 (/<league>/top25/): the best college teams on one phone screen, made for a screenshot. Both sites share
// it. It's a page of its own, outside the app, and always light. ui.css divides the screen between the 25 rows.

import { $, $$, esc, isNum } from "../js/util.js";
import { logo, teamVars, css } from "./colors.js";
import { curly, signed, slab, fitNames } from "./parts.js";

const main = $("#t25"), mark = $(".brand-logo", main), name = $(".stamp span", main).textContent;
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

const r = await fetch("../data/ratings.json", { cache: "no-cache" }).then((x) => (x.ok ? x.json() : null)).catch(() => null);
if (r) {
  const top = r.teams.slice().sort((a, b) => a.rank - b.rank).slice(0, 25), from = day(r.updated);
  const row = (t, i) => `<li style="${css(teamVars(t))}"><i>${t.rank}</i><a class="who" href="../team/${esc(t.slug)}/">${logo(t)}<span class="nm">${esc(curly(t.team))}</span>${moved(t)}</a>
    <span>${record(t)}</span>${slab(signed(t.power), t.power / top[0].power, i)}</li>`;
  main.innerHTML = `<header><a class="home" href="../" aria-label="Teams"></a><p><b>${esc(curly(name))}</b>${from}</p></header>
    <div class="t25-h"><h1>Top 25</h1><span>W-L</span><span>Power</span></div><ol>${top.map(row).join("")}</ol>`;
  $(".home", main).append(mark);
  main.dataset.view = "top25";
  $$('meta[name="theme-color"]').forEach((m) => (m.content = "#ffffff"));
  const fit = () => fitNames($$(".who", main));
  fit();
  addEventListener("resize", fit);
  document.fonts.ready.then(fit);
}
