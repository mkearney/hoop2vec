// The frame around every page: the top bar, the menu and its ball, the league and More menus, search, motion, and the
// router. Both sites share this file. Each site's app.js hands it the pages and the words (start, at the end).

import { $, $$, esc, etTime, art } from "./util.js";
import { app, LEAGUE, BASE, href } from "./league.js";
import { get, grab } from "./data.js";
import { THEMES, isDark, logo } from "./colors.js";
import { showTip, hideTip } from "./tooltip.js";
import { ICON, words, curly, fitSides } from "./parts.js";

const root = document.documentElement;
// wide: a computer. roomy: that, a tablet, or a phone on its side.
const wide = matchMedia("(width >= 900px) and (height >= 480px)"), roomy = matchMedia("(width >= 640px)"), calm = matchMedia("(prefers-reduced-motion: reduce)");
// how many pixels a page has between its margins
const room = () => { const s = getComputedStyle(app); return app.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight) - 2 * parseFloat(s.getPropertyValue("--pad")); };
let SITE = null;   // what start() was given
// Opened from an iPhone's Home Screen, the page scrolls in a pane of its own with the menu outside it. There an iPhone can lose
// track of what's pinned while a page with a long table scrolls, and the menu goes off with the rows.
let pane = null;   // Everywhere else the page scrolls by itself.
const down = () => (pane ? pane.scrollTop : scrollY), jumpTo = (y) => (pane || window).scrollTo(0, y);
const named = (league) => SITE.leagues.find(([k]) => k === league)[1];

// ---------------------------------------------------------------- motion
// Runs fn, which changes the page, inside a view transition where the browser has them. A transition the browser skips
// (a hidden tab, a second one on top of it) is not an error.
function swap(fn) {
  if (!document.startViewTransition || calm.matches || document.hidden) { fn(); return Promise.resolve(); }
  const t = document.startViewTransition(fn);
  t.ready.catch(() => {});
  return t.finished.catch(() => {});
}
// Sorting or filtering a table: every row on screen glides to its new place.
const rowName = (r) => "row-" + r.dataset.row.replace(/[^\w]/g, "-");
const onScreen = (r) => { const b = r.getBoundingClientRect(); return b.bottom > 0 && b.top < innerHeight; };
const nameRows = () => $$("tr[data-row]", app).filter(onScreen).slice(0, 40).forEach((r) => (r.style.viewTransitionName = rowName(r)));
const clearNames = () => $$("[style*='view-transition-name']").forEach((x) => (x.style.viewTransitionName = ""));

// ---------------------------------------------------------------- pages
// A page is { title, html, set, after, leave }: html() draws all of it from the page's own state, set holds a function
// for every choice on the page (data-set), after() runs once the HTML is in, and leave() stops anything still running.
let page = null, drawn = null, turn = 0, here = "";   // drawn: the page whose HTML is in. here: the address of the page on screen
// whether a page is the one on the screen. One that fills in late asks before it does.
const showing = (p) => p === drawn || !!side && p === side.page;

// What the first page looks like until its data is here, in gray. A list has its tabs, or home's heading, and rows. A page
// about one team, player, or game has its name, its chart or court, and rows, side by side on a computer.
function blank(name) {
  const rows = (n) => "<p><b></b><i></i><i></i></p>".repeat(n), who = /^(team|player)$/.test(name);
  return who || /^(matchup|game)$/.test(name) ? `<div class="wait open" aria-hidden="true"><div>${who ? "<header><b></b><i></i></header>" : `<div>${rows(2)}</div>`}<div>${rows(9)}</div></div><div><figure></figure></div></div>`
    : `<div class="wait" aria-hidden="true">${name === "home" ? "<h2></h2>" : "<nav><i></i><i></i><i></i></nav>"}${rows(14)}</div>`;
}
// A page whose data didn't come says so and offers to ask again. It asks by itself once the connection is back.
const failed = (name) => ({ title: SITE.titles[name], failed: true, set: { again() { route(true); return false; } },
  html: () => `<h1 class="sr">${esc(SITE.titles[name])}</h1><div class="none"><p>${navigator.onLine === false ? "You’re offline." : "This page didn’t load."}</p><button class="btn" data-set="again">Try again</button></div>` });
addEventListener("online", () => { if (page && page.failed) route(true); });

// A page's main file, when some leagues don't have it: nothing if there isn't one, and an error if it couldn't be reached.
const maybe = (name) => get(name).catch((e) => { if (/HTTP 404/.test(e.message)) return null; throw e; });
// ---------------------------------------------------------------- a list that stays open
// On a computer with room for it, the list a page belongs to stays on its left, in its phone form (SITE.beside: a page's
// name, then its list's). A page in SITE.follows only has one when it was opened from that list, which the entry in the
// browser's history remembers. The list is a page too, with choices of its own, but the address belongs to the other one.
const split = matchMedia("(width >= 1280px) and (height >= 480px)"), asked = {};   // asked: the choices each list had when it was last a page by itself
let side = null;   // { el, name, page }
// whether a link leads to the page that's open. A matchup is the same one wherever it's played.
function isHere(link) {
  const u = new URL(link, location.href), now = new URLSearchParams(location.search);
  return u.pathname === location.pathname && ["a", "b"].every((k) => !u.searchParams.has(k) || u.searchParams.get(k) === now.get(k));
}
function flank(name) {
  const from = (history.state && history.state.from) || "", list = split.matches && (SITE.beside[name] || (from && SITE.follows[name] === from && from));
  root.classList.toggle("split", !!list);
  if (side && side.name === list) { if (!markSide() && side.page) loadSide(); return; }   // when it doesn't have this one, it starts over
  if (side) { side.el.remove(); if (side.page && side.page.leave) side.page.leave(); }
  side = null;
  if (!list) return;
  side = { el: document.createElement("nav"), name: list, page: null };
  side.el.id = "side"; side.el.setAttribute("aria-label", SITE.titles[list]);
  app.before(side.el);
  loadSide();
}
async function loadSide() {
  const mine = side, old = mine.page;
  let next;
  try { next = await SITE.routes[mine.name]([], new URLSearchParams(asked[mine.name]), true); } catch (e) { console.error(e); return; }
  if (mine !== side || mine.page !== old) { if (next.leave) next.leave(); return; }
  if (old && old.leave) old.leave();
  mine.page = next;
  drawSide(); midTab(); markSide();
}
function drawSide() { if (side && side.page) { fill(side.el, side.page); markSide(false); } }
// its tabs don't all fit, so the current one goes in the middle, with the next ones in reach on both sides
const midTab = () => $$(".tabs > div", side.el).forEach((t) => { const on = $(".on", t); if (on) t.scrollLeft = on.offsetLeft - (t.clientWidth - on.offsetWidth) / 2; });
// marks the line for the page that's open, scrolls to it when it's out of sight, and says whether there is one
function markSide(show = true) {
  let on = null;
  $$(".who[href]", side.el).forEach((a) => { if (!on && isHere(a.getAttribute("href"))) { a.setAttribute("aria-current", "page"); on = a.closest("tr"); } else a.removeAttribute("aria-current"); });
  if (on && show) {
    const box = side.el.getBoundingClientRect(), b = on.getBoundingClientRect(), under = Math.max(...$$(".tabs, .wt .head", side.el).map((x) => x.getBoundingClientRect().bottom));
    if (b.top < under || b.bottom > box.bottom) side.el.scrollTop += b.top - box.top - box.height / 2;
  }
  return !!on;
}

// The first of these copies that answers. The last one is the site's own, so that's the one that says whether there's any.
async function newest(...urls) {
  let down = null;
  for (const url of urls) {
    try { const r = await grab(url); if (r.ok) return await r.json(); down = null; } catch (e) { down = e; }
  }
  if (down) throw down;
  return null;
}

// puts a page's HTML in el, with what was open, slid, or in focus there left as it was
function fill(el, p) {
  const kept = Object.fromEntries($$("[data-keep]", el).map((x) => [x.dataset.keep, [x.scrollLeft, x.open]]));
  const f = el.contains(document.activeElement) && document.activeElement, key = f && f.dataset.set, val = f && f.dataset.v;
  const same = () => $$(`[data-set="${key}"]`, el).filter((x) => x.dataset.v === val), nth = key ? same().indexOf(f) : 0;   // two tables can offer the same choice
  el.innerHTML = p.html(); if (el === app) drawn = p;
  $$("[data-keep]", el).forEach((x) => { const [left, open] = kept[x.dataset.keep] || []; if (left) x.scrollLeft = left; if (open !== undefined) x.open = open; });
  if (el === app) fitSides();
  if (p.after) p.after();
  if (key) { const to = same()[nth] || same()[0]; if (to) to.focus({ preventScroll: true }); }
}
function paint() {
  const ball = $(".floor-ball", app), was = ball && ball.style.cssText, at = down();
  fill(app, page);
  if (down() !== at) jumpTo(at);   // Safari lays out the top of a game's page last, and until then the page can be too short to stay put
  return was;
}
// Draws the page again after its state changed. how: "glide" moves table rows to their new places, "roll" rolls
// the ball on a court or a field from where it was, "fade" fades, and nothing at all just redraws (live scores).
function redraw(how = "") {
  if (!page) return Promise.resolve();
  root.classList.add("still");   // a chart's points move from where they were, but not when its page opens (plot.js)
  if (how === "glide" || how === "fade") {
    if (how === "glide") nameRows();
    return swap(() => { paint(); showTab(); if (how === "glide") nameRows(); }).then(clearNames);
  }
  const was = paint(), ball = $$(".floor-ball, .floor-shadow", app);
  if (how === "roll" && was && ball.length && !calm.matches) {
    const to = ball[0].style.cssText;
    ball.forEach((x) => { x.style.cssText = `${was};transition:none`; });
    void ball[0].offsetWidth;                                                // the browser takes the old spot first
    ball.forEach((x) => { x.style.cssText = to; });
  }
  return Promise.resolve();
}
// the big tabs scroll sideways: start on the current one, with the ones before it off to the left
function showTab(jump) {
  $$(".tabs > div", app).forEach((t) => {
    const on = $(".on", t); if (!on || t.scrollWidth <= t.clientWidth) return;
    const pad = parseFloat(getComputedStyle(t).paddingLeft), left = on.offsetLeft - pad, right = left + on.offsetWidth + 2 * pad;
    if (jump || left < t.scrollLeft || right > t.scrollLeft + t.clientWidth) t.scrollTo({ left, behavior: jump || calm.matches ? "auto" : "smooth" });
  });
}
function choose(key, value) {
  const f = page && page.set && page.set[key]; if (!f) return;
  const how = f(value);
  if (how === false) return;
  // a new tab, or a table in a new order, starts at its top with the tabs still in view
  if ((how === "fade" || how === "glide") && $(".tabs", app)) { const top = $(".top").offsetHeight; if (down() > top) jumpTo(top); }
  redraw(how === "stay" ? "glide" : how);   // stay: a table with others around it sorts where it is
}
function chosen(el, value) {
  if (!el) return;
  if (app.contains(el)) choose(el.dataset.set, value);
  else if (side && side.el.contains(el)) { side.page.set[el.dataset.set](value); drawSide(); midTab(); side.el.scrollTop = 0; }
}
document.addEventListener("click", (e) => { const b = e.target.closest("button[data-set]"); chosen(b, b && b.dataset.v); });
document.addEventListener("change", (e) => { const s = e.target.closest("select[data-set]"); chosen(s, s && s.value); });

// ---------------------------------------------------------------- the router
// home, and any other page outside the leagues' folders, is in SITE.outside: its address, then its name
const parts = (path) => (path in SITE.outside ? [SITE.outside[path]] : path.startsWith(BASE) ? path.slice(BASE.length).split("/").filter(Boolean).map(decodeURIComponent) : ["missing"]);
// an address outside the leagues' folders that nothing is at
const missing = () => ({ title: "No page here", html: () => `<div class="nowhere"><p aria-hidden="true">4${art("ball")}4</p><h1>No page here</h1><a class="then" href="/">Home${ICON.right}</a></div>` });
const inApp = (path) => path in SITE.outside || (path.startsWith(BASE) && (parts(path)[0] || "ratings") in SITE.routes);
// the entry the reader is on keeps their place in the page for the back button
const stay = () => { try { history.replaceState({ ...(history.state || {}), y: down() }, ""); } catch (e) { /* ignore */ } };
async function route(back = false) {
  const me = ++turn, [name = "ratings", ...args] = parts(location.pathname);
  if (name !== "missing" && !(name in SITE.routes)) { location.replace(BASE); return; }   // no page has this name: show the league's front page
  if (location.pathname.startsWith(BASE)) try { localStorage.setItem("league", LEAGUE); } catch (e) { /* storage blocked */ }   // home opens in the last one
  const fresh = SITE.fresh ? SITE.fresh() : null;
  const renewed = page && await fresh;   // the first page has nothing older to replace, so it doesn't wait for the check
  if (page && page.leave) { page.leave(); page.leave = null; }
  const section = SITE.section[name] || name;
  roll(section);
  const slow = setTimeout(() => root.classList.add("busy"), 250);   // the ball spins while a page loads
  if (!page) { flank(name); app.innerHTML = blank(name); }
  app.setAttribute("aria-busy", "true");
  let next;
  try {
    next = await (SITE.routes[name] || missing)(args, new URLSearchParams(location.search));
  } catch (e) {
    console.error(e);
    next = failed(name);
  }
  clearTimeout(slow);
  if (me !== turn) { if (next && next.leave) next.leave(); return; }   // the reader has moved on
  root.classList.remove("busy"); app.removeAttribute("aria-busy");
  const first = !page, from = here;
  here = location.pathname + location.search;
  page = next; app.dataset.view = name;
  document.title = (name === "home" ? [SITE.site, SITE.titles.home] : [page.title || SITE.titles[name], location.pathname.startsWith(BASE) ? SITE.name : "", SITE.site]).filter(Boolean).join(" · ");
  const draw = () => {
    root.classList.remove("still"); flank(name); if (renewed && side) loadSide();
    paint(); showTab(true); jumpTo((back && history.state && history.state.y) || 0);
    if (!first && from !== here) land(back && $$("a[href]", app).find((a) => a.getAttribute("href") === from));
  };
  if (first) draw(); else await swap(draw);
  clearNames();
}
// The keyboard and a screen reader follow the reader to the top of a new page, or back to the link they left by.
function land(link) {
  const to = link || $("h1", app) || app;
  if (!link) to.tabIndex = -1;
  to.focus({ preventScroll: true });
}
// a tab that comes back to the front shows what's new since it was last seen
document.addEventListener("visibilitychange", async () => {
  if (document.hidden || !page || !SITE.fresh || !(await SITE.fresh())) return;
  stay();
  route(true);
});
// opens another page here. from: the list it was opened from (see flank)
function open(url, replace = false, from = "") {
  if (page) asked[app.dataset.view] = location.search;
  if (replace) history.replaceState(null, "", url); else { stay(); history.pushState(from ? { from } : null, "", url); }
  return route();
}
// Keeps a page's choices in its address, so a reload, the back button, and a shared link all come back to them. The usual
// choice for each is left out, as "" or false.
function keep(choices) {
  const q = String(new URLSearchParams(Object.entries(choices).filter(([, v]) => v || v === 0).map(([k, v]) => [k, v === true ? "1" : v])));
  history.replaceState(history.state, "", location.pathname + (q ? `?${q}` : ""));
  if (side) markSide(false);
}
if ("scrollRestoration" in history) history.scrollRestoration = "manual";
addEventListener("popstate", () => route(true));
document.addEventListener("click", (e) => {
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const row = e.target.closest("tr.go"), a = e.target.closest("a[href]") || (row && !e.target.closest("button, select") && document.getSelection().type !== "Range" && $("a[href]", row));   // selecting a row's text doesn't open it
  if (!a || (a.target && a.target !== "_self") || a.hasAttribute("download")) return;
  const u = new URL(a.href, location.href);
  if (u.origin !== location.origin || !inApp(u.pathname)) { stay(); if (row && !e.target.closest("a")) location.href = a.href; return; }
  e.preventDefault();
  shut();
  if (u.pathname + u.search === location.pathname + location.search) { if (a.closest("#nav")) (pane || window).scrollTo({ top: 0, behavior: calm.matches ? "auto" : "smooth" }); return; }   // the page you're on, tapped in the menu: back to its top
  open(u.pathname + u.search, false, !(app.contains(a) || a.closest("#side")) ? "" : side ? side.name : app.dataset.view);
});

// ---------------------------------------------------------------- the ball on the menu
let at = null, spin = 0;
function roll(section, jump = false) {
  const more = SITE.more.some(([k]) => k === section), el = $(`#nav [data-route="${more ? "more" : section}"]`), ball = $("#nav .ball");
  $$("#nav [data-route]").forEach((a) => { a.classList.toggle("on", a === el); if (a === el) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  ball.style.opacity = el ? 1 : 0;
  if (!el) return;
  const x = el.offsetLeft + el.offsetWidth / 2, art = $("svg", ball);
  jump = jump || at === null;
  if (jump) spin = 0; else spin += SITE.round ? ((x - at) / 10) * 57.3 : 360 * Math.sign(x - at);   // a round ball turns by the distance it rolls
  if (jump) ball.style.transition = art.style.transition = "none";
  ball.style.transform = `translateX(${x}px)`; art.style.transform = `rotate(${spin}deg)`;
  at = x;
  if (jump) { void ball.offsetWidth; ball.style.transition = art.style.transition = ""; }
}

// ---------------------------------------------------------------- menus
let menu = null;   // the open one: { el, btn }
function shut(focus = false) {
  if (!menu) return;
  menu.el.remove(); menu.btn.setAttribute("aria-expanded", "false");
  if (focus) menu.btn.focus();
  menu = null;
}
function drop(btn, html, cls = "") {
  const same = menu && menu.btn === btn;
  shut(); if (same) return;
  const el = document.createElement("div"), r = btn.getBoundingClientRect(), on = btn.closest("#pane") || document.body;
  el.className = `pop ${cls}`;
  el.innerHTML = html;
  on.append(el);
  el.style.setProperty("--x", `${Math.max(8, Math.min(r.left - 14, innerWidth - el.offsetWidth - 8))}px`);
  el.style.setProperty("--y", `${r.bottom + down()}px`);
  btn.setAttribute("aria-expanded", "true");
  menu = { el, btn };
  if (btn.matches(":focus-visible")) { const a = $("a, button", el); if (a) a.focus(); }
}
document.addEventListener("click", (e) => { if (menu && !menu.el.contains(e.target) && !menu.btn.contains(e.target)) shut(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") shut(true); });
// the other leagues, opened at the same section when they have it
function leagueMenu(btn) {
  const sec = parts(location.pathname)[0], keep = SITE.common.includes(sec) ? `${sec}/` : "";
  drop(btn, SITE.leagues.map(([k, name]) => `<a href="/${k}/${keep}"${k === LEAGUE ? ` class="on" aria-current="true"` : ""}>${esc(name)}</a>`).join(""));
}
const themeNow = () => root.dataset.theme || "auto";
async function moreMenu(btn) {
  const meta = await get("meta.json", true);
  drop(btn, `<nav aria-label="More">${SITE.more.map(([k, l]) => `<a href="${href(k)}"${k === parts(location.pathname)[0] ? ` class="on" aria-current="page"` : ""}>${esc(l)}</a>`).join("")}</nav>
    ${THEMES ? `<div class="set"><span>Theme</span>${words("theme", [["auto", "Auto"], ["light", "Light"], ["dark", "Dark"]], themeNow())}</div>` : ""}
    <p>${meta && meta.updated ? `Updated ${esc(etTime(meta.updated))}` : ""}<span>${SITE.links.map(([l, u]) => `<a href="${esc(u)}">${esc(l)}</a>`).join("")}</span></p>`, "more");
}
function setTheme(t) {
  if (t === "auto") delete root.dataset.theme; else root.dataset.theme = t;
  try { if (t === "auto") localStorage.removeItem(SITE.themeKey); else localStorage.setItem(SITE.themeKey, t); } catch (e) { /* storage blocked */ }
  if (menu) $$("[data-set=theme]", menu.el).forEach((b) => { const on = b.dataset.v === t; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
  bars(); drawSide(); redraw("fade");
}
// the browser's own bars take the page's color
function bars() {
  $$('meta[name="theme-color"]').forEach((m) => (m.content = isDark() ? "#000000" : "#ffffff"));
}
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { bars(); drawSide(); redraw(); });
document.addEventListener("click", (e) => { const b = e.target.closest(".pop [data-set=theme]"); if (b) setTheme(b.dataset.v); });

// ---------------------------------------------------------------- what a number means
// A column, a strip, or a stat with a data-tip explains itself: under a mouse, on a tap, or when a keyboard gets to it.
let finger = false, over = null, hush = 0;
const tipped = (e) => (e.target.closest ? e.target.closest("[data-tip]") : null);
document.addEventListener("pointerdown", (e) => { finger = e.pointerType !== "mouse"; clearTimeout(hush); hideTip(); }, true);
document.addEventListener("pointermove", (e) => {
  if (e.pointerType !== "mouse") return;
  const el = tipped(e);
  if (el) showTip(esc(el.dataset.tip), e); else if (over) hideTip();
  over = el;
});
document.addEventListener("click", (e) => {   // before the tap sorts a table and takes the header it was on away
  const el = finger && e.isTrusted && tipped(e);
  if (el) { showTip(esc(el.dataset.tip), { clientX: e.clientX, clientY: e.clientY, pointerType: "touch" }); hush = setTimeout(hideTip, 5000); }
}, true);
document.addEventListener("focusin", (e) => { const el = tipped(e), r = el && el.getBoundingClientRect(); if (el && e.target.matches(":focus-visible")) showTip(esc(el.dataset.tip), { clientX: r.left, clientY: r.bottom }); });
document.addEventListener("focusout", (e) => { if (tipped(e)) hideTip(); });
document.addEventListener("scroll", hideTip, { capture: true, passive: true });
// A chart that follows a mouse or a finger. move(e) puts the marker on a spot and shows its tip. Both go when a mouse
// leaves. A finger covers them, so they stay when it lifts, until the next touch or a scroll.
function follow(hit, marker, move) {
  const out = () => { marker.setAttribute("visibility", "hidden"); hideTip(); };
  for (const k of ["pointermove", "pointerdown"]) hit.addEventListener(k, move);
  hit.addEventListener("pointercancel", out);
  hit.addEventListener("pointerleave", (e) => {
    if (e.pointerType === "mouse") return out();
    for (const k of ["pointerdown", "scroll"]) document.addEventListener(k, out, { capture: true, once: true, passive: true });
  });
}

// ---------------------------------------------------------------- search
// Opens on the / key, or the button in the top bar. With a function, it lists teams only and hands that function the
// name of the one picked (Matchups).
function find(then) {
  const choose = typeof then === "function" ? then : null;
  shut();
  let d = $("#find");
  if (!d) {
    d = document.createElement("dialog"); d.id = "find"; d.className = "find"; document.body.append(d);
    d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
  }
  d.innerHTML = `<form method="dialog"><input type="search" role="combobox" aria-expanded="true" aria-controls="found" aria-autocomplete="list" enterkeyhint="go" placeholder="${choose ? "Team" : "Team or player"}" autocomplete="off" autocorrect="off" spellcheck="false" aria-label="${choose ? "Pick a team" : "Search teams and players"}">
    <button type="button" class="icon" aria-label="Close">${ICON.close}</button></form><div class="found" id="found" role="listbox" aria-label="Results"></div>`;
  const input = $("input", d), out = $(".found", d), all = {};   // all: teams, then players, whose file is a lot bigger
  let on = -1, shown = [], down = false;   // down: a list that couldn't be reached
  const flat = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();   // Doncic finds Dončić
  const mark = (i) => {
    on = i;
    $$("a", out).forEach((x, j) => { x.classList.toggle("on", j === on); x.setAttribute("aria-selected", j === on); });
    if (on < 0) input.removeAttribute("aria-activedescendant"); else input.setAttribute("aria-activedescendant", `found-${on}`);
  };
  const draw = () => {
    const { teams = [], players = [] } = all, q = flat(input.value.trim()), hit = (x) => flat(x.name).includes(q) || (x.also && flat(x.also).includes(q));
    const starts = (x) => (flat(x.name).startsWith(q) || flat(x.name).includes(" " + q) ? 0 : 1);
    const top = (list, n) => list.filter(hit).sort((a, b) => starts(a) - starts(b)).slice(0, n);
    const xs = choose ? (q ? top(teams, 40) : teams.slice(0, 40)) : q ? [...top(teams, 6), ...top(players, 14)] : teams.slice(0, 12);
    shown = xs;
    out.innerHTML = xs.map((x, i) => `<a href="${esc(x.href)}" id="found-${i}" role="option" tabindex="-1">${logo(x.team)}<b>${esc(curly(x.name))}</b><small>${esc(curly(x.note))}</small></a>`).join("")
      || (all.teams && (choose || all.players) ? `<p class="none">Nothing by that name.</p>` : down ? `<p class="none">Search didn’t load.</p>` : q ? `<p class="none">Loading players</p>` : "");
    mark(q && xs.length ? 0 : -1);   // return opens the best match
  };
  const step = (by) => { const xs = $$("a", out); if (!xs.length) return; mark(on < 0 ? (by > 0 ? 0 : xs.length - 1) : (on + by + xs.length) % xs.length); xs[on].scrollIntoView({ block: "nearest" }); };
  input.addEventListener("input", draw);
  input.addEventListener("keydown", (e) => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); step(e.key === "ArrowDown" ? 1 : -1); } });
  $("form", d).addEventListener("submit", (e) => { e.preventDefault(); const a = $("a.on", out); if (a) a.click(); });
  out.addEventListener("click", (e) => {
    const a = e.target.closest("a"); if (!a) return;
    if (choose) { e.preventDefault(); choose(shown[$$("a", out).indexOf(a)].name); }
    d.close();
  });
  $(".icon", d).addEventListener("click", () => d.close());
  d.showModal(); input.focus();
  for (const [k, list] of Object.entries(SITE.search())) list.then((xs) => { all[k] = xs; draw(); }, () => { down = true; draw(); });
}
document.addEventListener("keydown", (e) => {
  const typing = /^(INPUT|SELECT|TEXTAREA)$/.test((e.target.tagName || ""));
  if (((e.metaKey || e.ctrlKey) && e.key === "k") || (e.key === "/" && !typing)) { e.preventDefault(); find(); }
});

// ---------------------------------------------------------------- start
// The top bar and the menu are in the page as built (site.py), so they show before any of this has loaded.
function frame() {
  if (navigator.standalone || ("standalone" in navigator && matchMedia("(display-mode: standalone)").matches)) {   // an iPhone, from the Home Screen
    const top = $(".top"), nav = $("#nav"), side = matchMedia("(width >= 900px) or ((width >= 640px) and (height < 480px))");   // where the menu is in the top bar (style.css)
    const dock = () => { if (side.matches) $(".home", top).after(nav); else document.body.append(nav); };
    pane = document.createElement("div"); pane.id = "pane"; top.before(pane); pane.append(top, app);
    dock(); side.addEventListener("change", dock);
  }
  $(".skip").addEventListener("click", (e) => { e.preventDefault(); land(); });
  $(".league").addEventListener("click", (e) => leagueMenu(e.currentTarget));
  $("[data-route=more]").addEventListener("click", (e) => moreMenu(e.currentTarget));
  $(".search").addEventListener("click", () => find());
}
// Safari runs the page under an iPhone's camera when it's on its side, so the margins have to clear it (.bleed in
// style.css). Other browsers keep the page clear by themselves, and it's narrower than the screen.
const bleed = () => root.classList.toggle("bleed", root.clientWidth >= Math.max(screen.width, screen.height));
async function start(site) {
  SITE = site;
  SITE.name = named(LEAGUE);
  bars(); bleed(); frame();
  // iPhone Safari zooms in when a reader taps a box or menu with type under 16px, and stays zoomed. A maximum scale
  // stops that zoom, and Safari still lets readers pinch to zoom.
  const vp = $('meta[name="viewport"]'), apple = /iP(hone|od|ad)/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
  if (vp && apple) vp.content += ", maximum-scale=1";
  // links from before the sites had a page per view put it after a #
  if (location.hash.startsWith("#/")) {
    const [p, q] = location.hash.slice(2).split("?");
    history.replaceState(null, "", href(...p.split("/").filter(Boolean)) + (q ? `?${q}` : ""));
  }
  const shape = () => `${innerWidth} ${innerWidth >= 640 && innerHeight < 480}`;   // what the layouts in style.css go by
  let was = shape(), timer = 0;
  addEventListener("resize", () => {   // a turned phone or a dragged window gets a new layout
    clearTimeout(timer);
    timer = setTimeout(() => { if (shape() === was) return; was = shape(); bleed(); shut(); flank(app.dataset.view); redraw(); const on = $("#nav .on"); if (on) { at = null; roll(on.dataset.route, true); } }, 80);
  });
  if (document.fonts) document.fonts.ready.then(() => { const on = $("#nav .on"); if (on) { at = null; roll(on.dataset.route, true); } fitSides(); if (page && page.after) page.after(); });
  await route(true);
  // the other pages' code, and what the More menu says, so the next tap doesn't wait
  const rest = () => { for (const r of Object.values(SITE.routes)) r.load().catch(() => {}); get("meta.json", true); };
  if (window.requestIdleCallback) requestIdleCallback(rest); else setTimeout(rest, 300);
}

export { start, open, keep, maybe, newest, find, follow, redraw, drawSide, isHere, showing, named, room, wide, roomy, calm };
