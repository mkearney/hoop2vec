// Method: one card per model, and the backtests.

import { esc, isNum, fmt, pct, art } from "./util.js";
import { app, IS_PRO } from "./league.js";
import { get } from "./data.js";

// ================================================================ METHOD
// One compact card per model (docs/<league>/data/models.json, built by hoop2vec/model_cards.py at every deploy).
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const day = (iso) => { if (!iso) return ""; const [y, m, d] = String(iso).slice(0, 10).split("-").map(Number); return `${MONTHS[m - 1]} ${d}, ${y}`; };
let VERSIONING = "", TESTING = "";   // hover text, from models.json
// Every card: Purpose, Performance, Method, Inputs, Limitations, then the metadata (version, last run, history).
const KIND = { oos: "Out-of-sample", partial: "Partly out-of-sample", insample: "In-sample only", none: "No out-of-sample test" };

function perfBlock(p) {
  const kind = KIND[p.kind] ? p.kind : "none", ev = p.eval, st = p.stale;
  const groups = (p.groups || []).map((g) => `<div class="mc-tg"><div class="mc-tg-h">${esc(g.g)}</div><div class="mc-tiles">${g.tiles.map((t) => `<div title="${esc(t.h || "")}"><b>${esc(t.v)}</b><span>${esc(t.k)}</span></div>`).join("")}</div></div>`).join("");
  const note = (x) => `<p class="mc-note">${esc(x)}</p>`;
  const how = ev ? `<p class="mc-eval">${[ev.method, ev.period, ev.n].filter(Boolean).map(esc).join(" · ")}${ev.run ? ` · run ${day(ev.run)}` : ""}</p>` : "";
  const stale = st ? `<p class="mc-note mc-stale">Run before ${st.name ? `${esc(st.name)} ` : ""}v${esc(st.v)} (${day(st.date)}).</p>` : "";
  const b = p.bench, rows = (b && b.rows) || [];
  const bench = rows.length ? `<div class="mc-sub"><div class="mc-sub-h">Benchmarks${b.metric ? ` <span>· ${esc(b.metric)}</span>` : ""}</div>${rows.map((r) => `<p class="mc-note">${esc(r.k)}: <b>${esc(r.v)}</b>${r.ours ? `, ours <b>${esc(r.ours)}</b>` : ""}${r.x ? ` <span class="faint">(${esc(r.x)})</span>` : ""}</p>`).join("")}</div>` : "";
  const live = (p.live || []).length ? `<div class="mc-sub"><div class="mc-sub-h">Live tracking</div>${p.live.map(note).join("")}</div>` : "";
  return `<section class="mc-perf ${kind}">
        <div class="mc-perf-h"><span class="mc-lab">Performance</span><span class="mc-kind" title="${esc(TESTING)}">${KIND[kind]}</span></div>
        ${groups ? `<div class="mc-groups">${groups}</div>` : ""}${how}${p.text ? note(p.text) : ""}${(p.also || []).map(note).join("")}${stale}${bench}${live}
      </section>`;
}

function modelCard(m) {
  const tr = m.trained || {};
  const row = (k, v) => (v ? `<dt>${k}</dt><dd>${esc(v)}</dd>` : "");
  return `<article class="card mc" id="model-${esc(m.id)}">
      <header class="mc-head"><h3>${esc(m.name)}</h3><span class="mc-ver" title="${esc(`Released ${day(m.released)}. ${VERSIONING}`)}">v${esc(m.version)}</span></header>
      <dl class="mc-dl">${row("Purpose", m.purpose)}</dl>
      ${perfBlock(m.perf || {})}
      <dl class="mc-dl">${row("Method", m.method)}${row("Inputs", m.inputs)}${row("Limitations", m.limits)}</dl>
      <footer class="mc-foot">
        <span>${tr.date ? `${esc(tr.label || "Last trained")}: <b>${day(tr.date)}</b>${tr.cadence ? ` · ${esc(tr.cadence)}` : ""}` : esc((tr.cadence || "").replace(/^./, (x) => x.toUpperCase()))}</span>
        <details class="mc-log"><summary>Version history (${(m.changelog || []).length})</summary>
          <ol>${(m.changelog || []).map((c) => `<li><b>v${esc(c.v)}</b> <span class="faint">${day(c.date)}</span> ${esc(c.note)}</li>`).join("")}</ol></details>
      </footer>
    </article>`;
}

function backtestTables(bt) {
  if (!bt || !bt.models || !bt.subsets) return "";
  const keys = bt.models.map((m) => m.key);
  const label = Object.fromEntries(bt.models.map((m) => [m.key, m.label]));
  const short = Object.fromEntries(bt.models.map((m) => [m.key, m.short || m.label]));
  const bench = { market: "<i>Betting line (benchmark)</i>", torvik: "<i>Outside rating pre-game odds (benchmark)</i>" };
  const table = (sub, title) => {
    const r = bt.subsets[sub]; if (!r) return "";
    const ks = keys.filter((k) => r[k]).concat(["market", "torvik"].filter((k) => r[k]));
    const best = Math.min(...ks.filter((k) => !bench[k]).map((k) => r[k].log_loss));
    return `<h3 class="mc-bt-h">${title}</h3><div class="tbl-wrap"><table><thead><tr><th class="l nosort">Model</th><th class="nosort">Games</th><th class="nosort">Log loss ↓</th><th class="nosort">Brier ↓</th><th class="nosort">Picked ↑</th><th class="nosort">RMSE ↓</th></tr></thead><tbody>
        ${ks.map((k) => `<tr><td class="l">${bench[k] || esc(label[k])}${k === bt.final ? ` <span class="pill acc">live</span>` : ""}</td><td class="num">${r[k].n.toLocaleString()}</td><td class="num ${r[k].log_loss === best ? "best" : ""}">${fmt(r[k].log_loss, 4)}</td><td class="num">${fmt(r[k].brier, 4)}</td><td class="num">${pct(r[k].accuracy, 1)}</td><td class="num">${isNum(r[k].rmse) ? fmt(r[k].rmse, 2) : "–"}</td></tr>`).join("")}
        </tbody></table></div>`;
  };
  const ps = IS_PRO ? [] : bt.per_season || [];
  const psKeys = keys.filter((k) => ps.some((s) => s[k] != null));
  const perSeason = ps.length ? `<h3 class="mc-bt-h">NCAA tournament log loss by season</h3><div class="tbl-wrap"><table><thead><tr><th class="l nosort">Season</th><th class="nosort">Games</th>${psKeys.map((k) => `<th class="nosort" title="${esc(label[k])}">${esc(short[k])}</th>`).join("")}</tr></thead><tbody>
      ${ps.map((s) => { const m = Math.min(...psKeys.map((k) => s[k]).filter(isNum)); return `<tr><td class="l">${s.season}</td><td class="num">${s.n}</td>${psKeys.map((k) => `<td class="num ${s[k] === m ? "best" : ""}">${fmt(s[k], 3)}</td>`).join("")}</tr>`; }).join("")}</tbody></table></div>` : "";
  return `<details class="card mc-bt"><summary>Full backtest tables: every rating and model, seasons ${bt.seasons[0]}–${bt.seasons[1]}</summary>
      <p class="note">Season-ahead: each season predicted by models trained only on earlier seasons. The same games are scored for every model. Betting lines${bt.subsets.torvik_games ? " and an outside rating system's stored odds" : ""} are benchmarks, never inputs. Older consensus lines are soft; single-sportsbook lines are sharp.</p>
      ${table("all", IS_PRO ? "All games" : "All D-I games")}${table("holdout", "The two most recent seasons")}${table("ncaa", IS_PRO ? "Playoff games" : "NCAA tournament games")}
      ${table("torvik_games", "Games with an outside pre-game probability")}${table("book_line_games", "Games with a sportsbook line")}${table("consensus_line_games", "Games with a consensus line")}${perSeason}
    </details>`;
}

async function viewMethod(_, params) {
  const [mc, bt] = await Promise.all([get("models.json", true), get("backtest.json", true)]);
  VERSIONING = (mc && mc.versioning) || ""; TESTING = (mc && mc.testing) || "";
  const groups = mc && mc.models ? mc.groups.map((g, i) => `<section class="mc-group"><h2>${esc(g)}</h2>
        <div class="mc-grid">${mc.models.filter((m) => m.group === g).map(modelCard).join("")}</div>${i === 0 ? backtestTables(bt) : ""}</section>`).join("")
    : `<div class="card"><p class="muted">The model cards for this league haven't been published yet.</p></div>`;
  app.innerHTML = `<div class="page-head"><div><h1>Method</h1></div>${art("mark")}</div>
      ${groups}`;
  // /mens/method/?card=<id> opens the page at that model's card, clear of the sticky header
  const el = params && params.get("card") && document.getElementById(`model-${params.get("card")}`);
  if (el) requestAnimationFrame(() => { const bar = document.querySelector(".topbar"); window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - (bar && getComputedStyle(bar).position === "sticky" ? bar.offsetHeight : 0) - 12); });
}

export { viewMethod };
