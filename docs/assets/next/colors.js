// Team logos and team colors for the light or dark theme.

import { esc } from "../js/util.js";

const isDark = () => { const t = document.documentElement.dataset.theme; return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; };

// ---------------------------------------------------------------- logos
// The site's own small copies (docs/logos), 64 pixels for rows and 160 for bigger spots, with a dark-background version
// for a dark page. A logo the site doesn't have loads the original.
const LOGO_URL = /^https:\/\/a\.espncdn\.com\/i\/teamlogos\/([a-z]+)\/500\/([\w-]+)\.png$/;
const logoSrc = (u, big, dark) => { const m = LOGO_URL.exec(u); return m ? `/logos/${m[1]}/${m[2]}${big ? "-lg" : ""}${dark ? "-dark" : ""}.webp` : u; };
const LOGO_ERR = `onerror="this.removeAttribute('srcset');if(this.src!==this.dataset.logo){this.src=this.dataset.logo}else{this.style.visibility='hidden'}"`;
// a logo on the page's own background
const logo = (t, cls = "") => (t && t.logo ? `<img class="logo ${cls}" src="${esc(logoSrc(t.logo, false, isDark()))}" data-logo="${esc(t.logo)}" alt="" loading="lazy" ${LOGO_ERR}>` : `<span class="logo ${cls}"></span>`);
// a logo on a field of team color: always the light-page version, cut out like a sticker with a thin white edge.
// size "xl" is the big one on a team's page, sharp enough only as the original
const badge = (t, size = "") => (t && t.logo ? `<img class="badge ${size}" src="${esc(logoSrc(t.logo, true, false))}"${size === "xl" ? ` srcset="${esc(logoSrc(t.logo, true, false))} 160w, ${esc(t.logo)} 500w" sizes="(min-width: 900px) 220px, 112px"` : ""} data-logo="${esc(t.logo)}" alt="" ${LOGO_ERR}>` : "");

// ---------------------------------------------------------------- team colors
// Each team has a main color and an alternate. Pages draw with versions of them that show up on the current background
// and that words can be read on: the hue stays, and the lightness moves as little as it has to. In a game the two teams
// also need colors that look different. When their main colors clash, one team switches to its alternate, the visitor
// first. If no pair works, a team gets a lighter or darker shade of its color, or gray. The light theme decides who
// switches, and the dark theme keeps that when it can.
const lin = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const gam = (c) => (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);
const ok = (h) => (h && /^#?[0-9a-f]{6}$/i.test(h) ? h.replace("#", "").toLowerCase() : null);
const rgbOf = (h) => [0, 2, 4].map((i) => lin(parseInt(h.slice(i, i + 2), 16) / 255));
const toLab = ([r, g, b]) => {   // linear sRGB -> OKLab
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
};
const toRgb = ([L, a, b]) => {   // OKLab -> linear sRGB
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
};
const lum = ([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
const ratio = (y1, y2) => (Math.max(y1, y2) + 0.05) / (Math.min(y1, y2) + 0.05);
const hex = (rgb) => "#" + rgb.map((v) => Math.round(gam(Math.min(1, Math.max(0, v))) * 255).toString(16).padStart(2, "0")).join("");
// the color at lightness L with lab's hue, its chroma cut until it fits in sRGB
const at = (lab, L) => {
  for (let k = 1; ; k *= 0.92) {
    const rgb = toRgb([L, lab[1] * k, lab[2] * k]);
    if (k < 0.01 || rgb.every((v) => v > -1e-4 && v < 1.0001)) return rgb;
  }
};
const dist = (x, y) => Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2]);
const PAGE = { light: lum(rgbOf("ffffff")), dark: lum(rgbOf("000000")) };
// the closest color to rgb (same hue) with at least min contrast against the page: darker on a light page, lighter on a
// dark one. dL: how far the lightness had to move.
const fit = (rgb, dark, min) => {
  const bg = dark ? PAGE.dark : PAGE.light, lab = toLab(rgb);
  if (ratio(lum(rgb), bg) >= min) return { rgb, lab, dL: 0 };
  let lo = lab[0], hi = dark ? 1 : 0;   // lo fails, hi passes
  for (let i = 0; i < 24; i++) { const mid = (lo + hi) / 2; if (ratio(lum(at(lab, mid)), bg) >= min) hi = mid; else lo = mid; }
  const out = at(lab, hi);
  return { rgb: out, lab: toLab(out), dL: Math.abs(hi - lab[0]) };
};
// white, silver and gray say little about a team: they lose to a real color unless that color needs a big change
const bland = (lab) => (Math.hypot(lab[1], lab[2]) < 0.04 ? (lab[0] > 0.85 ? 2 : 0.35) : 0);
// one team's choices: its main color, its alternate, each fit to the page, with a cost (lower is better)
const options = (hexes, dark, min, altCost) => {
  const [m, a] = hexes.map(ok), out = [];
  [m, a].forEach((h, i) => { if (h && !out.some((o) => o.src === h)) { const f = fit(rgbOf(h), dark, min); out.push({ ...f, src: h, cost: 2 * f.dL + (i && m ? altCost : 0) + bland(toLab(rgbOf(h))) }); } });
  return out;
};
// lighter and darker shades of a team's first choice, then gray: what a team falls back on when both of its colors
// clash with the other team's
const shades = (c, dark, min, extra) => [
  ...[-0.2, 0.2, -0.3, 0.3].map((d) => ({ ...fit(at(c.lab, Math.min(0.97, Math.max(0.03, c.lab[0] + d))), dark, min), src: `${c.src}${d}`, cost: 1.8 + 2 * Math.abs(d) + extra })),
  { ...fit(rgbOf(dark ? "9a9a94" : "6b6a65"), dark, min), src: "gray", cost: 3 + extra },
];
const GAP = 0.2;    // OKLab distance below which two colors read as the same
const pick2 = (ha, hb, home, dark, min) => {
  const side = (h, isHome) => {
    const xs = options(h, dark, min, isHome ? 1 : 0.5);
    return xs.length ? [...xs, ...shades(xs[0], dark, min, isHome ? 0.4 : 0)] : shades({ lab: toLab(rgbOf("6b6a65")), src: "none" }, dark, min, 0).slice(-1);
  };
  const lit = dark ? pick2(ha, hb, home, false, min) : null, keep = (x, i) => (lit && x.src === lit[i].src ? 0.8 : 0);
  let top = null;
  for (const x of side(ha, home !== "b")) for (const y of side(hb, home === "b")) {
    const d = dist(x.lab, y.lab), cost = x.cost + y.cost - keep(x, 0) - keep(y, 1) + (d < GAP ? 10 + 40 * (GAP - d) : 0);
    if (!top || cost < top.cost) top = { a: x, b: y, cost };
  }
  return [top.a, top.b];
};
const pick1 = (h, dark, min) => { const xs = options(h, dark, min, 0.6); return xs.length ? xs.reduce((m, x) => (x.cost < m.cost ? x : m)) : fit(rgbOf(dark ? "9a9a94" : "6b6a65"), dark, min); };
// A color with words on it. White words where a small darkening gets them to 4.5:1, near-black words otherwise. Orange
// to yellow keeps its color and takes black words sooner: a darker orange reads as red or brown.
const fill = (rgb) => {
  const w = ratio(lum(rgb), 1);
  if (w >= 4.5) return { rgb, on: "#fff" };
  const [, x, y] = toLab(rgb), hue = Math.atan2(y, x) * 180 / Math.PI, gold = hue > 33 && hue < 115 && Math.hypot(x, y) > 0.1;
  if (w >= 3.9 || (w >= 3 && !gold)) return { rgb: fit(rgb, false, 4.62).rgb, on: "#fff" };
  return { rgb, on: "#101113" };
};

// ---------------------------------------------------------------- what the pages use: CSS variables for a style attribute
// The least contrast with the page: a big field only has to show its edge, a small slab needs more, the thin trails on a
// court or a field strip need more than that, and a line in a chart needs the most.
const FIELD = 1.15, SLAB = 1.6, TRAIL = 2.4, LINE = 3;
const memo = new Map();
const once = (k, f) => { if (!memo.has(k)) memo.set(k, f()); return memo.get(k); };
const hexes = (t) => (t ? [t.color, t.alt_color] : []);
const vars = (pre, rgb) => { const f = fill(rgb); return { [`--${pre}`]: hex(f.rgb), [`--${pre}-on`]: f.on }; };
// one team: --tc for the fill and --tc-on for words on it
const teamVars = (t, min = SLAB) => { const h = hexes(t), dark = isDark(); return once(`1${dark}${min}${h}`, () => vars("tc", pick1(h, dark, min).rgb)); };
// two teams in a game: --ta, --ta-on, --tb, --tb-on. home: "a", "b", or "" on a neutral site
const gameVars = (a, b, home = "", min = FIELD) => {
  const ha = hexes(a), hb = hexes(b), dark = isDark();
  return once(`2${dark}${min}${ha}|${hb}|${home}`, () => { const [x, y] = pick2(ha, hb, home, dark, min); return { ...vars("ta", x.rgb), ...vars("tb", y.rgb) }; });
};
// the same two colors for the trails on strips: the hues stay, and the lightness moves until they stand out
const trailVars = (a, b, home = "") => { const c = gameVars(a, b, home); return gameVars({ color: c["--ta"] }, { color: c["--tb"] }, home, TRAIL); };
// a team's own two colors side by side, for its page
const bannerVars = (t) => {
  const [m, a] = hexes(t).map(ok), show = (h) => fit(rgbOf(h), isDark(), FIELD).rgb;
  return { ...vars("ta", show(m || a || "6b6a65")), ...vars("tb", show(m && a && a !== m ? a : "808080")) };
};
const css = (o) => Object.entries(o).map(([k, v]) => `${k}:${v}`).join(";");

export { isDark, logo, badge, teamVars, gameVars, trailVars, bannerVars, css, TRAIL, LINE };
