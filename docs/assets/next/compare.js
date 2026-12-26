// Ratings Compared (men's): our Power next to other sites' ratings. Every team gets a line with a dot for each site and
// the ball for us, all on Power's scale (js/comparemodel.js), and then its rank on each site.

import { $, esc, ord, sgn, art } from "../js/util.js";
import { app, seasonLabel } from "../js/league.js";
import { RATINGS, teams } from "../js/data.js";
import { showTip, hideTip } from "../js/tooltip.js";
import { SHORT, build } from "../js/comparemodel.js";
import { title, pick, words } from "./parts.js";
import { keep, maybe, wide, roomy } from "./shell.js";
import { col, table, settle, sortBy, opened } from "./table.js";
import { teamRow, confPick, confAsked } from "./teams.js";

const TOPS = [["25", "Top 25"], ["100", "Top 100"], ["all", "All"]], BALL = art("dot", "");

async function viewCompare(args, params) {
  const [cmp] = await Promise.all([maybe("compare.json"), teams()]), name = "Ratings compared";
  if (!cmp || !cmp.sites || !cmp.sites.length) return { title: name, html: () => `${title(name)}<p class="none">Other sites’ ratings come in with the next daily update.</p>` };
  const { sites, rows } = build(cmp), others = sites.slice(1);
  const S = { top: TOPS.some((t) => t[0] === params.get("top")) ? params.get("top") : "25", conf: confAsked(params), site: others.some((s) => s.key === params.get("site")) ? params.get("site") : "", ...opened(params) };
  const shown = () => { const xs = rows.filter((r) => !S.conf || r.t.conf === S.conf); return S.top === "all" ? xs : xs.slice(0, Number(S.top)); };   // rows come in order of the average

  // the drawing: every row shares one scale, wide enough for the teams that are showing
  function drawing(list) {
    const least = Math.min(...list.map((r) => r.lo)), most = Math.max(...list.map((r) => r.hi)), room = Math.max(1, 0.05 * (most - least)), lo = least - room, hi = most + room;
    const width = Math.round(Math.max(76, wide.matches ? Math.max(160, Math.min(app.clientWidth - 870, 340)) : Math.min(app.clientWidth - 262, 300))), at = (v) => ((100 * (v - lo)) / (hi - lo)).toFixed(1);
    const step = [2, 5, 10, 20].find((s) => (hi - lo) / s <= width / 38) || 25, ticks = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
    const lines = ticks.map((v) => `<u style="left:${at(v)}%"></u>`).join("");
    const dot = (r, k, cls = "") => (r.by[k] ? `<i class="${cls}" style="left:${at(r.by[k].v)}%"></i>` : "");
    return { k: "line", label: "Every site", draw: (r) => `<span class="spots" data-team="${esc(r.t.team)}">${lines}<s style="left:${at(r.lo)}%;right:${(100 - at(r.hi)).toFixed(1)}%"></s>${others.filter((s) => s.key !== S.site).map((s) => dot(r, s.key)).join("")}<b style="left:${at(r.by.power.v)}%">${BALL}</b>${S.site ? dot(r, S.site, "on") : ""}</span>`,
      head: `<span class="spots">${ticks.filter((v) => at(v) > 5 && at(v) < 95).map((v) => `<em style="left:${at(v)}%">${v ? sgn(v, 0) : 0}</em>`).join("")}</span>`, width };
  }
  const cols = (list) => [drawing(list),
    ...sites.map((s) => col(s.key, roomy.matches ? s.name : SHORT[s.key] || s.name, 0, -1, `The rank on ${s.key === "power" ? "hoop2vec" : s.name}${s.top ? `, which only shows its top ${s.top}` : ""}. Darker when it’s at least 2 points higher on a team than the average.`, { val: (r) => (r.by[s.key] || {}).rank, best: (r) => r.by[s.key].v - r.avg >= 2 })),
    col("spread", "Spread", 1, 0, "The gap between the highest and lowest site, in points per 100 possessions."),
    col("avg", "Average", 1, 1, "The average of every site, ours included, on Power’s scale: points per 100 possessions better than an average team.", { sign: true })];

  const html = () => {
    const list = shown();
    return `${title(name)}<div class="filters">${words("top", TOPS, S.top)}${pick("site", [["", "Every site"], ...others.map((s) => [s.key, s.name])], S.site, "Site to point out")}</div>
      ${table({ id: "compare", all: rows, rows: list, cols: cols(list), main: "avg", state: S, first: confPick(S.conf), who: (r) => teamRow(r.t), rank: (r) => r.rank, least: 110 })}
      <p class="acc">The ball is us. Every site has its own scale, so we line them up by rank: each site’s best team sits where our best team does.</p>`;
  };
  function after() {
    settle();
    const box = $(".wt .body", app), by = Object.fromEntries(rows.map((r) => [r.t.team, r]));
    const tip = (r) => `<b>${esc(r.t.team)}</b>${sites.filter((s) => r.by[s.key]).map((s) => `<span>${esc(s.name)} ${sgn(r.by[s.key].v)}: ${ord(r.by[s.key].rank)}</span>`).join("")}<span>Average ${sgn(r.avg)}: ${ord(r.rank)}</span>`;
    const over = (e) => { const el = e.target.closest(".spots"); return el && by[el.dataset.team]; };
    box.onpointermove = (e) => { if (e.pointerType !== "mouse") return; const r = over(e); if (r) { e.stopPropagation(); showTip(tip(r), e); } else hideTip(); };
    box.onpointerleave = hideTip;
    box.onclick = (e) => { const r = e.pointerType !== "mouse" && over(e); if (r) { e.preventDefault(); showTip(tip(r), { clientX: e.clientX, clientY: e.clientY, pointerType: "touch" }); } };   // a tap on the rest of the row opens the team
  }
  const set = (f, how = "glide") => (v) => { f(v); S.drawn = 0; keep({ top: S.top === "25" ? "" : S.top, conf: S.conf, site: S.site, sort: S.sort, flip: S.flip }); return how; };
  return { title: `${name}, ${seasonLabel(RATINGS.season)}`, html, after, set: { top: set((v) => { S.top = v; }), conf: set((v) => { S.conf = v; }), site: set((v) => { S.site = v; }, ""), sort: set((k) => sortBy(S, k, "avg")) } };
}

export { viewCompare };
