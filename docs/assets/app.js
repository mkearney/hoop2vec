/* hoop2vec front end: one static SPA for ratings, players, prospects, team identities, the matchup lab, games, bracket and method.
   Shared by docs/mens/ and docs/womens/ (body[data-league]); each league's data lives in docs/<league>/data: meta, ratings, teams/<slug>, games, bracket, model + vectors (in-browser game model),
   style (style dictionary), season_<S> (identity cards), seasons, backtest, power_history. */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const app = $("#app");
  const tip = $("#tooltip");
  const cache = {};
  // league: the same app serves the men's and women's sites
  const LEAGUE = document.body.dataset.league || "mens";
  const IS_W = LEAGUE === "womens";                       // women's college
  const IS_PRO = LEAGUE === "nba" || LEAGUE === "wnba";   // pro leagues: playoffs instead of a bracket, no prospects
  const FEMALE = LEAGUE === "womens" || LEAGUE === "wnba";
  const ESPN_ONLY = LEAGUE !== "mens";                    // every stat from ESPN box scores (no Torvik)
  const LG = IS_PRO ? LEAGUE.toUpperCase() : "D-I";       // "an average D-I team" / "an average NBA team"
  const PRO = FEMALE ? "WNBA" : "NBA";
  const GAME_MIN = LEAGUE === "nba" ? 48 : 40;
  const RATE_SRC = ESPN_ONLY ? "box scores" : "season stats";
  // Column definitions, shown when you hover over or tap a column header (see "column headers" below). Plain language
  // on purpose: the Method page and the code have the details. Player columns are keyed by their players.json field.
  const PDEF = {
    value: `How well a player plays while on the floor. It's points per 100 possessions compared with an average ${LG} player, so 0 is average.`,
    impact: `How much a player has added to the team. It's how far the player's Value is above a typical backup's, times the share of the minutes played. Missed games count as zero.`,
    o: "The offense part of Value.", d: "The defense part of Value.",
    mpg: "Minutes per game, in games played.", ppg: "Points per game.", rpg: "Rebounds per game.", apg: "Assists per game.",
    spg: "Steals per game.", bpg: "Blocks per game.", tpg: "Turnovers per game.", tpm: "Threes made per game.", tpa: "Threes attempted per game.",
    usg: "Usage rate: the share of the team's plays that end with the player's shot, free throws, or turnover while on the floor.",
    ts: "True shooting percentage. It measures scoring efficiency and counts the extra point on threes and the points from free throws.",
    efg: "Effective field goal percentage. It's FG% with a made three counted as one and a half makes, since it's worth 50 percent more.",
    fg_pct: "Field goal percentage: the share of shots that go in. Free throws don't count.",
    tp_pct: "Three-point percentage.", ft_pct: "Free throw percentage.",
    ortg: "Offensive rating: points produced per 100 possessions the player ends.",
    ast_pct: "Assist rate: the share of teammates' baskets the player assisted while on the floor.",
    to_pct: "Turnover rate: the share of the player's plays that end in a turnover. Lower is better.",
    orb_pct: "Offensive rebound rate: the share of the team's misses the player grabs while on the floor.",
    drb_pct: "Defensive rebound rate: the share of opponents' misses the player grabs while on the floor.",
    stl_pct: "Steal rate: steals per 100 opponent possessions while on the floor.",
    blk_pct: "Block rate: the share of opponents' two-point shots the player blocks while on the floor.",
    avail: `Chance the player plays in the next game, from ${IS_W ? "recent missed games and hand-entered reports" : "injury reports and recent missed games"}.`,
    cls: IS_PRO ? "Years in the league. R is a rookie." : "Class: freshman, sophomore, junior, or senior.",
    ht: "Height.", pos: "Position.", role: "The player's role, from stats and height.",
    rec: "Recruiting score from 0 to 100, based on high school ranking. Higher is better.",
    g: "Games played.", gs: "Games started.",
    min_pct: `Percent of the available minutes played, counting missed games. 100 would be every minute of every game.`,
  };
  const TOPN = IS_PRO ? 8 : 25;
  const seasonLabel = (x) => (LEAGUE === "wnba" ? String(x) : `${x - 1}–${String(x).slice(2)}`);
  const ROUND_NAMES = ["Opening Round", "Round of 64", "Round of 32", "Sweet 16", "Elite 8", "Final Four", "Championship"];
  const BLOCKS = [["offense", "Offense", "of"], ["defense", "Defense", "df"], ["roster", "Personnel", "ro"]];

  // ---------------------------------------------------------------- utils
  // conference names as fans say them. The men's data has Torvik's codes ("B10", "Slnd") and the women's ESPN's
  // ("BIG10", "LAND"); both become the same short names. Display only: the data and models keep their codes.
  const CONF_NAME = { A10: "A-10", ATL10: "A-10", ASun: "ASUN", AE: "America East", AEAST: "America East", Amer: "American", B12: "Big 12", BIG12: "Big 12", BE: "Big East", BIGE: "Big East", BSKY: "Big Sky", BSky: "Big Sky", BSOU: "Big South", BSth: "Big South", B10: "Big Ten", BIG10: "Big Ten", BIGW: "Big West", BW: "Big West", CUSA: "C-USA", USA: "C-USA", COL: "CAA", HOR: "Horizon", Horz: "Horizon", IVY: "Ivy", METRO: "MAAC", MIDAM: "MAC", MWC: "Mountain West", MWEST: "Mountain West", NEAST: "NEC", PAC12: "Pac-12", pac12: "Pac-12", PAT: "Patriot", Pat: "Patriot", SC: "SoCon", SOUTH: "SoCon", LAND: "Southland", Slnd: "Southland", SUMM: "Summit", Sum: "Summit", BELT: "Sun Belt", SB: "Sun Belt" };
  function confNames(d) {
    const fix = (o) => { if (o && CONF_NAME[o.conf]) o.conf = CONF_NAME[o.conf]; };
    if (d && typeof d === "object") {
      ["teams", "players"].forEach((k) => { if (Array.isArray(d[k])) d[k].forEach(fix); });
      if (d.conf && typeof d.conf === "object") for (const t in d.conf) d.conf[t] = CONF_NAME[d.conf[t]] || d.conf[t];
    }
    return d;
  }
  async function get(name, optional = false) {
    if (name in cache) return cache[name];
    try {
      const r = await fetch(`data/${name}`, { cache: "no-cache" });
      if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
      return (cache[name] = confNames(await r.json()));
    } catch (e) {
      if (optional) return (cache[name] = null);
      throw e;
    }
  }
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
  const sgn = (v, d = 1) => (isNum(v) ? (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v).toFixed(d) : "–");
  const pct = (p, d = 0) => {
    if (!isNum(p)) return "–";
    const lim = d === 0 ? 0.99 : 0.999;
    if (p > lim) return ">" + (100 * lim).toFixed(d) + "%";
    if (p < 1 - lim && p > 0) return "<" + (100 * (1 - lim)).toFixed(d) + "%";
    return (100 * p).toFixed(d) + "%";
  };
  const ord = (n) => { n = Math.round(n); const s = ["th", "st", "nd", "rd"], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); };
  const slugify = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  // team logos: ESPN's dark-background version when the page is dark (navy and black logos vanish otherwise), and the
  // usual one if a dark version won't load. relogo() swaps every logo on the page when the theme changes, and redoes
  // the team colors (below).
  const isDark = () => { const t = document.documentElement.dataset.theme; return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; };
  const logoSrc = (u) => (isDark() ? u.replace(/(espncdn\.com\/i\/teamlogos\/[a-z]+)\/500\//, "$1/500-dark/") : u);
  const LOGO_ERR = `onerror="if(this.src!==this.dataset.logo){this.src=this.dataset.logo}else{this.style.visibility='hidden'}"`;
  const logo = (t, cls = "") => (t && t.logo ? `<img class="logo ${cls}" src="${esc(logoSrc(t.logo))}" data-logo="${esc(t.logo)}" alt="" loading="lazy" ${LOGO_ERR}>` : `<span class="logo ${cls}"></span>`);
  const relogo = () => { document.querySelectorAll("img[data-logo]").forEach((i) => { i.style.visibility = ""; i.src = logoSrc(i.dataset.logo); }); tintAll(); };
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
  // logo mark and spot art: <template id="art-*"> in the page shell (hoop2vec/brand.py), colored by theme tokens
  const art = (k, cls = "") => { const t = document.getElementById("art-" + k); return t ? (cls ? t.innerHTML.replace('class="art spot"', `class="art spot ${cls}"`) : t.innerHTML) : ""; };
  const locWord = (l) => (l > 0 ? "vs" : l < 0 ? "@" : "N");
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
  function showTip(html, ev) {
    tip.innerHTML = html; tip.classList.add("show");
    const w = tip.offsetWidth, h = tip.offsetHeight;
    if (ev.pointerType === "touch" || ev.pointerType === "pen") {
      // a finger covers the spot it touches, so center the tip above it, clear of the fingertip, and drop it below
      // only when there's no room on top
      const above = ev.clientY - h - 44;
      tip.style.left = clamp(ev.clientX - w / 2, 8, innerWidth - w - 8) + "px";
      tip.style.top = (above >= 8 ? above : Math.min(ev.clientY + 44, innerHeight - h - 8)) + "px";
      return;
    }
    tip.style.left = Math.min(ev.clientX + 14, innerWidth - w - 8) + "px";
    tip.style.top = Math.min(ev.clientY + 14, innerHeight - h - 8) + "px";
  }
  const hideTip = () => tip.classList.remove("show");

  // ---------------------------------------------------------------- column headers
  // Definitions: a header's title shows in a popover, on hover with a mouse and on tap with a finger (the tap still
  // sorts). The title moves to data-tip the first time, so the browser's own slower tooltip doesn't show as well.
  const colTip = document.createElement("div");
  colTip.className = "tooltip coltip";
  colTip.setAttribute("role", "tooltip");
  document.body.append(colTip);
  let colTipTimer = 0, lastPointer = "mouse";
  const headCell = (e) => (e.target.closest ? e.target.closest("thead th") : null);
  function thDef(th) {
    if (th.title) {
      th.dataset.tip = th.title;
      th.setAttribute("aria-description", th.title);
      th.removeAttribute("title");
    }
    return th.dataset.tip || "";
  }
  function showColTip(th, ms) {
    clearTimeout(colTipTimer);
    const text = thDef(th);
    if (!text) { hideColTip(); return; }
    colTip.textContent = text;
    colTip.style.left = "0px";   // measure at full width, then place
    const r = th.getBoundingClientRect(), w = colTip.offsetWidth, h = colTip.offsetHeight;
    colTip.style.left = `${Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2))}px`;
    colTip.style.top = `${r.bottom + h + 12 > innerHeight ? Math.max(8, r.top - h - 6) : r.bottom + 6}px`;
    colTip.classList.add("show");
    if (ms) colTipTimer = setTimeout(hideColTip, ms);
  }
  function hideColTip() { clearTimeout(colTipTimer); colTip.classList.remove("show"); }
  document.addEventListener("pointerdown", (e) => { lastPointer = e.pointerType || "mouse"; if (!headCell(e)) hideColTip(); }, true);
  document.addEventListener("pointerover", (e) => { const th = e.pointerType === "mouse" && headCell(e); if (th) showColTip(th); });
  document.addEventListener("pointerout", (e) => {
    const th = e.pointerType === "mouse" && headCell(e);
    if (th && !th.contains(e.relatedTarget)) hideColTip();
  });
  // Capture phase: this runs before the header's own click handler redraws the table and takes the header away.
  document.addEventListener("click", (e) => {
    const th = e.isTrusted && lastPointer !== "mouse" && headCell(e);
    if (th) showColTip(th, 5000);
  }, true);

  // Floating header: once a table's header row scrolls off the top, a copy stays pinned there until the table ends.
  // CSS sticky can't do this: .tbl-wrap scrolls sideways for wide tables, and that traps a sticky header inside it.
  const fhead = document.createElement("div");
  fhead.className = "fhead";
  fhead.hidden = true;
  fhead.setAttribute("aria-hidden", "true");
  document.body.append(fhead);
  let fhSrc = null, fhKey = "", fhFrame = 0;
  function floatHead() {
    fhFrame = 0;
    const bar = $(".topbar");
    const top = bar && getComputedStyle(bar).position !== "static" ? Math.max(0, bar.getBoundingClientRect().bottom) : 0;
    const tbl = $$(".tbl-wrap > table").find((t) => {
      if (!t.tHead || !t.tHead.rows.length) return false;
      const r = t.getBoundingClientRect();
      return r.top < top && r.bottom > top + 2.5 * t.tHead.offsetHeight;   // its header is gone and rows still show
    });
    if (!tbl) { fhead.hidden = true; fhSrc = null; return; }
    const wrap = tbl.parentElement, wr = wrap.getBoundingClientRect();
    const tw = tbl.getBoundingClientRect().width;
    const ws = [...tbl.tHead.rows[0].cells].map((c) => c.getBoundingClientRect().width);
    const key = `${tw}|${ws}`;
    if (fhSrc !== tbl.tHead || fhKey !== key) {
      fhead.innerHTML = `<table class="${tbl.className}" style="width:${tw}px"><colgroup>${ws.map((w) => `<col style="width:${w}px">`).join("")}</colgroup>${tbl.tHead.outerHTML}</table>`;
      fhSrc = tbl.tHead; fhKey = key;
    }
    fhead.style.top = `${top}px`;
    fhead.style.left = `${wr.left + wrap.clientLeft}px`;
    fhead.style.width = `${wrap.clientWidth}px`;
    fhead.hidden = false;
    fhead.scrollLeft = wrap.scrollLeft;
  }
  const queueHead = () => { if (!fhFrame) fhFrame = requestAnimationFrame(floatHead); };
  document.addEventListener("scroll", (e) => { if (e.target !== fhead) { hideColTip(); queueHead(); } }, { capture: true, passive: true });
  addEventListener("resize", queueHead);
  new MutationObserver(queueHead).observe(app, { childList: true, subtree: true });
  fhead.addEventListener("click", (e) => {   // a click on the copy sorts the real table
    const th = e.target.closest("th"), src = fhSrc && th && fhSrc.rows[0].cells[th.cellIndex];
    if (src) { src.click(); floatHead(); }
  });

  const seg = (id, opts, cur) => `<div class="seg" id="${id}" role="group">${opts.map(([v, l]) => `<button data-v="${v}" class="${v === cur ? "on" : ""}">${esc(l)}</button>`).join("")}</div>`;
  function onSeg(id, fn) {
    $("#" + id).addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      $$(`#${id} button`).forEach((x) => x.classList.toggle("on", x === b)); fn(b.dataset.v);
    });
  }

  // ---------------------------------------------------------------- shared data
  let TEAMS = {}, BY_ESPN = {}, RATINGS = null;
  async function teams() {
    if (RATINGS) return TEAMS;
    RATINGS = await get("ratings.json");
    RATINGS.teams.forEach((t) => { TEAMS[t.team] = t; if (t.espn_id) BY_ESPN[t.espn_id] = t; });
    return TEAMS;
  }
  // availability vs usual participation, in points per game: negative = injuries/absences, positive = players back
  const availChip = (t) => Math.abs(t.injury_pts || 0) < 0.1 ? `<span class="pill">usual lineup</span>`
    : t.injury_pts < 0 ? `<span class="pill bad" title="Players out vs their usual participation">✚ injuries ${sgn(t.injury_pts)} pts</span>`
      : `<span class="pill good" title="Players back who missed earlier games">↑ returning ${sgn(t.injury_pts)} pts</span>`;
  const teamLink = (name, t = TEAMS[name]) => `<a href="#/team/${slugify(name)}" class="teamcell" title="${esc(name)}">${logo(t)}<span class="nm">${esc(name)}</span></a>`;
  // the Matchup Lab's symbol, a flask: on every link into the Lab, so a win chance with a flask reads as "open in the Lab"
  const LAB_ICON = `<svg class="lab-ico" viewBox="0 0 16 16" aria-hidden="true"><path class="liq" d="M4.4 9.4h7.2l1.5 2.9a1.1 1.1 0 0 1-1 1.6H3.9a1.1 1.1 0 0 1-1-1.6z"/><path d="M5.8 1.9h4.4M6.7 1.9v4.2l-3.9 6.3a1.1 1.1 0 0 0 1 1.6h8.4a1.1 1.1 0 0 0 1-1.6L9.3 6.1V1.9"/></svg>`;
  // loc: 1 = Team A at home, -1 = Team B at home, 0 = neutral. type: the Lab's game type (reg, ncaa, conf)
  const labHref = (a, b, loc, type = "reg") => `#/matchup?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}&site=${loc > 0 ? "a" : loc < 0 ? "b" : "neutral"}&type=${type}`;
  let STYLE = null;
  async function style() {
    if (STYLE) return STYLE;
    STYLE = await get("style.json", true);
    if (STYLE) BLOCKS.forEach(([b]) => STYLE.blocks[b].archetypes.forEach((a, i) => (a.idx = i)));
    return STYLE;
  }
  async function identities(season) {
    const S = await get("seasons.json", true);
    const s = season || (S && S.current);
    if (!s) return null;
    const d = await get(`season_${s}.json`, true);
    if (d && !d.byId) d.byId = Object.fromEntries(d.teams.map((t) => [String(t.id), t]));
    return d;
  }
  const arch = (b, i) => (STYLE && i !== null && i !== undefined ? STYLE.blocks[b].archetypes[i] : null);

  // ---------------------------------------------------------------- theme & router
  const root = document.documentElement;
  try { const t = localStorage.getItem("hoop2vec-theme"); if (t) root.dataset.theme = t; } catch (e) { /* storage blocked */ }
  $("#theme").addEventListener("click", () => {
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("hoop2vec-theme", root.dataset.theme); } catch (e) { /* ignore */ }
    relogo();
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", relogo);
  const routes = { playoffs: viewPlayoffs, ratings: viewRatings, players: viewPlayers, prospects: viewProspects, team: viewTeam, bracket: viewBracket, matchup: viewMatchup, games: viewGames, record: viewRecord,
    styles: viewStyles, guide: viewGuide, method: viewMethod, player: viewPlayer, game: viewGame };
  const NAV = { team: "ratings", guide: "styles", player: "players", game: "games" };
  async function route() {
    hideTip();
    if (teardown) { teardown(); teardown = null; }   // a live view stops its updates
    const h = location.hash.replace(/^#\/?/, "") || "ratings";
    const [path, query] = h.split("?");
    const [name, arg, arg2] = path.split("/");
    const params = new URLSearchParams(query || "");
    $$("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.route === (NAV[name] || name)));
    const fn = routes[name] || viewRatings;
    // tab title per section (link previews use the static tags in the page head)
    const sec = { ratings: "Ratings", players: "Players", prospects: "Prospects", bracket: "Bracket", playoffs: "Playoffs",
      matchup: "Matchup Lab", games: "Games", game: "Game", record: "Track record", styles: "Styles", guide: "Style guide", method: "Method" }[name];
    const lgName = { mens: "Men's college", womens: "Women's college", nba: "NBA", wnba: "WNBA" }[LEAGUE];
    document.title = [name === "team" && arg ? decodeURIComponent(arg).replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()) : sec,
      lgName, "hoop2vec"].filter(Boolean).join(" · ");
    // Go to the top as the placeholder goes in, not after the data arrives: the placeholder is a screen tall (#app in
    // style.css), so from the top the footer stays out of view while it loads and nothing visible jumps when it lands.
    app.innerHTML = `<div class="loading">${art("mark")}<span>Loading…</span></div>`;
    window.scrollTo({ top: 0 });
    try {
      await fn(arg ? decodeURIComponent(arg) : null, params, arg2 ? decodeURIComponent(arg2) : null);
    } catch (e) {
      console.error(e);
      app.innerHTML = `<div class="card">Could not load data (${esc(e.message)}). The daily pipeline may not have run yet.</div>`;
    }
    const y = history.state && history.state.y;
    if (y) window.scrollTo({ top: y });
  }
  window.addEventListener("hashchange", route);
  // Back from a player or team page lands where you left the list. A click on an in-app link notes the scroll position
  // in the history entry it leaves, and route() returns to it when the back button brings that entry back. A new
  // page opens at the top.
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest('a[href^="#/"]');
    if (!a || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    try { history.replaceState({ ...(history.state || {}), y: window.scrollY }, ""); } catch (err) { /* ignore */ }
  }, true);
  // structured data (page head) follows the data actually loaded: HTML can be cached, data/*.json never is
  function syncLd(updated, ratings) {
    const el = document.getElementById("ld");
    if (!el) return;
    try {
      const ld = JSON.parse(el.textContent), page = (ld["@graph"] || []).find((x) => x["@type"] === "WebPage");
      if (!page) return;
      const m = /^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})/.exec(updated || "");
      if (m) page.dateModified = `${m[1]}T${m[2]}:00Z`;
      if (ratings && ratings.teams) {
        const top = ratings.teams.slice().sort((a, b) => a.rank - b.rank).slice(0, 5);
        page.mainEntity = { "@type": "ItemList", name: "Power ratings: top 5", itemListOrder: "https://schema.org/ItemListOrderAscending", numberOfItems: top.length,
          itemListElement: top.map((t) => ({ "@type": "ListItem", position: t.rank, item: { "@type": "SportsTeam", name: t.team } })) };
      }
      el.textContent = JSON.stringify(ld).replace(/<\//g, "<\\/");
    } catch (e) { /* leave the published version */ }
  }
  Promise.all([get("meta.json", true), get("ratings.json", true)]).then(([m, r]) => syncLd(r && r.updated, r));
  get("meta.json", true).then((m) => {
    if (m) $("#updated").textContent = `Updated ${etTime(m.updated)}`;
  });

  // ================================================================ RATINGS
  const VIEWS = {
    core: [
      ["power", "Power", 1, false, `How many points per 100 possessions this team would beat an average ${LG} team by on a neutral floor. 0 is average.`],
      ["k_em", "Dynamic", 1, false, "A rating that updates after every game and starts each season from the roster. Offense minus defense, in points per 100 possessions.", true],
      ["eff_o", "AdjO", 1, false, "Adjusted offense: points scored per 100 possessions against an average defense."],
      ["eff_d", "AdjD", 1, true, "Adjusted defense: points allowed per 100 possessions against an average offense. Lower is better."],
      ["adjem", "AdjEM", 1, false, "Adjusted efficiency margin: AdjO minus AdjD, or how many points per 100 possessions this team would beat an average team by."],
      ["adjt", "Tempo", 1, null, `Possessions per ${GAME_MIN} minutes against an average opponent.`, true],
      ["roster", "Roster", 1, false, `Strength from the players alone: each player's Value times the player's share of minutes, added up. Points per 100 possessions.`, true],
      ["injury_pts", "Inj", 1, false, "Points the next game's forecast gains or loses from who's expected to play, compared with recent games. Negative means a regular is likely out."],
      ["sos", "SOS", 1, false, `Strength of schedule: the average Power of the opponents faced. 0 is an average ${LG} schedule.`, true],
    ],
    offense: [
      ["efg_o", "eFG%", 1, false, "Effective field goal percentage: shooting accuracy, with a made three counted as one and a half makes."],
      ["tov_o", "TO%", 1, true, "Turnover rate: the share of possessions that end in a turnover. Lower is better."],
      ["orb_o", "OR%", 1, false, "Offensive rebound rate: the share of its own misses the team gets back."],
      ["ftr_o", "FTR", 1, false, "Free throw rate: free throw attempts per 100 shots from the field."],
      ["tpar_o", "3PA%", 1, null, "Share of shots taken from three."], ["tp_o", "3P%", 1, false, "Three-point percentage."],
      ["twop_o", "2P%", 1, false, "Two-point percentage."], ["ast_o", "Ast%", 1, false, "Share of made baskets that came off an assist."],
    ],
    defense: [
      ["efg_d", "eFG%", 1, true, "Opponents' effective field goal percentage, with a made three counted as one and a half makes. Lower is better."],
      ["tov_d", "TO%", 1, false, "Share of opponents' possessions that end in a turnover. Higher is better."],
      ["orb_d", "OR%", 1, true, "Share of their own misses that opponents get back. Lower is better."],
      ["ftr_d", "FTR", 1, true, "Opponents' free throw attempts per 100 shots from the field. Lower is better."],
      ["tpar_d", "3PA%", 1, null, "Share of opponents' shots taken from three."], ["tp_d", "3P%", 1, true, "Opponents' three-point percentage."],
      ["blk_d", "Blk%", 1, false, "Block rate: the share of opponents' two-point shots the team blocks."],
      ["stl_d", "Stl%", 1, false, "Steal rate: steals per 100 opponent possessions."],
    ],
    roster: [
      ["roster", "Roster", 1, false, `Strength from the players alone: each player's Value times the player's share of minutes, added up. Points per 100 possessions.`],
      ["star", "Best player", 1, false, "Value of the team's best regular, a player who's on the floor for at least a quarter of the game."],
      ["height", "Height", 1, false, "Average height in inches, weighted by minutes."],
      ["experience", "Exp.", 2, false, IS_PRO ? "Average years in the league, weighted by minutes." : "Average class, weighted by minutes: 1 is all freshmen and 4 is all seniors."],
      ["continuity", "Continuity", 2, false, "Share of minutes, from 0 to 1, played by players who were on the team last season."],
      ["bench", "Bench min", 2, null, "Share of minutes, from 0 to 1, that go to players outside the top five."],
      ["elo", "Elo", 0, false, "Elo rating: it rises with wins and falls with losses, more when the result is a surprise."],
      ["form", "Form", 1, false, "Last five games: how much better or worse the team played than its ratings expected, in points per 100 possessions."],
    ],
  };
  const R = { sort: "rank", dir: 1, view: "core", conf: "", q: "" };

  async function viewRatings() {
    await teams();
    await style();
    const r = RATINGS;
    const confs = [...new Set(r.teams.map((t) => t.conf).filter(Boolean))].sort();
    const views = [["core", "Ratings"], ["offense", "Offense"], ["defense", "Defense"], ["roster", "Roster"]];
    if (STYLE) views.push(["identity", "Identity"]);
    app.innerHTML = `
      <div class="page-head"><div>
        <h1>Power Ratings</h1>
        <p class="sub">${seasonLabel(r.season)} · ${r.teams.length} teams · updated ${esc(etTime(r.updated))}. Power is how many points per 100 possessions a team would beat an average ${LG} team by on a neutral floor (0 = average). It comes from the game model, a matchup neural network blended with a linear model.</p>
      </div>${art("vector")}</div>
      <div class="controls">
        <input type="search" id="q" placeholder="Search teams…" value="${esc(R.q)}" style="width:220px" aria-label="Search teams">
        <select id="conf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === R.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        ${seg("view", views, R.view)}
      </div>
      <div class="card flush tbl-wrap"><table id="tbl" class="ratings-table"></table></div>
      <p class="note">Small numbers are national ranks. Red is the bottom, clear is the median, and blue is the top. ▲▼ = change in Power rank since yesterday.</p>`;
    $("#q").addEventListener("input", (e) => { R.q = e.target.value; drawRatings(); });
    $("#conf").addEventListener("change", (e) => { R.conf = e.target.value; drawRatings(); });
    onSeg("view", (v) => { R.view = v; if (!["rank", "team", "conf", "wins"].includes(R.sort)) { R.sort = "rank"; R.dir = 1; } drawRatings(); });
    drawRatings();
  }

  function drawRatings() {
    const all = RATINGS.teams;
    const idView = R.view === "identity";
    const cols = idView ? [] : VIEWS[R.view];
    const dist = {};
    cols.forEach(([k]) => (dist[k] = all.map((t) => t[k]).filter(isNum)));
    const q = R.q.toLowerCase();
    let rows = all.filter((t) => (!R.conf || t.conf === R.conf) && (!q || t.team.toLowerCase().includes(q) || (t.location || "").toLowerCase().includes(q)));
    const key = R.sort, d = R.dir;
    const val = (t) => (key.startsWith("arch_") ? (arch({ arch_o: "offense", arch_d: "defense", arch_r: "roster" }[key], (t.arch || {})[key.slice(5)]) || {}).name : t[key]);
    rows = rows.slice().sort((a, b) => {
      const x = val(a), y = val(b);
      if (typeof x === "string" || typeof y === "string") return d * String(x ?? "~").localeCompare(String(y ?? "~"));
      return d * ((x ?? -1e9) - (y ?? -1e9));
    });
    const th = (k, label, cls = "", title = "") => `<th data-k="${k}" class="${cls} ${key === k ? "sorted" : ""}" title="${esc(title)}" scope="col">${label}${key === k ? (d > 0 ? " ↑" : " ↓") : ""}</th>`;
    const extra = idView ? th("arch_o", "Offense identity", "l", "The offense style this team plays most like, from its stats. The Styles tab describes each one.") + th("arch_d", "Defense identity", "l", "The defense style this team plays most like, from its stats.") + th("arch_r", "Personnel", "l hide-sm", "How the roster is built: who gets the shots, how deep the rotation goes, and how big the lineup is.") :
      cols.map(([k, lab, , , title, low]) => th(k, lab, low ? "lowprio" : "", title || "")).join("");
    const head = `<thead><tr>${th("rank", "#", "rankcol", "Rank by Power.")}${th("team", "Team", "l")}${th("conf", "Conf", "l hide-sm", "Conference.")}${th("wins", "W-L", "", "Wins and losses.")}${idView ? th("power", "Power", "", VIEWS.core[0][4]) : ""}${extra}</tr></thead>`;
    const body = rows.map((t) => {
      let mv = "";
      if (isNum(t.rank_prev) && t.rank_prev !== t.rank) {
        const ch = t.rank_prev - t.rank;
        mv = `<span class="mv ${ch > 0 ? "up" : "dn"}" title="Power rank change since yesterday">${ch > 0 ? "▲" : "▼"}${Math.abs(ch)}</span>`;
      }
      let cells;
      if (idView) {
        const a = t.arch || {};
        const tag = (b, i, c) => { const x = arch(b, i); return x ? `<span class="tag ${c}">${esc(x.name)}</span>` : `<span class="faint">–</span>`; };
        cells = `<td><b>${sgn(t.power)}</b></td><td class="l">${tag("offense", a.o, "o")}</td><td class="l">${tag("defense", a.d, "d")}</td><td class="l hide-sm">${tag("roster", a.r, "")}</td>`;
      } else {
        cells = cols.map(([k, , dg, inv, , low]) => {
          const v = t[k];
          const p = pctRank(dist[k], v);
          const rk = t[k + "_rank"] ? `<span class="rk">${t[k + "_rank"]}</span>` : "";
          const txt = k === "injury_pts" ? (Math.abs(v || 0) < 0.05 ? "<span class='faint'>–</span>" : `<span class="${v < 0 ? "neg" : "pos"}">${sgn(v)}</span>`)
            : k === "power" ? `<b>${sgn(v)}</b>` : fmt(v, dg);
          const st = k === "power" || k === "injury_pts" || inv === null ? "" : heat(p, inv);
          return `<td class="${low ? "lowprio" : ""}"><span class="heat" style="${st}">${txt}</span>${rk}</td>`;
        }).join("");
      }
      return `<tr><td class="rankcol">${t.rank}${mv}</td><td class="l">${teamLink(t.team, t)}</td><td class="l hide-sm faint conf">${esc(t.conf || "")}</td><td class="faint">${t.wins}-${t.losses}</td>${cells}</tr>`;
    }).join("");
    const tbl = $("#tbl");
    tbl.innerHTML = head + `<tbody>${body}</tbody>`;
    $$("th", tbl).forEach((h) => h.addEventListener("click", () => {
      const k = h.dataset.k;
      if (R.sort === k) R.dir *= -1;
      else { R.sort = k; R.dir = ["rank", "team", "conf", "eff_d"].includes(k) || k.startsWith("arch_") || (cols.find((c) => c[0] === k) || [])[3] === true ? 1 : -1; }
      drawRatings();
    }));
  }


  // ================================================================ PLAYERS
  // [field, label, digits (null = text), lower is better]; the definition comes from PDEF
  const pc = (k, label, dg, inv) => [k, label, dg, PDEF[k] || "", inv];
  const PCOLS = {
    overview: [pc("impact", "Impact", 1), pc("value", "Value", 1), pc("o", "Off", 1), pc("d", "Def", 1), pc("mpg", "MPG", 1),
      pc("ppg", "PPG", 1), pc("rpg", "RPG", 1), pc("apg", "APG", 1), pc("usg", "Usg%", 1), pc("ts", "TS%", 1), pc("avail", "Avail", 0)],
    scoring: [pc("ppg", "PPG", 1), pc("fg_pct", "FG%", 1), pc("tpm", "3PM", 1), pc("tp_pct", "3P%", 1), pc("ft_pct", "FT%", 1),
      pc("ts", "TS%", 1), pc("efg", "eFG%", 1), pc("usg", "Usg%", 1)].concat(ESPN_ONLY ? [] : [pc("ortg", "ORtg", 1)]),
    playmaking: [pc("apg", "APG", 1), pc("tpg", "TOPG", 1), pc("ast_pct", "Ast%", 1), pc("to_pct", "TO%", 1, true),
      pc("rpg", "RPG", 1), pc("orb_pct", "OR%", 1), pc("drb_pct", "DR%", 1), pc("spg", "SPG", 1), pc("bpg", "BPG", 1), pc("stl_pct", "Stl%", 1), pc("blk_pct", "Blk%", 1)],
    profile: [pc("cls", "Yr", null), pc("ht", "Ht", null), pc("pos", "Pos", null)].concat(ESPN_ONLY ? [] : [pc("role", "Role", null), pc("rec", "Recruit", 1)]).concat([
      pc("g", "G", 0), pc("gs", "GS", 0), pc("mpg", "MPG", 1), pc("min_pct", "Min%", 1)]),
  };
  // Filters: the defaults show regular rotation players league-wide. A team link shows its whole roster instead.
  const PF_DEF = { conf: "", team: "", q: "", pool: "rotation", gmin: 3, pos: "", cls: "" };
  const PF = { sort: "impact", dir: -1, view: "overview", limit: 100, ...PF_DEF };
  const POOLS = [["stars", "25+ min/game"], ["rotation", "15+ min/game"], ["regulars", "8+ min/game"], ["all", "Any minutes"]];
  const inPool = (p) => PF.pool === "all" || p.mpg >= ({ stars: 25, rotation: 15, regulars: 8 }[PF.pool]);
  // Positions come as G, F, and C, plus a few PG, SF, and the like; those fold into the three.
  const posGrp = (p) => ({ PG: "G", SG: "G", G: "G", SF: "F", PF: "F", F: "F", C: "C" }[p.pos] || "");
  // Class: Fr to Sr in college. In the pros "cls" is the season in the league (R = rookie).
  const CLS = IS_PRO ? [["R", "Rookies"], ["2-4", "Years 2 to 4"], ["5+", "5+ years"]] : [["Fr", "Freshmen"], ["So", "Sophomores"], ["Jr", "Juniors"], ["Sr", "Seniors"]];
  const inCls = (p) => {
    if (!PF.cls) return true;
    if (!IS_PRO || PF.cls === "R") return p.cls === PF.cls;
    const y = Number(p.cls);
    return PF.cls === "5+" ? y >= 5 : y >= 2 && y <= 4;
  };
  // Games cutoffs that make sense this far into the season: none above the most games anyone has played.
  const gameSteps = (gmax) => [0, 3, 5, 8, 10, 15, 20, 30, 40, 50, 60, 70].filter((g) => g === 0 || g <= gmax);
  const htFmt = (h) => (isNum(h) && h > 0 ? `${Math.floor(h / 12)}'${Math.round(h % 12)}"` : "");

  async function viewPlayers(_, params) {
    const [d] = await Promise.all([get("players.json"), teams()]);
    if (params.has("team")) { PF.team = params.get("team"); if (PF.team) { PF.pool = "all"; PF.gmin = 0; PF.conf = ""; } }  // "?team=" clears it
    const P = d.players;
    const confs = [...new Set(P.map((p) => p.conf).filter(Boolean))].sort();
    const gmax = Math.max(0, ...P.map((p) => p.g || 0));
    const qual = P.filter((p) => p.g >= 3 && p.mpg >= 15);
    // The Value and Impact note uses live numbers from the rotation players on the two boards: where the top 10 percent
    // by Value start, and the best player whose Impact rank is far below their Value rank (they sit a lot or have missed
    // games). Impact = share of minutes x (Value - replacement), so their share comes straight back out of it.
    const repl = d.replacement;
    const byVal = qual.filter((p) => isNum(p.value) && isNum(p.impact)).sort((a, b) => b.value - a.value);
    const impRank = new Map(byVal.slice().sort((a, b) => b.impact - a.impact).map((p, i) => [p, i + 1]));
    const p90 = byVal.length >= 50 ? byVal[Math.floor(0.1 * byVal.length)].value : null;
    const gapI = byVal.slice(0, 10).findIndex((p, i) => p.value > repl && impRank.get(p) - (i + 1) >= 15);
    const gap = gapI >= 0 ? byVal[gapI] : null;
    const board = (key, title, note) => {
      const top = qual.slice().sort((a, b) => b[key] - a[key]).slice(0, 10);
      const mx = Math.max(...top.map((p) => p[key]));
      return `<div class="card"><h2>${title}</h2><p class="note" style="margin-top:-4px">${note}</p>${top.map((p, i) => `
        <div class="odds-row lb-row${p.pid ? " linkrow" : ""}"><span class="faint num">${i + 1}</span>
          <span class="teamcell" style="font-weight:500">${logo(TEAMS[p.team])}<span class="nm">${playerLink(p, "stretch")} <span class="faint small">${esc(p.team)}</span></span></span>
          <div class="pbar lb-bar"><span style="width:${(100 * Math.max(0, p[key]) / mx).toFixed(1)}%"></span></div><div class="num" style="text-align:right;font-weight:600">${sgn(p[key])}</div></div>`).join("")}</div>`;
    };
    // A team link (#/players?team=X) opens that team's list: its own heading, no league-wide boards or intro, so the
    // table is the first thing on a phone screen instead of several screens down.
    const tv = params.get("team");
    app.innerHTML = `${tv ? `
      <div class="page-head"><div><h1>${esc(tv)} players</h1>
        <p class="sub">Updated ${esc(etTime(d.updated))}. <a href="#/team/${slugify(tv)}">Team page</a> · <a href="#/players?team=">All ${LG} players</a></p></div></div>
      <div class="section controls filters">` : `
      <div class="page-head"><div><h1>Players</h1>
        <p class="sub">${P.length.toLocaleString()} ${LG} players this season · updated ${esc(etTime(d.updated))}.</p></div></div>
      <div class="card defs"><dl>
        <div class="def"><dt>Value</dt><dd>Points per 100 possessions above an average ${LG} player. 0 is average${p90 !== null ? `; the top 10 percent of rotation players are above ${sgn(p90)}` : ""}.</dd></div>
        <div class="def"><dt>Impact</dt><dd>How much a player has added to the team: Value above a replacement-level backup (${sgn(repl, 0)}), scaled by share of minutes played.</dd></div></dl>
        <details><summary>How Value and Impact work</summary>
          <p>A possession is one trip down the floor. Value comes from box-score stats, adjusted for the opponent. Until a player's minutes pile up, it leans on ${IS_PRO ? "last season and years in the league" : IS_W ? "last season and class" : "last season, class, and recruiting"}.</p>
          <p>Play every minute of every game and Impact is Value plus ${-repl}. Play half the minutes and it's half that. Missed games count as zero.</p>
          <p>So a player who sits a lot ranks higher in Value than in Impact.${gap ? ` ${esc(gap.name)} is #${gapI + 1} in Value and #${impRank.get(gap)} in Impact, after playing ${Math.round(100 * gap.impact / (gap.value - repl))} percent of the available minutes.` : ""} A starter at ${sgn(repl / 2, 0)} who plays most of every game still has a positive Impact, because the backup would be worse.</p>
        </details></div>
      <div class="grid g2">${board("value", "Best players", "Highest Value, 15+ minutes per game")}${board("impact", "Biggest impact", "Highest Impact, 15+ minutes per game")}</div>
      <div class="section controls filters">`}
        <input type="search" id="pq" placeholder="Search players or teams…" value="${esc(PF.q)}" aria-label="Search players">
        <select id="pconf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === PF.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        <select id="pteam" aria-label="Team"></select>
        <select id="ppos" aria-label="Position"><option value="">All positions</option>${[["G", "Guards"], ["F", "Forwards"], ["C", "Centers"]].map(([v, l]) => `<option value="${v}" ${v === PF.pos ? "selected" : ""}>${l}</option>`).join("")}</select>
        <select id="pcls" aria-label="${IS_PRO ? "Experience" : "Class"}"><option value="">${IS_PRO ? "Any experience" : "All classes"}</option>${CLS.map(([v, l]) => `<option value="${v}" ${v === PF.cls ? "selected" : ""}>${l}</option>`).join("")}</select>
        <select id="ppool" aria-label="Minimum minutes per game">${POOLS.map(([v, l]) => `<option value="${v}" ${v === PF.pool ? "selected" : ""}>${l}</option>`).join("")}</select>
        <select id="pgmin" aria-label="Minimum games played">${gameSteps(Math.max(gmax, PF.gmin)).map((g) => `<option value="${g}" ${g === PF.gmin ? "selected" : ""}>${g ? `${g}+ games` : "Any games"}</option>`).join("")}</select>
      </div>
      <div class="controls">${seg("pview", [["overview", "Overview"], ["scoring", "Scoring"], ["playmaking", "Playmaking & D"], ["profile", "Profile"]], PF.view)}
        <span class="fsum"><button type="button" class="chip" id="preset" hidden>Reset filters</button><span id="pcount" class="small muted"></span></span></div>
      <div class="card flush tbl-wrap"><table id="ptbl" class="ratings-table players-table"></table></div>
      <div id="pmore" style="margin-top:10px"></div>
      <p class="note">${ESPN_ONLY ? "Per-game stats and rates (usage, TS%, assist/turnover/rebound/block/steal rates) are computed from box scores." : "Per-game stats come from box scores; rates (usage, TS%, assist/turnover/rebound/block/steal rates, ORtg) from aggregated season stats."} Shading is a percentile among players in the current filter. ✚ = on an injury report.</p>`;
    // The team menu lists only the chosen conference's teams.
    const teamOpts = () => {
      const ts = [...new Set(P.filter((p) => !PF.conf || p.conf === PF.conf).map((p) => p.team))].sort();
      if (PF.team && !ts.includes(PF.team)) PF.team = "";
      $("#pteam").innerHTML = `<option value="">All teams</option>${ts.map((t) => `<option ${t === PF.team ? "selected" : ""}>${esc(t)}</option>`).join("")}`;
    };
    teamOpts();
    const redraw = () => { PF.limit = 100; drawPlayers(P); };
    const pick = (id, key, num = false) => $(id).addEventListener("change", (e) => { PF[key] = num ? Number(e.target.value) : e.target.value; redraw(); });
    $("#pq").addEventListener("input", (e) => { PF.q = e.target.value; redraw(); });
    $("#pconf").addEventListener("change", (e) => { PF.conf = e.target.value; teamOpts(); redraw(); });
    // Picking a team shows its whole roster: the minutes and games cutoffs drop to none.
    $("#pteam").addEventListener("change", (e) => {
      PF.team = e.target.value;
      if (PF.team) { PF.pool = "all"; PF.gmin = 0; $("#ppool").value = "all"; $("#pgmin").value = "0"; }
      redraw();
    });
    pick("#ppos", "pos"); pick("#pcls", "cls"); pick("#ppool", "pool"); pick("#pgmin", "gmin", true);
    $("#preset").addEventListener("click", () => {
      Object.assign(PF, PF_DEF);
      $("#pq").value = ""; [["#pconf", "conf"], ["#ppos", "pos"], ["#pcls", "cls"], ["#ppool", "pool"], ["#pgmin", "gmin"]].forEach(([id, k]) => { $(id).value = String(PF[k]); });
      // a team's own list goes back to the league-wide page
      if (location.hash.includes("team=")) { location.hash = "#/players?team="; return; }
      teamOpts(); redraw();
    });
    onSeg("pview", (v) => { PF.view = v; redraw(); });
    drawPlayers(P);
  }

  function drawPlayers(P) {
    const cols = PCOLS[PF.view];
    const q = PF.q.toLowerCase();
    let rows = P.filter((p) => inPool(p) && (p.g || 0) >= PF.gmin && (!PF.conf || p.conf === PF.conf) && (!PF.team || p.team === PF.team)
      && (!PF.pos || posGrp(p) === PF.pos) && inCls(p) && (!q || p.name.toLowerCase().includes(q) || p.team.toLowerCase().includes(q)));
    // A menu set away from its default is tinted, and Reset shows, so a filter that hides players is never invisible.
    const off = Object.keys(PF_DEF).filter((k) => PF[k] !== PF_DEF[k]);
    [["#pconf", "conf"], ["#pteam", "team"], ["#ppos", "pos"], ["#pcls", "cls"], ["#ppool", "pool"], ["#pgmin", "gmin"]].forEach(([id, k]) => $(id).classList.toggle("set", off.includes(k)));
    $("#preset").hidden = !off.length;
    const dist = {};
    cols.forEach(([k]) => (dist[k] = rows.map((p) => p[k]).filter(isNum)));
    const k = PF.sort, dr = PF.dir;
    rows.sort((a, b) => {
      const x = a[k], y = b[k];
      if (typeof x === "string" || typeof y === "string") return dr * String(x ?? "~").localeCompare(String(y ?? "~"));
      return dr * ((x ?? -1e9) - (y ?? -1e9));
    });
    const n = rows.length;
    const shown = rows.slice(0, PF.limit);
    const th = (key, label, cls = "", title = "") => `<th data-k="${key}" class="${cls} ${k === key ? "sorted" : ""}" title="${esc(title)}" scope="col">${label}${k === key ? (dr > 0 ? " ↑" : " ↓") : ""}</th>`;
    const head = `<thead><tr><th class="rownum nosort" title="Row number in the current sort.">#</th>${th("name", "Player", "l")}${th("team", "Team", "l")}${cols.map(([c, l, , t, inv]) => th(c, l, "", t || "")).join("")}</tr></thead>`;
    const body = shown.map((p, i) => {
      const cells = cols.map(([c, , dg, , inv]) => {
        const v = p[c];
        if (c === "ht") return `<td class="faint">${htFmt(v)}</td>`;
        if (dg === null) return `<td class="faint">${esc(v ?? "")}</td>`;
        if (c === "avail") return `<td class="num ${isNum(v) && v < 0.5 ? "neg" : "faint"}">${isNum(v) ? pct(v) : ""}</td>`;
        const txt = ["impact", "value", "o", "d"].includes(c) ? sgn(v, dg) : fmt(v, dg);
        return `<td><span class="heat num" style="${heat(pctRank(dist[c], v), inv === true)}">${isNum(v) ? txt : "–"}</span></td>`;
      }).join("");
      return `<tr><td class="rownum">${i + 1}</td><td class="l">${playerLink(p)}${p.status ? ` <span class="pill bad" title="${esc(injShort(p))}">✚</span>` : ""}<div class="small faint">${esc([p.cls, htFmt(p.ht), p.pos].filter(Boolean).join(" · "))}</div></td>
        <td class="l">${teamLink(p.team)}</td>${cells}</tr>`;
    }).join("");
    const tbl = $("#ptbl");
    tbl.innerHTML = head + `<tbody>${body || `<tr><td colspan="${cols.length + 3}" class="l faint">No players match.</td></tr>`}</tbody>`;
    $$("th[data-k]", tbl).forEach((h) => h.addEventListener("click", () => {
      const key = h.dataset.k;
      if (PF.sort === key) PF.dir *= -1;
      else { PF.sort = key; const spec = cols.find((c) => c[0] === key); PF.dir = key === "name" || key === "team" || (spec && (spec[2] === null || spec[4] === true)) ? 1 : -1; }
      drawPlayers(P);
    }));
    $("#pcount").textContent = `${n.toLocaleString()} ${n === 1 ? "player" : "players"}`;
    $("#pmore").innerHTML = n > shown.length ? `<span class="small muted">Showing ${shown.length} of ${n.toLocaleString()} players.</span> <button class="chip" id="pm1">Show 200 more</button> <button class="chip" id="pm2">Show all</button>`
      : `<span class="small muted">${n.toLocaleString()} players.</span>`;
    if (n > shown.length) {
      $("#pm1").addEventListener("click", () => { PF.limit += 200; drawPlayers(P); });
      $("#pm2").addEventListener("click", () => { PF.limit = n; drawPlayers(P); });
    }
  }


  // ================================================================ PLAYER PAGES (career + shot chart)
  const playerHref = (team, pid) => `#/player/${slugify(team)}/${pid}`;
  // Injury labels: "Out (Hip)" plus, on team rosters, the feed's news line (inj_note) and estimated return (inj_ret).
  // Data published before those fields carried the whole news line in the label ("Out (Landale (hip) is out…)"):
  // that gets split the same way, with the body part pulled from the first parentheses.
  const injParts = (p) => {
    const s = String(p.status || ""), i = s.indexOf(" (");
    let part = i < 0 ? "" : s.slice(i + 2).replace(/\)$/, ""), note = p.inj_note || "";
    if (part.length > 30) { note = note || part; const m = /\(([^()]{1,30})\)/.exec(part); part = m ? m[1] : ""; }
    return { label: i < 0 ? s : s.slice(0, i), part: part.toLowerCase(), note, ret: p.inj_ret };
  };
  const injShort = (p) => { const x = injParts(p); return x.label + (x.part ? ` · ${x.part}` : ""); };   // "Out · hip"
  const injPill = (p) => `<span class="pill bad" title="${esc(injParts(p).note || injShort(p))}">✚ ${esc(injShort(p))}</span>`;
  const injNote = (p) => {
    const x = injParts(p), back = x.ret && x.ret >= dayKey(new Date()) ? `Est. return ${new Date(x.ret + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" })}. ` : "";
    return back || x.note ? `<div class="inj-note" title="Tap to show all">${esc(back)}${esc(x.note)}</div>` : "";
  };
  document.addEventListener("click", (e) => { const n = e.target.closest(".inj-note"); if (n) n.classList.toggle("open"); });
  // cls "stretch": the link covers its whole .linkrow, so a tap anywhere on a leaderboard row opens the player
  const playerLink = (p, cls = "") => (p.pid ? `<a href="${playerHref(p.team, p.pid)}" class="plink ${cls}"><b>${esc(p.name)}</b></a>` : `<b>${esc(p.name)}</b>`);
  // court geometry in feet, basket at (25, 0), y toward half court (ESPN's shot coordinates)
  function courtSpec(season) {
    const s = Number(season);
    if (IS_PRO) return LEAGUE === "nba" ? { arc: 23.75, corner: 22, lane: 16, ra: 4 } : (s >= 2013 ? { arc: 22.15, corner: 21.65, lane: 16, ra: 4 } : { arc: 20.5, corner: 20.5, lane: 16, ra: 4 });
    const pro3 = IS_W ? s >= 2022 : s >= 2020;   // NCAA moved to the 22' 1.75" line: men 2019-20, women 2021-22
    return pro3 ? { arc: 22.15, corner: 21.65, lane: 12, ra: 4 } : { arc: 20.75, corner: 20.75, lane: 12, ra: 4 };
  }
  const BASE = -5.25, TOP = 34, CORNER_Y = 8;   // baseline and top of the drawn floor (feet from the basket); corner-3 cutoff
  const sy = (y) => +(TOP - y).toFixed(3);       // court y -> svg y (basket near the bottom)
  const ZONE_INFO = { rim: ["At the rim", "Layups, dunks, tips, and shots within 4 ft"], smid: ["Short mid-range", "Twos from 5–14 ft"],
    lmid: ["Long mid-range", "Twos from 15 ft out to the 3-point line"], c3: ["Corner 3", "Threes from the corners"], ab3: ["Above-the-break 3", "Threes outside the corners"],
    mid: ["Other 2s", "Twos away from the rim"], three: ["3-pointers", "Every three"] };
  const SCHEME_ZONES = { full: ["rim", "smid", "lmid", "c3", "ab3"], dist: ["rim", "smid", "lmid", "three"], coarse: ["rim", "mid", "three"] };
  function courtPaths(c) {
    const yc = Math.sqrt(Math.max(c.arc ** 2 - c.corner ** 2, 0));   // where the straight corner line meets the arc
    const xl = 25 - c.corner, xr = 25 + c.corner;
    const inside = `M${xl} ${sy(BASE)}L${xl} ${sy(yc)}A${c.arc} ${c.arc} 0 0 1 ${xr} ${sy(yc)}L${xr} ${sy(BASE)}Z`;
    const circ = (r, cy = 0) => `M${25 - r} ${sy(cy)}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`;
    const court = `M0 0H50V${sy(BASE)}H0Z`;
    const corners = `M0 ${sy(BASE)}H${xl}V${sy(CORNER_Y)}H0Z M${xr} ${sy(BASE)}H50V${sy(CORNER_Y)}H${xr}Z`;
    return { inside, court, corners, yc, xl, xr,
      zone: { rim: circ(c.ra), smid: circ(14) + circ(c.ra), lmid: inside + circ(14), c3: corners, ab3: court + inside + corners,
        mid: inside + circ(c.ra), three: court + inside } };
  }
  function courtLines(c, P) {
    const lw = c.lane / 2, ft = 19 + BASE;   // free-throw line 19 ft from the baseline
    return `<g class="court-lines">
      <rect x="0" y="0" width="50" height="${sy(BASE)}"/>
      <path d="M${P.xl} ${sy(BASE)}L${P.xl} ${sy(P.yc)}A${c.arc} ${c.arc} 0 0 1 ${P.xr} ${sy(P.yc)}L${P.xr} ${sy(BASE)}"/>
      <rect x="${25 - lw}" y="${sy(ft)}" width="${c.lane}" height="${(ft - BASE).toFixed(2)}"/>
      <path d="M19 ${sy(ft)}A6 6 0 0 1 31 ${sy(ft)}"/><path d="M19 ${sy(ft)}A6 6 0 0 0 31 ${sy(ft)}" stroke-dasharray=".8 .8"/>
      <path d="M${25 - c.ra} ${sy(0)}A${c.ra} ${c.ra} 0 0 1 ${25 + c.ra} ${sy(0)}"/>
      <line x1="22" y1="${sy(-1.25)}" x2="28" y2="${sy(-1.25)}" class="board"/><circle cx="25" cy="${sy(0)}" r=".75"/></g>`;
  }
  // FG% vs league in points -> diverging fill (blue above, red below, gray near average)
  const zoneFill = (d, floor = 18) => {
    if (!isNum(d)) return "var(--surface-3)";
    const t = Math.max(-1, Math.min(1, d / 10));
    return `color-mix(in srgb, ${t >= 0 ? "var(--heat-pos)" : "var(--heat-neg)"} ${Math.round(floor + (80 - floor) * Math.abs(t))}%, var(--surface-2))`;
  };
  function zoneStats(pz, lz, keys) {
    const tot = keys.reduce((s, k) => s + (pz[k] ? pz[k][0] : 0), 0), ltot = keys.reduce((s, k) => s + (lz[k] ? lz[k][0] : 0), 0);
    const out = {};
    keys.forEach((k) => {
      const [a, m] = pz[k] || [0, 0], [la, lm] = lz[k] || [0, 0];
      const fg = a ? (100 * m) / a : null, lfg = la ? (100 * lm) / la : null;
      out[k] = { a, m, fg, lfg, d: isNum(fg) && isNum(lfg) && a >= 5 ? fg - lfg : null, share: tot ? a / tot : 0, lshare: ltot ? la / ltot : 0 };
    });
    return { z: out, tot };
  }
  function shotChart(season, mode, rec, lg) {
    const L = (lg && lg.seasons[season]) || { scheme: "full", zones: {} };
    const keys = SCHEME_ZONES[L.scheme] || SCHEME_ZONES.full;
    const { z } = zoneStats((rec.zones || {})[season] || {}, L.zones || {}, keys);
    const c = courtSpec(season), P = courtPaths(c);
    const located = mode === "loc" && rec.shots && rec.shots[season];
    const zones = keys.map((k) => `<path d="${P.zone[k]}" fill-rule="evenodd" style="fill:${zoneFill(z[k].d)}" opacity="${located ? 0.22 : 0.92}"><title>${esc(ZONE_INFO[k][0])}: ${z[k].m}/${z[k].a}${isNum(z[k].fg) ? ` (${fmt(z[k].fg)}%, league ${fmt(z[k].lfg)}%)` : ""}</title></path>`).join("");
    let marks = "";
    if (located) {
      const cells = rec.shots[season];
      const mx = Math.max(...cells.map((x) => x[3]), 1);
      const order = SCHEME_ZONES.full;
      marks = cells.map(([x, y, zi, a, m]) => {
        const zk = keys.includes(order[zi]) ? order[zi] : (zi >= 3 ? "three" : zi === 0 ? "rim" : keys.includes("mid") ? "mid" : order[zi]);
        const r = (0.24 + 0.52 * Math.sqrt(a / mx)).toFixed(2);
        return `<circle cx="${x}" cy="${sy(y)}" r="${r}" style="fill:${zoneFill(z[zk] ? z[zk].d : null, 42)}" class="shot"><title>${m}/${a} from ${Math.round(Math.hypot(x - 25, y))} ft</title></circle>`;
      }).join("");
    } else {
      // label spots (x list, y of the FG% baseline) clear of the court lines for every league's geometry
      const anchor = { rim: [[25], 2.4], smid: [[14.3, 35.7], 5.6], lmid: [[25], 17.4], c3: [[1.5, 48.5], 2.4], ab3: [[25], 28.5], mid: [[25], 17.4], three: [[25], 28.5] };
      marks = keys.map((k) => {
        const s = z[k]; if (!s.a) return "";
        const [xs, y] = anchor[k], sm = k === "c3" ? " sm" : "";
        return xs.map((x) => `<text x="${x}" y="${sy(y)}" class="zlab${sm}">${fmt(s.fg, 0)}%</text><text x="${x}" y="${sy(y - (sm ? 1.2 : 1.5))}" class="zsub${sm}">${s.m}/${s.a}</text>`).join("");
      }).join("");
    }
    return `<svg class="court" viewBox="-0.5 -0.5 51 ${(sy(BASE) + 1).toFixed(2)}" role="img" aria-label="Shot chart, ${seasonLabel(season)}">
      <defs><clipPath id="courtclip"><rect x="0" y="0" width="50" height="${sy(BASE)}"/></clipPath></defs>
      <rect x="0" y="0" width="50" height="${sy(BASE)}" class="court-bg"/>
      <g clip-path="url(#courtclip)">${zones}</g>${courtLines(c, P)}<g clip-path="url(#courtclip)">${marks}</g></svg>`;
  }
  function zoneTable(season, rec, lg) {
    const L = (lg && lg.seasons[season]) || { scheme: "full", zones: {} };
    const keys = SCHEME_ZONES[L.scheme] || SCHEME_ZONES.full;
    const { z, tot } = zoneStats((rec.zones || {})[season] || {}, L.zones || {}, keys);
    if (!tot) return `<p class="muted">No play-by-play shots for this season.</p>`;
    const rows = keys.map((k) => { const s = z[k]; return `<tr><td class="l wrap"><span class="zdot" style="background:${zoneFill(s.d)}"></span>${esc(ZONE_INFO[k][0])}<div class="small faint hide-sm">${esc(ZONE_INFO[k][1])}</div></td>
      <td class="num">${s.m}/${s.a}</td><td class="num"><b>${isNum(s.fg) ? fmt(s.fg) : "–"}</b></td><td class="num faint">${isNum(s.lfg) ? fmt(s.lfg) : "–"}</td>
      <td class="num ${isNum(s.d) ? (s.d >= 0 ? "pos" : "neg") : "faint"}">${isNum(s.d) ? sgn(s.d) : "–"}</td><td class="num">${(100 * s.share).toFixed(0)}%<span class="faint small hide-sm"> / ${(100 * s.lshare).toFixed(0)}%</span></td></tr>`; }).join("");
    return `<div class="tbl-wrap"><table class="zones"><thead><tr><th class="l nosort">Zone</th><th class="nosort">FGM/A</th><th class="nosort">FG%</th><th class="nosort" title="League FG% from this zone">Lg</th><th class="nosort" title="FG% minus the league's, in points">+/−</th><th class="nosort" title="Share of the player's attempts / the league's">Diet</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  function careerTable(rows, cur) {
    if (!rows || !rows.length) return `<p class="muted">No season lines yet.</p>`;
    const valLab = ESPN_ONLY ? "Value" : "BPM";
    const cols = [["g", "G", 0, PDEF.g], ["mpg", "MPG", 1, PDEF.mpg], ["ppg", "PTS", 1, PDEF.ppg], ["rpg", "REB", 1, PDEF.rpg], ["apg", "AST", 1, PDEF.apg],
      ["spg", "STL", 1, PDEF.spg], ["bpg", "BLK", 1, PDEF.bpg], ["fg", "FG%", 1, PDEF.fg_pct], ["tp", "3P%", 1, PDEF.tp_pct], ["tpa", "3PA", 1, PDEF.tpa],
      ["ft", "FT%", 1, PDEF.ft_pct], ["ts", "TS%", 1, PDEF.ts]]
      .concat(ESPN_ONLY ? [] : [["usg", "Usg%", 1, PDEF.usg]])
      .concat([["val", valLab, 1, ESPN_ONLY ? `The season's Value before it's pulled toward the prior: points per 100 possessions compared with an average ${LG} player.`
        : "Box plus/minus for the season: points per 100 possessions compared with an average D-I player, estimated from box-score stats."]]);
    const body = rows.slice().reverse().map((r) => `<tr><td class="l">${seasonLabel(r.season)}${r.season === cur ? ` <span class="faint small">so far</span>` : ""}</td>
      <td class="l">${TEAMS[r.team] ? teamLink(r.team) : esc(r.team || "")}</td>${IS_PRO ? "" : `<td class="faint">${esc(r.cls || "")}</td>`}
      ${cols.map(([k, , d]) => `<td class="num">${k === "val" ? sgn(r[k], d) : fmt(r[k], d)}</td>`).join("")}</tr>`).join("");
    // career per-game averages, weighted by games (minutes for MPG-weighted rates)
    const G = rows.reduce((s, r) => s + (r.g || 0), 0);
    const wavg = (k, w = (r) => r.g || 0) => { let n = 0, d = 0; rows.forEach((r) => { if (isNum(r[k])) { n += w(r) * r[k]; d += w(r); } }); return d ? n / d : null; };
    const totals = rows.length > 1 ? `<tr class="total"><td class="l"><b>Career</b></td><td class="l faint small">${rows.length} seasons</td>${IS_PRO ? "" : "<td></td>"}
      ${cols.map(([k, , d]) => `<td class="num">${k === "g" ? G : ["fg", "tp", "ft", "ts", "usg"].includes(k) ? "" : k === "val" ? sgn(wavg(k, (r) => (r.g || 0) * (r.mpg || 0)), d) : fmt(wavg(k), d)}</td>`).join("")}</tr>` : "";
    return `<div class="tbl-wrap"><table class="career"><thead><tr><th class="l nosort">Season</th><th class="l nosort">Team</th>${IS_PRO ? "" : `<th class="nosort">Yr</th>`}${cols.map(([, l, , t]) => `<th class="nosort" title="${esc(t || "")}">${l}</th>`).join("")}</tr></thead><tbody>${body}${totals}</tbody></table></div>`;
  }
  async function viewPlayer(slug, params, pidArg) {
    const [d] = await Promise.all([get("players.json"), teams()]);
    const pid = Number(pidArg);
    const p = d.players.find((x) => x.pid === pid && slugify(x.team) === slug) || d.players.find((x) => x.pid === pid);
    const [shard, lg] = await Promise.all([get(`players/${slug}.json`, true), get("shots_league.json", true)]);
    const rec = (shard && shard.players[String(pid)]) || { career: [], zones: {}, shots: {} };
    if (!p && !rec.career.length) { app.innerHTML = `<div class="card">Player not found. <a href="#/players">All players</a></div>`; return; }
    const name = p ? p.name : `Player ${pid}`, team = p ? p.team : (shard && shard.team);
    document.title = [name, team, "hoop2vec"].filter(Boolean).join(" · ");
    const t = TEAMS[team];
    const stat = (k, v, r = "") => `<div class="tile"><span class="k">${k}</span><span class="v num">${v}</span><span class="r">${r}</span></div>`;
    const tiles = p ? [
      stat("Value", sgn(p.value), p.value_rank ? `#${p.value_rank} · per 100 vs avg ${LG}` : `per 100 vs avg ${LG}`),
      stat("Impact", sgn(p.impact), p.impact_rank ? `#${p.impact_rank} · team pts per 100` : "team pts per 100"),
      stat("Points", fmt(p.ppg), "per game"), stat("Rebounds", fmt(p.rpg), "per game"), stat("Assists", fmt(p.apg), "per game"),
      stat("True shooting", fmt(p.ts), `${fmt(p.fg_pct)} FG% · ${fmt(p.tp_pct)} 3P%`), stat("Minutes", fmt(p.mpg), `${p.g} games`),
      stat("Availability", isNum(p.avail) ? pct(p.avail) : "–", "chance to play next game"),
    ].join("") : "";
    const seasons = [...new Set([...Object.keys(rec.zones || {}), ...Object.keys(rec.shots || {})])].map(Number).sort((a, b) => b - a);
    let season = Number(params.get("season")) || seasons[0];
    if (!seasons.includes(season)) season = seasons[0];
    let mode = params.get("view") === "zones" ? "zones" : "loc";
    const bio = p ? [p.pos, htFmt(p.ht), IS_PRO ? (p.cls ? (p.cls === "R" ? "Rookie" : `Year ${p.cls}`) : "") : p.cls, p.role, p.conf].filter(Boolean) : [];
    app.innerHTML = `
      <div class="card team-card" data-tc="${esc(tcOf(t))}">
        <div class="team-hero">${logo(t, "lg")}<div class="meta"><h1>${esc(name)}</h1>
          <div class="badges">${team ? `<a class="pill acc" href="#/team/${slugify(team)}">${esc(team)}</a>` : ""}${bio.map((b) => `<span class="pill">${esc(b)}</span>`).join("")}${p && p.status ? injPill(p) : ""}</div></div>
          <a href="#/players${team ? `?team=${encodeURIComponent(team)}` : ""}">All ${esc(team || "")} players →</a></div>
      </div>
      ${tiles ? `<div class="section tiles">${tiles}</div>` : ""}
      <div class="section grid g2 top">
        <div class="card"><div class="chart-head"><h2>Shot chart</h2><div class="controls">
          ${seasons.length ? `<select id="shseason" aria-label="Season">${seasons.map((s) => `<option value="${s}" ${s === season ? "selected" : ""}>${seasonLabel(s)}</option>`).join("")}</select>` : ""}
          <span id="shmode"></span></div></div>
          <div id="shchart"></div><p class="note" id="shnote"></p></div>
        <div class="card"><h2>By zone</h2><div id="shzones"></div>
          <p class="note">From play-by-play, ${IS_PRO ? "regular season and playoffs" : "every game"}. Lg = the ${LG} average from that zone that season; Diet = share of the player's shots / the league's. +/− needs 5+ attempts.</p></div>
      </div>
      <div class="section card flush"><div style="padding:16px 20px 6px"><h2>Career</h2>
        <p class="note" style="margin-top:-4px">${ESPN_ONLY ? `Per-game averages from box scores (${IS_PRO ? `${LEAGUE.toUpperCase()} since 2008, regular season and playoffs` : "since 2018–19"}).` : "Every D-I season since 2007–08, from aggregated season stats."} A player who changed teams mid-season has a line for each team.</p></div>
        ${careerTable(rec.career, d.season)}</div>`;
    const draw = () => {
      const has = rec.shots && rec.shots[season];
      if (!has && mode === "loc") mode = "zones";
      $("#shmode").innerHTML = has ? seg("shm", [["loc", "Locations"], ["zones", "Zones"]], mode) : "";
      if (has) onSeg("shm", (v) => { mode = v; draw(); });
      $("#shchart").innerHTML = seasons.length ? shotChart(String(season), mode, rec, lg) : `<p class="muted">No play-by-play shots yet.</p>`;
      $("#shzones").innerHTML = seasons.length ? zoneTable(String(season), rec, lg) : `<p class="muted">No play-by-play shots yet.</p>`;
      const L = lg && lg.seasons[String(season)];
      $("#shnote").innerHTML = !seasons.length ? "" : (mode === "loc" && has
        ? `Each dot is a one-foot spot on the floor: bigger = more attempts. Color = the player's FG% in that zone vs the ${LG} average (blue above, red below, ±10 points at full color).`
        : `Zones colored by the player's FG% vs the ${LG} average from there (blue above, red below, ±10 points at full color).`)
        + (L && L.scheme !== "full" ? ` The play-by-play didn't record ${L.scheme === "coarse" ? "shot distances or locations" : "court locations"} this season, so zones are broader.` : "")
        + (!has && L && L.scheme === "full" ? " Exact spots weren't kept for this season, so the chart shows zones." : "");
    };
    draw();
    const sel = $("#shseason");
    if (sel) sel.addEventListener("change", () => { season = Number(sel.value); mode = "loc"; draw(); });
  }

  // ================================================================ PRO (NBA / WNBA) PROSPECTS
  const MONTH = IS_W ? "April" : "June";
  let XV = {};
  function prospectViews(d) {
    const T = d.thresholds || [5, 14, 30, 60], sw = d.success_ws, st = d.star_ws, w = d.window;
    const tierLab = IS_W ? ["Top " + T[0], "1st round", "Top " + T[2], "Drafted"] : ["Top 5", "Lottery", "1st round", "Drafted"];
    const tierKey = T.map((t) => "p" + t);
    const yrs = `the first ${w} ${PRO} seasons`;
    XV = {
      draft: tierKey.map((k, i) => [k, tierLab[i], "pct", i === 3 ? `P(drafted at all this ${MONTH})` : `P(picked in the top ${T[i]} this ${MONTH})`]).concat([
        ["p_success", `${PRO} success`, "pct", `P(${sw}+ Win Shares in ${yrs})`], ["bpm", "BPM", 1, `Box plus/minus this season (${RATE_SRC})`],
        ["pts", "PTS", 1], ["reb", "REB", 1], ["ast", "AST", 1]]),
      success: [["p_success", `${PRO} success`, "pct", `P(${sw}+ Win Shares in ${yrs}): an established rotation player`],
        ["p_star", "Star start", "pct", `P(${st}+ Win Shares in ${yrs})`], ["exp_ws", "Exp. WS", 1, `Expected Win Shares, first ${w} ${PRO} seasons`],
        [tierKey[1], tierLab[1], "pct"], ["rate", "Comp hit rate", "rate", `Of the 25 most similar finished college careers at the same stage: share that became ${PRO} rotation players`],
        ["college", `Closest ${PRO} comps`, "comps", `College players with the most similar projected ${PRO} profile at the same stage (click a row for details)`]],
      stats: [["mpg", "MPG", 1], ["pts", "PTS", 1], ["reb", "REB", 1], ["ast", "AST", 1], ["stl", "STL", 1], ["blk", "BLK", 1],
        ["bpm", "BPM", 1], ["obpm", "OBPM", 1], ["dbpm", "DBPM", 1], ["usg", "Usg%", 1], ["ts", "TS%", 1], ["ast_pct", "Ast%", 1],
        ["to_pct", "TO%", 1, "", true], ["blk_pct", "Blk%", 1], ["stl_pct", "Stl%", 1], ["tp_pct", "3P%", 1], ["tpa", "3PA", 1]].concat(IS_W ? [["ht", "Ht", 0, "Height (inches)"]] : [["rec", "Recruit", 1]]),
    };
    return { T, tierKey, tierLab };
  }
  const XF = { sort: "board", dir: 1, view: "draft", q: "", cls: "", conf: "", limit: 60 };
  const XOPEN = new Set();
  const NBA_DIM = [["usg_pct", "Usage"], ["ts_pct", "True shooting"], ["tpar", "3PA rate"], ["ftr", "FT rate"], ["ast_pct", "Assist%"],
    ["tov_pct", "Turnover%"], ["orb_pct", "Off. reb%"]].concat(IS_W ? [["trb_pct", "Total reb%"], ["stl_pct", "Steal%"], ["blk_pct", "Block%"], ["ws_per_40", "WS / 40"]]
    : [["drb_pct", "Def. reb%"], ["stl_pct", "Steal%"], ["blk_pct", "Block%"], ["bpm", "BPM"]]);
  let XD = { window: 4, first: 2009, last: 2026 };
  const statLine = (l) => !l ? "" : `${fmt(l.pts)} pts · ${fmt(l.trb)} reb · ${fmt(l.ast)} ast${isNum(l.fg3_pct) && l.fg3a >= 0.5 ? ` · ${(100 * l.fg3_pct).toFixed(0)}% 3P` : ""}`;
  function prospectDetail(p) {
    const w = XD.window, wy = `first ${w} yrs`;
    const prof = NBA_DIM.map(([k, lab]) => {
      const v = p.proj_pct ? p.proj_pct[k] : null;
      return `<div class="profile-row" style="grid-template-columns:110px minmax(0,1fr) 40px"><span class="lab">${lab}</span><div class="pct-track"><span style="width:${Math.max(3, 100 * (v ?? 0))}%;background:var(--accent)"></span></div><span class="small faint num" style="text-align:right">${v == null ? "" : ord(100 * v)}</span></div>`;
    }).join("");
    const r = p.rate || {};
    const col = (p.college || []).map((c) => `<tr><td class="l"><b>${esc(c.name)}</b><div class="small faint">${esc(c.cls || "")} at ${esc(c.team)}, ${seasonLabel(c.season)} · similarity ${c.sim}</div></td>
      <td class="num">${c.pick ? "#" + c.pick : "undrafted"}</td><td class="l small">${esc(c.pos || "")} · ${statLine(c.line)}</td><td class="num"><b>${fmt(c.ws, 1)}</b><div class="small faint">${c.seasons >= w ? wy : c.done ? `${c.seasons} of first ${w} yrs` : c.seasons + (c.seasons === 1 ? " season" : " seasons") + " so far"}</div></td></tr>`).join("");
    const imp = IS_W ? "ws_per_40" : "bpm";
    const sty = (p.style || []).map((c) => `<tr><td class="l"><b>${esc(c.name)}</b><div class="small faint">${esc(c.pos || "")} · ${esc(c.years.split("–")[0] === c.years.split("–")[1] ? c.years.split("–")[0] : c.years)}</div></td><td class="l small">${statLine(c.line)}</td><td class="num">${IS_W ? fmt(c[imp], 3) : sgn(c[imp])}</td></tr>`).join("");
    return `${p.pid ? `<p class="xd-link" style="margin:6px 2px 0"><a href="${playerHref(p.team, p.pid)}">${esc(p.name)}: shot chart and career stats →</a></p>` : ""}<div class="grid xdet" style="padding:6px 2px">
      <div><h3>Projected ${PRO} profile</h3><p class="note" style="margin:-2px 0 8px">What the player's college game translates to in the first ${PRO} seasons, as a percentile among ${PRO} players (${IS_W ? "1,000" : "2,000"}+ minutes).</p>${prof}
        <p class="note">Comp hit rate: of the ${r.n || 25} most similar finished college careers at this stage, ${pct(r.nba)} reached the ${PRO} and ${pct(r.success)} became rotation players.</p></div>
      <div><h3>College comps → what they became</h3><p class="note" style="margin:-2px 0 8px">Past college players at the same stage whose game projected most like this player's, each season measured against that year's D-I average. ${PRO} line = first ${w} ${PRO} seasons.</p>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Player</th><th class="nosort">Pick</th><th class="l nosort">${PRO}</th><th class="nosort">WS</th></tr></thead><tbody>${col || `<tr><td class="faint l" colspan="4">No comps.</td></tr>`}</tbody></table></div></div>
      <div><h3>Plays like</h3><p class="note" style="margin:-2px 0 8px">Established ${PRO} players (${IS_W ? "2,000" : "5,000"}+ minutes, internationals included) whose style is closest to this player's projected one: usage, shot mix, rebounding, passing, and defense. It matches how the player plays, not how good the player will be. Line = career average in ${XD.first}–${XD.last}.</p>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">${PRO} player</th><th class="l nosort">Line</th><th class="nosort">${IS_W ? "WS/40" : "BPM"}</th></tr></thead><tbody>${sty}</tbody></table></div></div></div>`;
  }

  async function viewProspects() {
    const [d] = await Promise.all([get("prospects.json"), teams()]);
    const P = d.players;
    const { tierKey, tierLab } = prospectViews(d);
    // projected draft order = expected draft value (same as prospects.py draft_value): each tier's probability times
    // the average value of its picks on a steep pick-value curve, so the likeliest high picks come first
    const T = d.thresholds || [5, 14, 30, 60], vs = (4 * T[T.length - 1]) / 60, val = (k) => 1 / (1 + (k - 1) / vs);
    const tierVal = T.map((t, i) => { const lo = i ? T[i - 1] : 0; let a = 0; for (let k = lo + 1; k <= t; k++) a += val(k); return a / (t - lo); });
    P.forEach((p) => { if (!isNum(p.draft_value)) p.draft_value = T.reduce((s, t, i) => s + (p["p" + t] - (i ? p["p" + T[i - 1]] : 0)) * tierVal[i], 0); });
    P.slice().sort((a, b) => b.draft_value - a.draft_value).forEach((p, i) => { p.board = i + 1; });
    XD = { window: d.window, first: d.pro_first || 2009, last: d.pro_last || 2026 };
    const confs = [...new Set(P.map((p) => p.conf).filter(Boolean))].sort();
    // each board is ranked by the number it shows (ties: overall draft score)
    const board = (key, title, note, head, fmtv) => `<div class="card"><h2>${title}</h2><p class="note" style="margin-top:-4px">${note}</p>
        <div class="odds-row lb-row pros-head"><span class="span">${head}</span></div>${P.slice().sort((a, b) => b[key] - a[key] || b.draft_score - a.draft_score).slice(0, 10).map((p, i) => `
        <div class="odds-row lb-row linkrow"><span class="faint num">${i + 1}</span>
          <span class="teamcell" style="font-weight:500">${logo(TEAMS[p.team])}<span class="nm lb-nm">${playerLink(p, "stretch")}<span class="faint small">${esc(p.cls || "")} · ${esc(p.team)}</span></span></span>
          <div class="pbar lb-bar"><span style="width:${(100 * p[key] / Math.max(...P.map((x) => x[key]))).toFixed(1)}%"></span></div><div class="num" style="text-align:right;font-weight:600">${fmtv(p)}</div></div>`).join("")}</div>`;
    // projected draft order, with the three tier probabilities that explain it
    const tiers = [0, 1, 2];
    const draftBoard = () => `<div class="card"><h2>Projected draft order</h2><p class="note" style="margin-top:-4px">College players ranked by where they're likeliest to be picked this ${MONTH}, weighting high picks most. Columns: chance of going in each range.</p>
        <div class="odds-row db-row db-head pros-head"><span></span><span></span>${tiers.map((i) => `<span class="num">${tierLab[i].replace("1st round", "1st rd")}</span>`).join("")}</div>
        ${P.slice().sort((a, b) => a.board - b.board).slice(0, 10).map((p) => `
        <div class="odds-row db-row linkrow"><span class="faint num">${p.board}</span>
          <span class="teamcell" style="font-weight:500">${logo(TEAMS[p.team])}<span class="nm lb-nm">${playerLink(p, "stretch")}<span class="faint small">${esc(p.cls || "")} · ${esc(p.team)}</span></span></span>
          ${tiers.map((i) => `<span class="num db-p${i === 0 ? " lead" : ""}">${pct(p[tierKey[i]])}</span>`).join("")}</div>`).join("")}</div>`;
    const bt = d.backtest;
    app.innerHTML = `
      <div class="page-head"><div><h1>${d.draft_year} ${PRO} Prospects</h1>
        <p class="sub">Two models, built on every D-I player-season since ${d.train ? d.train.first || (IS_W ? 2019 : 2008) : IS_W ? 2019 : 2008}. The draft model predicts where college players get picked this ${MONTH}. The success model predicts whether a player becomes a ${PRO} rotation player, meaning ${d.success_ws}+ Win Shares in the first ${d.window} seasons. Win Shares estimate how many wins a player added. Both are trained only on finished seasons and tested on drafts and careers they never saw. ${IS_W ? "College players only. The WNBA has just 36 picks and 144 roster spots, so even good college players often don't stick. The women's history is also shorter (box scores since 2019), so these models are less sure than the men's." : "College players only, so international and G League prospects push real picks later than board slots. Early in the season, ratings lean on last season and recruiting."}</p></div></div>
      <div class="grid g2 pros-pair">${draftBoard()}
        ${board("p_success", `Best ${PRO} bets`, `College players likeliest to become established ${PRO} rotation players: ${d.success_ws}+ Win Shares in the first ${d.window} ${PRO} seasons.`,
                `Chance of ${d.success_ws}+ Win Shares in ${d.window} seasons`, (p) => pct(p.p_success))}</div>
      <div class="section controls">
        <input type="search" id="xq" placeholder="Search prospects or teams…" style="width:230px" value="${esc(XF.q)}" aria-label="Search prospects">
        <select id="xcls" aria-label="Class"><option value="">All classes</option>${["Fr", "So", "Jr", "Sr"].map((c) => `<option ${c === XF.cls ? "selected" : ""}>${c}</option>`).join("")}</select>
        <select id="xconf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === XF.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>
        ${seg("xview", [["draft", "Draft"], ["success", `${PRO} success`], ["stats", "Stats"]], XF.view)}
      </div>
      <div class="card flush tbl-wrap"><table id="xtbl" class="ratings-table"></table></div>
      <div id="xmore" style="margin-top:10px"></div>
      ${prospectMethod(d, bt)}`;
    const redraw = () => { XF.limit = 60; drawProspects(P); };
    $("#xq").addEventListener("input", (e) => { XF.q = e.target.value; redraw(); });
    $("#xcls").addEventListener("change", (e) => { XF.cls = e.target.value; redraw(); });
    $("#xconf").addEventListener("change", (e) => { XF.conf = e.target.value; redraw(); });
    onSeg("xview", (v) => { XF.view = v; XF.sort = v === "success" ? "p_success" : "board"; XF.dir = v === "success" ? -1 : 1; redraw(); });
    drawProspects(P);
  }

  function drawProspects(P) {
    const cols = XV[XF.view];
    const q = XF.q.toLowerCase();
    let rows = P.filter((p) => (!XF.cls || p.cls === XF.cls) && (!XF.conf || p.conf === XF.conf) && (!q || p.name.toLowerCase().includes(q) || p.team.toLowerCase().includes(q)));
    const dist = {};
    cols.forEach(([k]) => (dist[k] = rows.map((p) => p[k]).filter(isNum)));
    const k = XF.sort, dr = XF.dir;
    rows.sort((a, b) => {
      const x = a[k], y = b[k];
      if (typeof x === "string" || typeof y === "string") return dr * String(x ?? "~").localeCompare(String(y ?? "~"));
      return dr * ((x ?? -1e9) - (y ?? -1e9));
    });
    const n = rows.length, shown = rows.slice(0, XF.limit);
    const th = (key, label, title = "", cls = "") => `<th data-k="${key}" class="${cls} ${k === key ? "sorted" : ""}" title="${esc(title)}" scope="col">${label}${k === key ? (dr > 0 ? " ↑" : " ↓") : ""}</th>`;
    const head = `<thead><tr>${th("board", "Board", "Projected order among college players (draft model)", "rankcol")}${th("name", "Player", "", "l")}${th("team", "Team", "", "l")}${IS_W ? "" : th("age", "Age", "Age on draft day")}${cols.map(([c, l, , t]) => c === "comps" ? `<th class="l nosort" title="${esc(t)}">${l}</th>` : th(c, l, t || "")).join("")}</tr></thead>`;
    const ncol = cols.length + (IS_W ? 3 : 4);
    const body = shown.map((p) => {
      const cells = cols.map(([c, , f, , inv]) => {
        const v = p[c];
        if (c === "comps") return `<td class="l small wrap" style="min-width:220px">${(v || []).slice(0, 3).map((x) => esc(x.name)).join(", ")}</td>`;
        if (f === "rate") return `<td class="num">${v && isNum(v.success) ? pct(v.success) : "–"}</td>`;
        if (f === "pct") return `<td><span class="heat num" style="background:color-mix(in srgb, var(--accent) ${Math.round(Math.min(1, v || 0) * 40)}%, transparent)">${v < 0.005 ? "<1%" : pct(v)}</span></td>`;
        return `<td><span class="heat num" style="${heat(pctRank(dist[c], v), inv === true)}">${fmt(v, f)}</span></td>`;
      }).join("");
      // the name opens the player page; the rest of the row, or the arrow, opens the comps below it
      const open = XOPEN.has(p.pid);
      return `<tr class="xrow" data-pid="${p.pid}" title="Click for ${PRO} comps. The name opens the player's stats page."><td class="rankcol">${p.board}</td><td class="l">${playerLink(p)}<button type="button" class="xtog" aria-expanded="${open}" aria-label="${open ? "Hide" : "Show"} ${PRO} comps for ${esc(p.name)}">${open ? "▾" : "▸"}</button><div class="small faint">${esc([p.cls, typeof p.ht === "number" ? htFmt(p.ht) : p.ht, p.role].filter(Boolean).join(" · "))}</div></td>
        <td class="l">${TEAMS[p.team] ? teamLink(p.team) : esc(p.team)}</td>${IS_W ? "" : `<td class="num">${fmt(p.age, 1)}</td>`}${cells}</tr>`
        + (XOPEN.has(p.pid) ? `<tr class="xdetail"><td colspan="${ncol}" class="l" style="white-space:normal;background:var(--surface-2)">${prospectDetail(p)}</td></tr>` : "");
    }).join("");
    const tbl = $("#xtbl");
    tbl.innerHTML = head + `<tbody>${body || `<tr><td class="l faint" colspan="9">No prospects match.</td></tr>`}</tbody>`;
    $$("tr.xrow", tbl).forEach((tr) => tr.addEventListener("click", (e) => {
      if (e.target.closest("a")) return;
      const id = +tr.dataset.pid, kb = !!e.target.closest(".xtog");
      if (XOPEN.has(id)) XOPEN.delete(id); else XOPEN.add(id);
      drawProspects(P);
      // the table is redrawn, so put keyboard focus back on the same arrow
      if (kb) { const b = $$("tr.xrow", tbl).find((r) => +r.dataset.pid === id); if (b) $(".xtog", b).focus(); }
    }));
    $$("th[data-k]", tbl).forEach((h) => h.addEventListener("click", () => {
      const key = h.dataset.k;
      if (XF.sort === key) XF.dir *= -1;
      else { XF.sort = key; const spec = cols.find((c) => c[0] === key); XF.dir = ["board", "name", "team", "age"].includes(key) || (spec && spec[4] === true) ? 1 : -1; }
      drawProspects(P);
    }));
    $("#xmore").innerHTML = n > shown.length ? `<span class="small muted">Showing ${shown.length} of ${n} prospects.</span> <button class="chip" id="xm1">Show 100 more</button> <button class="chip" id="xm2">Show all</button>` : `<span class="small muted">${n} prospects.</span>`;
    if (n > shown.length) {
      $("#xm1").addEventListener("click", () => { XF.limit += 100; drawProspects(P); });
      $("#xm2").addEventListener("click", () => { XF.limit = n; drawProspects(P); });
    }
  }

  function prospectMethod(d, bt) {
    if (!bt) return "";
    const D = bt.draft, S = bt.success;
    const T = d.thresholds || [5, 14, 30, 60], w = S.window;
    const slotT = IS_W ? `Top ${T[0]} (AUC)` : "Lottery picks (AUC)", t1 = IS_W ? "First-round" : "Actual";
    const yrs = `${w}-yr`;
    const row = (lab, a, b, c, best) => `<tr><td class="l">${lab}</td><td class="num ${best === 0 ? "best" : ""}">${a}</td><td class="num ${best === 1 ? "best" : ""}">${b}</td>${c !== undefined ? `<td class="num ${best === 2 ? "best" : ""}">${c}</td>` : ""}</tr>`;
    const slots = Object.entries(d.by_slot).map(([k, v]) => `<tr><td class="l">Picks ${k}</td><td class="num">${v.n}</td><td class="num">${pct(v.success)}</td><td class="num">${pct(v.star)}</td><td class="num">${fmt(v.median_ws)}</td></tr>`).join("");
    return `<div class="section prose" style="max-width:none">
      <h2>How the prospect models work</h2>
      <div class="grid g2">
        <div class="card"><h2>Draft model</h2>
          <p class="small muted">Gradient-boosted classifiers give each player-season the chance of being picked in the top ${T.slice(0, 3).join(", ")}, or ${T[3]} that ${MONTH}. Gradient boosting builds one model out of hundreds of small decision trees. Labels are ${IS_W ? "WNBA draft records, matched to college players by name, timing, and school" : "each player's recorded draft pick"}, counted only on a player's final college season. The board orders players by expected draft value, which weights high picks most. Backtest: drafts ${D.years[0]}–${D.years[1]}, each predicted by a model trained only on earlier drafts.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Test</th><th class="nosort">Model</th><th class="nosort">Baseline</th></tr></thead><tbody>
            ${row("Who gets drafted (AUC)", fmt(D.model.auc_drafted, 3), fmt(D.baseline.auc_drafted, 3), undefined, D.model.auc_drafted >= D.baseline.auc_drafted ? 0 : 1)}
            ${row(slotT, fmt(D.model.auc_lottery, 3), fmt(D.baseline.auc_lottery, 3), undefined, D.model.auc_lottery >= D.baseline.auc_lottery ? 0 : 1)}
            ${row("Draft order of picked players (Spearman)", fmt(D.model.spearman_pick, 2), fmt(D.baseline.spearman_pick, 2), undefined, D.model.spearman_pick >= D.baseline.spearman_pick ? 0 : 1)}
            ${row(IS_W ? `Actual draftees in the top ${T[1]} (avg)` : "Actual draftees in the top 30 (avg)", fmt(D.model.top30_hits, 1), fmt(D.baseline.top30_hits, 1), undefined, D.model.top30_hits >= D.baseline.top30_hits ? 0 : 1)}
          </tbody></table></div><p class="note">Baseline: a logistic model on ${IS_W ? "class, BPM, and height (recruiting and birth-date data aren't available for women's college players)" : "recruiting score, BPM, and age"}.</p></div>
        <div class="card"><h2>${PRO} success model</h2>
          <p class="small muted">Regularized logistic and Poisson models on about 70 college features. Regularized means the weights are pulled toward zero, so the model doesn't chase noise. Success means ${S.success_ws}+ Win Shares in the first ${S.window} ${PRO} seasons ${IS_W ? "(the rookie season starts a month after the draft)" : "after college"}, and a "star start" is ${S.star_ws}+. ${PRO} careers are matched to college players by ${IS_W ? "draft records, then name and timing" : "name, timing, and age"}. A player who never reaches the ${PRO} counts as zero. Backtest: classes ${S.years[0]}–${S.years[1]}, each predicted at its final college season by a model trained on earlier classes.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Test</th><th class="nosort">Model</th><th class="nosort">Baseline</th><th class="nosort">Draft slot</th></tr></thead><tbody>
            ${row("All players: log loss ↓", fmt(S.model.ll_all, 4), fmt(S.baseline.ll_all, 4), "–", S.model.ll_all <= S.baseline.ll_all ? 0 : 1)}
            ${row("Drafted players: success (AUC)", fmt(S.model.auc_drafted, 3), fmt(S.baseline.auc_drafted, 3), fmt(S.draft_slot.auc_drafted, 3), [S.model.auc_drafted, S.baseline.auc_drafted, S.draft_slot.auc_drafted].indexOf(Math.max(S.model.auc_drafted, S.baseline.auc_drafted, S.draft_slot.auc_drafted)))}
            ${row(`Drafted players: ${yrs} Win Shares (Spearman)`, fmt(S.model.spearman_ws_drafted, 2), "–", fmt(S.draft_slot.spearman_ws_drafted, 2), S.model.spearman_ws_drafted >= S.draft_slot.spearman_ws_drafted ? 0 : 2)}
          </tbody></table></div>
          <p class="note">${S.draft_slot.auc_drafted > S.model.auc_drafted ? `Draft position still predicts ${PRO} success better (AUC ${fmt(S.draft_slot.auc_drafted, 3)} vs ${fmt(S.model.auc_drafted, 3)}). Teams see workouts, medicals, and context that box scores don't` : `The model ranks drafted players' ${PRO} success at least as well as draft position (AUC ${fmt(S.model.auc_drafted, 3)} vs ${fmt(S.draft_slot.auc_drafted, 3)}), though with few classes the gap is noisy`}. AUC is the chance a random success is ranked above a random miss. Model and slot together score ${fmt(S.combined.auc_drafted, 3)}.</p></div>
      </div>
      <div class="section grid g2">
        <div class="card"><h2>Out of sample: the ${D.last_draft.year} draft</h2><p class="note" style="margin-top:-4px">The model's pre-draft college board (trained only on earlier drafts) vs where players actually went.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="nosort">Board</th><th class="l nosort">Player</th><th class="l nosort">Team</th><th class="nosort">P(${IS_W ? "top " + T[1] : "1st rd"})</th><th class="nosort">Actual pick</th></tr></thead><tbody>
          ${D.last_draft.board.map((r) => `<tr><td class="num">${r.rank}</td><td class="l">${esc(r.name)}</td><td class="l faint">${esc(r.team)}</td><td class="num">${pct(r.p30 ?? r["p" + T[1]])}</td><td class="num ${r.pick == null ? "faint" : r.pick <= T[1] * (IS_W ? 1 : 30 / 14) ? "pos" : ""}">${r.pick == null ? "undrafted / returned" : "#" + r.pick}</td></tr>`).join("")}</tbody></table></div></div>
        <div class="card"><h2>Out of sample: the ${S.last_class.year} class, ${S.window} years on</h2><p class="note" style="margin-top:-4px">The success model's top 20 at draft time (trained on earlier classes) and what happened.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="nosort">#</th><th class="l nosort">Player</th><th class="nosort">P(success)</th><th class="nosort">Pick</th><th class="nosort">${yrs} WS</th></tr></thead><tbody>
          ${S.last_class.board.map((r) => `<tr><td class="num">${r.rank}</td><td class="l">${esc(r.name)} <span class="faint small">${esc(r.team)}</span></td><td class="num">${pct(r.p_success)}</td><td class="num">${r.pick == null ? "undrafted" : "#" + r.pick}</td><td class="num ${r.success ? "pos" : "faint"}">${fmt(r.ws, 1)}</td></tr>`).join("")}</tbody></table></div></div>
      </div>
      ${bt.comps ? `<div class="section card"><h2>How the ${PRO} comps work</h2>
        <p class="small muted">A translation model (multi-output ridge regression) learns how a college profile turns into a ${PRO} profile over a player's first ${S.window} seasons. It's trained on ${bt.comps.n_players.toLocaleString()} college players who reached the ${PRO}, ${bt.comps.classes[0]}–${bt.comps.classes[1]}. College comps are past college players at the same stage (same class${IS_W ? "" : ", age within 1.5 years"}) whose projected ${PRO} profile and height are closest. "Plays like" comps are established ${PRO} players whose actual style is closest to the projection, leaving out level (${IS_W ? "WS/40" : "BPM"}). Every rate is measured against its own season, so a 2010 player and a 2026 player compare fairly. To validate, each held-out class's five comps, chosen from earlier classes, predict the player's real ${PRO} profile. R² is the share of the variation explained (1 = all of it). ${(() => { const m = (o) => Object.values(o).reduce((a, b) => a + b, 0) / Object.keys(o).length, l = m(bt.comps.learned), r = m(bt.comps.raw);
          return `Learned comps ${l > r + 0.01 ? "beat" : l < r - 0.01 ? "trail" : "are about as good as"} comps picked on raw college stats on average (R² ${fmt(l, 2)} vs ${fmt(r, 2)})${l <= r + 0.01 ? ", but they add the projected pro profile that raw stats can't" : ""}.`; })()}${bt.comps.plays_like ? ` For "plays like," a held-out player's own ${PRO} career ranks in the top 25 of the ${bt.comps.plays_like.pool.toLocaleString()} established pros ${pct(bt.comps.plays_like.top25)} of the time (top 5: ${pct(bt.comps.plays_like.top5)}).` : ""}</p>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">${PRO} dimension</th>${Object.keys(bt.comps.translation_r2).map((k) => `<th class="nosort">${esc(bt.comps.labels[k] || k)}</th>`).join("")}</tr></thead><tbody>
          <tr><td class="l">Translation model R²</td>${Object.values(bt.comps.translation_r2).map((v) => `<td class="num">${fmt(v, 2)}</td>`).join("")}</tr>
          <tr><td class="l">Learned comps R²</td>${Object.values(bt.comps.learned).map((v) => `<td class="num">${fmt(v, 2)}</td>`).join("")}</tr>
          <tr><td class="l">Raw-stat comps R²</td>${Object.values(bt.comps.raw).map((v) => `<td class="num">${fmt(v, 2)}</td>`).join("")}</tr></tbody></table></div>
        <p class="note">Out-of-sample. Rebounding, blocks, assists, and 3-point volume carry over from college. Efficiency and overall impact (true shooting, ${IS_W ? "WS/40" : "BPM"}) are much harder to see coming.</p></div>` : ""}
      <div class="section grid g3">
        <div class="card"><h2>Calibration</h2><p class="note" style="margin-top:-4px">Out-of-sample P(success) vs what happened (before the small Platt correction the live model applies).</p>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Bin</th><th class="nosort">Players</th><th class="nosort">Pred.</th><th class="nosort">Obs.</th></tr></thead><tbody>
          ${S.calibration.map((c) => `<tr><td class="l">${Math.round(100 * c.lo)}–${Math.round(100 * c.hi)}%</td><td class="num">${c.n.toLocaleString()}</td><td class="num">${pct(c.pred, 1)}</td><td class="num">${pct(c.obs, 1)}</td></tr>`).join("")}</tbody></table></div></div>
        <div class="card"><h2>What drives ${PRO} success</h2><p class="note" style="margin-top:-4px">Standardized weights in the success model (log-odds per SD).</p>
          <ul class="clean plus">${d.drivers.up.map((x) => `<li>${esc(x.f)} <span class="faint num">${sgn(x.w, 2)}</span></li>`).join("")}</ul>
          <ul class="clean minus" style="margin-top:8px">${d.drivers.down.map((x) => `<li>${esc(x.f)} <span class="faint num">${sgn(x.w, 2)}</span></li>`).join("")}</ul>
          <p class="note">${IS_W ? "Class stands in for age: the same production as a freshman or sophomore is worth far more than as a senior." : "Youth matters most: the same production at 19 is worth far more than at 23."}</p></div>
        <div class="card"><h2>History by draft slot</h2><p class="note" style="margin-top:-4px">College players drafted ${d.train.success_classes[0]}–${d.train.success_classes[1]}.</p>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Slot</th><th class="nosort">n</th><th class="nosort">Success</th><th class="nosort">Star</th><th class="nosort">Med. WS</th></tr></thead><tbody>${slots}</tbody></table></div></div>
      </div></div>`;
  }

  // ================================================================ TEAM
  function lineChart(el, pts, color, label) {
    if (pts.length < 2) { el.innerHTML = `<p class="faint small">Not enough games yet.</p>`; return; }
    const W = 560, H = 210, P = { l: 34, r: 14, t: 14, b: 24 };
    const ys = pts.map((p) => p.y);
    let lo = Math.min(...ys), hi = Math.max(...ys);
    const pad = Math.max(2, (hi - lo) * 0.15); lo -= pad; hi += pad;
    const x = (i) => P.l + (i / (pts.length - 1)) * (W - P.l - P.r);
    const y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
    const path = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.y).toFixed(1)}`).join("");
    let grid = "";
    for (let i = 0; i <= 4; i++) {
      const v = lo + ((hi - lo) * i) / 4;
      grid += `<line class="grid-line" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${P.l - 6}" y="${y(v) + 3}" text-anchor="end">${v.toFixed(0)}</text>`;
    }
    const labels = [0, Math.floor(pts.length / 2), pts.length - 1].map((i) => `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${pts[i].x.slice(5)}</text>`).join("");
    const last = pts[pts.length - 1];
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">
      ${grid}<path d="${path}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <line class="hover-line" id="hl" x1="0" x2="0" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      <circle id="hd" r="4" fill="${color}" stroke="var(--surface)" stroke-width="2" style="display:none"/>
      <circle cx="${x(pts.length - 1)}" cy="${y(last.y)}" r="4" fill="${color}" stroke="var(--surface)" stroke-width="2"/>${labels}
      <text x="${x(pts.length - 1) - 8}" y="${y(last.y) - 9}" text-anchor="end" style="fill:var(--text);font-weight:600">${last.y.toFixed(1)} · #${last.r}</text>
      <rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="hz"/></svg>`;
    const svg = $("svg", el), hz = $("#hz", el), hl = $("#hl", el), hd = $("#hd", el);
    hz.addEventListener("mousemove", (e) => {
      const b = svg.getBoundingClientRect();
      const fx = ((e.clientX - b.left) / b.width) * W;
      const i = Math.max(0, Math.min(pts.length - 1, Math.round(((fx - P.l) / (W - P.l - P.r)) * (pts.length - 1))));
      hl.setAttribute("x1", x(i)); hl.setAttribute("x2", x(i)); hl.style.display = "";
      hd.setAttribute("cx", x(i)); hd.setAttribute("cy", y(pts[i].y)); hd.style.display = "";
      showTip(`<b>${pts[i].x}</b><br>${esc(label)}: ${pts[i].y.toFixed(1)}<br>Rank #${pts[i].r}`, e);
    });
    hz.addEventListener("mouseleave", () => { hl.style.display = hd.style.display = "none"; hideTip(); });
  }

  // legend drawn with the same marks the sliders use
  const sliderKey = (recent) => `<div class="slider-key"><span><i class="k-pt"></i>season</span>${recent ? `<span><i class="k-pt r"></i>last ~8 games</span>` : ""}<span><i class="k-band"></i>uncertainty</span><span><i class="k-sig">★</i>signature trait</span></div>`;
  function slider(f, score, sd, p, strong, score2, cls2 = "b") {
    const lo = Phi(score - sd) * 100, hi = Phi(score + sd) * 100;
    const extra = isNum(score2) ? `<span class="pt ${cls2}" style="left:${(Phi(score2) * 100).toFixed(1)}%"></span>` : "";
    return `<div class="slider${strong ? " strong" : ""}"><div class="lab"><b>${esc(f.name)}</b><span class="pct num">${ord(p * 100)} pct</span></div>
      <div class="track"><span class="mid"></span>${sd ? `<span class="band" style="left:${lo.toFixed(1)}%;width:${Math.max(hi - lo, 1).toFixed(1)}%"></span>` : ""}<span class="pt" style="left:${(Phi(score) * 100).toFixed(1)}%"></span>${extra}</div>
      <div class="poles"><span>${esc(f.low)}</span><span>${esc(f.high)}</span></div></div>`;
  }
  function idCard(card, b, lab) {
    const B = card.blocks[b], a = arch(b, B.primary), a2 = arch(b, B.secondary), p1 = B.members[B.primary], p2 = B.members[B.secondary];
    return `<div class="id-card" style="--c:${b === "offense" ? "var(--hot)" : b === "defense" ? "var(--accent)" : "var(--text-3)"}"><div class="kind">${lab} identity</div><div class="arch">${esc(a.name)}</div>
      <div class="small muted">${Math.round(p1 * 100)}% match${p2 > 0.12 ? ` · also <b>${esc(a2.name)}</b> (${Math.round(p2 * 100)}%)` : ""}</div>
      <div class="memb"><i style="width:${p1 * 100}%"></i><i style="width:${p2 * 100}%"></i></div><p class="desc">${esc(a.desc)}</p></div>`;
  }

  async function viewTeam(slug, params) {
    const T = await teams();
    await style();
    const name = Object.keys(T).find((n) => slugify(n) === slug);
    if (!name) { app.innerHTML = `<div class="card">Team not found. <a href="#/ratings">All teams</a></div>`; return; }
    const t = T[name];
    const seasons = await get("seasons.json", true);
    const idSeason = Number(params.get("season")) || (seasons && seasons.current);
    const [d, ids] = await Promise.all([get(`teams/${slug}.json`), identities(idSeason)]);
    const card = ids && t.espn_id ? ids.byId[String(t.espn_id)] : null;
    const all = Object.values(T);
    const injChip = availChip(t);
    const stat = (k, v, r) => `<div class="tile"><span class="k">${k}</span><span class="v num">${v}</span><span class="r">${r}</span></div>`;
    const tiles = [
      stat("Power", sgn(t.power), `#${t.rank} · per 100 vs avg ${LG}`), stat("Adj. offense", fmt(t.eff_o), `#${t.eff_o_rank}`),
      stat("Adj. defense", fmt(t.eff_d), `#${t.eff_d_rank}`), stat("Tempo", fmt(t.adjt), `#${t.adjt_rank}`),
      stat("Dynamic rating", sgn(t.k_em), `#${t.k_em_rank} · ±${fmt(t.k_sd)}`), stat("Roster strength", fmt(t.roster), `#${t.roster_rank}`),
      stat("Win vs avg team", pct(t.win_vs_avg), "neutral floor"), stat(`Win vs top ${TOPN}`, pct(t.win_vs_top25), "neutral floor"),
    ].join("");
    const profile = [
      ["Shooting (eFG%)", "efg_o", false, "efg_d", true], ["Turnovers", "tov_o", true, "tov_d", false],
      ["Off. rebounding", "orb_o", false, "orb_d", true], ["Free-throw rate", "ftr_o", false, "ftr_d", true],
      ["3PA rate", "tpar_o", null, "tpar_d", null], ["3P%", "tp_o", false, "tp_d", true], ["2P%", "twop_o", false, "twop_d", true],
      ["Assist rate", "ast_o", false, "ast_d", true], ["Blocks", "blk_o", true, "blk_d", false], ["Steals", "stl_o", true, "stl_d", false],
    ];
    const bar = (key, inv) => {
      const vals = all.map((x) => x[key]).filter(isNum);
      const p = pctRank(vals, t[key]);
      if (p === null) return `<div></div><div></div>`;
      const shown = inv === null ? p : inv ? 1 - p : p;
      const col = inv === null ? "var(--text-3)" : shown >= 0.5 ? "var(--heat-pos)" : "var(--heat-neg)";
      return `<div class="pct-track" title="${ord(shown * 100)} percentile"><span style="width:${Math.max(3, shown * 100)}%;background:${col}"></span></div><div class="small muted num" style="text-align:right">${fmt(t[key])}</div>`;
    };
    const profileHtml = `<div class="profile-row profile-head"><span></span><span>Offense</span><span></span><span>Defense</span><span></span></div>` +
      profile.map(([lab, ko, io, kd, id]) => `<div class="profile-row"><span class="lab">${lab}</span>${bar(ko, io)}${bar(kd, id)}</div>`).join("");

    const sched = d.schedule.map((g) => {
      const opp = T[g.opp];
      // a game to come: the win chance opens it in the Matchup Lab, this team as Team A
      const type = g.type === "post" ? "ncaa" : g.type === "conftourney" && !IS_PRO ? "conf" : "reg";
      // a finished game with a live page links to it: win probability through the game and every play
      const score = LIVE_ON && g.id ? `<a class="num" href="#/game/${esc(g.id)}" title="Open the game: win probability and every play">${g.pts}-${g.opp_pts}</a>` : `${g.pts}-${g.opp_pts}`;
      const res = g.played ? `<span class="${g.pts > g.opp_pts ? "pos" : "neg"}"><b>${g.pts > g.opp_pts ? "W" : "L"}</b> ${score}</span>`
        : !isNum(g.p) ? "" : opp ? `<a class="lab-link" href="${labHref(name, g.opp, g.loc, type)}" title="Open this game in the Matchup Lab" aria-label="${esc(`${pct(g.p)} to win. Open this game in the Matchup Lab.`)}">${pct(g.p)}${LAB_ICON}</a>`
        : `<span class="muted">${pct(g.p)}</span>`;
      const pre = g.played && isNum(g.p) ? `<span class="faint small">pre-game ${pct(g.p)}</span>` : isNum(g.margin) && !g.played ? `<span class="faint small">${sgn(g.margin)}</span>` : "";
      return `<tr><td class="l faint">${g.date.slice(5)}</td><td class="l faint">${locWord(g.loc)}</td><td class="l">${opp ? teamLink(g.opp, opp) : esc(g.opp)}</td><td>${res}</td><td class="hide-sm">${pre}</td></tr>`;
    }).join("");
    const roster = d.roster.map((p) => `<tr><td class="l wrap">${playerLink({ name: p.player, pid: p.pid, team: name })}${p.status ? `<div class="small">${injPill(p)}</div>${injNote(p)}` : ""}</td>
      <td class="faint hide-xs">${esc(p.cls || "")}</td><td class="faint hide-sm">${p.inches ? `${Math.floor(p.inches / 12)}'${Math.round(p.inches % 12)}"` : ""}</td>
      <td class="num">${fmt(p.mpg)}</td><td class="num"><b>${sgn(p.value)}</b></td><td class="num hide-sm">${sgn(p.o)}</td><td class="num hide-sm">${sgn(p.d)}</td>
      <td class="num">${isNum(p.avail) ? pct(p.avail) : ""}</td></tr>`).join("");

    let identityHtml = "", styleHtml = "";
    if (card && STYLE) {
      const strong = new Set((card.traits || []).map((x) => x.block + ":" + x.idx));
      const seasonSel = seasons ? `<select id="idseason" aria-label="Identity season">${seasons.seasons.slice().reverse().map((s) => `<option value="${s}" ${s === idSeason ? "selected" : ""}>${seasonLabel(s)}</option>`).join("")}</select>` : "";
      identityHtml = `<div class="section card"><div class="section-head"><h2 style="margin:0">Identity <span class="conf-badge conf-${card.confidence.level}" title="${esc(card.confidence.notes.join(" · "))}">${card.confidence.level} confidence</span></h2>${seasonSel}</div>
        <p class="headline" style="margin-top:0">${esc(card.headline)}</p>
        <div class="identity">${BLOCKS.map(([b, lab]) => idCard(card, b, lab)).join("")}</div></div>
        <div class="section grid g2">
          <div class="card"><h2>Strengths</h2><ul class="clean plus">${card.strengths.map((s) => `<li>${esc(s)}</li>`).join("") || "<li class='empty muted'>Nothing stands out yet.</li>"}</ul></div>
          <div class="card"><h2>Vulnerabilities</h2><ul class="clean minus">${card.weaknesses.map((s) => `<li>${esc(s)}</li>`).join("") || "<li class='empty muted'>No clear weak spots yet.</li>"}</ul></div></div>
        <div class="section grid g2">
          <div class="card"><h2>Matchup notes</h2><h3 style="margin-top:6px">Likely to like facing</h3><ul class="clean arrow">${card.matchups.favorable.map((s) => `<li>${esc(s)}</li>`).join("") || "<li class='empty muted'>–</li>"}</ul>
            <h3 style="margin-top:14px">Watch out for</h3><ul class="clean arrow">${card.matchups.risky.map((s) => `<li>${esc(s)}</li>`).join("") || "<li class='empty muted'>–</li>"}</ul>
            <p class="note">Descriptive notes from the style profile. The Matchup Lab shows what the game model actually prices in.</p></div>
          <div class="card"><h2>Recent changes &amp; context</h2><ul class="clean warn">${card.changes.map((s) => `<li>${esc(s)}</li>`).join("") || "<li class='empty muted'>No significant style shift in recent games.</li>"}</ul>
            <ul class="clean arrow" style="margin-top:10px">${card.context.map((s) => `<li>${esc(s)}</li>`).join("")}</ul></div></div>`;
      styleHtml = `<div class="section grid g3">${BLOCKS.map(([b, lab]) => `<div class="card"><h2>${lab} dimensions</h2><p class="note" style="margin-top:-4px">Percentile vs all team-seasons.</p>${sliderKey(card.recent)}<div class="sliders">${STYLE.blocks[b].factors.map((f, i) => slider(f, card.blocks[b].scores[i], card.blocks[b].sd[i], card.blocks[b].pct[i], strong.has(b + ":" + i), card.recent ? card.recent[b][i] : null, "r")).join("")}</div></div>`).join("")}</div>
        <div class="section card"><h2>Supporting evidence</h2><p class="note" style="margin-top:-4px">Opponent- and venue-adjusted play-by-play stats behind the identity, vs the ${LG} average that season.</p>
          <div class="tbl-wrap"><table class="evidence"><thead><tr><th class="l nosort">Stat</th><th class="nosort">${esc(t.abbr || name)}</th><th class="nosort">${LG} avg</th><th class="l nosort">Percentile</th></tr></thead><tbody>${(card.evidence || []).map((e) => `<tr><td class="l">${esc(e.label)}</td><td class="num">${esc(e.value)}</td><td class="num faint">${esc(e.avg)}</td><td class="l"><span class="minibar"><i style="width:${e.pct}%"></i></span> <span class="small faint num">${ord(e.pct)}</span></td></tr>`).join("")}</tbody></table></div></div>`;
    } else if (ids) {
      identityHtml = `<div class="section card"><h2>Identity</h2><p class="muted">No style profile for this season (needs enough play-by-play games).</p></div>`;
    }

    app.innerHTML = `
      <div class="card team-card" data-tc="${esc(tcOf(t))}">
        <div class="team-hero">${logo(t, "lg")}<div class="meta"><h1>${esc(name)}</h1>
          <div class="badges"><span class="pill acc">#${t.rank} Power</span><span class="pill">${esc(t.conf || "")}</span><span class="pill">${t.wins}-${t.losses}</span>${injChip}
          ${card ? BLOCKS.map(([b, , ]) => `<span class="tag ${b === "offense" ? "o" : b === "defense" ? "d" : ""}">${esc(arch(b, card.blocks[b].primary).name)}</span>`).join("") : ""}</div></div>
          <a class="lab-a" href="#/matchup?a=${encodeURIComponent(name)}">${LAB_ICON}Open in Matchup Lab →</a></div>
      </div>
      <div class="section tiles">${tiles}</div>
      ${identityHtml}
      <div class="section grid g2 top">
        <div class="card"><h2>Rating through the season</h2><p class="note" style="margin-top:-4px">Adjusted efficiency margin (AdjEM) before each game day.</p><div class="chart" id="hist" data-tc="${esc(tcOf(t))}"></div></div>
        <div class="card"><h2>Four factors &amp; style, percentile</h2>${profileHtml}<p class="note">Bars are percentiles among ${LG} teams (longer = better; gray = no better/worse direction).</p></div>
      </div>
      ${styleHtml}
      <div class="section grid g2 top">
        <div class="card flush"><div style="padding:16px 20px 6px"><h2>Roster &amp; availability <a class="small" style="font-weight:500" href="#/players?team=${encodeURIComponent(name)}">all stats →</a></h2><p class="note" style="margin-top:-4px">Value = points per 100 possessions above an average ${LG} player (box score + prior). Avail = chance the player plays next game (${IS_W ? "recent missed games, overrides" : "injury reports, recent missed games"}).</p></div>
          <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Player</th>${[["cls", "Yr", "hide-xs"], ["ht", "Ht", "hide-sm"], ["mpg", "MPG"], ["value", "Value"], ["o", "Off", "hide-sm"], ["d", "Def", "hide-sm"], ["avail", "Avail"]].map(([k, l, c]) => `<th class="nosort ${c || ""}" title="${esc(PDEF[k])}">${l}</th>`).join("")}</tr></thead><tbody>${roster}</tbody></table></div></div>
        <div class="card flush"><div style="padding:16px 20px 6px"><h2>Schedule</h2>${d.schedule.some((g) => !g.played) ? `<p class="note" style="margin-top:-4px">Win chance for games to come. Each one opens that game in the Matchup Lab.</p>` : ""}</div>
          <div class="tbl-wrap"><table><tbody>${sched}</tbody></table></div></div>
      </div>`;
    const pts = (d.history || []).filter((h) => isNum(h.adjem)).map((h) => ({ x: h.date, y: h.adjem, r: h.rank }));
    lineChart($("#hist"), pts, "var(--tc, var(--accent))", "AdjEM");
    const sel = $("#idseason");
    if (sel) sel.addEventListener("change", () => { location.hash = `#/team/${slug}?season=${sel.value}`; });
  }

  // ================================================================ BRACKET
  let bracketMode = "pool", upsetLevel = 2, upsetVersion = 1;
  async function viewBracket() {
    const b = await get("bracket.json");
    const T = await teams();
    const hasUpsets = !!(b.pairs && b.upsets && b.upsets.strength);
    if (bracketMode === "upset" && !hasUpsets) bracketMode = "pool";
    const adv = b.advancement;
    const ep = b.expected_points || {};
    const U = b.upsets, M = hasUpsets ? bracketModel(b) : null;
    const modes = [["pool", "Pool-optimal"], ["likely", "Most likely"], ...(hasUpsets ? [["upset", "Upsets"]] : [])];
    const note = bracketMode === "upset" ? upsetNote(U) :
      `Pool-optimal picks the likeliest champion, then the likeliest team to reach each game given those picks${isNum(ep.pool) ? ` (expected ${fmt(ep.pool, 1)} points in a 1-2-4-8-16-32 pool` : ""}${isNum(ep.likely) ? `; most likely: ${fmt(ep.likely, 1)})` : isNum(ep.pool) ? ")" : ""}. Most likely takes the favorite in every game.${hasUpsets ? " Upsets picks as many upsets per round as past tournaments had, then lets the model choose which ones." : ""}`;
    app.innerHTML = `
      <div class="page-head"><div><h1>${b.projected ? "Projected " : ""}${b.season} NCAA Tournament</h1>
        <p class="sub">${b.field_size}-team field. Every game is priced by the game model, with each team's travel to the real venue. Advancement odds are exact: win probabilities are carried through the bracket, with no simulation noise.</p></div>
        ${seg("mode", modes, bracketMode)}</div>
      ${b.projected ? `<div class="notice">${esc(b.note)} The official bracket replaces this automatically after Selection Sunday.</div>` : ""}
      <p class="note" style="margin-top:-6px">${note}</p>
      ${bracketMode === "upset" ? `<div class="upctl">
        <label><span class="muted">Upset level</span> <input type="range" id="uplevel" min="0" max="${UPSET_LEVELS.length - 1}" step="1" value="${upsetLevel}" aria-label="Upset level"> <b id="uplabel"></b> <span class="faint small" id="updesc"></span></label>
        <div><span class="muted">Version</span> ${seg("upver", [1, 2, 3, 4, 5].map((v) => [String(v), String(v)]), String(upsetVersion))}</div></div>
        <div class="grid g2 top" id="upsum" style="margin:14px 0 4px"></div>` : ""}
      <div id="bk"></div>
      <div class="section-head" style="margin-top:8px"><h2 style="margin:0">Advancement odds</h2><input type="search" id="bq" placeholder="Filter…" aria-label="Filter teams"></div>
      <div class="card flush tbl-wrap"><table id="advt"></table></div>`;
    const draw = () => {
      let tree = b[bracketMode];
      if (bracketMode === "upset") {
        const [name, q, desc] = UPSET_LEVELS[upsetLevel];
        $("#uplabel").textContent = name;
        $("#updesc").textContent = desc;
        tree = upsetBracket(b, M, q, upsetVersion);
        $("#upsum").innerHTML = upsetSummary(b, M, tree);
      }
      $("#bk").innerHTML = bracketHtml(b, tree, T);
    };
    draw();
    const drawAdv = () => {
      const q = ($("#bq").value || "").toLowerCase();
      const rows = adv.filter((a) => !q || a.team.toLowerCase().includes(q));
      const cell = (a, k) => `<td><span class="heat num" style="background:color-mix(in srgb, var(--accent) ${Math.round(Math.min(1, a[k] * (k === "champ" ? 4 : k === "final" ? 3 : k === "f4" ? 2 : 1)) * 30)}%, transparent)">${a[k] < 0.001 ? "<span class='faint'>&lt;0.1%</span>" : pct(a[k], 1)}</span></td>`;
      $("#advt").innerHTML = `<thead><tr><th class="l nosort">Team</th><th class="nosort">Seed</th><th class="l hide-sm nosort">Region</th>${[["R32", "the round of 32"], ["S16", "the Sweet 16"], ["E8", "the Elite Eight"], ["F4", "the Final Four"], ["Final", "the title game"], ["Champ", ""]].map(([h, r]) => `<th class="nosort" title="${r ? `Chance to reach ${r}.` : "Chance to win the title."}">${h}</th>`).join("")}</tr></thead>
        <tbody>${rows.map((a) => `<tr><td class="l">${teamLink(a.team, T[a.team])}${a.main < 0.999 ? ` <span class="pill">opening rd ${pct(a.main)}</span>` : ""}</td><td class="faint">${a.seed ?? ""}</td><td class="l faint hide-sm">${esc(a.region || "")}</td>${["r32", "s16", "e8", "f4", "final", "champ"].map((k) => cell(a, k)).join("")}</tr>`).join("")}</tbody>`;
    };
    $("#bq").addEventListener("input", drawAdv);
    drawAdv();
    onSeg("mode", (v) => { bracketMode = v; viewBracket(); });
    if (bracketMode === "upset") {
      $("#uplevel").addEventListener("input", (e) => { upsetLevel = +e.target.value; draw(); });
      onSeg("upver", (v) => { upsetVersion = +v; draw(); });
    }
  }
  function bracketHtml(b, tree, T) {
    const adv = b.advancement;
    const regionsByName = {};
    (function collect(n) { if (!n) return; if (n.round === 4 && n.region) regionsByName[n.region] = n; (n.children || []).forEach(collect); })(tree);
    const ff = tree.children;
    const champ = tree.pick ? T[tree.pick] : null;
    const opening = [];
    (function findOpen(n) { if (!n) return; if (n.round === 0 && n.children) opening.push(n); (n.children || []).forEach(findOpen); })(tree);
    return `
      <div class="grid g3" style="margin:14px 0 22px">
        <div class="card champ-card"><h3>Champion pick</h3>${champ ? logo(champ, "lg") : ""}<div style="font-size:22px;font-weight:800;margin-top:6px">${esc(tree.pick || "–")}</div>
          <div class="muted">${tree.pick ? pct((adv.find((a) => a.team === tree.pick) || {}).champ, 1) + " to win it all" : ""}</div></div>
        <div class="card" style="grid-column: span 2"><h3>Title odds</h3>${adv.slice(0, 8).map((a) => `
          <div class="odds-row">${teamLink(a.team, T[a.team])}<div class="pbar"><span style="width:${(100 * a.champ / adv[0].champ).toFixed(1)}%"></span></div><div class="num" style="text-align:right;font-weight:600">${pct(a.champ, 1)}</div></div>`).join("")}</div>
      </div>
      <h2>Final Four · ${esc((ff[0] && ff[0].site) || "")}</h2>
      <div class="ff" style="margin-bottom:24px">${matchCard(ff[0], T, "National semifinal")}${matchCard(tree, T, "Championship")}${matchCard(ff[1], T, "National semifinal")}</div>
      ${opening.length ? `<h2>Opening Round</h2><div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;margin-bottom:24px">${opening.map((n) => matchCard(n, T)).join("")}</div>` : ""}
      ${b.regions.map((r) => regionHtml(regionsByName[r], r, T)).join("")}`;
  }

  // ---------------------------------------------------------------- upset mode
  // Round by round, past tournaments set how many upsets to pick and the model picks which games. An upset is a win
  // by a team seeded at least upsets.upset_gap lines worse. The count is a quantile of the number of upsets past rates
  // predict for that round's matchups (hoop2vec/upsets.py fits those rates); the upset level picks the quantile.
  // Version 1 takes the k underdogs the model rates best; later versions draw k with chances proportional to the
  // product of their odds, which is the model's own distribution given exactly k upsets.
  const UPSET_LEVELS = [["Chalky", 0.1, "About 1 in 10 years have this few upsets."], ["Calm", 0.3, "About 3 in 10 years have this few."],
    ["Typical", 0.5, "A median year."], ["Wild", 0.75, "About 1 in 4 years have more."], ["Madness", 0.95, "About 1 in 20 years have more."]];
  const leafTeams = (n) => (n.children ? [...leafTeams(n.children[0]), ...leafTeams(n.children[1])] : n.team ? [n.team] : []);
  function bracketModel(b) {
    const U = b.upsets, gap = U.upset_gap || 2, seed = {}, info = new Map(), dist = new Map(), expected = [0, 0, 0, 0, 0, 0, 0];
    const prob = (n, a, c) => {   // P(a beats c) if they meet at node n
      const x = info.get(n.slot);
      if (!x) return 0.5;
      if (x.li.has(a) && x.ri.has(c)) return x.p[x.li.get(a) * x.nr + x.ri.get(c)] / 1e4;
      if (x.li.has(c) && x.ri.has(a)) return 1 - x.p[x.li.get(c) * x.nr + x.ri.get(a)] / 1e4;
      return 0.5;
    };
    // P(each team wins each game), bottom up (the same numbers as the advancement table), and the model's expected
    // upsets per round: every matchup a game could have, weighted by its chance
    (function rec(n) {
      if (!n.children) { if (n.team) seed[n.team] = n.seed; return n.team ? { [n.team]: 1 } : {}; }
      const A = rec(n.children[0]), B = rec(n.children[1]);
      const L = leafTeams(n.children[0]), R = leafTeams(n.children[1]);
      info.set(n.slot, { li: new Map(L.map((t, i) => [t, i])), ri: new Map(R.map((t, i) => [t, i])), nr: R.length, p: b.pairs[n.slot] || [] });
      if (!L.length || !R.length) { const d = { ...A, ...B }; dist.set(n.slot, d); return d; }
      const d = {};
      for (const a in A) for (const c in B) {
        const p = prob(n, a, c), w = A[a] * B[c];
        d[a] = (d[a] || 0) + w * p; d[c] = (d[c] || 0) + w * (1 - p);
        if (n.round >= 1 && Math.abs(seed[a] - seed[c]) >= gap) expected[n.round] += w * (seed[a] > seed[c] ? p : 1 - p);
      }
      dist.set(n.slot, d);
      return d;
    })(b.pool);
    return { prob, dist, seed, expected };
  }
  const histUpset = (U, hi, lo) => 1 / (1 + Math.exp(U.strength[lo - 1] - U.strength[hi - 1]));
  function countQuantile(ps, q) {   // smallest k with P(at most k upsets) >= q, games independent
    let f = [1];
    for (const p of ps) { const g = new Array(f.length + 1).fill(0); f.forEach((v, k) => { g[k] += v * (1 - p); g[k + 1] += v * p; }); f = g; }
    let c = 0;
    for (let k = 0; k < f.length; k++) { c += f[k]; if (c >= q - 1e-9) return k; }
    return f.length - 1;
  }
  function drawK(w, k, rand) {   // k of the items, P(set) proportional to the product of their weights
    const n = w.length, E = Array.from({ length: n + 1 }, () => new Array(k + 1).fill(0));
    E[n][0] = 1;
    for (let i = n - 1; i >= 0; i--) for (let j = 0; j <= k; j++) E[i][j] = E[i + 1][j] + (j ? w[i] * E[i + 1][j - 1] : 0);
    const out = [];
    for (let i = 0, j = k; i < n && j > 0; i++) if (rand() * E[i][j] < w[i] * E[i + 1][j - 1]) { out.push(i); j--; }
    return out;
  }
  function seededRand(seed) {   // mulberry32: each version is the same draw every time
    return () => {
      seed = (seed + 0x6d2b79f5) | 0;
      let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function upsetBracket(b, M, q, version) {
    const U = b.upsets, gap = U.upset_gap || 2, tree = structuredClone(b.pool), rand = seededRand(version * 7919 + Math.round(q * 100));
    const byRound = [[], [], [], [], [], [], []];
    (function rec(n) { if (!n.children) { n.pick = n.team; return; } n.children.forEach(rec); byRound[n.round].push(n); })(tree);
    for (const nodes of byRound) {
      const elig = [];
      for (const n of nodes) {
        const [a, c] = n.children.map((x) => x.pick);
        n.upset = false;
        if (!a || !c) { n.pick = a || c; n.pick_prob = a || c ? 1 : null; continue; }
        const p = M.prob(n, a, c), sa = M.seed[a], sc = M.seed[c];
        if (n.round >= 1 && sa && sc && Math.abs(sa - sc) >= gap) {
          const dogIsA = sa > sc;
          elig.push({ n, fav: dogIsA ? c : a, dog: dogIsA ? a : c, pd: dogIsA ? p : 1 - p, ph: histUpset(U, Math.min(sa, sc), Math.max(sa, sc)) });
        } else {   // same or neighboring seed lines: the model's favorite, or a draw by its odds in versions 2 and up
          const aWins = version === 1 ? p >= 0.5 : rand() < p;
          n.pick = aWins ? a : c; n.pick_prob = aWins ? p : 1 - p;
        }
      }
      if (!elig.length) continue;
      const k = countQuantile(elig.map((e) => e.ph), q);
      const chosen = new Set(version === 1 ? elig.map((_, i) => i).sort((i, j) => elig[j].pd - elig[i].pd).slice(0, k)
        : drawK(elig.map((e) => e.pd / (1 - e.pd)), k, rand));
      elig.forEach((e, i) => {
        const up = chosen.has(i);
        e.n.upset = up; e.n.pick = up ? e.dog : e.fav; e.n.pick_prob = up ? e.pd : 1 - e.pd;
      });
    }
    return tree;
  }
  const upsetNote = (U) => `Upsets picks a bracket round by round. An upset is a win by a team seeded ${U.upset_gap} or more lines worse. Past tournaments set how many to pick, and the model picks which games. The upset level sets how wild a year to plan for. Version 1 takes the model's favorite underdogs; the others draw them at random, weighted by the model's odds.`;
  function upsetSummary(b, M, tree) {
    const U = b.upsets, picked = [0, 0, 0, 0, 0, 0, 0], list = [];
    const score = (t) => {   // expected points in a 1-2-4-8-16-32 pool: each pick's chance to win that game
      let s = 0;
      (function f(n) { if (!n.children) return; n.children.forEach(f); if (n.round >= 1 && n.pick) s += 2 ** (n.round - 1) * ((M.dist.get(n.slot) || {})[n.pick] || 0); })(t);
      return s;
    };
    (function rec(n) {
      if (!n.children) return;
      n.children.forEach(rec);
      if (n.upset) {
        picked[n.round]++;
        const loser = n.children.map((x) => x.pick).find((t) => t !== n.pick);
        list.push({ r: n.round, w: n.pick, l: loser, p: n.pick_prob });
      }
    })(tree);
    list.sort((x, y) => x.r - y.r || y.p - x.p);
    const o = U.opening_winners;
    const rows = [1, 2, 3, 4, 5, 6].map((r) => `<tr><td class="l">${ROUND_NAMES[r]}</td><td class="num">${fmt((U.rounds[String(r)] || {}).mean, 1)}</td><td class="num">${fmt(M.expected[r], 1)}</td><td class="num" style="font-weight:600">${picked[r]}</td></tr>`).join("");
    const short = ["", "R64", "R32", "S16", "E8", "F4", "Final"];
    return `<div class="card flush"><div style="padding:16px 20px 6px"><h2>Upsets by round</h2>
        <p class="note" style="margin-top:-4px">Past: average per tournament since ${U.seasons[0]}. Model: what the game model expects in this bracket, over every way it could play out.${b.projected ? " This projected field is seeded by the model's own ratings, so the model sees fewer upsets than past years had." : ""}</p></div>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Round</th><th class="nosort">Past</th><th class="nosort">Model</th><th class="nosort">Picked</th></tr></thead><tbody>${rows}</tbody></table></div>
        <p class="note" style="padding:0 20px 14px">Expected score in a 1-2-4-8-16-32 pool: ${fmt(score(tree), 1)}, against ${fmt(score(b.pool), 1)} for the pool-optimal bracket.${o && o.games ? ` Opening Round games pair teams on the same seed line, so none count. Past Opening Round winners won ${o.won} of ${o.games} next games as underdogs, close to the ${fmt(o.expected, 1)} their seed lines predict. So the rates carry over to the ${b.field_size}-team field.` : ""}</p></div>
      <div class="card"><h2>Upset picks</h2>${list.length ? list.map((x) => `<div class="up-row"><span class="faint small">${short[x.r]}</span><span class="ellip"><span class="faint">${M.seed[x.w]}</span> <a href="#/team/${slugify(x.w)}">${esc(x.w)}</a> over <span class="faint">${M.seed[x.l]}</span> ${esc(x.l)}</span><span class="num muted" title="The model's chance for this upset, if the game happens">${pct(x.p)}</span></div>`).join("") : `<p class="muted">No upsets at this level.</p>`}</div>`;
  }
  function matchCard(n, T, title = "") {
    if (!n) return "";
    const ents = (n.children || []).map((c) => c.pick || c.team);
    const top = Object.fromEntries(n.top || []);
    const seedOf = (c) => { let s = null; (function f(x) { if (!x || s) return; if (x.team === c) s = x.seed; (x.children || []).forEach(f); })(n); return s; };
    const row = (t) => t ? `<div class="row ${n.pick === t ? (n.upset ? "w upset" : "w") : ""}"><span class="seed">${seedOf(t) ?? ""}</span>${logo(T[t])}<span class="ellip">${esc(t)}</span><span class="p">${top[t] != null ? pct(top[t]) : ""}</span></div>` : `<div class="row"><span></span><span></span><span class="faint">TBD</span><span></span></div>`;
    return `<div class="mu">${title ? `<div class="site" style="border-top:0;border-bottom:1px solid var(--border)">${title}</div>` : ""}${row(ents[0])}${row(ents[1])}${n.site || n.upset ? `<div class="site">${esc(n.site || "")}${n.upset ? `${n.site ? " · " : ""}upset` : ""}${n.pick_prob ? ` · pick ${pct(n.pick_prob)}` : ""}</div>` : ""}</div>`;
  }
  function regionHtml(rootNode, name, T) {
    if (!rootNode) return "";
    const ordered = { 1: [], 2: [], 3: [], 4: [] };
    (function walk(n) { if (!n || !n.children) return; walk(n.children[0]); if (n.round >= 1) ordered[n.round].push(n); walk(n.children[1]); })(rootNode);
    const winner = rootNode.pick;
    return `<div class="region"><div class="region-title"><h2 style="margin:0">${esc(name)}</h2><span class="faint small">${esc((ordered[3][0] && ordered[3][0].site) || "")}</span></div>
      <div class="bracket-scroll"><div class="rounds rounds-head">${[1, 2, 3, 4].map((r) => `<h4>${ROUND_NAMES[r]}</h4>`).join("")}<h4>Regional champion</h4></div>
      <div class="rounds">${[1, 2, 3, 4].map((r) => `<div class="round-col">${ordered[r].map((n) => matchCard(n, T)).join("")}</div>`).join("")}
        <div class="round-col"><div class="mu"><div class="row w"><span></span>${logo(T[winner])}<span class="ellip">${esc(winner || "")}</span><span></span></div></div></div></div></div></div>`;
  }

  // ================================================================ GAME MODEL (in the browser)
  let MODEL = null, VEC = null;
  const gelu = (x) => 0.5 * x * (1 + Math.tanh(0.7978845608028654 * (x + 0.044715 * x * x * x)));
  const softplus = (x) => (x > 20 ? x : Math.log1p(Math.exp(x)));
  function dense(W, b, x, act) {
    const out = new Array(W.length);
    for (let i = 0; i < W.length; i++) { let s = b[i]; const w = W[i]; for (let j = 0; j < x.length; j++) s += w[j] * x[j]; out[i] = act ? act(s) : s; }
    return out;
  }
  function netForward(net, xa, xb, ctx) {
    const enc = (x) => dense(net.enc1[0], net.enc1[1], dense(net.enc0[0], net.enc0[1], x, gelu), gelu);
    const ea = enc(xa), eb = enc(xb);
    const prod = ea.map((v, i) => v * eb[i]);
    const ctxS = ctx.slice(); ctxS[0] = -ctxS[0];
    const pair = (u, v, c) => dense(net.pair1[0], net.pair1[1], dense(net.pair0[0], net.pair0[1], [...u, ...v, ...prod, ...c], gelu))[0];
    let mu = pair(ea, eb, ctx) - pair(eb, ea, ctxS) + net.hca * ctx[0];
    for (let j = 0; j < xa.length; j++) mu += net.skip[j] * (xa[j] - xb[j]);
    const sym = [...ea.map((v, i) => v + eb[i]), ...prod, ...ctx.slice(1)];
    const s = dense(net.sig1[0], net.sig1[1], dense(net.sig0[0], net.sig0[1], sym, gelu))[0];
    return [mu, 6 + softplus(s + 4)];
  }
  function km(a, b) {
    if (!a || !b || a[0] == null || b[0] == null) return null;
    const R = 6371, r = Math.PI / 180, dl = (b[0] - a[0]) * r, dn = (b[1] - a[1]) * r;
    const h = Math.sin(dl / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dn / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(h));
  }
  // opts: {loc: 1 (A home) | -1 (B home) | 0, venue: {lat, lon} | null, type: "reg" | "conf" | "ncaa"}
  function predict(A, B, opts) {
    const F = MODEL.features, iRest = F.indexOf("rest"), iB2b = F.indexOf("b2b"), iDist = F.indexOf("dist");
    const z = (i, v) => Math.max(-5, Math.min(5, (v - MODEL.norm.mean[i]) / MODEL.norm.std[i]));
    const dist = (name) => {
      if (opts.loc !== 0) { const home = opts.loc > 0 ? A : B; return name === home ? 0 : (km(VEC.loc[home], VEC.loc[name]) ?? 800); }
      return opts.venue ? (km([opts.venue.lat, opts.venue.lon], VEC.loc[name]) ?? 800) : 800;
    };
    const build = (name) => {
      const x = VEC.teams[name].slice(); x[iRest] = z(iRest, 4); x[iDist] = z(iDist, Math.log1p(dist(name)));
      if (iB2b >= 0) x[iB2b] = z(iB2b, 0);  // both teams rested, as rest: 4 above
      return x;
    };
    const xa = build(A), xb = build(B);
    const same = VEC.conf[A] && VEC.conf[A] === VEC.conf[B] ? 1 : 0;
    const ncaa = opts.type === "ncaa" ? 1 : 0;
    const ctx = [opts.loc, opts.loc === 0 ? 1 : 0, ncaa, opts.type === "conf" ? 1 : 0, ncaa, same, (ncaa ? (VEC.post_day ?? 138) : VEC.day) / 100];
    const mus = [], sg2 = [];
    for (const net of MODEL.nets) { const [m, s] = netForward(net, xa, xb, ctx); mus.push(m); sg2.push(s * s); }
    const muN = mus.reduce((a, b) => a + b, 0) / mus.length;
    const sgN = Math.sqrt(sg2.reduce((a, b) => a + b, 0) / sg2.length + mus.reduce((a, b) => a + (b - muN) ** 2, 0) / mus.length);
    // linear game model (dynamic + snapshot ratings, site, travel, availability)
    const ra = VEC.raw[A], rb = VEC.raw[B], L = MODEL.linear;
    const [pLo, pHi] = MODEL.poss_range || [55, 85];
    const poss = Math.max(pLo, Math.min(pHi, MODEL.mu_t + ra.k_t + rb.k_t));
    const x = {
      k_margin: ((ra.k_o - ra.k_d) - (rb.k_o - rb.k_d)) * poss / 100, r_margin: ((ra.adjem ?? 0) - (rb.adjem ?? 0)) * poss / 100,
      loc: opts.loc, travel: Math.log1p(dist(B)) - Math.log1p(dist(A)), rest: 0, avail: ((ra.avail ?? 0) - (rb.avail ?? 0)) * poss / 100,
    };
    const parts = { ratings: 0, site: 0, injuries: 0 };
    let muL = L.icpt || 0;
    L.cols.forEach((c, i) => {
      const v = L.coef[i] * (x[c] ?? 0); muL += v;
      if (c === "k_margin" || c === "r_margin") parts.ratings += v; else if (c === "avail") parts.injuries += v; else parts.site += v;
    });
    const sgL = L.s0 * Math.sqrt(poss / 68);
    const w = MODEL.w_net;
    const mu = w * muN + (1 - w) * muL;
    const sigma = Math.sqrt(w * sgN ** 2 + (1 - w) * sgL ** 2 + w * (1 - w) * (muN - muL) ** 2);
    // projected score from adjusted efficiencies and tempo
    const ta = TEAMS[A], tb = TEAMS[B];
    const lg = RATINGS.league_eff || 105;
    const tempo = ((ta.adjt || 68) + (tb.adjt || 68)) / 2;
    const total = ((ta.eff_o + tb.eff_d - lg) + (tb.eff_o + ta.eff_d - lg)) * tempo / 100;
    return { mu, sigma, p: Phi(mu / sigma), muN, muL, parts, poss, ptsA: total / 2 + mu / 2, ptsB: total / 2 - mu / 2 };
  }

  // ================================================================ MATCHUP LAB
  function combo(el, names, value, onPick) {
    el.innerHTML = `<div class="combo"><input type="text" placeholder="Type a team…" value="${esc(value)}" aria-label="Team"><div class="list" role="listbox"></div></div>`;
    const inp = $("input", el), list = $(".list", el);
    let act = -1, cur = value;
    const render = () => {
      const q = inp.value.trim().toLowerCase();
      const ts = names.filter((n) => !q || n.toLowerCase().includes(q) || (TEAMS[n].location || "").toLowerCase().includes(q)).slice(0, 40);
      list.innerHTML = ts.map((n, i) => `<div class="opt ${i === act ? "act" : ""}" data-n="${esc(n)}" role="option">${logo(TEAMS[n])}${esc(n)} <span class="faint small">#${TEAMS[n].rank}</span></div>`).join("");
      list.classList.add("open");
    };
    // Fill the box with the picked name. A rejected pick (the other side's team) shows the current team again.
    const pick = (n) => { if (onPick(n) !== false) cur = n; inp.value = cur; list.classList.remove("open"); inp.blur(); };
    inp.addEventListener("focus", () => { inp.select(); act = -1; render(); });
    inp.addEventListener("input", () => { act = 0; render(); });
    inp.addEventListener("keydown", (e) => {
      const opts = $$(".opt", list);
      if (e.key === "ArrowDown") { act = Math.min(opts.length - 1, act + 1); render(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { act = Math.max(0, act - 1); render(); e.preventDefault(); }
      else if (e.key === "Enter" && opts[Math.max(0, act)]) pick(opts[Math.max(0, act)].dataset.n);
      else if (e.key === "Escape") inp.blur();
    });
    // Leaving the box without picking puts the current team's name back.
    inp.addEventListener("blur", () => setTimeout(() => { list.classList.remove("open"); inp.value = cur; }, 150));
    list.addEventListener("mousedown", (e) => { const o = e.target.closest(".opt"); if (o) { e.preventDefault(); pick(o.dataset.n); } });
  }

  async function viewMatchup(_, params) {
    [MODEL, VEC] = await Promise.all([get("model.json"), get("vectors.json")]);
    const T = await teams();
    await style();
    const ids = await identities();
    const names = Object.keys(VEC.teams).filter((n) => T[n]).sort((a, b) => T[a].rank - T[b].rank);
    const st = { a: params.get("a") && T[params.get("a")] ? params.get("a") : names[0], b: params.get("b") && T[params.get("b")] ? params.get("b") : names[1],
      site: params.get("site") || (IS_PRO ? "a" : "neutral"), type: params.get("type") || (IS_PRO ? "reg" : "ncaa") };
    if (st.a === st.b) st.b = names.find((n) => n !== st.a);
    app.innerHTML = `
      <div class="page-head"><div><h1>Matchup Lab</h1><p class="sub">Any two teams, any site. The full game model runs in your browser, including travel to the venue, injuries, and style.</p></div>${art("neural")}</div>
      <div class="card">
        <div class="lab-pick"><div><label>Team A</label><div id="ca"></div></div><div class="vs-mid">vs</div><div><label>Team B</label><div id="cb"></div></div></div>
        <div class="controls" style="margin:12px 0 0">
          <select id="site" aria-label="Site"><option value="neutral">Neutral site (no travel)</option><option value="a">Team A home</option><option value="b">Team B home</option>
            ${VEC.venues.map((v, i) => `<option value="v${i}">${esc(v.group)}: ${esc(v.city)}</option>`).join("")}</select>
          <select id="gtype" aria-label="Game type">${IS_PRO ? `<option value="reg">Regular season</option><option value="ncaa">Playoffs</option>${LEAGUE === "nba" ? `<option value="conf">Play-in</option>` : ""}`
              : `<option value="ncaa">NCAA tournament</option><option value="reg">Regular season</option><option value="conf">Conference tournament</option>`}</select>
          <button class="icon-btn" id="swap" title="Swap teams" style="width:auto;padding:0 12px">⇄ swap</button>
        </div>
      </div>
      <div id="mres" class="section"></div>`;
    $("#site").value = st.site; $("#gtype").value = st.type;
    const go = () => {
      st.site = $("#site").value; st.type = $("#gtype").value;
      history.replaceState(null, "", `#/matchup?a=${encodeURIComponent(st.a)}&b=${encodeURIComponent(st.b)}&site=${st.site}&type=${st.type}`);
      renderMatchup(st, T, ids);
    };
    combo($("#ca"), names, st.a, (n) => { if (n === st.b) return false; st.a = n; go(); });
    combo($("#cb"), names, st.b, (n) => { if (n === st.a) return false; st.b = n; go(); });
    $("#site").addEventListener("change", go); $("#gtype").addEventListener("change", go);
    $("#swap").addEventListener("click", () => { [st.a, st.b] = [st.b, st.a]; const s = $("#site").value; if (s === "a" || s === "b") $("#site").value = s === "a" ? "b" : "a"; viewMatchupKeep(st); });
    go();
  }
  function viewMatchupKeep(st) { location.hash = `#/matchup?a=${encodeURIComponent(st.a)}&b=${encodeURIComponent(st.b)}&site=${$("#site").value}&type=${$("#gtype").value}`; }

  function renderMatchup(st, T, ids) {
    const A = st.a, B = st.b, ta = T[A], tb = T[B];
    const opts = { loc: st.site === "a" ? 1 : st.site === "b" ? -1 : 0, type: st.type, venue: st.site.startsWith("v") ? VEC.venues[+st.site.slice(1)] : null };
    const r = predict(A, B, opts);
    const neutral = predict(A, B, { loc: 0, type: st.type, venue: null });
    const reg = predict(A, B, { loc: 0, type: "reg", venue: null });
    const gap = ((ta.power ?? 0) - (tb.power ?? 0)) * r.poss / 100;
    const edge = reg.mu - gap;
    const all = Object.values(T);
    const P = (k, v) => pctRank(all.map((t) => t[k]).filter(isNum), v);
    // the four factors, in order of how much of a team's efficiency margin each explains (shooting most, free throws least)
    const duels = [["Shooting", "efg_o", 1, "efg_d", 1], ["Turnovers", "tov_o", -1, "tov_d", -1],
      ["Offensive rebounding", "orb_o", 1, "orb_d", 1], ["Free throws", "ftr_o", 1, "ftr_d", 1]];
    // rank among every team with the stat, 1st = best; better = higher when the sign is positive
    const rankOf = (k, v, sign) => 1 + all.map((t) => t[k]).filter((x) => isNum(x) && sign * (x - v) > 0).length;
    const duel = (off, def) => duels.map(([lab, ko, so, kd, sd]) => ({ lab,
      po: so > 0 ? P(ko, off[ko]) : 1 - P(ko, off[ko]), pd: sd > 0 ? 1 - P(kd, def[kd]) : P(kd, def[kd]),
      ro: rankOf(ko, off[ko], so), rd: rankOf(kd, def[kd], -sd) }));
    const nTeams = all.filter((t) => isNum(t.efg_o)).length;
    // oc, dc: the offense's and the defense's team colors
    const duelHtml = (off, def, on, dn, oc, dc) => duel(off, def).map((d) => `<div class="duel">
      <div class="duel-h">${esc(d.lab)}</div>
      <div class="duel-b"><div><b>${esc(on)}</b> <span class="muted">${ord(d.ro)}</span></div>
      <div class="cmp" title="each side's bar is longer the better that team ranks"><span style="width:${d.po * 50}%;background:${oc}"></span><span style="width:${(1 - d.po) * 50 + (1 - d.pd) * 50}%"></span><span style="width:${d.pd * 50}%;background:${dc}"></span></div>
      <div class="r"><span class="muted">${ord(d.rd)}</span> <b>${esc(dn)}</b></div></div></div>`).join("");
    // decomposition of the blended margin: (1-w) x linear parts + w x network margin
    const w = MODEL.w_net;
    const comps = [["Team strength (ratings)", r.parts.ratings], ["Site, travel & rest", r.parts.site],
      ["Injuries & availability", r.parts.injuries], ["Matchup network adjustment", w * (r.muN - r.muL)]];
    const mx = Math.max(4, ...comps.map((c) => Math.abs(c[1])), Math.abs(r.mu));
    const bdRow = (lab, v, bold) => `<div class="bd-row"><span class="${bold ? "" : "muted"}">${bold ? `<b>${esc(lab)}</b>` : esc(lab)}</span><div class="bd-bar"><span class="zero"></span><i style="${v >= 0 ? `left:50%;width:${(Math.abs(v) / mx) * 50}%` : `right:50%;width:${(Math.abs(v) / mx) * 50}%`};background:${v >= 0 ? "var(--ta, var(--accent))" : "var(--tb, var(--hot))"}"></i></div><span class="num" style="text-align:right">${bold ? `<b>${sgn(v)}</b>` : sgn(v)}</span></div>`;
    const inj = availChip;
    const ca = ids && ta.espn_id ? ids.byId[String(ta.espn_id)] : null, cb = ids && tb.espn_id ? ids.byId[String(tb.espn_id)] : null;
    let styleCmp = "";
    if (STYLE && ca && cb) {
      styleCmp = `<div class="section grid g3">${BLOCKS.map(([bk, lab]) => `<div class="card"><h2>${lab}</h2>
        <p class="note" style="margin-top:-4px"><span style="color:var(--ta, var(--accent))">●</span> ${esc(A)}: <b>${esc(arch(bk, ca.blocks[bk].primary).name)}</b><br><span style="color:var(--tb, var(--hot))">●</span> ${esc(B)}: <b>${esc(arch(bk, cb.blocks[bk].primary).name)}</b></p>
        <div class="sliders">${STYLE.blocks[bk].factors.map((f, i) => slider(f, ca.blocks[bk].scores[i], 0, ca.blocks[bk].pct[i], false, cb.blocks[bk].scores[i], "b")).join("")}</div></div>`).join("")}</div>
        <p class="note">Style identities describe how teams play, with strength removed. The network learns matchup effects from game results. Across a decade of games they're real but small (see Method).</p>`;
    }
    $("#mres").dataset.tc = tcPair(ta, tb, st.site === "a" ? "1" : st.site === "b" ? "2" : "");
    $("#mres").innerHTML = `
      <div class="card">
        <div class="versus"><a href="#/team/${slugify(A)}" class="side teamcell">${logo(ta, "md")}<div><h2>${esc(A)}</h2><div class="small muted">#${ta.rank} · ${esc(ta.conf || "")} · ${inj(ta)}</div></div></a>
          <div class="score"><b class="num">${Math.round(r.ptsA)}</b><span class="faint small">projected</span><b class="num">${Math.round(r.ptsB)}</b></div>
          <a href="#/team/${slugify(B)}" class="side right teamcell"><div><h2>${esc(B)}</h2><div class="small muted">#${tb.rank} · ${esc(tb.conf || "")} · ${inj(tb)}</div></div>${logo(tb, "md")}</a></div>
        <div class="split" style="margin-top:14px" role="img" aria-label="Win probability ${esc(A)} ${pct(r.p, 1)}, ${esc(B)} ${pct(1 - r.p, 1)}"><div style="width:${(r.p * 100).toFixed(1)}%">${pct(r.p, 1)}</div><div style="width:${(100 - r.p * 100).toFixed(1)}%">${pct(1 - r.p, 1)}</div></div>
        <div class="tiles" style="margin-top:14px">
          <div class="tile"><span class="k">Predicted margin</span><span class="v num">${sgn(r.mu)}</span><span class="r">${esc(A)} view · ±${fmt(r.sigma)} (1σ)</span></div>
          <div class="tile"><span class="k">Power gap</span><span class="v num">${sgn(gap)}</span><span class="r">at ~${Math.round(r.poss)} possessions</span></div>
          <div class="tile"><span class="k">Matchup effect</span><span class="v num">${sgn(edge)}</span><span class="r">${Math.abs(edge) < 0.3 ? "about even" : `helps ${esc(edge > 0 ? A : B)}`}</span></div>
          <div class="tile"><span class="k">Site effect</span><span class="v num">${sgn(r.mu - neutral.mu)}</span><span class="r">home court / travel</span></div>
          <div class="tile"><span class="k">Network vs linear</span><span class="v num">${sgn(r.muN - r.muL)}</span><span class="r">model disagreement</span></div>
        </div>
      </div>
      <div class="section grid g2">
        <div class="card"><h2>How the forecast is built</h2><p class="note" style="margin-top:-4px">The linear game model's terms, plus the matchup network's adjustment (its ${Math.round(w * 100)}% share of the gap between the two models). Positive = helps ${esc(A)}.</p>
          <div class="breakdown">${comps.map(([l, v]) => bdRow(l, v)).join("")}${bdRow("Predicted margin", r.mu, true)}</div>
          <p class="note">Matchup effect = how these two teams' styles fit together, in points: the neutral-floor margin minus the Power gap. It's already in the predicted margin.</p></div>
        <div class="card"><h2>${esc(A)} offense vs ${esc(B)} defense</h2><p class="note" style="margin-top:-4px">The four stats that explain most of the gap between good and bad teams. Numbers are ranks among all ${nTeams} teams, where 1st is best. A longer bar means a better rank.</p>${duelHtml(ta, tb, A, B, "var(--ta, var(--accent))", "var(--tb, var(--hot))")}<h2 style="margin-top:16px">${esc(B)} offense vs ${esc(A)} defense</h2>${duelHtml(tb, ta, B, A, "var(--tb, var(--hot))", "var(--ta, var(--accent))")}
          <p class="note">Shooting is effective field-goal percentage, where a three counts as one and a half makes. Turnovers are per possession. Offensive rebounding is the share of misses the offense gets back. Free throws are attempts per shot. The forecast already includes all four. This card shows how each team gets there.</p></div>
      </div>
      ${IS_PRO ? seriesHtml(A, B, st.type) : ""}
      ${styleCmp}`;
  }

  // best-of-N series from the two home/away game probabilities and the league's home pattern
  function seriesProb(ph, pa, n, sites, wa = 0, wb = 0) {
    const need = Math.floor(n / 2) + 1, memo = {};
    const f = (a, b) => {
      if (a >= need) return 1;
      if (b >= need) return 0;
      const k = a + "," + b;
      if (!(k in memo)) { const p = sites[a + b] ? ph : pa; memo[k] = p * f(a + 1, b) + (1 - p) * f(a, b + 1); }
      return memo[k];
    };
    return f(wa, wb);
  }
  function seriesHtml(A, B, type) {
    const fmtc = (VEC.playoff_format || {}), lens = [...new Set(fmtc.rounds || [7])].sort((x, y) => x - y);
    const pat = (n) => ((fmtc.patterns || {})[n] || [1, 1, 0, 0, 1, 0, 1].slice(0, n));
    const t = type === "reg" ? "ncaa" : type;
    const aHome = predict(A, B, { loc: 1, type: t, venue: null }).p, aAway = predict(A, B, { loc: -1, type: t, venue: null }).p;
    const rows = lens.map((n) => {
      const pA = seriesProb(aHome, aAway, n, pat(n)), pB = 1 - seriesProb(1 - aAway, 1 - aHome, n, pat(n));
      return `<tr><td class="l">Best of ${n}</td><td class="num"><b>${pct(pA, 1)}</b></td><td class="num"><b>${pct(pB, 1)}</b></td></tr>`;
    }).join("");
    // the games the team with home court hosts: "1, 2, 5, and 7"
    const hosts = (n) => { const g = pat(n).map((x, i) => (x ? i + 1 : 0)).filter(Boolean); return g.length > 2 ? `${g.slice(0, -1).join(", ")}, and ${g.at(-1)}` : g.join(" and "); };
    const say = (p) => pct(p, 0).replace("%", " percent");
    return `<div class="section card"><h2>Playoff series</h2><p class="note" style="margin-top:-4px">How often the ${esc(A)} win a playoff series against the ${esc(B)}.</p>
      <table class="series"><thead><tr><th class="l nosort">${esc(A)} win</th><th class="nosort">With home court</th><th class="nosort">Without</th></tr></thead><tbody>${rows}</tbody></table>
      <p class="note">In a single playoff game, the ${esc(A)} win ${say(aHome)} of the time at home and ${say(aAway)} on the road. The series odds account for where each game is played. With home court, a team hosts ${lens.map((n) => `games ${hosts(n)} of a best-of-${n}`).join("; ")}.</p></div>`;
  }

  // ================================================================ GAMES
  // the Games page's college filters, kept per league so a fan's conference sticks between visits
  const GKEY = `hoop2vec-games-${LEAGUE}`;
  const GV = { top: true, conf: "", day: "", q: "", nres: 50 };
  try { const v = JSON.parse(localStorage.getItem(GKEY) || "{}"); if (typeof v.top === "boolean") GV.top = v.top; if (typeof v.conf === "string") GV.conf = v.conf; } catch (e) { /* storage blocked */ }
  const saveGV = () => { try { localStorage.setItem(GKEY, JSON.stringify({ top: GV.top, conf: GV.conf })); } catch (e) { /* ignore */ } };
  async function viewGames() {
    const g = await get("games.json");
    const T = await teams();
    if (LIVE_ON) await liveModel();
    // finals from today stay on the board (with the score) until the day rolls over; they also go to the results list
    const today = boardDay();
    const gkey = (x) => `${x.date}|${x.team_a}|${x.team_b}`;
    const finals = g.recent.filter((x) => gameDay(x) === today).map((x) => ({ ...x, final: true }));
    const done = new Set(finals.map(gkey));
    const byDate = {};
    // upcoming keeps yesterday's unplayed games (late tip-offs still going); drop them once the board day rolls over
    [...g.upcoming.filter((x) => !done.has(gkey(x)) && gameDay(x) >= today), ...finals].forEach((x) => (byDate[gameDay(x)] = byDate[gameDay(x)] || []).push(x));
    const acc = g.season_accuracy;
    // Featured: both teams in the league's top tier (top 25 in college, the top third in the pros).
    const nTeams = Object.keys(T).length;
    const topN = nTeams > 100 ? 25 : Math.round(nTeams / 3);
    const rk = (n) => (T[n] || {}).rank || 999;
    const featured = (x) => rk(x.team_a) <= topN && rk(x.team_b) <= topN;
    const tip = (x) => { const t = x.start ? Date.parse(x.start) : NaN; return isNaN(t) ? Infinity : t; };  // earliest first; TBD last
    // a game in progress: the live score, the clock, and win probability, from the scoreboard feed
    const liveCard = (x, b) => {
      const ta = T[x.team_a], tb = T[x.team_b];
      const aHome = aIsHome(x, b.home.id), sa = aHome ? b.home : b.away, sb = aHome ? b.away : b.home;
      const w = boardWP(b, isNum(x.margin) ? (aHome ? x.margin : -x.margin) : 0);   // the home team's chance
      const wa = isNum(w) ? (aHome ? w : 1 - w) : null;                             // team_a's chance
      const clk = /HALFTIME/.test(b.name || "") ? "Halftime" : /END_PERIOD/.test(b.name || "") ? `End of ${isOT(b.q) ? "OT" : qOf(b.q)}` : `${qName(b.q)} ${b.disp || ""}`;
      const row = (t, team, s, o, p) => `<div class="g-team${s.score > o.score ? " fav" : ""}">${logo(team)}<a href="#/team/${slugify(t)}">${esc(t)}${b.poss === s.id && !/HALFTIME|END_PERIOD/.test(b.name || "") ? `<span class="sr"> has the ball</span>${BALL}` : ""}</a><span class="small faint">${isNum(p) ? `${pct(p)} to win` : ""}</span><b class="num">${s.score}</b></div>`;
      const pa = isNum(wa) ? wa : x.p_a;
      return `<div class="game live"><div class="g-meta small faint"><span class="ellip">${x.loc === 0 ? `neutral${x.city ? " · " + esc(x.city) : ""}` : `at ${esc(x.loc > 0 ? x.team_a : x.team_b)}`}</span><span class="live-pill"><i></i>${esc(clk)}</span></div>
        ${row(x.team_a, ta, sa, sb, wa)}${row(x.team_b, tb, sb, sa, isNum(wa) ? 1 - wa : null)}
        <div class="prob${isNum(w) ? "" : " stale"}" data-tc="${esc(tcPair(ta, tb, x.loc > 0 ? "1" : x.loc < 0 ? "2" : ""))}"><i style="width:${pa * 100}%"></i><i style="width:${(1 - pa) * 100}%"></i></div>
        <div class="g-foot small"><span class="muted">Win probability after every play</span><a class="lab-a stretch" href="#/game/${esc(b.id)}">Follow live →</a></div></div>`;
    };
    const card = (x0) => {
      const b = LIVE_ON ? boardFor(x0) : null;
      if (b && b.state === "in") return liveCard(x0, b);
      const aH = b ? aIsHome(x0, b.home.id) : false;
      const x = b && b.state === "post" && !x0.final ? { ...x0, final: true, pts_a: (aH ? b.home : b.away).score, pts_b: (aH ? b.away : b.home).score } : x0;
      const gid = LIVE_ON ? x.id || (b && b.id) : null;
      const ta = T[x.team_a], tb = T[x.team_b];
      const feat = featured(x);
      const favA = x.p_a >= 0.5;
      const fin = !!x.final, wonA = fin && x.pts_a > x.pts_b, ok = fin && favA === wonA;
      const edgeT = x.edge > 0 ? x.team_a : x.team_b;
      const site = x.loc === 0 ? `neutral${x.city ? " · " + esc(x.city) : ""}` : `at ${esc(x.loc > 0 ? x.team_a : x.team_b)}`;
      const when = timeFmt(x.start);
      const row = (t, team, isA) => {
        const won = fin && (isA ? wonA : !wonA);
        const cls = fin ? (won ? "won" : "lost") : (isA === favA ? "fav" : "");
        return `<div class="g-team ${cls}">${logo(team)}<a href="#/team/${slugify(t)}">${esc(t)}</a><span class="faint small">${won ? `<span class="win-check" title="Winner">✓</span> ` : ""}#${team ? team.rank : "–"}</span><b class="num">${fin ? (isA ? x.pts_a : x.pts_b) : fmt(isA ? x.pts_a : x.pts_b, 0)}</b></div>`;
      };
      const pill = fin ? `<span class="pill final-pill">Final</span>` : feat ? `<span class="pill acc" title="Both teams are in the top ${topN} by Power">Top ${topN} matchup</span>` : "";
      const foot = fin
        ? `<span>Pre-game: <b>${esc(favA ? x.team_a : x.team_b)}</b> ${pct(Math.max(x.p_a, 1 - x.p_a))} · <span class="${ok ? "pos" : "neg"}">${ok ? "✓ called it" : "✗ missed"}</span></span>`
        : `<span><b>${esc(favA ? x.team_a : x.team_b)}</b> ${pct(Math.max(x.p_a, 1 - x.p_a))} · by ${fmt(Math.abs(x.margin))}</span>
          ${isNum(x.edge) && Math.abs(x.edge) >= 0.75 ? `<span class="pill edge" title="How these two teams match up, beyond the gap in their Power ratings, is worth ${fmt(Math.abs(x.edge))} points to ${esc(edgeT)}. It's already in the forecast.">Matchup helps ${esc(edgeT)} by ${fmt(Math.abs(x.edge))}</span>` : ""}`;
      return `<div class="game${feat ? " featured" : ""}${fin ? " final" : ""}"><div class="g-meta small faint"><span class="ellip">${when ? `<span class="g-time">${esc(when)}</span> · ` : ""}${site}</span>${pill}</div>
        ${row(x.team_a, ta, true)}${row(x.team_b, tb, false)}
        <div class="prob" role="img" aria-label="${fin ? "Pre-game: " : ""}${esc(x.team_a)} ${pct(x.p_a)}" data-tc="${esc(tcPair(ta, tb, x.loc > 0 ? "1" : x.loc < 0 ? "2" : ""))}"><i style="width:${x.p_a * 100}%"></i><i style="width:${(1 - x.p_a) * 100}%"></i></div>
        <div class="g-foot small">${foot}
          ${fin && gid ? `<a class="lab-a stretch" href="#/game/${esc(gid)}">Recap →</a>` : `<a class="lab-a" href="${labHref(x.team_a, x.team_b, x.loc)}">${LAB_ICON}Lab →</a>`}</div></div>`;
    };
    const recent = g.recent.slice(-200).reverse();
    const resRow = (x) => {
      const favA = x.p_a >= 0.5, wonA = x.pts_a > x.pts_b, ok = favA === wonA;
      return `<div class="res-row"><span class="faint">${x.date.slice(5)}</span><span class="ellip ${wonA ? "" : "faint"}">${wonA ? "<b>" : ""}${esc(x.team_a)}${wonA ? "</b>" : ""}</span>
        ${LIVE_ON && x.id ? `<a class="sc num" href="#/game/${esc(x.id)}" title="Open the game: win probability and every play">${x.pts_a}-${x.pts_b}</a>` : `<span class="sc num">${x.pts_a}-${x.pts_b}</span>`}<span class="ellip r ${wonA ? "faint" : ""}">${!wonA ? "<b>" : ""}${x.loc === 0 ? "" : x.loc < 0 ? "@ " : "vs "}${esc(x.team_b)}${!wonA ? "</b>" : ""}</span>
        <span class="r pre small ${ok ? "pos" : "neg"}">${ok ? "✓" : "✗"} pre ${pct(Math.max(x.p_a, 1 - x.p_a))}</span></div>`;
    };
    const tzName = (inTZ(new Date(), { timeZoneName: "short" }).split(" ").pop() || "").replace(/[^A-Za-z0-9+\-:]/g, "");
    // The schedule shows one day at a time, picked from a strip. College has a few hundred games a week, so it also
    // narrows to games with a top-25 team (and tournament games, which have their own pages) or to a conference.
    // A team search looks at every day.
    const PICK = !IS_PRO;
    const confs = [...new Set(Object.values(T).map((t) => t.conf).filter(Boolean))].sort();
    if (GV.conf && !confs.includes(GV.conf)) GV.conf = "";
    const confOf = (n) => (T[n] || {}).conf;
    const keep = (x) => !PICK || ((!GV.conf || confOf(x.team_a) === GV.conf || confOf(x.team_b) === GV.conf)
      && (!GV.top || rk(x.team_a) <= topN || rk(x.team_b) <= topN || !!x.id));
    const query = () => ($("#gq").value || "").trim().toLowerCase();
    const hit = (x, q) => x.team_a.toLowerCase().includes(q) || x.team_b.toLowerCase().includes(q);
    const days = Object.keys(byDate).sort();
    if (!days.includes(GV.day)) GV.day = days.includes(today) ? today : days[0] || "";
    const dayLong = (d) => new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
    const tmrw = dayKey(new Date(Date.parse(today + "T12:00:00") + 864e5));
    const dayShort = (d) => (d === today ? "Today" : d === tmrw ? "Tomorrow" : `${new Date(d + "T12:00:00").toLocaleDateString(undefined, { weekday: "short" })} ${+d.slice(8)}`);
    // finished games go to the bottom of the day, in tip-off order like the rest
    const over = (x) => { if (x.final) return 1; const b = LIVE_ON ? boardFor(x) : null; return b && b.state === "post" ? 1 : 0; };
    const sortDay = (xs) => xs.sort((a, b) => (over(a) - over(b)) || (tip(a) - tip(b)) || (featured(b) - featured(a)) || (rk(a.team_a) + rk(a.team_b) - rk(b.team_a) - rk(b.team_b)));
    const dayBlock = (d, ys) => {
      const nf = ys.filter(featured).length, nd = ys.filter((x) => x.final).length;
      return `<h2 class="day">${dayLong(d)} <span class="faint small">${ys.length} games${nd ? ` · ${nd} final` : ""}${nf ? ` · ${nf} featured` : ""}</span></h2><div class="games">${sortDay(ys).map(card).join("")}</div>`;
    };
    app.innerHTML = `
      <div class="page-head"><div><h1>Games</h1><p class="sub">Forecasts for the next week of ${LG} games, and how this season's pre-game forecasts have done. The model never trains on the current season, so these results are out of sample.</p></div>${art("arc")}</div>
      ${acc ? `<div class="tiles">
        <div class="tile"><span class="k">Games this season</span><span class="v num">${acc.n.toLocaleString()}</span></div>
        <div class="tile"><span class="k">Winners called</span><span class="v num">${pct(acc.accuracy, 1)}</span></div>
        <div class="tile"><span class="k">Avg margin error</span><span class="v num">${fmt(acc.mae)}</span><span class="r">points</span></div>
        <div class="tile"><span class="k">Log loss</span><span class="v num">${fmt(acc.log_loss, 3)}</span>${isNum(acc.market_log_loss) ? `<span class="r">betting line ${fmt(acc.market_log_loss, 3)} on ${acc.market_n} games (model ${fmt(acc.model_log_loss_on_market_games, 3)})</span>` : ""}</div></div>` : ""}
      <div class="section-head" style="margin-top:20px"><h2 style="margin:0">Schedule</h2><input type="search" id="gq" placeholder="Find a team…" aria-label="Find a team" value="${esc(GV.q)}"></div>
      ${PICK ? `<div class="controls">${seg("gtop", [["1", `Top ${topN}`], ["0", "All games"]], GV.top ? "1" : "0")}
        <select id="gconf" aria-label="Conference"><option value="">All conferences</option>${confs.map((c) => `<option ${c === GV.conf ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></div>` : ""}
      <div id="gdays" class="days" role="group" aria-label="Day"></div>
      <p class="note">${PICK ? `Top ${topN} shows games with a team in the top ${topN} by Power, plus tournament games. A conference shows every game its teams play. ` : ""}Tip-off times are in your time zone${tzName ? ` (${esc(tzName)})` : ""}. Today's finals stay here with the score until the day is over.</p>
      <div id="up"></div>
      <h2 class="day" style="margin-top:28px">Recent results</h2>
      <div id="res"></div>`;
    const draw = () => {
      const q = query();
      $("#gdays").innerHTML = q ? "" : days.map((d) => {
        const n = byDate[d].filter(keep).length;
        return `<button data-v="${d}" class="${d === GV.day ? "on" : ""}${n ? "" : " none"}" aria-pressed="${d === GV.day}">${esc(dayShort(d))}<span class="n num">${n}</span></button>`;
      }).join("");
      let html;
      if (q) html = days.map((d) => { const ys = byDate[d].filter((x) => hit(x, q)); return ys.length ? dayBlock(d, ys) : ""; }).join("");
      else {
        const all = byDate[GV.day] || [], ys = all.filter(keep);
        html = ys.length ? dayBlock(GV.day, ys)
          : all.length ? `<p class="faint" style="margin-top:16px">No games for these filters on ${dayLong(GV.day)}. There are ${all.length} in all.</p>` : "";
      }
      $("#up").innerHTML = html || `<p class="faint">No ${LG} games scheduled in the next week${q ? " for that team" : ""}.</p>`;
    };
    const drawRes = () => {
      const q = query();
      const rs = recent.filter((x) => (q ? hit(x, q) : keep(x)));
      $("#res").innerHTML = `<div class="card flush">${rs.slice(0, GV.nres).map(resRow).join("") || `<p class="faint" style="padding:16px">No games yet${rs.length === recent.length ? "" : " for these filters"}.</p>`}</div>
        ${rs.length > GV.nres ? `<div style="margin-top:10px"><span class="small muted">Showing ${GV.nres} of ${rs.length} results.</span> <button class="chip" id="resmore">Show 50 more</button></div>` : ""}`;
      const m = $("#resmore");
      if (m) m.addEventListener("click", () => { GV.nres += 50; drawRes(); });
    };
    const both = () => { GV.nres = 50; draw(); drawRes(); };
    $("#gq").addEventListener("input", (e) => { GV.q = e.target.value; both(); });
    if (PICK) {
      onSeg("gtop", (v) => { GV.top = v === "1"; saveGV(); both(); });
      $("#gconf").addEventListener("change", (e) => {
        GV.conf = e.target.value;
        if (GV.conf && GV.top) { GV.top = false; $$("#gtop button").forEach((b) => b.classList.toggle("on", b.dataset.v === "0")); }   // a conference means all its games
        saveGV(); both();
      });
    }
    $("#gdays").addEventListener("click", (e) => { const b = e.target.closest("button[data-v]"); if (b) { GV.day = b.dataset.v; draw(); } });
    draw(); drawRes();
    if (LIVE_ON) {   // live scores: redraw the schedule when the scoreboard has news
      SB.subs.add(draw);
      teardown = () => SB.subs.delete(draw);
      if (Date.now() - SB.at > 25000) sbTick();
    }
  }

  // ================================================================ LIVE (NBA, college)
  // A game's own page (#/game/<id>): score, win probability through the game, the biggest swings, team and player
  // numbers, and every play. Every NBA game has one. In college, games.json gives an id (and so a page) to games with a
  // team in the top 25 by Power, conference tournament games, and NCAA tournament games (pipeline.live_events). Win probability comes from the site's own model, run here in the browser from
  // data/live_model.json (hoop2vec/winprob.py writes it, as plain trees), on the game states the play-by-play gives:
  // the score, the clock, and who has the ball. While a game is on, the page re-reads the game feed every 20 seconds,
  // only while the tab is visible. The Games page reads the scoreboard feed the same way, for live scores and win
  // probability on its cards.
  const LIVE_ON = LEAGUE === "nba" || LEAGUE === "mens" || LEAGUE === "womens";
  const FEED = `https://site.api.espn.com/apis/site/v2/sports/basketball/${{ mens: "mens-college-basketball", womens: "womens-college-basketball" }[LEAGUE] || LEAGUE}`;
  const BOARD_Q = IS_PRO ? "" : "?groups=50&limit=500";   // college: every Division I game, not just the featured ones
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const secs = (s) => { const t = String(s ?? ""); const m = /^(\d+):(\d+(?:\.\d+)?)/.exec(t); return m ? +m[1] * 60 + +m[2] : /^\d+(\.\d+)?$/.test(t) ? +t : NaN; };
  // regulation: two 20-minute halves in the men's college game, four quarters elsewhere (12 minutes in the NBA)
  const REG = LEAGUE === "mens" ? 2 : 4, QLEN = { mens: 1200, nba: 720 }[LEAGUE] || 600, OTLEN = 300, GAME_S = REG * QLEN;
  const HALVES = REG === 2;
  const isOT = (q) => q > REG;
  const plen = (q) => (isOT(q) ? OTLEN : QLEN);
  const tAt = (q, c) => (!isOT(q) ? (q - 1) * QLEN + (QLEN - c) : GAME_S + (q - REG - 1) * OTLEN + (OTLEN - Math.min(c, OTLEN)));
  let LIVE = null;   // the model, false when there is none
  async function liveModel() { if (LIVE === null) LIVE = (LIVE_ON && (await get("live_model.json", true))) || false; return LIVE; }
  function forest(m, x) {
    let s = m.base;
    for (const [f, t, l, r] of m.trees) { let k = 0; while (f[k] >= 0) k = x[f[k]] <= t[k] ? l[k] : r[k]; s += t[k]; }
    return s;
  }
  // the home team's chance to win. s: {diff, pre, q, clock, poss, home}, as winprob.features builds them (home view;
  // poss 1 home, -1 visitors, 0 nobody; home 1, or 0.5 on a neutral floor)
  function wpOf(s) {
    const left = isOT(s.q) ? Math.min(s.clock, OTLEN) : (REG - clamp(s.q, 1, REG)) * QLEN + s.clock;
    const sc = Math.sqrt(Math.max(left, 1) / GAME_S);
    const x = [s.diff, s.pre, left, (s.diff + (s.pre * left) / GAME_S) / sc, s.poss, (s.poss * (LIVE.poss_pts || 1)) / sc, isOT(s.q) ? 1 : 0, s.home];
    return 1 / (1 + Math.exp(-forest(LIVE.wp, x)));
  }
  // who has the ball after a play, as hoop2vec/sources/pbp.py's possession_after decides it (the two have to agree)
  const FT_OF = /(\d) of (\d)/;
  function possAfter(p, poss, hid, aid) {
    const typ = p.typ, low = p.low, tid = p.team;
    if (tid !== hid && tid !== aid) return poss;
    const other = tid === hid ? aid : hid;
    if (typ === "Jumpball") return low.includes("lost by") ? other : tid;   // college lists the winner and loser apart
    if (low.includes("free throw") || typ.startsWith("Free Throw")) {
      if (low.includes("technical") || typ.toLowerCase().includes("technical")) return poss;
      if (low.includes("flagrant") || typ.toLowerCase().includes("flagrant")) return tid;
      const m = FT_OF.exec(typ) || FT_OF.exec(low);
      return (!m || m[1] === m[2]) && p.scoring ? other : tid;
    }
    if (p.shooting) return p.scoring ? other : tid;
    if (typ.includes("Rebound")) return tid;
    if (typ.includes("Turnover") || low.includes("turnover")) return other;
    if (typ.includes("Technical") || low.includes("technical")) return poss;
    if (typ.includes("Foul")) return other;
    return poss;
  }
  // a team's short name in the feed: the nickname in the pros ("Heat"), the school in college ("Michigan", not "Wolverines")
  const feedNick = (t) => (IS_PRO ? t.name || t.shortDisplayName : t.location || t.shortDisplayName || t.name) || "";
  const isFT = (p) => /free throw/i.test(p.typ) || /free throw/.test(p.low);
  const isOther = (p) => !p.team || /Substitution|Timeout|TimeOut|End Period|End Game|Challenge|Review|Delay of Game/i.test(p.typ);
  const playOf = (p) => {
    const typ = String((p.type || {}).text || "").replace(/\n/g, " "), text = String(p.text || "").replace(/\s*\n\s*/g, " ").trim();
    return { id: String(p.id), typ, text, low: String(p.text || "").toLowerCase(), team: p.team && p.team.id ? String(p.team.id) : "",
      q: (p.period || {}).number || 0, clk: (p.clock || {}).displayValue || "", clock: secs((p.clock || {}).displayValue),
      hs: p.homeScore, as: p.awayScore, scoring: !!p.scoringPlay, shooting: !!p.shootingPlay,
      pid: String((((p.participants || [])[0] || {}).athlete || {}).id || "") };
  };

  // the pregame forecast for a game, from games.json: by ESPN id, else by the two teams and the date. team_a is the
  // visitors in the pros; in college it can be either team, so the home team is found by its ESPN id.
  function pregameFor(games, id, awayNick, homeNick, date, homeId) {
    if (!games) return null;
    const near = (d) => !date || !d || Math.abs(Date.parse(d + "T12:00:00Z") - Date.parse(date)) < 1.6 * 864e5;
    const all = [...(games.upcoming || []).map((g) => ({ ...g, up: true })), ...(games.recent || [])];
    const g = all.find((x) => x.id && String(x.id) === String(id)) || all.find((x) => x.team_a === awayNick && x.team_b === homeNick && near(x.date));
    if (!g) return null;
    const mA = isNum(g.margin) ? g.margin : g.pred_margin;
    const aHome = aIsHome(g, homeId, homeNick);
    return { p_home: aHome ? g.p_a : 1 - g.p_a, pre: isNum(mA) ? (aHome ? mA : -mA) : 0,
      pts_home: g.up ? (aHome ? g.pts_a : g.pts_b) : null, pts_away: g.up ? (aHome ? g.pts_b : g.pts_a) : null,
      team_a: g.team_a, team_b: g.team_b, loc: g.loc };
  }
  // whether a games.json game's team_a is the feed's home team: by ESPN id, else by name, else by the site's loc
  function aIsHome(g, homeId, homeNick) {
    const a = TEAMS[g.team_a] || {}, b = TEAMS[g.team_b] || {};
    if (homeId && a.espn_id && String(a.espn_id) === String(homeId)) return true;
    if (homeId && b.espn_id && String(b.espn_id) === String(homeId)) return false;
    if (homeNick) { if (g.team_a === homeNick) return true; if (g.team_b === homeNick) return false; }
    return g.loc > 0;
  }

  // The feed's summary of one game -> everything the page shows. pg: the pregame forecast, if any.
  function readGame(js, pg) {
    const comp = (js.header && js.header.competitions || [])[0] || {};
    const st = comp.status || {};
    const T = {};
    let home = null, away = null;
    for (const c of comp.competitors || []) {
      const t = c.team || {};
      const o = { id: String(t.id), abbr: t.abbreviation, nick: feedNick(t), name: t.displayName || t.name,
        color: t.color, alt_color: t.alternateColor, logo: (t.logos && t.logos[0] && t.logos[0].href) || t.logo, score: Number(c.score) || 0,
        side: c.homeAway, record: ((c.record || []).find((r) => r.type === "total") || {}).summary, lines: (c.linescores || []).map((l) => l.displayValue) };
      o.site = BY_ESPN[o.id] || (IS_PRO && TEAMS[o.nick]) || null;
      if (o.site && !IS_PRO) o.nick = o.site.team;   // the site's name for the school
      T[o.id] = o;
      if (c.homeAway === "home") home = o; else away = o;
    }
    if (!home || !away) throw new Error("this game isn't in the feed");
    const state = (st.type && st.type.state) || "pre";
    const G = { id: String(comp.id || (js.header || {}).id), T, home, away, state, status: st, date: comp.date, neutral: !!comp.neutralSite,
      venue: ((js.gameInfo || {}).venue || {}).fullName, pg, box: js.boxscore || {}, points: [] };
    G.q = st.period || 0; G.clock = secs(st.displayClock);
    G.plays = (js.plays || []).map(playOf);
    if (state === "post") G.final = { hs: home.score, as: away.score };
    let hs = 0, as = 0;
    G.plays.forEach((p) => { p.hs0 = hs; p.as0 = as; if (typeof p.hs === "number" && typeof p.as === "number") { hs = p.hs; as = p.as; } p.hs1 = hs; p.as1 = as; });
    if (LIVE) liveModelPass(G);
    return G;
  }

  // win probability after every moment of the game, as hoop2vec/sources/pbp.py's game_states builds the moments:
  // plays at the same clock reading count as one moment, and each period starts with the ball where the rules put it
  // (the team that lost the opening tip has it in the second and third quarters, the winner in the fourth)
  function liveModelPass(G) {
    const { home, away, plays } = G, hid = home.id, aid = away.id;
    const pre = G.pg ? G.pg.pre : 0, hm = G.neutral ? 0.5 : 1;
    let poss = null, opener = null, q0 = 0, hs = 0, as = 0;
    const pts = [];
    const now = (q, c) => wpOf({ diff: hs - as, pre, q, clock: c, poss: poss === hid ? 1 : poss === aid ? -1 : 0, home: hm });
    plays.forEach((p, i) => {
      const q = p.q;
      if (q < 1) return;
      if (q !== q0) {
        // pros: the team that lost the opening tip has the ball in the 2nd and 3rd quarters, the winner in the 4th; college
        // uses a possession arrow that held balls also turn, so a period starts with nobody's ball until its first play
        if (q > 1 && q0) poss = !IS_PRO || isOT(q) ? null : opener ? (q === REG ? opener : opener === hid ? aid : hid) : null;
        q0 = q;
        pts.push({ q, c: plen(q), t: tAt(q, plen(q)), wp: now(q, plen(q)), start: true, hs, as, plays: [] });
      }
      poss = possAfter(p, poss, hid, aid);
      if (opener === null && q === 1 && poss !== null) opener = poss;
      hs = p.hs1; as = p.as1;
      if (p.typ === "End Period" || p.typ === "End Game" || !isNum(p.clock)) return;
      const x = { q, c: p.clock, t: tAt(q, p.clock), wp: now(q, p.clock), hs, as, poss, plays: [p] };
      const last = pts[pts.length - 1];
      if (last && last.q === q && last.c === p.clock) { x.plays = last.plays.concat(p); x.start = last.start; pts[pts.length - 1] = x; } else pts.push(x);
    });
    G.poss = poss;
    // now: the clock has run since the last play
    const lastP = pts[pts.length - 1];
    if (G.state === "in" && lastP && G.q === lastP.q && isNum(G.clock) && G.clock < lastP.c && !/HALFTIME|END_PERIOD/.test((G.status.type || {}).name || "")) {
      pts.push({ q: G.q, c: G.clock, t: tAt(G.q, G.clock), wp: now(G.q, G.clock), hs, as, poss, plays: [], now: true });
    }
    if (G.final) {
      const lastT = pts.length ? pts[pts.length - 1].t : GAME_S;
      pts.push({ q: 99, t: Math.max(lastT, isOT(G.q) ? tAt(G.q, 0) : GAME_S), wp: G.final.hs > G.final.as ? 1 : G.final.hs < G.final.as ? 0 : 0.5, end: true, hs: G.final.hs, as: G.final.as, plays: [] });
    }
    // a moment's change in win probability goes to its first made shot (an and-one's shot, not its free throw), else to
    // its last real play (not a substitution or timeout); never across the end of a period, where the ball goes where
    // the rules put it, not where the last play left it
    pts.forEach((x, k) => {
      const real = x.plays.filter((p) => !isOther(p));
      const lead = real.find((p) => p.scoring && !isFT(p)) || real[real.length - 1] || null;
      x.play = lead || x.plays[x.plays.length - 1] || null;
      x.plays.forEach((p) => { p.wpA = x.wp; });
      const prev = pts[k - 1];
      x.dwp = lead && prev && prev.q === x.q ? x.wp - prev.wp : 0;
      if (lead && prev && prev.q === x.q) lead.dwp = x.dwp;
    });
    G.points = pts;
    G.wp = pts.length ? pts[pts.length - 1].wp : null;
  }

  // ---------------------------------------------------------------- page pieces
  const dpct = (d) => (!isNum(d) ? "" : Math.abs(d) < 0.005 ? "0%" : `${d > 0 ? "+" : "−"}${Math.round(Math.abs(d) * 100)}%`);
  const otName = (q) => (q === REG + 1 ? "OT" : `${q - REG}OT`);
  const qName = (q) => (isOT(q) ? otName(q) : HALVES ? `${q}H` : ord(q));
  const qLong = (q) => (isOT(q) ? (q === REG + 1 ? "Overtime" : otName(q)) : `${ord(q)} ${HALVES ? "half" : "quarter"}`);
  const qOf = (q) => (isOT(q) ? (q === REG + 1 ? "overtime" : otName(q)) : `${ord(q)}${HALVES ? " half" : ""}`);   // "the 1st", "the 1st half"
  const sideCls = (G, id) => (id === G.home.id ? "h" : "a");
  function statusLine(G) {
    const st = G.status, t = st.type || {};
    if (G.state === "pre") return `Tip-off ${new Date(G.date).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}, ${timeFmt(G.date)}`;
    if (G.state === "post") return isOT(G.q) ? "Final, overtime" : "Final";
    if (/HALFTIME/.test(t.name || "")) return "Halftime";
    if (/END_PERIOD/.test(t.name || "")) return `End of the ${qOf(G.q)}`;
    return `${qLong(G.q)} · ${esc(st.displayClock || "")}`;
  }
  const BALL = `<svg class="poss" viewBox="0 0 12 12" aria-hidden="true"><circle cx="6" cy="6" r="5.5"/><path d="M.5 6h11M6 .5v11M2.1 2.1q2.6 3.9 0 7.8M9.9 2.1q-2.6 3.9 0 7.8"/></svg>`;
  function heroSide(G, t) {
    const name = t.site ? `<a href="#/team/${slugify(t.site.team)}">${esc(t.nick)}</a>` : esc(t.nick);
    const ball = G.state === "in" && G.poss === t.id && !/HALFTIME|END_PERIOD/.test((G.status.type || {}).name || "") ? `<span class="sr">has the ball</span>${BALL}` : "";
    const won = G.final && ((t.side === "home" && G.final.hs > G.final.as) || (t.side === "away" && G.final.as > G.final.hs));
    return `<div class="lg-side ${t.side}${G.final && !won ? " lost" : ""}">
      ${logo(t, "lg")}<div class="lg-name"><span class="nm">${name}${ball}</span>
        <span class="small faint">${esc(t.record || "")}</span></div>
      <b class="lg-score num" data-side="${t.side}">${G.state === "pre" ? "" : t.score}</b></div>`;
  }
  // after the game: who won, what the forecast said, and the winner's lowest point along the way
  function finalLine(G, pre) {
    const { hs, as } = G.final;
    const w = hs > as ? G.home : G.away, of = (p) => (w === G.home ? p : 1 - p);
    const low = G.points.filter((p) => !p.end).reduce((m, p) => (!m || of(p.wp) < of(m.wp) ? p : m), null);
    const bits = [`${esc(w.nick)} win.`];
    if (isNum(pre)) bits.push(`Before tip-off, the model gave them ${pct(of(pre))}.`);
    if (low && of(low.wp) < 0.5) bits.push(`Their lowest point was ${pct(of(low.wp))}, ${qName(low.q)} ${esc(low.play ? low.play.clk : "")}.`);
    return `<div class="lg-wp"><p class="small muted lg-wp-note">${bits.join(" ")}</p></div>`;
  }
  function heroHTML(G) {
    const pre = G.pg ? G.pg.p_home : null;
    const wpH = isNum(G.wp) ? G.wp : G.state === "pre" ? pre : null;
    const since = isNum(pre) && isNum(G.wp) && G.state !== "pre" && !G.final ? G.wp - pre : null;
    const wpLine = G.final ? (LIVE ? finalLine(G, pre) : "") : isNum(wpH) ? `<div class="lg-wp">
        <div class="lg-wp-nums"><span class="a"><b class="num">${pct(1 - wpH)}</b> ${esc(G.away.abbr)}</span><span class="lg-wp-k">${G.state === "pre" ? "Pregame win probability" : "Win probability"}</span><span class="h">${esc(G.home.abbr)} <b class="num">${pct(wpH)}</b></span></div>
        <div class="prob lg-bar" role="img" aria-label="${esc(`${G.away.nick} ${pct(1 - wpH)}, ${G.home.nick} ${pct(wpH)}`)}"><i style="width:${(1 - wpH) * 100}%"></i><i style="width:${wpH * 100}%"></i></div>
        ${G.state === "pre" ? "" : `<p class="small faint lg-wp-note">${isNum(pre) ? `Before tip-off: ${esc(pre >= 0.5 ? G.home.nick : G.away.nick)} ${pct(Math.max(pre, 1 - pre))}.` : ""}${isNum(since) && Math.abs(since) >= 0.005 ? ` Since then, ${esc(since > 0 ? G.home.nick : G.away.nick)} ${dpct(Math.abs(since))}.` : ""}</p>`}
      </div>` : "";
    return `
      ${heroSide(G, G.away)}
      <div class="lg-mid">
        <span class="lg-clock">${statusLine(G)}</span>
        ${G.state === "pre" && G.venue ? `<span class="small faint">${esc(G.venue)}</span>` : ""}
        ${G.state !== "pre" && G.home.lines.length ? lineScore(G) : ""}
      </div>
      ${heroSide(G, G.home)}
      ${wpLine}`;
  }
  function lineScore(G) {
    const n = Math.max(G.home.lines.length, G.away.lines.length, REG);
    const hd = Array.from({ length: n }, (_, k) => `<th>${k < REG ? k + 1 : otName(k + 1)}</th>`).join("");
    const row = (t) => `<tr><th scope="row">${esc(t.abbr)}</th>${Array.from({ length: n }, (_, k) => `<td>${esc(t.lines[k] ?? "")}</td>`).join("")}<td class="tot">${t.score}</td></tr>`;
    return `<table class="lg-lines" aria-label="Score by ${HALVES ? "half" : "quarter"}"><thead><tr><th></th>${hd}<th class="tot">T</th></tr></thead><tbody>${row(G.away)}${row(G.home)}</tbody></table>`;
  }

  // the win probability chart: the visitors' chance on top and the home team's below, the same order as the score,
  // the whole game across
  function wpChart(el, G) {
    const pts = G.points;
    if (pts.length < 2) { el.innerHTML = `<p class="faint small lg-empty">${G.state === "pre" ? "The chart starts at tip-off." : "Waiting for the first plays."}</p>`; return; }
    const nOT = Math.max(0, G.q - REG, ...pts.map((p) => (p.t > GAME_S ? Math.ceil((p.t - GAME_S) / OTLEN) : 0)));
    const T = GAME_S + nOT * OTLEN;
    const W = Math.round(clamp(el.clientWidth || 720, 280, 1100)), H = W < 520 ? 210 : 260, P = { l: 40, r: 10, t: 14, b: 26 };
    const x = (t) => P.l + (clamp(t, 0, T) / T) * (W - P.l - P.r);
    const y = (w) => P.t + w * (H - P.t - P.b);   // w is the home team's chance, so the home side is the lower half
    const y50 = y(0.5);
    const line = pts.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.wp).toFixed(1)}`).join("");
    const area = `${line}L${x(pts[pts.length - 1].t).toFixed(1)},${y50}L${x(pts[0].t).toFixed(1)},${y50}Z`;
    const qs = [...Array(REG - 1).keys()].map((k) => (k + 1) * QLEN).concat([...Array(nOT).keys()].map((k) => GAME_S + k * OTLEN));
    const qLab = [...Array(REG).keys()].map((k) => `<text x="${x(k * QLEN + QLEN / 2)}" y="${H - 7}" text-anchor="middle">${qLong(k + 1).replace(" quarter", "")}</text>`).join("")
      + [...Array(nOT).keys()].map((k) => `<text x="${x(GAME_S + (k + 0.5) * OTLEN)}" y="${H - 7}" text-anchor="middle">${k ? `${k + 1}OT` : "OT"}</text>`).join("");
    const grid = [0.25, 0.75].map((w) => `<line class="grid-line" x1="${P.l}" x2="${W - P.r}" y1="${y(w)}" y2="${y(w)}"/><text x="${P.l - 7}" y="${y(w) + 4}" text-anchor="end" class="${w > 0.5 ? "th" : "ta"}">75%</text>`).join("")
      + `<line class="mid-line" x1="${P.l}" x2="${W - P.r}" y1="${y50}" y2="${y50}"/><text x="${P.l - 7}" y="${y50 + 4}" text-anchor="end">50%</text>`
      + qs.map((t) => `<line class="q-line" x1="${x(t)}" x2="${x(t)}" y1="${P.t}" y2="${H - P.b}"/>`).join("");
    const lastP = pts[pts.length - 1];
    const nowM = G.state === "in" ? `<circle class="now-ring" cx="${x(lastP.t)}" cy="${y(lastP.wp)}" r="9"/><circle class="now-pt" cx="${x(lastP.t)}" cy="${y(lastP.wp)}" r="4.2"/>` : "";
    const lab = (t, top) => `<g class="wp-team ${t === G.home ? "h" : "a"}"><text x="${P.l + 8}" y="${top ? P.t + 15 : H - P.b - 8}">${esc(t.nick)}</text></g>`;
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="wp-svg" role="img" aria-label="${esc(`Win probability through the game. ${G.home.nick} ${pct(lastP.wp)}, ${G.away.nick} ${pct(1 - lastP.wp)}${G.final ? " at the end" : " now"}.`)}">
      <defs><clipPath id="wp-top"><rect x="0" y="0" width="${W}" height="${y50}"/></clipPath><clipPath id="wp-bot"><rect x="0" y="${y50}" width="${W}" height="${H - y50}"/></clipPath></defs>
      ${grid}${qLab}
      <path d="${area}" class="wp-area a" clip-path="url(#wp-top)"/><path d="${area}" class="wp-area h" clip-path="url(#wp-bot)"/>
      <path d="${line}" class="wp-line a" clip-path="url(#wp-top)"/><path d="${line}" class="wp-line h" clip-path="url(#wp-bot)"/>
      ${lab(G.away, true)}${lab(G.home, false)}${nowM}
      <line class="hover-line" x1="0" x2="0" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      <circle class="hover-pt" r="4.5" style="display:none"/>
      <rect class="wp-hit" x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent"/></svg>`;
    const svg = $("svg", el), hit = $(".wp-hit", el), hl = $(".hover-line", el), hp = $(".hover-pt", el);
    const move = (e) => {
      const b = svg.getBoundingClientRect(), t = ((((e.clientX - b.left) / b.width) * W - P.l) / (W - P.l - P.r)) * T;
      let best = pts[0];
      for (const p of pts) if (p.t <= t) best = p;     // the latest state at that point in the game
      hl.setAttribute("x1", x(best.t)); hl.setAttribute("x2", x(best.t)); hl.style.display = "";
      hp.setAttribute("cx", x(best.t)); hp.setAttribute("cy", y(best.wp)); hp.setAttribute("class", `hover-pt ${best.wp >= 0.5 ? "h" : "a"}`); hp.style.display = "";
      const pl = best.play;
      const when = best.end ? "Final" : best.now ? `${qName(best.q)} ${esc(G.status.displayClock || "")}` : best.start && !pl ? `Start of the ${qOf(best.q)}` : `${qName(best.q)} ${esc(pl ? pl.clk : "")}`;
      showTip(`<div class="wp-tip"><div class="wp-tip-h"><b>${when}</b><span class="faint">${esc(G.away.abbr)} ${best.as}, ${esc(G.home.abbr)} ${best.hs}</span></div>
        <div class="wp-tip-p"><span class="${best.wp >= 0.5 ? "h" : "a"}">${esc(best.wp >= 0.5 ? G.home.nick : G.away.nick)} ${pct(Math.max(best.wp, 1 - best.wp))}</span></div>
        ${pl && !best.end && !best.now ? `<div class="wp-tip-t">${esc(pl.text.slice(0, 180))}</div>` : ""}</div>`, e);
    };
    const out = () => { hl.style.display = hp.style.display = "none"; hideTip(); };
    hit.addEventListener("pointermove", move);
    hit.addEventListener("pointerdown", (e) => { move(e); });
    hit.addEventListener("pointerleave", out);
    hit.addEventListener("pointercancel", out);
  }

  // The biggest swings: single moments and runs, whichever moved win probability the most, none overlapping, so a run
  // counts once instead of as three separate threes. A run is up to four minutes of game clock in which the team it
  // helped scored at least twice, outscored the other team, and lost no more than 10 points of win probability on any
  // one moment (late in a close game every basket is its own swing). Its change is the sum of its moments' changes, so
  // not the jumps at period breaks.
  const SWING_S = 240, SWING_BACK = 0.1;
  function swingsOf(G, n = 5) {
    const pts = G.points.filter((x) => !x.end && !x.now);
    const cum = [];
    pts.forEach((x, k) => { cum[k] = (k ? cum[k - 1] : 0) + (k ? x.dwp || 0 : 0); });
    const scores = (x, side) => (side > 0 ? x.hs - x.plays[0].hs0 : x.as - x.plays[0].as0) > 0;   // that side scored here
    const taken = [], out = [];
    while (out.length < n) {
      let best = null;
      for (let i = 0; i < pts.length; i++) {
        let hi = 0, lo = 0, hn = 0, an = 0;   // the worst moment each way so far, and each side's scoring moments
        for (let j = i + 1; j < pts.length && pts[j].t - pts[i].t <= SWING_S; j++) {
          const x = pts[j];
          if (x.plays.length) { hi = Math.max(hi, x.dwp || 0); lo = Math.min(lo, x.dwp || 0); hn += scores(x, 1); an += scores(x, -1); }
          if (!x.plays.length || taken.some(([a, b]) => i < b && j > a)) continue;
          const d = cum[j] - cum[i], net = (x.hs - pts[i].hs) - (x.as - pts[i].as);
          if (j > i + 1 && (Math.sign(net) !== Math.sign(d) || (d > 0 ? hn < 2 || lo < -SWING_BACK : an < 2 || hi > SWING_BACK))) continue;
          if (!best || Math.abs(d) > Math.abs(best.d)) best = { i, j, d };
        }
      }
      if (!best || Math.abs(best.d) < 0.005) break;
      while (best.j > best.i + 1 && !pts[best.i + 1].dwp) best.i++;   // start at the first moment that moved anything
      taken.push([best.i, best.j]);
      out.push({ ...best, from: pts[best.i], moments: pts.slice(best.i + 1, best.j + 1) });
    }
    return out;
  }
  const nameIn = (text) => (/^(.+?) (?:makes|misses) /.exec(text) || [])[1] || "";
  // one moment's plays in a line: the shot and its free throw read as one play
  function momentText(x) {
    const real = x.plays.filter((p) => !isOther(p));
    const fts = real.filter(isFT), shot = real.find((p) => p.scoring && !isFT(p));
    if (!shot && !fts.length) return real.slice(-3).map((p) => p.text).join(". ") || (x.play || {}).text || "";   // a stop: the miss and the rebound
    if (!fts.length || (!shot && fts.length === 1)) return (shot || fts[0]).text;
    const made = fts.filter((p) => p.scoring).length;
    if (shot && fts.length === 1) return `${shot.text}, ${made ? "and the free throw" : "but misses the free throw"}`;
    const who = nameIn(fts[0].text);
    const ftT = made === 0 ? `misses ${fts.length === 2 ? "both" : `all ${fts.length}`} free throws` : `makes ${made} of ${fts.length} free throws`;
    return shot ? `${shot.text}, then ${who === nameIn(shot.text) ? "" : `${who} `}${ftT}` : `${who} ${ftT}`;
  }
  function swingsHTML(G) {
    const top = swingsOf(G).sort((a, b) => a.i - b.i);   // picked by size, shown in game order
    if (!top.length) return `<p class="faint small">Nothing yet.</p>`;
    const names = {};
    for (const blk of G.box.players || []) for (const a of ((blk.statistics || [])[0] || {}).athletes || []) if (a.athlete) names[String(a.athlete.id)] = a.athlete.shortName || a.athlete.displayName;
    const pts = (p) => (p.hs1 - p.hs0) + (p.as1 - p.as0);
    return `<ol class="swings">${top.map(({ d, from, moments }) => {
      const t = d > 0 ? G.home : G.away, o = t === G.home ? G.away : G.home, x = moments[moments.length - 1], first = moments[0];
      const run = moments.length > 1, clk = (m) => `${qName(m.q)} ${esc(m.play.clk)}`;
      let when = clk(x), text = esc(momentText(x));
      if (run) {
        const by = (side) => (side === G.home ? x.hs - from.hs : x.as - from.as);
        const who = new Map();
        for (const m of moments) for (const p of m.plays) if (pts(p) > 0 && p.team === t.id) { const k = names[p.pid] || nameIn(p.text); if (k) who.set(k, (who.get(k) || 0) + pts(p)); }
        when = `${clk(first)} to ${first.q === x.q ? esc(x.play.clk) : clk(x)}`;
        text = `<span class="sw-n">${esc(t.abbr)} ${by(t)}-${by(o)} run</span>: ${[...who].sort((a, b) => b[1] - a[1]).map(([k, v]) => `<span class="sw-n">${esc(k)} ${v}</span>`).join(", ")}`;
      }
      return `<li><span class="sw-amt ${sideCls(G, t.id)}">${dpct(Math.abs(d)).replace("+", "")}<span class="sw-who">${esc(t.abbr)}</span></span>
        <span class="sw-body"><span class="small faint">${when} · ${esc(G.away.abbr)} ${x.as}, ${esc(G.home.abbr)} ${x.hs}</span><span class="sw-text">${text}</span></span></li>`;
    }).join("")}</ol>`;
  }

  // team numbers and the players' lines, from the feed's box score
  function boxTeams(G) {
    const out = {};
    for (const t of G.box.teams || []) {
      const s = {};
      for (const x of t.statistics || []) s[x.name] = x.displayValue;
      out[String((t.team || {}).id)] = s;
    }
    return out;
  }
  function numbersHTML(G) {
    const B = boxTeams(G), a = B[G.away.id], h = B[G.home.id];
    if (!a || !h) return `<p class="faint small">Nothing yet.</p>`;
    const ma = (s) => { const m = /^(\d+)-(\d+)$/.exec(s || ""); return m ? [+m[1], +m[2]] : null; };
    const shoot = (k) => (s) => { const v = ma(s[k]); return v ? { txt: `${v[0]}-${v[1]}`, sub: v[1] ? `${Math.round((100 * v[0]) / v[1])}%` : "", v: v[1] ? v[0] / v[1] : null } : null; };
    const n = (k) => (s) => (isNum(parseFloat(s[k])) ? { txt: s[k], v: parseFloat(s[k]) } : null);
    const rows = [
      ["Field goals", shoot("fieldGoalsMade-fieldGoalsAttempted"), "Made and attempted, and the share that went in."],
      ["Threes", shoot("threePointFieldGoalsMade-threePointFieldGoalsAttempted"), "Three-pointers made and attempted."],
      ["Free throws", shoot("freeThrowsMade-freeThrowsAttempted"), "Free throws made and attempted."],
      ["Rebounds", n("totalRebounds"), "All rebounds."],
      ["Offensive rebounds", n("offensiveRebounds"), "Rebounds of the team's own misses, which give it another shot."],
      ["Assists", n("assists"), "Passes that led straight to a basket."],
      ["Turnovers", n("totalTurnovers"), "Possessions lost without a shot. Fewer is better."],
      ["Steals", n("steals"), "Turnovers forced by taking the ball."],
      ["Blocks", n("blocks"), "Shots blocked."],
      ["Points in the paint", n("pointsInPaint"), "Points scored close to the basket."],
      ["Fast break points", n("fastBreakPoints"), "Points scored in transition, before the defense sets up."],
      ["Largest lead", n("largestLead"), "The biggest lead the team had."],
    ];
    const lower = new Set(["Turnovers"]);
    return `<table class="lg-num"><thead><tr><th class="l" scope="col"><span class="sr">Stat</span></th><th scope="col">${logo(G.away)}<span class="sr">${esc(G.away.nick)}</span></th><th scope="col">${logo(G.home)}<span class="sr">${esc(G.home.nick)}</span></th></tr></thead><tbody>
      ${rows.map(([k, f, tipT]) => {
        const va = f(a), vh = f(h);
        const b = !va || !vh || !isNum(va.v) || !isNum(vh.v) || va.v === vh.v ? "" : (lower.has(k) ? va.v < vh.v : va.v > vh.v) ? "a" : "h";
        const cell = (v) => (v ? `${esc(v.txt)}${v.sub ? ` <span class="faint small">${v.sub}</span>` : ""}` : "–");
        return `<tr><th class="l" scope="row" title="${esc(tipT)}">${k}</th><td class="${b === "a" ? "lead a" : ""}">${cell(va)}</td><td class="${b === "h" ? "lead h" : ""}">${cell(vh)}</td></tr>`;
      }).join("")}
      </tbody></table>`;
  }
  function playersHTML(G) {
    const rows = [];
    for (const blk of G.box.players || []) {
      const tid = String((blk.team || {}).id), s0 = (blk.statistics || [])[0];
      if (!s0 || !G.T[tid]) continue;
      for (const a of s0.athletes || []) {
        if (!a.stats || !a.stats.length || a.didNotPlay) continue;
        const v = Object.fromEntries(s0.keys.map((k, i) => [k, a.stats[i]]));
        const ath = a.athlete || {};
        rows.push({ team: tid, pid: ath.id, name: ath.shortName || ath.displayName || "", full: ath.displayName || "", min: +v.minutes || 0, pts: +v.points || 0,
          reb: +v.rebounds || 0, ast: +v.assists || 0, pm: v.plusMinus });
      }
    }
    const ps = rows.filter((p) => p.min > 0).sort((a, b) => b.pts - a.pts || b.min - a.min);
    if (!ps.length) return `<p class="faint small">Nothing yet.</p>`;
    const link = (p) => { const t = G.T[p.team].site; return t && p.pid ? `<a href="${playerHref(t.team, p.pid)}" title="${esc(p.full)}">${esc(p.name)}</a>` : esc(p.name); };
    const pm = (v) => { const x = parseFloat(v); return isNum(x) ? `<span class="${x > 0 ? "pos" : x < 0 ? "neg" : ""}">${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x)}</span>` : "–"; };
    const hasPM = ps.some((p) => isNum(parseFloat(p.pm)));   // college box scores don't have plus-minus
    const row = (p) => `<tr><td class="l"><span class="teamcell">${logo(G.T[p.team])}<span class="nm"><b>${link(p)}</b></span></span></td><td class="num hide-xs">${p.min}</td><td class="num"><b>${p.pts}</b></td><td class="num">${p.reb}</td><td class="num">${p.ast}</td>${hasPM ? `<td class="num">${pm(p.pm)}</td>` : ""}</tr>`;
    return `<table class="lg-pl"><thead><tr><th class="l" scope="col">Player</th><th scope="col" class="hide-xs" title="Minutes played.">Min</th><th scope="col" title="Points.">Pts</th><th scope="col" title="Rebounds.">Reb</th><th scope="col" title="Assists.">Ast</th>${hasPM ? `<th scope="col" title="Plus-minus: the team's points minus the other team's while the player was on the floor.">+/−</th>` : ""}</tr></thead>
      <tbody>${ps.slice(0, 10).map(row).join("")}</tbody></table>
      <p class="note">The game's top 10 scorers.</p>`;
  }

  // every play, newest first, by period
  function playsHTML(G, open) {
    const byQ = new Map();
    for (const p of G.plays) { if (p.q >= 1 && !/Substitution/.test(p.typ)) { if (!byQ.has(p.q)) byQ.set(p.q, []); byQ.get(p.q).push(p); } }
    const curQ = G.state === "in" ? G.q : null;
    const out = [];
    for (const q of [...byQ.keys()].sort((a, b) => b - a)) {
      const ps = byQ.get(q), lastP = ps[ps.length - 1];
      const startPt = G.points.find((x) => x.q === q), endPts = G.points.filter((x) => x.q === q);
      const endPt = endPts[endPts.length - 1];
      let dw = startPt && endPt && startPt !== endPt ? endPt.wp - startPt.wp : null;
      const who = isNum(dw) ? (dw >= 0 ? G.home : G.away) : null;
      const pa = lastP.as1 - (ps[0].as0 ?? 0), ph = lastP.hs1 - (ps[0].hs0 ?? 0);
      const rows = ps.slice().reverse().map((p) => {
        const t = G.T[p.team];
        if (isOther(p)) return `<li class="pl other"><span class="pl-when mono">${esc(p.clk)}</span>${t ? logo(t) : `<span class="logo"></span>`}<span class="pl-text">${esc(p.text || p.typ)}</span></li>`;
        const dwT = isNum(p.dwp) && t ? (t.side === "home" ? p.dwp : -p.dwp) : null;   // the change for the play's team
        const big = isNum(p.dwp) && Math.abs(p.dwp) >= 0.05;   // tinted with the color of the team it helped
        return `<li class="pl${p.hs1 !== p.hs0 || p.as1 !== p.as0 ? " scoring" : ""}${big ? ` big ${p.dwp > 0 ? "h" : "a"}` : ""}">
          <span class="pl-when mono">${esc(p.clk)}</span>${t ? logo(t) : `<span class="logo"></span>`}
          <span class="pl-text">${esc(p.text || p.typ)}</span>
          <span class="pl-sc num">${p.as1}–${p.hs1}</span>
          <span class="pl-wp num ${isNum(dwT) ? (dwT > 0.004 ? "up" : dwT < -0.004 ? "dn" : "") : ""}" title="Change in ${esc(t ? t.nick : "the team")}'s win probability">${isNum(dwT) ? dpct(dwT) : ""}</span></li>`;
      }).join("");
      const isCur = q === curQ;
      const isOpen = open.has(q) || (isCur && !open.has(-q));
      out.push(`<details class="per${isCur ? " cur" : ""}" data-q="${q}"${isOpen ? " open" : ""}>
        <summary><span class="dr-main"><b>${qLong(q)}${isCur ? " · in progress" : ""}</b><span class="small faint">${esc(G.away.abbr)} ${pa}, ${esc(G.home.abbr)} ${ph} in the period · ${esc(G.away.abbr)} ${lastP.as1}, ${esc(G.home.abbr)} ${lastP.hs1} after it</span></span>
          ${who && Math.abs(dw) >= 0.005 ? `<span class="dr-wp num" title="Change in win probability over the period">${esc(who.abbr)} ${dpct(Math.abs(dw))}</span>` : "<span></span>"}<span class="chev" aria-hidden="true"></span></summary>
        <ol class="pls">${rows}</ol></details>`);
    }
    return out.join("") || `<p class="faint small" style="padding:14px 18px">No plays yet.</p>`;
  }

  function pregameHTML(G) {
    const g = G.pg;
    if (!g) return "";
    const h = G.home, a = G.away, fav = g.p_home >= 0.5 ? h : a;
    const sc = isNum(g.pts_home) ? `, ${esc(a.abbr)} ${Math.round(g.pts_away)}, ${esc(h.abbr)} ${Math.round(g.pts_home)}` : "";
    const lab = g.team_a && g.team_b ? `<a class="lab-a small" href="${labHref(g.team_a, g.team_b, g.loc)}">${LAB_ICON}Matchup Lab →</a>` : "";
    return `<div class="card lg-pre"><h2>Before tip-off</h2>
      <p style="margin:0">${esc(fav.nick)} by ${fmt(Math.abs(g.pre), 1)}${sc}. ${esc(fav.nick)} ${pct(Math.max(g.p_home, 1 - g.p_home))} to win.</p>
      <div class="g-foot" style="margin-top:10px"><span class="small faint">The game model's forecast, made before tip-off.</span>${lab}</div></div>`;
  }

  // ---------------------------------------------------------------- the page
  let teardown = null;
  const POLL = { in: 20000, pre: 60000 };
  async function viewGame(id) {
    if (!LIVE_ON) { location.hash = "#/games"; return; }
    const [games] = await Promise.all([get("games.json", true), liveModel(), teams()]);
    let G = null, pg = null, timer = 0, ticker = 0, fails = 0, lastOk = 0, alive = true, ro = null;
    const open = new Set();   // periods the reader opened (-q: the period in progress, closed by the reader)
    const fetchGame = async () => {
      const r = await fetch(`${FEED}/summary?event=${encodeURIComponent(id)}`);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return r.json();
    };
    app.innerHTML = `<div class="loading">${art("mark")}<span>Loading the game…</span></div>`;
    const draw = (js) => {
      const prev = G;
      if (!pg) {
        const comp = (js.header && js.header.competitions || [])[0] || {}, side = (k) => ((comp.competitors || []).find((c) => c.homeAway === k) || {}).team || {};
        const siteName = (t) => (BY_ESPN[String(t.id)] || {}).team || feedNick(t);
        pg = pregameFor(games, id, siteName(side("away")), siteName(side("home")), comp.date, side("home").id);
      }
      G = readGame(js, pg);
      const title = `${G.away.abbr} ${G.state === "pre" ? "at" : `${G.away.score}, ${G.home.abbr} ${G.home.score}`}${G.state === "pre" ? ` ${G.home.abbr}` : ""}`;
      document.title = `${G.state === "in" ? "● " : ""}${title} · ${G.state === "post" ? "Final" : G.state === "in" ? `${qName(G.q)} ${G.status.displayClock || ""}` : IS_PRO ? PRO : "Preview"} · hoop2vec`;
      if (!prev) {
        app.innerHTML = `<div class="lg-page" data-tc="${esc(tcPair(G.away, G.home, G.neutral ? "" : "2"))}">
          <div class="lg-top"><a class="back" href="#/games">← Games</a><span class="lg-state" id="lg-state"></span></div>
          <section class="card lg-hero" id="lg-hero" aria-label="Score"></section>
          <div class="sr" aria-live="polite" id="lg-say"></div>
          <div class="lg-grid">
            <div class="lg-main">
              <div class="card lg-chart-card" ${LIVE ? "" : "hidden"}><div class="section-head"><h2>Win probability</h2><span class="small faint">After every play · <a href="#/method?card=wp">how it works</a></span></div><div class="chart" id="lg-chart"></div></div>
              <div class="card flush lg-plays lg-ingame"><div class="section-head lg-pad"><h2>Play-by-play</h2><span class="small faint lg-legend"><span>Score: visitors first</span><span>%: change in that team's win chance</span></span></div><div id="lg-plays"></div></div>
            </div>
            <aside class="lg-side-col">
              <div class="card lg-ingame" data-live="1"><h2>Biggest swings</h2><div id="lg-swings"></div></div>
              <div class="card lg-ingame"><h2>By the numbers</h2><div id="lg-nums"></div></div>
              <div class="card lg-ingame"><h2>Players</h2><div id="lg-players"></div></div>
              <div id="lg-pre"></div>
            </aside>
          </div></div>`;
        $("#lg-plays").addEventListener("toggle", (e) => {
          const d = e.target.closest && e.target.closest("details.per"); if (!d) return;
          const q = +d.dataset.q, cur = d.classList.contains("cur");
          if (cur) { if (d.open) open.delete(-q); else open.add(-q); } else if (d.open) open.add(q); else open.delete(q);
        }, true);
      }
      $$(".lg-ingame").forEach((el) => { el.hidden = G.state === "pre" || (el.dataset.live && !LIVE); });
      const was = $$("#lg-hero .lg-bar i").map((i) => i.style.width);
      $("#lg-hero").innerHTML = heroHTML(G);
      const bar = $$("#lg-hero .lg-bar i");     // the bar moves from where it was
      if (was.length === 2 && bar.length === 2) {
        const now = bar.map((i) => i.style.width);
        bar.forEach((i, k) => { i.style.width = was[k]; });
        requestAnimationFrame(() => requestAnimationFrame(() => bar.forEach((i, k) => { i.style.width = now[k]; })));
      }
      $("#lg-hero").classList.toggle("is-live", G.state === "in");
      if (prev) for (const t of ["home", "away"]) if (prev[t].score !== G[t].score) { const el = $(`.lg-score[data-side="${t}"]`); if (el) el.classList.add("bump"); }
      if (LIVE) { wpChart($("#lg-chart"), G); $("#lg-swings").innerHTML = swingsHTML(G); }
      if (LIVE && !prev && window.ResizeObserver) {   // redraw the chart when its width changes (rotation, window resize)
        let w0 = $("#lg-chart").clientWidth, rt = 0;
        ro = new ResizeObserver(() => { const w = $("#lg-chart") && $("#lg-chart").clientWidth; if (w && Math.abs(w - w0) > 8) { w0 = w; clearTimeout(rt); rt = setTimeout(() => G && wpChart($("#lg-chart"), G), 120); } });
        ro.observe($("#lg-chart"));
      }
      $("#lg-nums").innerHTML = numbersHTML(G);
      $("#lg-players").innerHTML = playersHTML(G);
      $("#lg-plays").innerHTML = playsHTML(G, open);
      $("#lg-pre").innerHTML = pregameHTML(G);
      if (prev && (prev.home.score !== G.home.score || prev.away.score !== G.away.score || prev.state !== G.state)) {
        $("#lg-say").textContent = `${G.away.nick} ${G.away.score}, ${G.home.nick} ${G.home.score}. ${statusLine(G).replace(/<[^>]+>/g, "")}.`;
      }
      lastOk = Date.now(); fails = 0; stamp();
    };
    const stamp = () => {
      const el = $("#lg-state"); if (!el || !G) return;
      if (G.state === "post") { el.innerHTML = `<span class="pill final-pill">Final</span>`; return; }
      const ago = Math.round((Date.now() - lastOk) / 1000);
      el.innerHTML = `${G.state === "in" ? `<span class="live-pill"><i></i>Live</span>` : `<span class="pill">Not started</span>`}<span class="small faint">${fails ? "Reconnecting…" : `Updated ${ago < 5 ? "just now" : ago < 60 ? `${ago}s ago` : `${Math.round(ago / 60)} min ago`}`}</span>`;
    };
    const schedule = () => {
      clearTimeout(timer);
      if (!alive || !G || G.state === "post" || document.hidden) return;
      timer = setTimeout(tick, (POLL[G.state] || 60000) * (fails ? Math.min(2 ** fails, 6) : 1));
    };
    const tick = async () => {
      try { draw(await fetchGame()); } catch (e) { fails++; stamp(); }
      schedule();
    };
    const onVis = () => { if (!document.hidden && G && G.state !== "post" && Date.now() - lastOk > 10000) tick(); else schedule(); };
    try {
      draw(await fetchGame());
    } catch (e) {
      app.innerHTML = `<div class="lg-top"><a class="back" href="#/games">← Games</a></div><div class="card">Couldn't load this game (${esc(e.message)}). <a href="#/games">Back to Games</a></div>`;
      return;
    }
    document.addEventListener("visibilitychange", onVis);
    ticker = setInterval(stamp, 5000);
    schedule();
    teardown = () => { alive = false; if (ro) ro.disconnect(); clearTimeout(timer); clearInterval(ticker); document.removeEventListener("visibilitychange", onVis); };
  }

  // ---------------------------------------------------------------- the scoreboard (Games page cards, nav dot)
  // Read only while a game could be on: from ten minutes before tip-off to four hours after, by the schedule in
  // games.json.
  const SB = { map: new Map(), names: new Map(), at: 0, timer: 0, subs: new Set() };
  const gameWindow = (games) => {
    const now = Date.now();
    return (games ? games.upcoming : []).some((g) => { const k = Date.parse(g.start || ""); return (IS_PRO || g.id) && !isNaN(k) && k - 10 * 60e3 <= now && now <= k + 4 * 3600e3; });
  };
  function readBoard(js) {
    const m = new Map();
    for (const e of js.events || []) {
      const c = (e.competitions || [])[0] || {}, st = c.status || e.status || {}, sit = c.situation || {};
      const t = {};
      for (const x of c.competitors || []) t[x.homeAway] = { id: String(x.team.id), abbr: x.team.abbreviation, nick: feedNick(x.team), score: Number(x.score) || 0 };
      if (!t.home || !t.away) continue;
      // who has the ball: the feed's own flag when it has one, else from the last play
      let poss = sit.possession ? String(sit.possession) : null;
      const lp = sit.lastPlay;
      if (!poss && lp && lp.team) poss = possAfter(playOf(lp), null, t.home.id, t.away.id);
      m.set(String(e.id), { id: String(e.id), state: (st.type || {}).state, name: (st.type || {}).name, q: st.period, clock: secs(st.displayClock), disp: st.displayClock,
        home: t.home, away: t.away, neutral: !!c.neutralSite, poss });
    }
    return m;
  }
  function boardWP(b, pre) {
    if (!LIVE || !b || b.state !== "in" || !isNum(b.clock) || !b.q) return null;
    return wpOf({ diff: b.home.score - b.away.score, pre: isNum(pre) ? pre : 0, q: b.q, clock: b.clock,
      poss: b.poss === b.home.id ? 1 : b.poss === b.away.id ? -1 : 0, home: b.neutral ? 0.5 : 1 });
  }
  // by ESPN id; the pros also by the two names (team_a is the visitors there). A college game without an id has no page.
  const boardFor = (x) => SB.map.get(String(x.id || "")) || (IS_PRO && SB.names.get(`${x.team_a}|${x.team_b}`)) || null;
  async function sbTick() {
    clearTimeout(SB.timer);
    if (!LIVE_ON) return;
    const games = await get("games.json", true).catch(() => null);
    const on = () => gameWindow(games) || [...SB.map.values()].some((b) => b.state === "in");
    if (!on()) { setNavLive(false); return; }
    if (!document.hidden) {
      try {
        const r = await fetch(`${FEED}/scoreboard${BOARD_Q}`);
        if (r.ok) {
          SB.map = readBoard(await r.json()); SB.at = Date.now();
          SB.names = new Map([...SB.map.values()].map((b) => [`${b.away.nick}|${b.home.nick}`, b]));
        }
      } catch (e) { /* keep the last copy */ }
      const live = [...SB.map.values()].filter((b) => b.state === "in");
      if (live.length) await liveModel();
      setNavLive(live.length > 0);
      SB.subs.forEach((f) => f());
    }
    if (on()) SB.timer = setTimeout(sbTick, 30000);
  }
  function setNavLive(on) {
    const a = $('#nav a[data-route="games"]');
    if (a) { a.classList.toggle("has-live", on); a.setAttribute("aria-label", on ? "Games, live now" : "Games"); }
  }
  document.addEventListener("visibilitychange", () => { if (LIVE_ON && !document.hidden && Date.now() - SB.at > 25000) sbTick(); });

  // ================================================================ STYLES (map) & GUIDE
  async function viewStyles(_, params) {
    await style();
    await teams();
    if (!STYLE) { app.innerHTML = `<div class="card">Style identities are not available yet.</div>`; return; }
    const seasons = await get("seasons.json");
    const s = Number(params.get("season")) || seasons.current;
    const d = await identities(s);
    const M = (b) => STYLE.blocks[b];
    app.innerHTML = `
      <section class="hero"><div>${art("latent", "hero-spot")}<h1>How every team plays, separate from how good it is</h1>
          <p>Each ${LG} team gets an offensive, defensive, and personnel identity from play-by-play: shot locations, ball movement, pace, pressure, rebounding, and roster build. Team strength is removed first, so a style says nothing about how good a team is. <a href="#/guide">Style guide →</a></p></div>
        <div class="kpis"><div class="tile"><span class="v">${d.teams.length}</span><span class="k">teams profiled</span></div><div class="tile"><span class="v">${M("offense").factors.length + M("defense").factors.length + M("roster").factors.length}</span><span class="k">style dimensions</span></div><div class="tile"><span class="v">${M("offense").archetypes.length + M("defense").archetypes.length + M("roster").archetypes.length}</span><span class="k">archetypes</span></div></div></section>
      <section class="section card"><div class="section-head"><h2 style="margin:0">Style map</h2>
          <select id="season" aria-label="Season">${seasons.seasons.slice().reverse().map((x) => `<option value="${x}" ${x === s ? "selected" : ""}>${seasonLabel(x)}</option>`).join("")}</select></div>
        <div class="controls"><label class="small faint" for="mx">X</label><select id="mx"></select><label class="small faint" for="my">Y</label><select id="my"></select><input type="search" id="mq" placeholder="Find a team…" style="flex:1;min-width:140px" aria-label="Find a team"></div>
        <div class="controls"><span class="small faint">Highlight an archetype:</span><div class="chips" id="mchips"></div></div>
        <div class="map-wrap" id="map"></div>
        <p class="note">Each dot is a team. Hover for details; click to open its page.</p></section>
      <section class="section grid g3" id="archsum"></section>`;
    const opts = [];
    BLOCKS.forEach(([b, lab]) => M(b).factors.forEach((f, i) => opts.push([`${b}:${i}`, `${lab}: ${f.name}`])));
    const optHtml = opts.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join("");
    $("#mx").innerHTML = optHtml; $("#my").innerHTML = optHtml; $("#mx").value = "offense:0"; $("#my").value = "defense:0";
    let hl = null;
    const chips = [];
    BLOCKS.forEach(([b, lab]) => M(b).archetypes.forEach((a, i) => chips.push([`${b}:${i}`, a.name, lab])));
    $("#mchips").innerHTML = chips.map(([k, n, l]) => `<button class="chip" data-k="${k}" title="${l}">${esc(n)}</button>`).join("");
    $("#mchips").addEventListener("click", (e) => { const c = e.target.closest(".chip"); if (!c) return; hl = hl === c.dataset.k ? null : c.dataset.k; $$("#mchips .chip").forEach((x) => x.classList.toggle("on", x.dataset.k === hl)); draw(); });
    const draw = () => styleMap($("#map"), d, $("#mx").value, $("#my").value, hl, $("#mq").value.trim().toLowerCase(), s);
    ["mx", "my"].forEach((id) => $("#" + id).addEventListener("change", draw)); $("#mq").addEventListener("input", draw);
    $("#season").addEventListener("change", (e) => { location.hash = `#/styles?season=${e.target.value}`; });
    draw();
    const ro = new ResizeObserver(() => { if (!document.body.contains(ro.el)) return ro.disconnect(); draw(); });
    ro.el = $("#map"); ro.observe(ro.el);
    $("#archsum").innerHTML = BLOCKS.map(([b, lab]) => {
      const counts = M(b).archetypes.map((a, i) => [a, d.teams.filter((t) => t.blocks[b].primary === i)]);
      return `<div class="card"><h2>${lab} archetypes</h2><ul class="clean arrow">${counts.map(([a, ts]) => {
        const top = ts.sort((x, y) => y.blocks[b].members[a.idx] - x.blocks[b].members[a.idx]).slice(0, 3);
        return `<li><b>${esc(a.name)}</b> <span class="faint small">${ts.length} teams</span><br><span class="small muted">${top.map((t) => idLink(t, s)).join(", ")}</span></li>`;
      }).join("")}</ul></div>`;
    }).join("");
  }
  function idLink(card, season) {
    const t = BY_ESPN[String(card.id)];
    const nm = card.short || card.name;
    if (!t) return esc(nm);
    return `<a href="#/team/${slugify(t.team)}${season ? `?season=${season}` : ""}">${esc(nm)}</a>`;
  }
  function styleMap(el, d, xk, yk, hl, q, season) {
    const [xb, xi] = xk.split(":"), [yb, yi] = yk.split(":");
    const W = el.clientWidth || 800, H = Math.max(320, Math.min(560, W * 0.62)), m = { l: 18, r: 18, t: 22, b: 30 };
    const ts = d.teams;
    const xs = ts.map((t) => t.blocks[xb].scores[xi]), ys = ts.map((t) => t.blocks[yb].scores[yi]);
    const lim = Math.max(2.5, ...xs.map(Math.abs), ...ys.map(Math.abs)) * 1.05;
    const sx = (v) => m.l + ((v + lim) / (2 * lim)) * (W - m.l - m.r), sy = (v) => H - m.b - ((v + lim) / (2 * lim)) * (H - m.t - m.b);
    const fx = STYLE.blocks[xb].factors[xi], fy = STYLE.blocks[yb].factors[yi];
    const [hb, hi] = hl ? hl.split(":") : [null, null];
    let dots = "", labels = "";
    const order = ts.map((t, i) => i).sort((a, b) => (hb && ts[a].blocks[hb].primary == hi) - (hb && ts[b].blocks[hb].primary == hi));
    for (const i of order) {
      const t = ts[i], isH = hb && t.blocks[hb].primary == hi, isQ = q && ((t.name || "").toLowerCase().includes(q) || (t.abbr || "").toLowerCase() === q);
      dots += `<circle class="dotm${isH ? " hl" : ""}${isQ ? " sel" : ""}" data-i="${i}" cx="${sx(xs[i]).toFixed(1)}" cy="${sy(ys[i]).toFixed(1)}" r="${isQ ? 7 : isH ? 5.5 : 4.5}"/>`;
      if (isQ) labels += `<text x="${sx(xs[i]) + 9}" y="${sy(ys[i]) + 4}" style="font-size:12px;font-weight:600;fill:var(--text)">${esc(t.short || t.name)}</text>`;
    }
    el.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="Teams by ${esc(fx.name)} and ${esc(fy.name)}">
      <g class="axis"><line x1="${sx(0)}" x2="${sx(0)}" y1="${m.t}" y2="${H - m.b}"/><line x1="${m.l}" x2="${W - m.r}" y1="${sy(0)}" y2="${sy(0)}"/></g>
      <text x="${m.l}" y="${H - 8}" style="font-size:12px">← ${esc(fx.low)}</text><text x="${W - m.r}" y="${H - 8}" text-anchor="end" style="font-size:12px">${esc(fx.high)} →</text>
      <text x="${sx(0) + 6}" y="${m.t - 6}" style="font-size:12px">↑ ${esc(fy.high)}</text><text x="${sx(0) + 6}" y="${H - m.b - 6}" style="font-size:12px">↓ ${esc(fy.low)}</text>${dots}${labels}</svg>`;
    const svg = $("svg", el);
    svg.addEventListener("mousemove", (e) => {
      const c = e.target.closest("circle"); if (!c) return hideTip();
      const t = ts[c.dataset.i];
      showTip(`<b>${esc(t.name)}</b> · ${esc(t.conf || "")}<br>O: ${esc(arch("offense", t.blocks.offense.primary).name)}<br>D: ${esc(arch("defense", t.blocks.defense.primary).name)}<br>${esc(fx.name)}: ${ord(t.blocks[xb].pct[xi] * 100)} pct<br>${esc(fy.name)}: ${ord(t.blocks[yb].pct[yi] * 100)} pct`, e);
    });
    svg.addEventListener("mouseleave", hideTip);
    svg.addEventListener("click", (e) => { const c = e.target.closest("circle"); if (!c) return; const t = BY_ESPN[String(ts[c.dataset.i].id)]; if (t) location.hash = `#/team/${slugify(t.team)}?season=${season}`; });
  }
  async function viewGuide() {
    await style();
    await teams();
    if (!STYLE) { app.innerHTML = `<div class="card">Style identities are not available yet.</div>`; return; }
    const d = await identities();
    const lead = (b, i, dir) => d.teams.slice().sort((x, y) => dir * (y.blocks[b].scores[i] - x.blocks[b].scores[i])).slice(0, 4).map((t) => idLink(t)).join(", ");
    app.innerHTML = `<div class="page-head"><div><h1>Style guide</h1><p class="sub">Every dimension comes from a factor analysis of ${STYLE.n_train.toLocaleString()} team-seasons (${STYLE.train_seasons[0]}–${STYLE.train_seasons[STYLE.train_seasons.length - 1]}), with team strength removed, then named by hand. Factor analysis finds the few patterns that explain most of the stats. Archetypes are soft clusters (a Gaussian mixture), so a team can partly belong to more than one.</p></div>${art("latent")}</div>
      ${BLOCKS.map(([b, lab]) => `<section class="section"><h2>${lab} dimensions</h2><div class="grid g3">${STYLE.blocks[b].factors.map((f, i) => `<div class="card factor-card">
          <h2 style="font-size:16px">${esc(f.name)}</h2><p class="small muted" style="margin:2px 0 6px">${esc(f.desc)}</p><div class="poles2"><span>← ${esc(f.low)}</span><span>${esc(f.high)} →</span></div>
          <div class="loads">${f.loadings.slice(0, 6).map((l) => `<div class="load"><span>${esc(l.label)}</span><span class="bar"><i style="${l.w >= 0 ? `left:50%;width:${Math.min(50, Math.abs(l.w) * 50)}%;background:var(--accent)` : `right:50%;width:${Math.min(50, Math.abs(l.w) * 50)}%;background:var(--hot)`}"></i></span></div>`).join("")}</div>
          <div class="examples"><b>Most:</b> ${lead(b, i, 1)}<br><b>Least:</b> ${lead(b, i, -1)}</div></div>`).join("")}</div>
        <h2 style="margin-top:20px">${lab} archetypes</h2><div class="grid g3">${STYLE.blocks[b].archetypes.map((a, i) => {
          const mem = d.teams.filter((t) => t.blocks[b].primary === i).sort((x, y) => y.blocks[b].members[i] - x.blocks[b].members[i]);
          return `<div class="card"><h2 style="font-size:16px">${esc(a.name)}</h2><p class="small muted" style="margin:2px 0 8px">${esc(a.desc)}</p><div class="chips">${a.signature.map((s) => `<span class="tag">${esc(s)}</span>`).join("")}</div>
            <div class="examples"><b>${mem.length} teams this season</b>${mem.length ? ": " + mem.slice(0, 6).map((t) => idLink(t)).join(", ") : ""}</div>${a.history ? `<div class="examples"><b>Historical examples:</b> ${esc(a.history)}</div>` : ""}</div>`;
        }).join("")}</div></section>`).join("")}`;
  }

  // ================================================================ PLAYOFFS (NBA / WNBA)
  async function viewPlayoffs() {
    const [d] = await Promise.all([get("playoffs.json"), teams()]);
    const R = d.rounds, nR = R.length, done = d.phase === "complete", inPost = d.phase === "postseason";
    const byConf = !!d.format.by_conference, playIn = !!d.format.play_in;
    const usePre = done && d.teams.some((t) => t.pre_title != null);
    const P = (t) => (usePre ? { title: t.pre_title, round: t.pre_round } : { title: t.p_title, round: t.p_round });
    const heat = (v) => `<span class="heat num" style="background:color-mix(in srgb, var(--accent) ${Math.round(Math.min(1, v || 0) * 45)}%, transparent)">${v == null ? "–" : v < 0.005 ? (v > 0 ? "<1%" : "–") : v > 0.995 && v < 1 ? ">99%" : pct(v)}</span>`;
    const short = (n) => (/^W?NBA Finals$/.test(n) ? "Finals" : n.replace("Conference ", "Conf. "));
    const head = `<thead><tr><th class="l nosort">Team</th><th class="nosort" title="Wins and losses.">Record</th>${done || inPost ? "" : `<th class="nosort" title="Average final record in 10,000 simulated seasons. The small numbers are the 10th to 90th percentile in wins.">Projected</th>`}
      ${playIn && !(done || inPost) ? `<th class="nosort" title="Chance of seeds 1 to 6, which go straight into the playoffs.">Top 6</th><th class="nosort" title="Chance of seeds 7 to 10, which go to the play-in.">Play-in</th>` : ""}
      <th class="nosort" title="Chance to make the playoffs.">Playoffs</th>${R.slice(1).map((r) => `<th class="nosort" title="${esc(`Chance to reach the ${/NBA/.test(r) ? r : r.toLowerCase()}.`)}">${esc(short(r))}</th>`).join("")}<th class="nosort" title="Chance to win the title.">Title</th></tr></thead>`;
    const row = (t) => {
      const x = P(t), ch = d.champion === t.team;
      const proj = `${Math.round(t.proj_w)}–${Math.round(t.g_total - t.proj_w)}<div class="small faint">${Math.round(t.w_lo)}–${Math.round(t.w_hi)} W</div>`;
      return `<tr><td class="l">${teamLink(t.team)}${ch ? ` <span class="pill good">champion</span>` : ""}</td><td class="num">${t.w}–${t.l}</td>
        ${done || inPost ? "" : `<td class="num">${proj}</td>`}
        ${playIn && !(done || inPost) ? `<td>${heat(t.p_top6)}</td><td>${heat(t.p_playin)}</td>` : ""}
        ${x.round.map((v) => `<td>${heat(v)}</td>`).join("")}<td>${heat(x.title)}</td></tr>`;
    };
    const groups = byConf ? [...new Set(d.teams.map((t) => t.conf))].sort() : [null];
    const tables = groups.map((g) => {
      const ts = d.teams.filter((t) => g == null || t.conf === g)
        .sort((a, b) => (P(b).round[0] - P(a).round[0]) || (P(b).title - P(a).title) || (b.proj_w - a.proj_w));
      return `<div class="card flush tbl-wrap section">${g ? `<h2 style="padding:14px 16px 0">${esc(g)}</h2>` : ""}<table class="ratings-table">${head}<tbody>${ts.map(row).join("")}</tbody></table></div>`;
    }).join("");
    const fav = d.teams.slice().sort((a, b) => P(b).title - P(a).title).slice(0, 8);
    const mx = Math.max(...fav.map((t) => P(t).title), 0.01);
    const odds = `<div class="card"><h2>${usePre ? "Title odds before the playoffs" : "Title odds"}</h2>${fav.map((t, i) => `
      <div class="odds-row lb-row"><span class="faint num">${i + 1}</span><span class="teamcell" style="font-weight:500">${logo(TEAMS[t.team])}<span class="nm">${esc(t.team)}${d.champion === t.team ? " 🏆" : ""}</span></span>
        <div class="pbar lb-bar"><span style="width:${(100 * P(t).title / mx).toFixed(1)}%"></span></div><div class="num" style="text-align:right;font-weight:600">${pct(P(t).title, 1)}</div></div>`).join("")}</div>`;
    const champCard = done ? `<div class="card champ-card">${logo(TEAMS[d.champion], "lg")}<div><div class="kind">${esc(seasonLabel(d.season))} champion</div><h2 style="font-size:28px;margin:2px 0">${esc(d.champion)}</h2>
      <p class="muted small">Before the playoffs the model gave them ${pct((d.teams.find((t) => t.team === d.champion) || {}).pre_title, 1)} to win the title${(() => { const o = d.teams.slice().sort((a, b) => (b.pre_title || 0) - (a.pre_title || 0)); const r = o.findIndex((t) => t.team === d.champion) + 1; return r ? `, ${ord(r)} best in the league` : ""; })()}.</p></div></div>` : "";
    const ser = d.series || [];
    const serRounds = [...new Set(ser.map((x) => x.round))].sort((a, b) => a - b);
    const serHtml = ser.length ? `<div class="section"><h2>Series</h2>${serRounds.map((r) => `<h3 style="margin:14px 0 8px">${esc(R[r - 1] || "Round " + r)}</h3><div class="grid g3">${ser.filter((x) => x.round === r).map((x) => {
        const win = x.done ? (x.w_hi > x.w_lo ? x.hi : x.lo) : null;
        const line = (t, w, p) => `<div class="row ${win === t ? "w" : ""}" style="display:flex;align-items:center;gap:8px;padding:4px 0">${logo(TEAMS[t])}<span class="ellip" style="flex:1">${teamLink(t)}</span><b class="num">${w}</b><span class="num small faint" style="width:52px;text-align:right">${p == null ? "" : pct(p)}</span></div>`;
        return `<div class="card">${x.conf ? `<div class="small faint">${esc(x.conf)}</div>` : ""}${line(x.hi, x.w_hi, x.done ? null : x.p_hi)}${line(x.lo, x.w_lo, x.done ? null : 1 - x.p_hi)}
          <div class="small muted" style="margin-top:6px">Best of ${x.n}${x.done ? ` · ${esc(win)} won ${Math.max(x.w_hi, x.w_lo)}–${Math.min(x.w_hi, x.w_lo)}` : " · live odds at right"}${x.p_hi_pre != null ? ` · before game 1: ${esc(x.hi)} ${pct(x.p_hi_pre)}` : ""}</div></div>`;
      }).join("")}</div>`).join("")}</div>` : "";
    const bt = d.backtest;
    const lab = { home_court: "Home-court team wins (base rate from earlier seasons)", blend: "hoop2vec blend (live model)", net: "Matchup network", net_mmai: "Matchup network (core features)",
      linear: "Linear game model", kalman: "Dynamic (Kalman) rating", efficiency: "Adjusted efficiency", elo: "Elo" };
    const btHtml = bt && bt.models ? (() => {
      const ks = Object.keys(bt.models), best = Math.min(...ks.map((k) => bt.models[k].log_loss));
      return `<div class="section card"><h2>Backtest: ${bt.n} playoff series, ${bt.seasons[0]}–${bt.seasons[1]}</h2>
        <p class="note" style="margin-top:-4px">Each series predicted before game 1 by models trained only on earlier seasons, with each game priced at its arena. The team with home court won ${pct(bt.home_court_won)} of these series.</p>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Model</th><th class="nosort">Log loss ↓</th><th class="nosort">Brier ↓</th><th class="nosort">Accuracy ↑</th></tr></thead><tbody>
        ${ks.sort((a, b) => bt.models[a].log_loss - bt.models[b].log_loss).map((k) => `<tr><td class="l">${esc(lab[k] || k)}</td><td class="num ${bt.models[k].log_loss === best ? "best" : ""}">${fmt(bt.models[k].log_loss, 3)}</td><td class="num">${fmt(bt.models[k].brier, 3)}</td><td class="num">${pct(bt.models[k].accuracy, 1)}</td></tr>`).join("")}</tbody></table></div></div>`;
    })() : "";
    const phaseTxt = done ? `The ${esc(seasonLabel(d.season))} season is over. Odds below are what the model expected before the first round, with the same models the site uses now (trained on earlier seasons).`
      : inPost ? "The playoffs are under way. Every game played is locked in, and each series is priced from its current score."
      : `${d.remaining_games.toLocaleString()} regular-season games left. Each one is priced by the game model at its arena, and the rest of the season is played out ${d.n_sims.toLocaleString()} times.`;
    app.innerHTML = `<div class="page-head"><div><h1>${esc(seasonLabel(d.season))} ${LEAGUE.toUpperCase()} Playoffs</h1>
      <p class="sub">${phaseTxt} ${byConf ? "Seeds come from each conference's standings, with a play-in for seeds 7 to 10." : "The top eight teams make the playoffs, regardless of conference."} Series are best-of-${[...new Set(d.format.rounds)].join("/")}, with home court to the better seed. Each series is solved exactly from its home and away game odds. Updated ${esc(etTime(d.updated))}.</p></div></div>
      ${done ? `<div class="grid g2">${champCard}${odds}</div>` : odds}
      ${tables}
      ${serHtml}
      ${btHtml}
      <div class="section prose" style="max-width:none"><h2>How the playoff odds work</h2>
        <p>Each simulation plays out every remaining regular-season game with the game model's win probability. Team strength isn't fixed: each simulated season shifts every team up or down by a random amount, sized from history (how much ratings moved between this point of a season and its end). Early in the season that spread is wide; by April it's small.</p>
        <p>Ties in the standings go to head-to-head record among the tied teams, then ${byConf ? "conference record, then" : ""} a coin flip. The official rules have a few more steps, which rarely decide anything. Once the regular season ends, the official seeds replace the simulated ones.</p>
        <p>${byConf ? "The play-in is three single games: 7 hosts 8 (winner is the 7 seed), 9 hosts 10, and the loser of 7-8 hosts the winner of 9-10 for the 8 seed. " : ""}A series is priced from two numbers: the chance the home-court team wins a game it hosts, and a game on the road. Those go through the series home pattern (${Object.entries(d.format.patterns || {}).map(([n, pt]) => `best-of-${n}: ${pt.map((x) => (x ? "H" : "A")).join("")}`).join(", ")}) to give the exact chance of winning the series from any score.</p></div>`;
  }

  // ================================================================ METHOD
  // One compact card per model (docs/<league>/data/models.json, built by hoop2vec/model_cards.py at every deploy).
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const day = (iso) => { if (!iso) return ""; const [y, m, d] = String(iso).slice(0, 10).split("-").map(Number); return `${MONTHS[m - 1]} ${d}, ${y}`; };
  let VERSIONING = "", TESTING = "";   // hover text, from models.json
  const PERF_KIND = { oos: "Out-of-sample results", partial: "Partial test", insample: "In-sample only", none: "No out-of-sample test" };

  function modelCard(m) {
    const p = m.perf || {}, ev = m.eval, tr = m.trained || {};
    const row = (k, v) => (v ? `<dt>${k}</dt><dd>${v}</dd>` : "");
    const tested = ev ? `<b>${esc([ev.period, ev.n].filter(Boolean).join(" · "))}</b><br>${esc(ev.method)}${ev.run ? `, run ${day(ev.run)}` : ""}`
      : `<span class="faint">Not separately evaluated.</span>`;
    const st = m.stale ? `<p class="mc-stale">Run before ${m.stale.name ? `${esc(m.stale.name)} ` : ""}v${esc(m.stale.v)} (${day(m.stale.date)}).</p>` : "";
    return `<article class="card mc" id="model-${esc(m.id)}">
      <header class="mc-head"><h3>${esc(m.name)}</h3><span class="mc-ver" title="${esc(`Released ${day(m.released)}. ${VERSIONING}`)}">v${esc(m.version)}</span></header>
      <p class="mc-purpose">${esc(m.purpose)}</p>
      <div class="mc-perf ${esc(p.kind || "none")}">
        <div class="mc-kind" title="${esc(TESTING)}">${PERF_KIND[p.kind] || PERF_KIND.none}</div>
        ${(p.tiles || []).length ? `<div class="mc-tiles">${p.tiles.map((t) => `<div title="${esc(t.h || "")}"><b>${esc(t.v)}</b><span>${esc(t.k)}</span></div>`).join("")}</div>` : ""}
        ${p.text ? `<p class="mc-note">${esc(p.text)}</p>` : ""}${(p.notes || []).map((n) => `<p class="mc-note">${esc(n)}</p>`).join("")}${st}
      </div>
      <dl class="mc-dl">${row("Tested", tested)}${row("Approach", esc(m.approach))}${row("Data", esc(m.data))}${row("Features", esc(m.features))}${row("Limits", esc(m.limits))}</dl>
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

  // ---------------------------------------------------------------- track record: locked forecasts against the line
  // hoop2vec/bets.py locks our forecast next to the line about 12 hours before each game, on the repository's bets
  // branch, and never edits it. track.json sums those picks up, so a model update can't change a past result.
  const TRACK_URL = "https://raw.githubusercontent.com/mkearney/hoop2vec/bets/track.json";
  const TRACK_SHOW = 25;
  async function viewRecord() {
    const fetchJ = (u) => fetch(u, { cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))));
    const [d] = await Promise.all([fetchJ(TRACK_URL).catch(() => fetchJ("../bets/data/track.json")).catch(() => null), teams()]);
    const L = d && d.leagues && d.leagues[LEAGUE];
    const byAbbr = {};
    RATINGS.teams.forEach((t) => { if (t.abbr) byAbbr[t.abbr] = t; });
    const team = (r, side) => BY_ESPN[r[side + "_id"]] || byAbbr[r[side]] || { team: r[side] };
    const label = (t) => `<span class="rec-full">${esc(t.team)}</span>${t.abbr ? `<span class="rec-abbr">${esc(t.abbr)}</span>` : ""}`;
    const nm = (t) => (TEAMS[t.team] ? `<a href="#/team/${slugify(t.team)}" title="${esc(t.team)}">${label(t)}</a>` : label(t));
    const gameCell = (r) => { const a = team(r, "away"), h = team(r, "home"); return `<span class="rec-game"><span>${logo(TEAMS[a.team] && a)}${nm(a)}</span><span><span class="faint">at</span>${logo(TEAMS[h.team] && h)}${nm(h)}</span></span>`; };
    // every number is "Team by N" from the home margin, so our forecast, the line, and the final read the same way
    const by = (r, m) => { if (!isNum(m)) return "–"; const t = team(r, m >= 0 ? "home" : "away"); return Math.abs(m) < 0.05 ? "Even" : `${esc(t.abbr || t.team)} by ${fmt(Math.abs(m), Number.isInteger(Math.abs(m)) ? 0 : 1)}`; };
    const day = (iso) => inTZ(new Date(iso), { month: "short", day: "numeric" }, "toLocaleDateString");
    const head = `<div class="page-head"><div><h1>Track record</h1>
      <p class="sub">Our forecast against the betting line. Each forecast is locked about 12 hours before tip-off and never changes, even when the models do.</p></div>${art("mark")}</div>`;
    if (!L) {
      app.innerHTML = `${head}<div class="card"><p class="muted">The record starts with the next ${IS_PRO ? LEAGUE.toUpperCase() : "college"} game that has a line. Forecasts show up here once they're locked.</p></div>`;
      return;
    }
    const s = L.summary, n = s.n, a = s.ats || {};
    const tile = (k, v, sub) => `<div class="card bet-tile"><div class="k">${k}</div><div class="v num">${v}</div><div class="s">${sub}</div></div>`;
    const tiles = [
      tile("Closer to the final", n ? pct(s.closer) : "–", n ? `${s.closer_n} of ${n} games. The line was closer in ${s.line_closer_n}.` : "Results come in after the first games end"),
      tile("Average miss", n ? `${fmt(s.miss_model)} pts` : "–", n ? `The line missed by ${fmt(s.miss_line)}` : "Points between the forecast and the final margin"),
      tile("Against the spread", a.w + a.l + (a.push || 0) ? `${a.w}-${a.l}${a.push ? "-" + a.push : ""}` : "–", a.w + a.l ? `${pct(a.win, 1)} won. Breaking even takes 52.4%.` : "Our side of every line"),
      tile("Line moved our way", s.clv_n ? pct(s.clv_beat) : "–", s.clv_n ? `${s.clv_n} games, by tip-off` : "Needs a closing line"),
    ].join("");
    const pill = (c) => (c === "model" ? `<span class="pill acc">hoop2vec</span>` : c === "line" ? `<span class="pill edge">Line</span>` : `<span class="pill">Tie</span>`);
    const openRows = L.open.map((r) => `<tr><td class="l">${day(r.start)}<span class="faint rec-time"> ${timeFmt(r.start)}</span></td><td class="l">${gameCell(r)}</td>
      <td class="l"><b>${by(r, r.model)}</b></td><td class="l">${by(r, -r.line)}</td><td class="num">${fmt(Math.abs(r.model + r.line))}</td></tr>`).join("");
    const gradedRows = (all) => (all ? L.graded : L.graded.slice(0, TRACK_SHOW)).map((r) => `<tr><td class="l">${day(r.start)}</td><td class="l">${gameCell(r)}</td>
      <td class="l">${by(r, r.model)}</td><td class="l">${by(r, -r.line)}</td><td class="l"><b>${by(r, r.home_score - r.away_score)}</b> <span class="faint">${r.away_score}-${r.home_score}</span></td><td>${pill(r.closer)}</td></tr>`).join("");
    const gradedTable = (all) => `<div class="tbl-wrap"><table><thead><tr><th class="l nosort">Date</th><th class="l nosort">Game</th><th class="l nosort">hoop2vec</th><th class="l nosort">Line</th>
        <th class="l nosort" title="The final margin, then the score (away first)">Final</th><th class="nosort" title="Whose number was closer to the final margin">Closer</th></tr></thead><tbody>${gradedRows(all)}</tbody></table></div>
        ${!all && L.graded.length > TRACK_SHOW ? `<p class="bet-more"><button id="rec-more">Show all ${L.graded.length}</button></p>` : ""}`;
    app.innerHTML = `${head}
      <div class="bet-tiles">${tiles}</div>
      <div class="card section"><div class="chart-head"><h2>Average miss so far</h2>
        <div class="rec-legend"><span><i style="background:var(--accent)"></i>hoop2vec</span><span><i style="background:var(--hot)"></i>Line</span></div></div>
        <p class="note" style="margin-top:-6px">Points between each forecast and the final margin, averaged over every game to date. Lower is better.</p><div class="chart" id="rec-chart"></div></div>
      <div class="card flush section"><div class="bet-head"><h2>Locked</h2><p class="note">Saved before tip-off, next to the line at that moment.</p></div>
        ${L.open.length ? `<div class="tbl-wrap"><table><thead><tr><th class="l nosort">Starts</th><th class="l nosort">Game</th><th class="l nosort">hoop2vec</th><th class="l nosort">Line</th>
          <th class="nosort" title="Points between our forecast and the line">Gap</th></tr></thead><tbody>${openRows}</tbody></table></div>` : `<p class="bet-empty">Nothing locked right now.</p>`}</div>
      <div class="card flush section"><div class="bet-head"><h2>Results</h2><p class="note">Newest first.</p></div>
        <div id="rec-graded">${L.graded.length ? gradedTable(false) : `<p class="bet-empty">No results yet.</p>`}</div></div>
      <p class="note">Every forecast is a public, timestamped commit: <a href="https://github.com/mkearney/hoop2vec/commits/bets/">the full history</a>. The same picks drive the <a href="../bets/">simulated bets</a>. Updated ${esc(new Date(d.updated).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }))}.</p>`;
    const more = () => { const b = $("#rec-more"); if (b) b.addEventListener("click", () => { $("#rec-graded").innerHTML = gradedTable(true); }); };
    more();
    const el = $("#rec-chart");
    const draw = () => recordChart(el, L.series);
    draw();
    let rw = 0;
    const onResize = () => { clearTimeout(rw); rw = setTimeout(draw, 150); };
    addEventListener("resize", onResize);
    teardown = () => removeEventListener("resize", onResize);
  }
  // running average miss: two series (hoop2vec and the line) on one axis, each labeled at its end
  function recordChart(el, pts) {
    if (!el) return;
    if (pts.length < 2) { el.innerHTML = `<p class="note">The chart starts once games have finished on two different days.</p>`; return; }
    const W = Math.max(300, Math.min(1200, el.clientWidth || 760)), H = W < 500 ? 190 : 240, P = { l: 30, r: 46, t: 12, b: 24 };   // drawn at the card's own width, so the labels keep their size
    const ys = pts.flatMap((p) => [p[1], p[2]]);
    let lo = Math.min(...ys), hi = Math.max(...ys);
    const pad = Math.max(0.5, (hi - lo) * 0.15); lo = Math.max(0, lo - pad); hi += pad;
    const n = pts.length - 1;
    const x = (i) => P.l + (i / n) * (W - P.l - P.r);
    const y = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
    const step = [0.5, 1, 2, 5, 10].find((st) => (hi - lo) / st <= 5) || 20;
    let grid = "";
    for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) grid += `<line class="grid-line" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${P.l - 6}" y="${y(v) + 3.5}" text-anchor="end">${+v.toFixed(1)}</text>`;
    const path = (k) => pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
    const dd = (iso) => new Date(iso + "T12:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric" });
    const ticks = [0, Math.floor(n / 2), n].filter((v, i, a) => a.indexOf(v) === i)
      .map((i) => `<text x="${x(i)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === n ? "end" : "middle"}">${dd(pts[i][0])}</text>`).join("");
    const last = pts[n];
    // end labels: keep them 13px apart when the two lines finish close together
    let ym = y(last[1]), yl = y(last[2]);
    if (Math.abs(ym - yl) < 13) { const mid = (ym + yl) / 2, up = ym <= yl ? -1 : 1; ym = mid + up * 6.5; yl = mid - up * 6.5; }
    const dot = (cx, cy, c) => `<circle cx="${cx}" cy="${cy}" r="4" fill="${c}" stroke="var(--surface)" stroke-width="2"/>`;
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Average miss in points to date. hoop2vec ${fmt(last[1])}, the line ${fmt(last[2])}, over ${last[3]} games.">
      ${grid}
      <path d="${path(2)}" fill="none" stroke="var(--hot)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <path d="${path(1)}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <line class="hover-line" id="rh" y1="${P.t}" y2="${H - P.b}" style="display:none"/>
      ${dot(x(n), y(last[2]), "var(--hot)")}${dot(x(n), y(last[1]), "var(--accent)")}
      <g id="rd" style="display:none"><circle r="4" fill="var(--hot)" stroke="var(--surface)" stroke-width="2"/><circle r="4" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/></g>
      <text class="end" x="${x(n) + 9}" y="${ym + 4}">${fmt(last[1])}</text><text class="end" x="${x(n) + 9}" y="${yl + 4}">${fmt(last[2])}</text>${ticks}
      <rect x="${P.l}" y="0" width="${W - P.l - P.r}" height="${H}" fill="transparent" id="rz"/></svg>`;
    const svg = $("svg", el), rz = $("#rz", el), rh = $("#rh", el), rd = $("#rd", el), [c1, c2] = rd.querySelectorAll("circle");
    const move = (e) => {
      const b = svg.getBoundingClientRect();
      const i = clamp(Math.round(((((e.clientX - b.left) / b.width) * W - P.l) / (W - P.l - P.r)) * n), 0, n), p = pts[i];
      rh.setAttribute("x1", x(i)); rh.setAttribute("x2", x(i)); rh.style.display = ""; rd.style.display = "";
      c1.setAttribute("cx", x(i)); c1.setAttribute("cy", y(p[2])); c2.setAttribute("cx", x(i)); c2.setAttribute("cy", y(p[1]));
      showTip(`<b>Through ${dd(p[0])}</b><br>hoop2vec missed by ${fmt(p[1])}<br>The line missed by ${fmt(p[2])}<br><span class="faint">${p[3]} games</span>`, e);
    };
    rz.addEventListener("pointermove", move);
    rz.addEventListener("pointerdown", move);
    rz.addEventListener("pointerleave", () => { rh.style.display = rd.style.display = "none"; hideTip(); });
  }

  async function viewMethod(_, params) {
    const [mc, bt] = await Promise.all([get("models.json", true), get("backtest.json", true)]);
    VERSIONING = (mc && mc.versioning) || ""; TESTING = (mc && mc.testing) || "";
    const groups = mc && mc.models ? mc.groups.map((g, i) => `<section class="mc-group"><h2>${esc(g)}</h2>
        <div class="mc-grid">${mc.models.filter((m) => m.group === g).map(modelCard).join("")}</div>${i === 0 ? backtestTables(bt) : ""}</section>`).join("")
      : `<div class="card"><p class="muted">The model cards for this league haven't been published yet.</p></div>`;
    app.innerHTML = `<div class="page-head"><div><h1>Method</h1></div>${art("mark")}</div>
      ${groups}`;
    // #/method?card=<id> opens the page at that model's card, clear of the sticky header
    const el = params && params.get("card") && document.getElementById(`model-${params.get("card")}`);
    if (el) requestAnimationFrame(() => { const bar = document.querySelector(".topbar"); window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - (bar && getComputedStyle(bar).position === "sticky" ? bar.offsetHeight : 0) - 12); });
  }

  route();
  setTimeout(sbTick, 1500);   // live scores: the nav's dot, while games are on
})();
