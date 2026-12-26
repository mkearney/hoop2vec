// Method: a card for every model, a tab for each kind, and the full backtests behind them. Both sites share this page. The
// cards come from docs/<league>/data/models.json, which each site's model_cards.py builds at every deploy, and each site's
// method.js says which backtest tables to show.

import { $, esc, isNum, fmt, sgn, pct, slugify } from "../js/util.js";
import { app } from "../js/league.js";
import { get } from "../js/data.js";
import { tabs, nums, say, curly, fold } from "./parts.js";
import { facts, slides } from "./profile.js";
import { keep, wide } from "./shell.js";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const day = (iso) => { if (!iso) return ""; const [y, m, d] = String(iso).slice(0, 10).split("-").map(Number); return `${MONTHS[m - 1]} ${d}, ${y}`; };

// ---------------------------------------------------------------- one model
// Every card has the same five parts, in the same order: Purpose, Performance, Method, Inputs, Limitations.
const PLAIN = new Set(["Probability", "Classification", "Regression", "Ranking"]);   // kinds of number that their names already give away
const KIND = { oos: "Out-of-sample", partial: "Partly out-of-sample", insample: "In-sample only", none: "No out-of-sample test" };
const part = (name, inner, aside = "") => (inner || aside ? `<div><dt>${name}${aside}</dt><dd>${inner}</dd></div>` : "");
const says = (name, text) => part(name, text ? `<p>${esc(curly(text))}</p>` : "");
function performance(p, testing) {
  const ev = p.eval, b = p.bench, st = p.stale, small = (x) => `<p class="small">${esc(curly(x))}</p>`;
  const tiles = (p.groups || []).flatMap((g) => g.tiles.map((t) => [t.k, esc(t.v), PLAIN.has(g.g) ? "" : esc(g.g.toLowerCase()), curly(t.h || "")]));
  const next = (r) => { const more = [r.ours && `ours ${esc(r.ours)}`, r.x && esc(r.x)].filter(Boolean).join(", "), long = r.v.length > 12; return [curly(r.k), `${esc(curly(r.v))}${long && more ? `<small class="under">${more}</small>` : ""}`, long ? "" : more]; };
  const inner = `${tiles.length ? nums(tiles) : ""}
    ${ev ? small([ev.method, ev.period, ev.n, ev.run && `run ${day(ev.run)}`].filter(Boolean).join(", ")) : ""}${p.text ? small(p.text) : ""}${(p.also || []).map(small).join("")}
    ${st ? small(`Run before ${st.name ? `${st.name} ` : ""}version ${st.v} came out (${day(st.date)}).`) : ""}
    ${b && b.rows && b.rows.length ? `<h3>Benchmarks${b.metric ? `, by ${esc(b.metric[0].toLowerCase() + b.metric.slice(1))}` : ""}</h3>${facts(b.rows.map(next))}` : ""}
    ${(p.live || []).length ? `<h3>Live</h3>${p.live.map(small).join("")}` : ""}`;
  return part("Performance", inner.trim(), `<span${say(testing)}>${KIND[p.kind] || KIND.none}</span>`);
}
function card(m, { versioning, testing }) {
  const tr = m.trained || {}, log = m.changelog || [];
  const ran = tr.date ? `${tr.label || "Last trained"} ${day(tr.date)}${tr.cadence ? `, ${tr.cadence}` : ""}` : (tr.cadence || "").replace(/^./, (x) => x.toUpperCase());
  return `<article class="model" id="model-${esc(m.id)}">
    <div><header class="hd"><h2>${esc(curly(m.name))}</h2><span${say(`Released ${day(m.released)}. ${versioning}`)}>Version ${esc(m.version)}</span></header>
      <dl>${says("Purpose", m.purpose)}${performance(m.perf || {}, testing)}</dl></div>
    <div><dl>${says("Method", m.method)}${says("Inputs", m.inputs)}${says("Limitations", m.limits)}</dl>
      ${ran ? `<p class="acc">${esc(curly(ran))}.</p>` : ""}
      ${fold(`Version history (${log.length})`, `<ol>${log.map((c) => `<li><b>${esc(c.v)}</b> <small>${day(c.date)}</small> ${esc(curly(c.note))}</li>`).join("")}</ol>`)}</div>
  </article>`;
}

// ---------------------------------------------------------------- the backtests
// A table that slides under a thumb when it doesn't fit, with its first column in place. rows: cells, the first one words.
const grid = (names, rows) => `<div class="slide"><table class="tbl plain sheet ledger"><thead><tr>${names.map(([x, tip], i) => `<th scope="col"${i ? "" : ` class="l"`}><span${say(tip)}>${esc(x)}</span></th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((x, i) => `<td${i ? "" : ` class="l"`}>${x}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
// bt: backtest.json. show: { why: what the numbers are, tables: [[subset, title, note]], bench: { key: name } for rows that
// aren't our models, apart: true to show each model's gap to the linear one, seasons: [title, rows, keys, extra columns] }
function backtests(bt, { why, tables, bench = {}, apart = false, seasons }) {
  if (!bt || !bt.models || !bt.subsets) return "";
  const names = new Map(bt.models.map((m) => [m.key, [m.short || m.label, m.label]])), big = wide.matches;
  const table = ([sub, title, note]) => {
    const r = bt.subsets[sub]; if (!r) return "";
    const ours = [...names.keys()].filter((k) => r[k] && !bench[k]), keys = [...ours, ...Object.keys(bench).filter((k) => r[k])], best = Math.min(...ours.map((k) => r[k].log_loss));
    const cols = [["Model"], ["Games"], ["Log loss", "A grade for the chances themselves. Lower is better."], ["Brier", "Squared error of the chances. Lower is better."], ["Picked", "Share of games the favorite won."], ["RMSE", "The size of a typical miss on the margin, in points. Lower is better."],
      ...(apart ? [["Against the linear model", "Log loss minus the linear model’s, with a 95 percent interval. Below zero is better."]] : [])];
    return `<section><h3>${esc(title)}</h3>${grid(cols, keys.map((k) => { const x = r[k], v = x.vs_ref, [short, long] = names.get(k) || []; return [`<b${say(bench[k] ? "" : long)}>${esc(curly(bench[k] || (big && !apart ? long : short)))}</b>${k === bt.final ? ` <small>in use</small>` : ""}`,
      x.n.toLocaleString(), x.log_loss === best ? `<b>${fmt(x.log_loss, 4)}</b>` : fmt(x.log_loss, 4), fmt(x.brier, 4), pct(x.accuracy, 1), isNum(x.rmse) ? fmt(x.rmse, 2) : "–", ...(apart ? [v ? `${sgn(v.delta, 4)} <small>(${sgn(v.lo, 4)} to ${sgn(v.hi, 4)})</small>` : ""] : [])]; }))}${note ? `<p>${esc(note)}</p>` : ""}</section>`;
  };
  const bySeason = () => {
    const [title, rows, keys, extra = []] = seasons;
    return rows && rows.length ? `<section><h3>${esc(title)}</h3>${grid([["Season"], ["Games"], ...keys.map((k) => names.get(k) || [k]), ...extra.map(([x, , tip]) => [x, tip])], rows.map((s) => { const best = Math.min(...keys.map((k) => s[k]).filter(isNum)); return [`<b>${s.season}</b>`, s.n.toLocaleString(), ...keys.map((k) => (s[k] === best ? `<b>${fmt(s[k], 3)}</b>` : fmt(s[k], 3))), ...extra.map(([, f]) => f(s))]; }))}</section>` : "";
  };
  return fold(`Every backtest, seasons ${bt.seasons[0]} to ${bt.seasons[1]}`, `<p>${esc(why)}</p>${tables.map(table).join("")}${seasons ? bySeason() : ""}`);
}

// ---------------------------------------------------------------- the page
// /<league>/method/?card=<id> opens at that model
async function viewMethod(params, show) {
  const [mc, bt] = await Promise.all([get("models.json", true), get("backtest.json", true)]);
  if (!mc || !mc.models) return { title: "Method", html: () => `${tabs("part", [["", "Method"]], "")}<p class="none">The model cards for this league haven’t come out yet.</p>` };
  const parts = mc.groups.map((g) => [slugify(g), g]), asked = mc.models.find((m) => m.id === params.get("card"));
  let cur = asked ? slugify(asked.group) : parts.some(([k]) => k === params.get("part")) ? params.get("part") : parts[0][0], jump = asked && asked.id;
  const html = () => `<h1 class="sr">Method</h1>${tabs("part", parts, cur)}
    ${mc.models.filter((m) => slugify(m.group) === cur).map((m) => card(m, { versioning: mc.versioning || "", testing: mc.testing || "" })).join("")}
    ${cur === parts[0][0] ? `<div class="tests">${backtests(bt, show(bt))}</div>` : ""}`;
  const after = () => {
    slides();
    const el = jump && $(`#model-${CSS.escape(jump)}`, app);
    jump = "";
    if (el) requestAnimationFrame(() => el.scrollIntoView());   // after the shell has gone to the top of the page
  };
  return { title: "Method", html, after, set: { part(v) { cur = v; keep({ part: v === parts[0][0] ? "" : v }); return "fade"; } } };
}

export { viewMethod };
