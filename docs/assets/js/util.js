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
// the ball, from the <template id="art-*"> in every page (brand.py)
const art = (k, cls = "") => { const t = document.getElementById("art-" + k); return t ? (cls ? t.innerHTML.replace(/class="art [^"]*/, `$& ${cls}`) : t.innerHTML) : ""; };
// Game times in the visitor's own time zone (Eastern, Detroit, when the browser doesn't say). A format takes far longer to
// make than to use, and a list of games needs hundreds of dates, so each one is made once.
const TZ = (() => { try { const z = Intl.DateTimeFormat().resolvedOptions().timeZone; Intl.DateTimeFormat("en-US", { timeZone: z }); return z || "America/Detroit"; } catch (e) { return "America/Detroit"; } })();
const formats = {}, format = (opts, lang) => (formats[JSON.stringify([opts, lang])] ||= new Intl.DateTimeFormat(lang, { ...opts, timeZone: TZ }));
const inTZ = (d, opts) => (isNaN(d) ? "" : format(opts).format(d));
const timeFmt = (iso) => { const d = new Date(iso); return iso && !isNaN(d) ? inTZ(d, { hour: "numeric", minute: "2-digit", timeZoneName: "short" }) : ""; };
const dayKey = (d) => { const p = {}; format({ year: "numeric", month: "2-digit", day: "2-digit" }, "en-US").formatToParts(d).forEach((x) => (p[x.type] = x.value)); return `${p.year}-${p.month}-${p.day}`; };
const boardDay = () => dayKey(new Date(Date.now() - 4 * 3600e3));  // "today" on the Games page rolls over at 4 a.m., so late finals stay up overnight
const erf = (x) => { const t = 1 / (1 + 0.3275911 * Math.abs(x)); const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x); return x >= 0 ? y : -y; };
const Phi = (z) => 0.5 * (1 + erf(z / Math.SQRT2));
function pctRank(values, v) {
  if (!isNum(v)) return null;
  let below = 0;
  for (const x of values) if (x < v) below++;
  return below / Math.max(values.length - 1, 1);
}
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

export { $, $$, esc, isNum, fmt, etTime, sgn, pct, ord, slugify, art, inTZ, timeFmt, dayKey, boardDay, Phi, pctRank,
  clamp };
