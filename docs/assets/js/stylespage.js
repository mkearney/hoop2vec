// Styles: how teams play, apart from how well. Both sites share this page, and each site's styles.js turns its own data
// into the one shape used here.

import { $, esc, isNum, ord, sgn } from "./util.js";
import { app, href } from "./league.js";
import { logo } from "./colors.js";
import { tabs, pick, say, curly, fold } from "./parts.js";
import { facts } from "./profile.js";
import { plot, draw, span } from "./plot.js";
import { keep, redraw, wide, roomy } from "./shell.js";

const LOGOS = 34, MANY = 60;   // the most logos a chart has room for, on a phone and on a computer
const logos = (ts) => `<span class="logos">${ts.map((t) => (t.href ? `<a href="${esc(t.href)}" aria-label="${esc(curly(t.name))}"${say(t.name)}>${logo(t.t)}</a>` : `<span${say(t.name)}>${logo(t.t)}</span>`)).join("")}</span>`;

// site: { sides: [[key, name]], model: { side: { scales: [{ name, what, low, high, parts: [[label, weight]] }],
//   styles: [{ name, what, tags, before }] } }, seasons: [[season, label]], current, usual: the group a page starts with,
//   groups(season): what the menu of teams offers, within(team, group), load(season): its teams, each { id, t, name, href,
//   rank, on: { side: { at: a number for each scale, style, fit } } }, how: HTML about the method }
// style is where the team's style is in styles, and fit how typical of it the team is. A team can have a few: then both are lists.
// guide: the page was opened at the scales
async function viewStyles(site, params, guide = false) {
  const has = (k, xs, or) => (xs.some((x) => String(x) === params.get(k)) ? params.get(k) : or), first = site.sides[0][0];
  const axes = site.sides.flatMap(([side]) => site.model[side].scales.map((_, i) => `${side}.${i}`));
  const S = { side: has("side", site.sides.map((x) => x[0]), first), season: Number(has("season", site.seasons.map((x) => x[0]), site.current)), style: params.get("style") || "" };
  S.x = has("x", axes, `${S.side}.0`); S.y = has("y", axes, `${S.side}.1`);
  const offered = () => site.groups(S.season).flatMap((o) => (Array.isArray(o) ? [o[0]] : o.opts.map((x) => x[0])));
  let all = await site.load(S.season);   // the groups on offer come from its teams
  const asked = params.get("teams") === "all" && !offered().includes("all") ? "" : params.get("teams");
  S.group = offered().includes(asked) ? asked : site.usual;
  const M = () => site.model[S.side], scale = (key) => { const [side, i] = key.split("."); return { side, i: Number(i), ...site.model[side].scales[i] }; };
  if (!M().styles[S.style]) S.style = "";
  const at = (t, a) => (t.on[a.side] ? t.on[a.side].at[a.i] : null), mine = (t) => t.on[S.side] || {}, better = (a, b) => (a.rank ?? 1e4) - (b.rank ?? 1e4);
  const kinds = (t) => [mine(t).style ?? []].flat(), is = (t, i) => kinds(t).includes(Number(i));
  const fit = (t, i) => [mine(t).fit ?? 0].flat()[kinds(t).indexOf(i)] ?? 0, typical = (i) => (a, b) => fit(b, i) - fit(a, i) || better(a, b);
  const called = (t) => curly(kinds(t).map((i, n) => { const s = M().styles[i].name; return n ? s[0].toLowerCase() + s.slice(1) : s; }).join(", "));

  // Where a team sits on a scale: the end it leans to, and how far along it is, counted from that end. "Run-and-gun: 3rd of 30"
  const lean = (t, a) => {
    const xs = all.map((x) => at(x, a)).filter(isNum), v = at(t, a), high = v >= 0;
    return isNum(v) ? `<span>${esc(high ? a.high : a.low)}: ${ord(1 + xs.filter((x) => (high ? x > v : x < v)).length)} of ${xs.length}</span>` : "";
  };
  const chart = () => {
    const ax = scale(S.x), ay = scale(S.y), room = roomy.matches ? MANY : LOGOS;
    // the picked style's teams, or the picked group's. A chart can only hold so many logos, so the best teams get them.
    const about = all.filter((t) => isNum(at(t, ax)) && isNum(at(t, ay))).filter((t) => (S.style === "" ? site.within(t, S.group) : is(t, S.style) && (S.group === site.usual || site.within(t, S.group)))).sort(better);
    const show = new Map(about.map((t, i) => [t.id, i < room ? 2 : 1]));
    const pts = all.filter((t) => isNum(at(t, ax)) && isNum(at(t, ay))).map((t) => ({ id: String(t.id), t: t.t, href: t.href, x: at(t, ax), y: at(t, ay), show: show.get(t.id) || 0,
      tip: `<b>${esc(curly(t.name))}</b>${kinds(t).length ? `<span>${esc(called(t))}</span>` : ""}${lean(t, ax)}${ay.name === ax.name ? "" : lean(t, ay)}` }));
    return { pts, x: { ...span(pts, "x"), mid: 0 }, y: { ...span(pts, "y"), mid: 0 } };
  };
  const axisPick = (key, cur, label) => pick(key, site.sides.map(([side, name]) => ({ label: name, opts: site.model[side].scales.map((s, i) => [`${side}.${i}`, s.name]) })), cur, label);

  const styles = () => {
    const near = all.filter((t) => site.within(t, S.group));
    return `<ol class="kinds">${M().styles.map((s, i) => {
      const on = S.style === String(i), they = all.filter((t) => is(t, i)).sort(typical(i)), few = near.filter((t) => is(t, i)).sort(typical(i)), some = on ? they.slice(0, 12) : [];
      return `<li${on ? ` class="on"` : ""}><button data-set="style" data-v="${on ? "" : i}" aria-pressed="${on}"${say(s.tags && s.tags.length ? s.tags.join(", ") : "")}><b>${esc(curly(s.name))}</b><span>${they.length} team${they.length === 1 ? "" : "s"}</span></button>
        ${s.what ? `<p>${esc(curly(s.what))}</p>` : ""}${on && they.length > few.length ? `<div class="most">${some.map((t) => `<a${t.href ? ` href="${esc(t.href)}"` : ""}>${logo(t.t)}<span class="nm">${esc(curly(t.name))}</span></a>`).join("")}</div>` : few.length ? logos(few) : ""}
        ${on && s.before ? `<p class="small">Before: ${esc(curly(s.before))}.</p>` : ""}</li>`;
    }).join("")}</ol>`;
  };
  // the teams at each end of a scale
  const ends = (s, i) => {
    const a = { side: S.side, i }, xs = all.filter((t) => site.within(t, S.group) && isNum(at(t, a))).sort((p, q) => at(q, a) - at(p, a)), n = wide.matches || !roomy.matches ? 4 : 3;
    const end = (word, ts) => `<div><p>${esc(word)}</p>${logos(ts)}</div>`;
    return `<div class="scale"><h3${say(curly(s.what))}>${esc(s.name)}</h3>${end(s.high, xs.slice(0, n))}${end(s.low, xs.slice(-n).reverse())}</div>`;
  };
  const inside = () => `${site.how}<div class="mixes">${M().scales.map((s) => `<section><h3>${esc(s.name)}</h3><p>${esc(curly(s.what))}</p>${facts(s.parts.map(([label, w]) => [curly(label), sgn(w, 2)]))}</section>`).join("")}</div>`;

  const html = () => `<h1 class="sr">Styles</h1>${tabs("side", site.sides, S.side)}
    <div class="filters">${pick("season", site.seasons, S.season, "Season")}${pick("teams", site.groups(S.season), S.group, "Teams")}${pick("style", [["", "All styles"], ...M().styles.map((s, i) => [String(i), curly(s.name)])], S.style, "Style")}</div>
    <div class="map"><div>${plot({ name: axisPick("x", S.x, "Across"), low: scale(S.x).low, high: scale(S.x).high }, { name: axisPick("y", S.y, "Up"), low: scale(S.y).low, high: scale(S.y).high }, `Teams by ${scale(S.x).name} and ${scale(S.y).name}. The lists after it have the same teams.`)}</div>
      <section class="sec"><h2>${esc(site.sides.find((x) => x[0] === S.side)[1])} styles</h2>${styles()}</section></div>
    <section class="sec" id="scales"><h2>At the extremes</h2><div class="scales">${M().scales.map(ends).join("")}</div></section>
    <div class="last-fold">${fold("What goes into each number", inside())}</div>
    <p class="acc"><a class="link" href="${href("method")}?part=team-style">How the style models work</a></p>`;
  const after = () => {
    draw($(".plot", app), chart());
    if (guide) { guide = false; requestAnimationFrame(() => $("#scales", app).scrollIntoView()); }
  };
  const saved = () => keep({ side: S.side === first ? "" : S.side, x: S.x === `${S.side}.0` ? "" : S.x, y: S.y === `${S.side}.1` ? "" : S.y, season: S.season === site.current ? "" : S.season, teams: S.group === site.usual ? "" : S.group || "all", style: S.style });
  const set = (f, how = "") => (v) => { f(v); saved(); return how; };
  return { title: "Styles", html, after, set: {
    side: set((v) => { S.side = v; S.x = `${v}.0`; S.y = `${v}.1`; S.style = ""; }, "fade"), x: set((v) => { S.x = v; }), y: set((v) => { S.y = v; }), teams: set((v) => { S.group = v; }),
    style(v) {
      S.style = v; saved(); redraw();
      const map = $(".plot", app);
      if (v !== "" && !roomy.matches && map.getBoundingClientRect().bottom < 200) map.scrollIntoView({ behavior: "smooth", block: "center" });   // the chart is what changed
      return false;
    },
    season(v) { S.season = Number(v); site.load(S.season).then((ts) => { if (S.season !== Number(v)) return; all = ts; if (!offered().includes(S.group)) S.group = site.usual; saved(); redraw(); }); return false; },
  } };
}

export { viewStyles };
