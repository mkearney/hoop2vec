// Team logos and team colors, redrawn for the light or dark theme.

import { esc } from "./util.js";

// team logos: the site's own small copies (docs/logos, hoop2vec/logos.py), 64 pixels or 160 for the big ones ("lg"),
// in the dark-background version when the page is dark (navy and black logos vanish otherwise). A logo the site
// doesn't have loads ESPN's original. relogo() swaps every logo on the page when the theme changes, and redoes the
// team colors (below).
const isDark = () => { const t = document.documentElement.dataset.theme; return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; };
const LOGO_URL = /^https:\/\/a\.espncdn\.com\/i\/teamlogos\/([a-z]+)\/500\/([\w-]+)\.png$/;
const logoSrc = (u, big) => { const m = LOGO_URL.exec(u); return m ? `/logos/${m[1]}/${m[2]}${big ? "-lg" : ""}${isDark() ? "-dark" : ""}.webp` : u; };
const LOGO_ERR = `onerror="if(this.src!==this.dataset.logo){this.src=this.dataset.logo}else{this.style.visibility='hidden'}"`;
const logo = (t, cls = "") => (t && t.logo ? `<img class="logo ${cls}" src="${esc(logoSrc(t.logo, /\blg\b/.test(cls)))}" data-logo="${esc(t.logo)}" alt="" loading="lazy" ${LOGO_ERR}>` : `<span class="logo ${cls}"></span>`);
const relogo = () => { document.querySelectorAll("img[data-logo]").forEach((i) => { i.style.visibility = ""; i.src = logoSrc(i.dataset.logo, i.classList.contains("lg")); }); tintAll(); };
// ---------------------------------------------------------------- team colors
// Each team has a main color and an alternate. Pages draw with versions of them that read on the current background:
// the hue stays, and the lightness moves until the color stands out from the page (2.4:1 contrast for bars and
// lines, 4.5:1 for text). In a game, the two teams also need colors that look different. When their main colors
// clash, one team switches to its alternate, the visitor first. If no pair works, a team gets a lighter or darker
// shade of its color, or gray. The light theme decides who switches, and the dark theme keeps that when it can.
// Markup carries the colors in data-tc: "main alt" for one team, "main alt|main alt|home" for two (home: 1, 2 or
// empty). A watcher sets the CSS variables when the markup lands, and again when the theme changes: --tc, --tc-ink
// and --tc-on for one team; --ta, --ta-ink, --ta-on and --tb, --tb-ink, --tb-on for two. -ink is for text on the
// page, -on for text on a fill of that color.
const TC = (() => {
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
  const Y = ([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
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
  const FILL = 2.4;   // contrast a bar or line needs against the page (text gets 4.5)
  const BG = { light: rgbOf("fcfcfb"), dark: rgbOf("1a1a19") };
  // the closest color to rgb (same hue) with at least min contrast against the page: darker on a light page, lighter
  // on a dark one. dL: how far the lightness had to move.
  const fit = (rgb, dark, min) => {
    const bg = Y(dark ? BG.dark : BG.light), lab = toLab(rgb);
    if (ratio(Y(rgb), bg) >= min) return { rgb, lab, dL: 0 };
    let lo = lab[0], hi = dark ? 1 : 0;   // lo fails, hi passes
    for (let i = 0; i < 24; i++) { const mid = (lo + hi) / 2; if (ratio(Y(at(lab, mid)), bg) >= min) hi = mid; else lo = mid; }
    const out = at(lab, hi);
    return { rgb: out, lab: toLab(out), dL: Math.abs(hi - lab[0]) };
  };
  // white, silver and gray say little about a team: they lose to a real color unless that color needs a big change
  const bland = (lab) => (Math.hypot(lab[1], lab[2]) < 0.04 ? (lab[0] > 0.85 ? 2 : 0.35) : 0);
  // one team's choices: its main color, its alternate, each fit to the page, with a cost (lower is better)
  const options = (spec, dark, altCost) => {
    const [m, a] = String(spec || "").split(/\s+/).map(ok);
    const out = [];
    [m, a].forEach((h, i) => { if (h && !out.some((o) => o.src === h)) { const f = fit(rgbOf(h), dark, FILL); out.push({ ...f, src: h, cost: 2 * f.dL + (i && m ? altCost : 0) + bland(toLab(rgbOf(h))) }); } });
    return out;
  };
  // lighter and darker shades of a team's first choice, then gray: what a team falls back on when both of its colors
  // clash with the other team's
  const shades = (c, dark, extra) => [
    ...[-0.2, 0.2, -0.3, 0.3].map((d) => ({ ...fit(at(c.lab, Math.min(0.97, Math.max(0.03, c.lab[0] + d))), dark, FILL), src: `${c.src}${d}`, cost: 1.8 + 2 * Math.abs(d) + extra })),
    { ...fit(rgbOf(dark ? "9a9a94" : "6b6a65"), dark, FILL), src: "gray", cost: 3 + extra },
  ];
  const GAP = 0.2;    // OKLab distance below which two colors read as the same
  // The light theme decides which team switches; the dark theme keeps those picks unless they clash there.
  const pair = (sa, sb, home, dark) => {
    const side = (s, isHome) => {
      const xs = options(s, dark, isHome ? 1 : 0.5);
      return xs.length ? [...xs, ...shades(xs[0], dark, isHome ? 0.4 : 0)] : shades({ lab: toLab(rgbOf("6b6a65")), src: "none" }, dark, 0).slice(-1);
    };
    const lit = dark ? pair(sa, sb, home, false) : null, keep = (x, i) => (lit && x.src === lit[i].src ? 0.8 : 0);
    let top = null;
    for (const x of side(sa, home !== "2")) for (const y of side(sb, home === "2")) {
      const d = dist(x.lab, y.lab), cost = x.cost + y.cost - keep(x, 0) - keep(y, 1) + (d < GAP ? 10 + 40 * (GAP - d) : 0);
      if (!top || cost < top.cost) top = { a: x, b: y, cost };
    }
    return [top.a, top.b];
  };
  const one = (s, dark) => { const xs = options(s, dark, 0.6); return xs.length ? xs.reduce((m, x) => (x.cost < m.cost ? x : m)) : null; };
  const vars = (pre, c, dark) => {
    if (!c) return {};
    const ink = fit(c.rgb, dark, 4.5), y = Y(c.rgb);
    return { [`--${pre}`]: hex(c.rgb), [`--${pre}-ink`]: hex(ink.rgb), [`--${pre}-on`]: ratio(y, 1) >= ratio(y, Y(rgbOf("111111"))) ? "#fff" : "#111" };
  };
  const memo = new Map();
  const css = (spec, dark) => {
    const k = (dark ? "d" : "l") + spec;
    if (!memo.has(k)) {
      const p = spec.split("|");
      memo.set(k, p.length > 1 ? (([a, b]) => ({ ...vars("ta", a, dark), ...vars("tb", b, dark) }))(pair(p[0], p[1], p[2] || "", dark)) : vars("tc", one(p[0], dark), dark));
    }
    return memo.get(k);
  };
  return { css };
})();
const TC_VARS = ["ta", "tb", "tc"].flatMap((k) => [`--${k}`, `--${k}-ink`, `--${k}-on`]);
const tint = (el) => { const v = TC.css(el.dataset.tc || "", isDark()); TC_VARS.forEach((k) => (v[k] ? el.style.setProperty(k, v[k]) : el.style.removeProperty(k))); };
const tintAll = (el = document) => el.querySelectorAll("[data-tc]").forEach(tint);
new MutationObserver((ms) => ms.forEach((m) => {
  if (m.type === "attributes") tint(m.target);
  else m.addedNodes.forEach((n) => { if (n.nodeType === 1) { if (n.dataset.tc !== undefined) tint(n); tintAll(n); } });
})).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["data-tc"] });
// a team's colors as data-tc wants them, and a game's: the first team, the second, and which is at home ("1", "2", "")
const tcOf = (t) => (t ? `${t.color || ""} ${t.alt_color || ""}`.trim() : "");
const tcPair = (a, b, home = "") => `${tcOf(a)}|${tcOf(b)}|${home}`;

export { logo, relogo, tcOf, tcPair };
