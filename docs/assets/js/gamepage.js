// A game's own page, live or final, as both sites draw it: the two teams with the score and each one's chance to win,
// then the win probability chart, the biggest swings, the team stats, and every play, or the box score. Each site's
// game.js reads its feed and hands over the parts that depend on the sport.

import { $, esc, isNum, pct, clamp, slugify } from "./util.js";
import { href } from "./league.js";
import { showTip, hideTip } from "./tooltip.js";
import { gameVars, css, logo } from "./colors.js";
import { versus, tape, tabs, fitNames, ICON } from "./parts.js";
import { boxScore } from "./box.js";
import { redraw, follow, wide, keep, showing } from "./shell.js";

const HOME = (G) => (G.neutral ? "" : "b");   // the home team is on the right

// ---------------------------------------------------------------- win probability through the game
// The home team's chance, from 0 at the bottom to 100 percent at the top. The space between the line and the middle is in
// the color of the team that's ahead: the home team's above the middle, the visitors' below it.
// plan: { total: seconds, marks: [where a period starts], labels: [[middle, name]], dots: [points to mark] }
function chart(el, G, plan, about) {
  const pts = G.points;
  if (!el || pts.length < 2) return;
  const W = Math.round(el.clientWidth || 390), H = W < 640 ? 200 : 260, foot = 24;
  const x = (t) => (clamp(t, 0, plan.total) / plan.total) * W, y = (w) => (1 - w) * H;   // w is the home team's chance
  const last = pts[pts.length - 1], end = x(last.t).toFixed(1), n = (v) => v.toFixed(1);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${n(x(p.t))} ${n(y(p.wp))}`).join(""), area = `${line}V${H / 2}H${n(x(pts[0].t))}Z`;
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H + foot}" role="img" aria-label="${esc(`Win probability through the game. ${G.home.nick} ${pct(last.wp)}, ${G.away.nick} ${pct(1 - last.wp)}${G.final ? " at the end" : " now"}.`)}">
    <clipPath id="wp-up"><rect width="${W}" height="${H / 2}"/></clipPath><clipPath id="wp-down"><rect y="${H / 2}" width="${W}" height="${H / 2}"/></clipPath>
    ${plan.marks.map((t) => `<path class="wp-mark" d="M${n(x(t))} 0V${H}"/>`).join("")}<path class="wp-b" clip-path="url(#wp-up)" d="${area}"/><path class="wp-a" clip-path="url(#wp-down)" d="${area}"/>
    <path class="wp-half" d="M0 ${H / 2}H${W}"/><path class="wp-line" d="${line}"/>
    ${(plan.dots || []).map((p) => `<circle class="wp-dot" cx="${n(x(p.t))}" cy="${n(y(p.wp))}" r="3.2"/>`).join("")}
    <text class="wp-ab" x="10" y="20">${esc(G.home.abbr)}</text><text class="wp-ab" x="10" y="${H - 11}">${esc(G.away.abbr)}</text>
    ${plan.labels.map(([t, name]) => `<text class="wp-q" x="${n(x(t))}" y="${H + 17}">${esc(name)}</text>`).join("")}
    ${G.state === "in" ? `<circle class="wp-now" cx="${end}" cy="${n(y(last.wp))}" r="5"/>` : ""}
    <g class="wp-hover" visibility="hidden"><path d="M0 0V${H}"/><circle r="5"/></g><rect class="wp-hit" width="${W}" height="${H}"/></svg>`;
  const svg = $("svg", el), hit = $(".wp-hit", el), hover = $(".wp-hover", el);
  const move = (e) => {
    const b = svg.getBoundingClientRect(), t = ((e.clientX - b.left) / b.width) * plan.total;
    let p = pts[0];
    for (const q of pts) if (q.t <= t) p = q;   // the latest moment by then
    hover.setAttribute("visibility", "visible"); hover.setAttribute("transform", `translate(${n(x(p.t))} 0)`); $("circle", hover).setAttribute("cy", n(y(p.wp)));
    const m = about(G, p), up = p.wp >= 0.5 ? G.home : G.away;
    showTip(`<b>${esc(m.when)}</b><span>${esc(G.away.abbr)} ${m.as}, ${esc(G.home.abbr)} ${m.hs}</span><b>${esc(up.nick)} ${pct(Math.max(p.wp, 1 - p.wp))}</b>${m.text ? `<p>${esc(m.text.slice(0, 180))}</p>` : ""}`, e);
  };
  follow(hit, hover, move);
}

// ---------------------------------------------------------------- the parts
const point = (d) => `${Math.round(100 * Math.abs(d))}%`;   // a change in win probability, without a sign
function lines(G, names) {
  const n = Math.max(G.home.lines.length, G.away.lines.length, names.length);
  if (!G.home.lines.length) return "";
  const cols = Array.from({ length: n }, (_, k) => k), nameOf = (k) => names[k] || (k === names.length ? "OT" : `${k - names.length + 1}OT`);
  const row = (t) => `<tr><th scope="row">${logo(t)}${esc(t.abbr)}${t.record ? `<small>${esc(t.record.replace(/-/g, "–"))}</small>` : ""}</th>${cols.map((k) => `<td>${esc(t.lines[k] ?? "")}</td>`).join("")}</tr>`;
  return `<table class="lines"><thead><tr><th><span class="sr">Team</span></th>${cols.map((k) => `<th scope="col">${esc(nameOf(k))}</th>`).join("")}</tr></thead><tbody>${row(G.away)}${row(G.home)}</tbody></table>`;
}
// xs: [{ d, when, text }], the change in the home team's chance, when, and what happened (HTML)
const swings = (G, xs) => `<ol class="swings">${xs.map((x) => `<li><div><small>${x.when}</small><p>${x.text}</p></div><b>${esc((x.d > 0 ? G.home : G.away).abbr)} +${point(x.d)}</b></li>`).join("")}</ol>`;
// one play: { clk, team, text, note, score, d, big }. d is the change for the play's team, and a big one is in bold. Rows of
// plays that all belong to one team leave the team out.
const play = (G, p) => {
  const t = G.T[p.team], up = isNum(p.d) && p.d > 0.004, dn = isNum(p.d) && p.d < -0.004;
  return `<li class="play${p.scored ? " scored" : ""}${p.quiet ? " quiet" : ""}"><span class="at">${esc(p.clk)}${p.note ? `<small>${esc(p.note)}</small>` : ""}</span>${t ? logo(t) : "team" in p ? `<span class="logo"></span>` : ""}<span class="did">${esc(p.text)}</span>${
    p.quiet ? "" : `<span class="then-it">${p.score}<span class="chg${p.big ? " big" : ""}">${up || dn ? `${up ? "+" : "−"}${point(p.d)}` : ""}</span></span>`}</li>`;
};
const rowsOf = (G, f, head) => (head ? `<li class="play heads"><span class="then-it">${head[0]}<span class="chg">${head[1]}</span></span></li>` : "") + f.rows().map((p) => play(G, p)).join("");
// a period or a drive that opens to its plays: { key, title, sub, team, d, now, rows }
const fold = (G, f, open, head) => {
  const t = f.team && G.T[f.team];
  return `<details class="fold" data-key="${esc(f.key)}"${open ? " open" : ""}><summary>${t ? logo(t) : ""}<span><b>${esc(f.title)}</b><small>${esc(f.sub)}</small></span>${
    isNum(f.d) && Math.abs(f.d) >= 0.005 ? `<span class="chg">${f.who ? `${esc(f.who)} +` : f.d > 0 ? "+" : "−"}${point(f.d)}</span>` : ""}${ICON.down}</summary><ol>${open ? rowsOf(G, f, head) : ""}</ol></details>`;
};

// ---------------------------------------------------------------- the page
// Once a game starts, its page has two tabs under the score: the game, and the box score (box.js).
// site: { load(): the game from the feed, status(G), aside(G): what's next to it, title(G), forecast(G): { text, href },
//   before(G): our score for a game that hasn't started, has(G): the id of the team with the ball, beside(G, team): more
//   after its name, scene(G): a court or a field with the ball on it, periods: regulation's names, plan(G) and
//   about(G, point) for the chart, swings(G), numbers(G): rows for a tape, more(G): sections after the team stats, folds(G),
//   plays: what to call them, box: the box score, and box.load(): what it can do without at first, soon(G): rows for a
//   tape before the game starts, where(G): the place and the weather under them, rowHead: what a play's two numbers are,
//   when they need names, few: the plays of a finished game are only a few lines }
const POLL = { in: 20000, pre: 60000 };   // how often a live game and one about to start are read again
async function gamePage(site, params) {
  let G = await site.load(), timer = 0, fails = 0, at = Date.now(), alive = true, fresh = {}, show = params.get("show") === "box" ? "box" : "";
  const box = boxScore(site.box, params);
  const opened = new Map();   // the periods and drives the reader opened or closed, by key; the rest follow the game
  const isOpen = (f) => opened.get(f.key) ?? !!f.now;
  const side = (k) => {
    const t = k === "a" ? G.away : G.home, p = chance(G), mine = k === "a" ? 1 - p : p;
    return { t, name: t.nick, url: t.site ? href("team", t.site.slug || slugify(t.site.team)) : "", num: G.state === "pre" ? site.before(G)[k] : t.score, fresh: fresh[k],
      p: isNum(p) ? mine : null, more: site.beside ? site.beside(G, t) : "", has: G.state === "in" && site.has(G) === t.id };
  };
  const chance = () => (G.state === "in" && isNum(G.wp) ? G.wp : G.pg ? G.pg.p_home : null);
  const section = (title, body, right = "", cls = "") => (body ? `<section class="sec ${cls}"><div class="hd"><h2>${title}</h2>${right ? `<span>${right}</span>` : ""}</div>${body}</section>` : "");
  const html = () => {
    const on = G.state !== "pre", xs = on ? site.swings(G) : [], rows = on ? site.numbers(G) : null, folds = on ? site.folds(G) : [];
    const f = site.forecast(G), said = f ? `<a href="${esc(f.href)}">${on ? "Forecast: " : ""}${f.text}${ICON.right}</a>` : "";
    const top = `<div>${versus(side("a"), side("b"), { home: HOME(G), state: G.state })}<div class="sr" aria-live="polite">${fresh.a || fresh.b ? `${esc(G.away.nick)} ${G.away.score}, ${esc(G.home.nick)} ${G.home.score}` : ""}</div>
        <div class="line ${G.state}"><b>${fails > 1 ? "Reconnecting" : esc(site.status(G))}</b><span>${on ? site.aside(G) : said}</span></div></div>`, h1 = `<h1 class="sr">${esc(G.away.nick)} at ${esc(G.home.nick)}</h1>`, vars = css(gameVars(G.away, G.home, HOME(G)));
    if (!on) return `${h1}<div class="live" style="${vars}"><div class="open"><div>${top}${site.soon ? `<section class="sec first">${tape(site.soon(G), G.away, G.home)}<p class="acc">${esc(site.where(G))}</p></section>` : ""}</div><div>${site.scene(G)}</div></div></div>`;
    const by = lines(G, site.periods), head = `${h1}<div class="live" style="${vars}"><div class="score">${top}${wide.matches ? by : ""}</div>${tabs("show", [["", "Game"], ["box", "Box score"]], show)}`;
    if (show) return `${head}${box.html(G)}</div>`;
    const swung = xs.length ? section("Biggest swings", swings(G, xs), "Win probability", "swung") : "", every = section(site.plays, folds.map((f) => fold(G, f, isOpen(f), site.rowHead)).join(""), "", "plays"), few = site.few && G.state === "post";
    return `${head}<div class="open"><div>${wide.matches ? "" : by}${few || site.more ? "" : swung}${rows ? section("Team stats", tape(rows, G.away, G.home)) : ""}${site.more ? site.more(G) : ""}${few ? every : ""}</div>
      <div>${site.scene(G)}${G.points.length > 1 ? section("Win probability", `<div class="wp"></div>`, said, "chance") : ""}${few || site.more ? swung : ""}${few ? "" : every}</div></div></div>`;
  };
  const after = () => { const el = $(".wp"); if (el) chart(el, G, site.plan(G), site.about); fitNames(); box.after(); };
  const page = { get title() { return site.title(G); }, html, after };
  let extra = null;
  const more = () => { if (show && !extra && site.box.load) extra = site.box.load().then(() => { if (alive && show && showing(page)) redraw(); }, () => { extra = null; }); };
  const kept = (f) => (v) => { const how = f(v); keep({ show, ...(show ? box.choices() : {}) }); more(); return how; };
  page.set = { show: kept((v) => { show = v; return "fade"; }), ...Object.fromEntries(Object.entries(box.set).map(([k, f]) => [k, kept(f)])) };
  more();
  const read = async () => {
    try {
      const old = G; G = await site.load();
      fresh = { a: old.away.score !== G.away.score, b: old.home.score !== G.home.score };
      fails = 0; at = Date.now();
    } catch (e) { fails++; }
    if (!alive) return;
    document.title = page.title;
    hideTip(); redraw("roll"); fresh = {}; wait();
  };
  const wait = () => {
    clearTimeout(timer);
    if (alive && G.state !== "post" && !document.hidden) timer = setTimeout(read, POLL[G.state] * (fails ? Math.min(2 ** fails, 6) : 1));   // slower while the feed is down
  };
  const back = () => { if (!document.hidden && G.state !== "post" && Date.now() - at > 10000) read(); else wait(); };
  // a period's plays are drawn when it's opened: a whole game is about 500 rows
  const toggled = (e) => {
    const d = e.target.closest && e.target.closest("details.fold"), f = d && site.folds(G).find((x) => x.key === d.dataset.key);
    if (!f || d.open === isOpen(f)) return;
    opened.set(f.key, d.open);
    if (d.open && !$("ol", d).childElementCount) $("ol", d).innerHTML = rowsOf(G, f, site.rowHead);
  };
  document.addEventListener("visibilitychange", back);
  document.addEventListener("toggle", toggled, true);
  wait();
  page.leave = () => { alive = false; clearTimeout(timer); hideTip(); document.removeEventListener("visibilitychange", back); document.removeEventListener("toggle", toggled, true); };
  return page;
}

export { gamePage };
