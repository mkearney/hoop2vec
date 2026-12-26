// Small helpers shared by every page: DOM shortcuts, number and time formats, and a little math.

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isNum = (v) => v !== null && v !== undefined && !Number.isNaN(v);
const fmt = (v, d = 1) => (isNum(v) ? Number(v).toFixed(d) : "–");
// update times are stored in UTC ("2026-12-02 01:10 UTC"); readers see Eastern time (Detroit): "Dec 1, 8:10 PM ET"
const etTime = (s) => {
  const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})/.exec(s || "");
  if (!m) return s || "";
  const t = new Date(Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5]));
  return t.toLocaleString("en-US", { timeZone: "America/Detroit", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) + " ET";
};
// how long ago, for the meta beside a page title: "40 min ago", "3h ago", "2d ago", then the date
const ago = (s) => {
  const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})/.exec(s || "");
  if (!m) return s || "";
  const t = Date.UTC(+m[1], m[2] - 1, +m[3], +m[4], +m[5]), min = Math.max(0, Math.round((Date.now() - t) / 60000));
  if (min < 2) return "just now";
  if (min < 60) return `${min} min ago`;
  if (min < 1440) return `${Math.round(min / 60)}h ago`;
  if (min < 10080) return `${Math.round(min / 1440)}d ago`;
  return new Date(t).toLocaleDateString("en-US", { timeZone: "America/Detroit", month: "short", day: "numeric" });
};
// the small meta stack beside a page title: one short line each (season, count, freshness), the last can be an update time
const stamp = (lines, updated) => `<p class="stamp">${lines.filter(Boolean).map((l) => `<span>${l}</span>`).join("")}${
  updated ? `<span title="Updated ${esc(etTime(updated))}">Updated ${esc(ago(updated))}</span>` : ""}</p>`;
const sgn = (v, d = 1) => {
  if (!isNum(v)) return "–";
  const s = Math.abs(v).toFixed(d);
  return (!/[1-9]/.test(s) ? "" : v > 0 ? "+" : "−") + s;   // what rounds to zero has no sign
};
const pct = (p, d = 0) => {
  if (!isNum(p)) return "–";
  const lim = d === 0 ? 0.99 : 0.999;
  if (p > lim) return ">" + (100 * lim).toFixed(d) + "%";
  if (p < 1 - lim && p > 0) return "<" + (100 * (1 - lim)).toFixed(d) + "%";
  return (100 * p).toFixed(d) + "%";
};
const ord = (n) => { n = Math.round(n); const s = ["th", "st", "nd", "rd"], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); };
const slugify = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
// logo mark, ball, and spot art: <template id="art-*"> in the page shell (hoop2vec/brand.py), colored by theme tokens
const art = (k, cls = "") => { const t = document.getElementById("art-" + k); return t ? (cls ? t.innerHTML.replace(/class="art [^"]*/, `$& ${cls}`) : t.innerHTML) : ""; };
// game times in the visitor's own time zone (Eastern, Detroit, when the browser doesn't say)
const TZ = (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "America/Detroit"; } catch (e) { return "America/Detroit"; } })();
const inTZ = (d, opts, f = "toLocaleTimeString") => { try { return d[f](undefined, { ...opts, timeZone: TZ }); } catch (e) { return d[f](undefined, { ...opts, timeZone: "America/Detroit" }); } };
const timeFmt = (iso) => { const d = new Date(iso); return iso && !isNaN(d) ? inTZ(d, { hour: "numeric", minute: "2-digit", timeZoneName: "short" }) : ""; };
const dayKey = (d) => { const p = {}; new Intl.DateTimeFormat("en-US", { year: "numeric", month: "2-digit", day: "2-digit", timeZone: TZ }).formatToParts(d).forEach((x) => (p[x.type] = x.value)); return `${p.year}-${p.month}-${p.day}`; };
const gameDay = (x) => (x.start && !isNaN(new Date(x.start)) ? dayKey(new Date(x.start)) : x.date);  // local calendar day of tip-off
const boardDay = () => dayKey(new Date(Date.now() - 4 * 3600e3));  // "today" on the Games page rolls over at 4 a.m., so late finals stay up overnight
const erf = (x) => { const t = 1 / (1 + 0.3275911 * Math.abs(x)); const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x); return x >= 0 ? y : -y; };
const Phi = (z) => 0.5 * (1 + erf(z / Math.SQRT2));
function pctRank(values, v) {
  if (!isNum(v)) return null;
  let below = 0;
  for (const x of values) if (x < v) below++;
  return below / Math.max(values.length - 1, 1);
}
// diverging heat: blue = good, red = bad, transparent at the median
function heat(p, invert = false) {
  if (p === null || p === undefined) return "";
  if (invert) p = 1 - p;
  const a = Math.abs(p - 0.5) * 2;
  const col = p >= 0.5 ? "var(--heat-pos)" : "var(--heat-neg)";
  return `background: color-mix(in srgb, ${col} ${Math.round(a * 24)}%, transparent)`;
}
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

// ---------------------------------------------------------------- views that keep updating
// A live view (a game page, the Games board) hands over a function that stops its updates; route() calls it when the
// reader moves on.
let teardown = null;
const onLeave = (fn) => { teardown = fn; };
const leave = () => { if (teardown) { teardown(); teardown = null; } };
// opens another view without reloading the page. The entry it leaves keeps the scroll position for the back button;
// replace swaps the current entry instead (a view that sends the reader elsewhere).
const go = (url, replace = false) => {
  if (replace) history.replaceState(null, "", url);
  else {
    try { history.replaceState({ ...(history.state || {}), y: window.scrollY }, ""); } catch (e) { /* ignore */ }
    history.pushState(null, "", url);
  }
  window.dispatchEvent(new PopStateEvent("popstate"));
};

export { $, $$, esc, isNum, fmt, etTime, ago, stamp, sgn, pct, ord, slugify, art, inTZ, timeFmt, dayKey, gameDay, boardDay, Phi,
  pctRank, heat, clamp, onLeave, leave, go };
