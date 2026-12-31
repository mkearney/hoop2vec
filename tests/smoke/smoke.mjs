// Browser smoke test: serves docs/ the way GitHub Pages does (docs/404.html for any missing path) and opens every page of
// every league in Chromium, on a phone held upright and on its side, on a computer, and on a small laptop. Both sites
// share this file (scripts/share_ui.py).
//
//   node tests/smoke/smoke.mjs [docs-dir] [which]
//
// docs/ needs the published data first (scripts/site_data.sh pull) and the page shells (python -m <pkg> site). which is a
// pattern that picks checks by name, to run a few again: "nba (team|player)".
//
// A page fails if it throws, if its data doesn't load, if anything hangs off the screen or gets cut off, or if the thing
// it's for is missing (an empty table, a live game without a score). Each league also gets a layout-shift pass, on a
// computer and a phone, that fails if its CLS goes over 0.1. Requests to other hosts (analytics, logos) are blocked, and
// the live games' feed is answered from recorded ones, so the test needs no network.
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { readFile, readdir, stat } from "node:fs/promises";
import { extname, join, normalize, resolve } from "node:path";

const { chromium } = createRequire(import.meta.url)("playwright"); // require() also honors NODE_PATH
const ROOT = resolve(process.argv[2] || "docs"), WHICH = process.argv[3] ? new RegExp(process.argv[3]) : null;
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".woff2": "font/woff2",
  ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml", ".txt": "text/plain", ".xml": "application/xml" };

const server = createServer(async (req, res) => {
  let p = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname)).replace(/^(\.\.[/\\])+/, "");
  let f = join(ROOT, p);
  try {
    if ((await stat(f)).isDirectory()) f = join(f, "index.html");
    const body = await readFile(f);
    res.writeHead(200, { "content-type": TYPES[extname(f)] || "application/octet-stream" }); res.end(body);
  } catch {
    let page = "not found";
    try { page = await readFile(join(ROOT, "404.html")); } catch { /* no fallback page */ }
    res.writeHead(404, { "content-type": "text/html" }); res.end(page);
  }
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}`;

const json = async (...path) => JSON.parse(await readFile(join(ROOT, ...path), "utf8")), maybe = (...path) => json(...path).catch(() => null);
const there = (...path) => stat(join(ROOT, ...path)).then(() => true, () => false);
const recorded = async (name) => { try { return JSON.parse(await readFile(new URL(`fixtures/${name}.json`, import.meta.url), "utf8")); } catch { return null; } };
const leagues = [];
for (const d of await readdir(ROOT)) if (await there(d, "data", "ratings.json")) leagues.push(d);
if (!leagues.length) { console.error(`no league data under ${ROOT}: run scripts/site_data.sh pull first`); process.exit(1); }

// ---------------------------------------------------------------- the checks, a few at a time
const failures = [], jobs = [];
let checked = 0;
function report(label, errors) {
  checked++;
  if (errors.length) failures.push(`${label}: ${errors.join("; ")}`);
  console.log(`${errors.length ? "FAIL" : "ok  "} ${label}`);
}
// Letters rounded to whole pixels, the way some computers draw them. It's when names are hardest to fit.
const browser = await chromium.launch({ args: ["--font-render-hinting=full"] }), UPRIGHT = { width: 390, height: 844 }, SIDEWAYS = { width: 852, height: 393 };
const COMPUTER = { width: 1440, height: 900 }, LAPTOP = { width: 1024, height: 768 };
// opens path on a phone and runs check(page). feed: answers the live game feed. scores: answers the scoreboard. now: the
// time it is, as the page sees it. bets: answers the record of bets. players: answers the list of players. home: opened from an
// iPhone's Home Screen.
function visit(label, path, check, { feed, scores, now, bets, players, home, js = true } = {}) {
  if (WHICH && !WHICH.test(label)) return;
  jobs.push(async () => {
    // Eastern time, like the schedule. The Games page keeps last night's results up until 4 a.m., so in UTC it can open on
    // them while tonight's first games are on.
    const ctx = await browser.newContext({ viewport: UPRIGHT, javaScriptEnabled: js, timezoneId: "America/New_York" }), page = await ctx.newPage(), errors = [];
    page.on("pageerror", (e) => errors.push(`uncaught: ${e.message}`));
    page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource|ERR_|net::/.test(m.text())) errors.push(`console: ${m.text()}`); });
    await page.route((u) => !u.href.startsWith(base), (r) => r.abort());   // routes added later take precedence
    const answer = (where, body) => page.route(where, (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify(body) }));
    if (feed) await answer(/site\.api\.espn\.com\/.*\/summary/, feed);
    if (scores) await answer(/site\.api\.espn\.com\/.*\/scoreboard/, scores);
    if (now) await page.clock.setFixedTime(now);
    if (home) await page.addInitScript(() => Object.defineProperty(navigator, "standalone", { value: true }));
    if (bets) await answer(/\/bets\.json$/, bets);
    if (players) await answer(/\/data\/players\.json$/, players);
    try {
      await page.goto(base + path, { waitUntil: "load", timeout: 30000 });
      await check(page);
    } catch (e) {
      errors.push(e.message.split("\n")[0]);
    }
    report(label, errors);
    await ctx.close();
  });
}
async function drawn(page, view) {
  await page.waitForFunction((v) => document.querySelector("#app").dataset.view === v && !document.documentElement.classList.contains("busy"), view, { timeout: 30000 });
  if (await page.locator('#app [data-set="again"]').count()) throw new Error("the page says it didn't load");
  if (!(await page.locator("#app h1").first().textContent({ timeout: 10000 })).trim()) throw new Error("no heading");
}
// the page is drawn, and it fits a phone both ways, a computer, and a small laptop
async function whole(page, view) {
  await drawn(page, view);
  await fits(page, "upright");
  // The margins an iPhone's camera needs in Safari, which this browser can't report. A phone has them by the time it
  // tells the page it turned, so they're set first: the page fits its names to the room it has at that moment.
  await page.evaluate(() => document.documentElement.style.setProperty("--clear", "59px"));
  await page.setViewportSize(SIDEWAYS);
  await page.waitForTimeout(300);
  await fits(page, "sideways");
  await page.setViewportSize(COMPUTER);
  await page.evaluate(() => document.documentElement.style.removeProperty("--clear"));
  await page.waitForTimeout(300);
  await fits(page, "a computer");
  await page.setViewportSize(LAPTOP);
  await page.waitForTimeout(300);
  await fits(page, "a small laptop");
  await page.setViewportSize(COMPUTER);
  await page.waitForTimeout(300);
  if (view === "games") await addsUp(page);
  const tie = await page.evaluate(() => {
    const cells = [...document.querySelectorAll("#app .tape > *")], best = (c) => c.classList.contains("up");
    const i = cells.findIndex((c, n) => n % 3 === 0 && c.textContent === cells[n + 2].textContent && (best(c) || best(cells[n + 2])));
    return i < 0 ? "" : cells[i + 1].textContent;
  });
  if (tie) throw new Error(`${tie} reads the same for both teams, but one is marked as better`);
}
// An iPhone shrinks the whole page when anything hangs off its side, even something the page cuts off. A colored number has
// to stay on its color. And a list is a plain table: no colored numbers in it, lines that start and end at the page's
// margins, and room for every number.
async function fits(page, way) {
  await page.waitForFunction(() => !document.getAnimations().some((a) => a.playState === "running"));   // slabs grow in
  const bad = await page.evaluate(() => {
    const inBox = (el) => { for (let p = el.parentElement; p && p.id !== "app"; p = p.parentElement) if (getComputedStyle(p).overflowX !== "visible") return true; return false; };
    const name = (el) => `${el.tagName.toLowerCase()}.${el.getAttribute("class") || ""} "${(el.textContent || "").trim().slice(0, 24)}"`;
    const off = [...document.querySelectorAll("#app *")].find((el) => { const b = el.getBoundingClientRect(); return b.width && (b.right > innerWidth + 1 || b.left < -1) && !inBox(el); });
    if (off) return `${name(off)} hangs off the side`;
    const root = document.documentElement;
    if (root.scrollWidth > root.clientWidth) return `the page is ${root.scrollWidth} wide on a screen of ${root.clientWidth}`;
    const cut = [...document.querySelectorAll("#app :is(.lead, .versus, .tbl) .nm, #app .tbl .l small:not(.in .under)")].find((el) => el.scrollWidth > el.clientWidth + 1);
    if (cut) return `${name(cut)} is cut off`;
    const tiny = [...document.querySelectorAll("#app :is(.lead, .versus) .nm")].find((el) => parseFloat(getComputedStyle(el).fontSize) < 13);
    if (tiny) return `${name(tiny)} is only ${getComputedStyle(tiny).fontSize} tall`;
    const out = [...document.querySelectorAll("#app .slab:not(.off)")].filter((el) => el.checkVisibility()).find((el) => {   // not in a closed fold
      const r = document.createRange(); r.selectNodeContents(el);
      const t = r.getBoundingClientRect(), b = el.getBoundingClientRect();
      return b.width && (t.left < b.left + 4 || t.right > b.right - 4);
    });
    if (out) return `${name(out)} doesn't fit its color`;
    const loud = document.querySelector("#app table .slab");
    if (loud) return `${name(loud)} is a colored number in a list`;
    const pad = parseFloat(getComputedStyle(root).getPropertyValue("--pad")), shown = (q) => [...document.querySelectorAll(q)].filter((el) => el.checkVisibility());
    const past = shown("#app :is(.wt, .slide, .tbl)").find((el) => { const b = el.getBoundingClientRect(); return !el.parentElement.closest(".wt, .slide") && (b.left < pad - 1 || b.right > root.clientWidth - pad + 1); });
    if (past) return `${name(past)} runs past the margins`;
    const tight = shown("#app .gt :is(.v, .made, .part, .time)").find((el) => {
      const seen = [...el.childNodes].filter((n) => !(n.classList && n.classList.contains("sr"))), r = document.createRange(); if (!seen.length) return false;
      r.setStartBefore(seen[0]); r.setEndAfter(seen[seen.length - 1]); return r.getBoundingClientRect().width > el.clientWidth + 1;
    });
    return tight ? `${name(tight)} is wider than its column` : "";
  });
  if (bad) throw new Error(`${way}: ${bad}`);
  const ragged = await page.evaluate(uneven);
  if (ragged) throw new Error(`${way}: ${ragged}`);
}
// Numbers in a column line up, because a digit is as wide as any other, bold or not. This looks at digits 100 pixels tall,
// since this browser rounds each letter to a whole pixel.
function uneven() {
  const shown = (q) => [...document.querySelectorAll(`#app ${q}`)].filter((el) => el.checkVisibility()), probe = document.body.appendChild(document.createElement("span")), known = new Map();
  probe.style.cssText = "position: absolute; font-size: 100px;";
  const wide = (x) => { probe.textContent = x; return probe.getBoundingClientRect().width; };
  const digit = ({ fontWeight, fontStretch, fontVariantNumeric }) => {
    const key = `${fontWeight} ${fontStretch} ${fontVariantNumeric}`;
    if (!known.has(key)) { Object.assign(probe.style, { fontWeight, fontStretch, fontVariantNumeric }); known.set(key, Math.abs(wide("1") - wide("0")) > 1 ? NaN : wide("0")); }
    return known.get(key);
  };
  const columns = [".tape > :nth-child(3n + 1):not(.say)", ".tape > :nth-child(3n):not(.say)", ".versus .pts", ".versus .slab", ".seeds small", ".then-it", "summary .chg"].map(shown);
  for (const table of shown(":is(.tbl, .lines)")) {
    const cols = [];
    for (const row of [...table.rows].slice(0, 60)) [...row.cells].forEach((c, i) => { if (c.matches("td:not(.time, [colspan])")) (cols[i] ||= []).push(...(c.matches(".l") ? c.querySelectorAll(".pts, .ledger .who b") : [c])); });
    columns.push(...cols);
  }
  const name = (el) => `${el.className || el.tagName.toLowerCase()} "${el.textContent.trim().slice(0, 14)}"`;
  let off = "";
  for (const column of columns.filter(Boolean)) {
    const first = new Map();   // by size, since a note beside a number is smaller
    for (const el of column) for (const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); w.nextNode();) {
      const at = w.currentNode.parentElement; if (!/\d/.test(w.currentNode.data) || at.closest(".sr, .clock")) continue;
      const style = getComputedStyle(at), d = digit(style);
      if (!first.has(style.fontSize)) first.set(style.fontSize, [d, el]);
      const [was, other] = first.get(style.fontSize);
      if (Number.isNaN(d)) off ||= `${name(el)} has a 1 narrower than its other digits`;
      else if (Math.abs(d - was) > 1) off ||= `the digits in ${name(el)} aren't as wide as in ${name(other)}`;
    }
  }
  probe.remove();
  return off;
}
// A computer shows what each part of a forecast is worth. Together they come to the spread beside them, for the team in bold.
async function addsUp(page) {
  const off = await page.evaluate(() => {
    const value = (el) => parseFloat(el.textContent.replace("−", "-"));
    return [...document.querySelectorAll(".big tr.pre")].map((tr) => {
      const parts = [...tr.querySelectorAll("td.part")].map((x) => x.textContent), ours = tr.querySelector("td.main"), team = tr.querySelector(".fav .nm");
      const sum = parts.reduce((t, x) => { const [who, by] = x.split(" "); return t + (by ? (who === team.dataset.abbr ? 1 : -1) * parseFloat(by) : 0); }, 0);
      return { row: tr.textContent, parts: parts.length, gap: Math.abs(sum + value(ours)) };
    }).find((x) => x.parts && x.gap > 0.01);
  });
  if (off) throw new Error(`the parts are ${off.gap.toFixed(1)} off the spread in "${off.row}"`);
}
async function least(page, n, what, sel) {
  const got = await page.locator(sel).count();
  if (got < n) throw new Error(`${got} ${what}, not ${n}`);
}
// presses one of a page's own buttons, and waits for the page to show it
async function pick(page, key, value) {
  const button = `[data-set="${key}"][data-v="${value}"]`;
  await page.click(button);
  await page.waitForSelector(`${button}.on`);
}
const longest = (xs, k) => xs.reduce((a, x) => (x[k].length > a[k].length ? x : a));

// ---------------------------------------------------------------- outside the leagues
const top5 = async (page) => {
  await least(page, 5 * leagues.length, "teams in the top fives", ".five tbody tr[data-row]");
};
visit("home", "/", async (page) => { await whole(page, "home"); await top5(page); });
visit("no page here", "/nothing/here/", async (page) => {
  await whole(page, "missing");
  await page.locator("#app a").click();
  await drawn(page, "home");
});
const BETS = await recorded("bets");
if (BETS) visit("simulated bets", "/bets/", async (page) => {
  await whole(page, "bets");
  await least(page, 2, "running totals", ".run-now");
  await least(page, BETS.open.length + Math.min(BETS.settled.length, 25), "bets", ".slips tr:not(.cols)");
  await page.locator(".fold summary").first().click();   // how it works
  await page.waitForSelector(".fold[open] p");
  await fits(page, "a fold");
}, { bets: BETS });

// ---------------------------------------------------------------- every league
// Pages every league has, then the ones only some have, each with a file that's there when a league has it
const VIEWS = [["ratings"], ["players"], ["games"], ["matchup"], ["record"], ["styles"], ["method"], ["playoffs", "data/playoffs.json"], ["prospects", "data/prospects.json"],
  ["compare", "data/compare.json"], ["bracket", "data/bracket.json"], ["epa", "epa/index.html"]];
const TABLES = new Set(["ratings", "players", "playoffs", "prospects", "compare", "epa"]);
// what a recorded game's page says while it's on: its clock, and how many periods or drives it has
const LIVE = { nba: [/3rd quarter/i, 3], mens: [/2nd half/i, 2], nfl: [/3rd/i, 5], cfb: [/3rd/i, 5] };

for (const lg of leagues) {
  const { teams } = await json(lg, "data", "ratings.json"), at = (view) => (view === "ratings" ? `/${lg}/` : `/${lg}/${view}/`), slugOf = (name) => (teams.find((t) => t.team === name) || {}).slug;
  for (const [view, needs] of VIEWS) {
    if (needs && !(await there(lg, needs))) continue;
    const data = needs ? await maybe(lg, needs) : null;
    visit(`${lg} ${view}`, at(view), async (page) => {
      await whole(page, view);
      if (TABLES.has(view)) await least(page, view === "ratings" ? Math.min(5, teams.length) : 1, "rows", ".wt .body tbody tr");
      if (view === "method") {   // every model has a card under one of the tabs
        const { models } = await json(lg, "data", "models.json"), tabs = await page.locator('[data-set="part"]').evaluateAll((xs) => xs.map((x) => x.dataset.v));
        let cards = 0;
        for (const v of tabs) { await pick(page, "part", v); cards += await page.locator(".model").count(); }
        if (cards !== models.length) throw new Error(`${cards} cards for ${models.length} models`);
      }
      if (view === "bracket" && data.pairs && data.upsets) {   // a higher level picks more upsets, and every version is a full bracket
        const upsets = async (level) => { await pick(page, "level", level); return page.locator(".ups tr.go").count(); };
        await pick(page, "view", "upsets");
        const calm = await upsets(0), wild = await upsets(4);
        if (!(wild > calm)) throw new Error(`the level doesn't change the picks (${calm} and ${wild} upsets)`);
        await page.selectOption('[data-set="version"]', "2");
        await least(page, 64, "teams in the bracket", ".bks tr.go");
        await pick(page, "view", "yours");   // a reader's own picks fill the bracket, and they're still there after a reload
        const line = page.locator("[data-line].go").first(), picked = () => page.locator('[data-line] [aria-pressed="true"]').count();
        if (await line.count()) {
          await line.click();
          if ((await picked()) !== 1) throw new Error("a tap doesn't pick a team");
        }
        await page.click('[data-set="rest"]'); await pick(page, "round", "all");
        await least(page, 64, "teams in your bracket", ".bks tr.go");
        if (data.public && Object.keys(data.results || {}).length < 63) await page.waitForFunction(() => /\d%/.test((document.querySelector('[data-part="chance"] .slab') || {}).textContent), null, { timeout: 30000 });   // and its chance to win a pool
        await page.reload(); await page.waitForSelector(".bks tr.go");
        await least(page, 64, "teams in your saved bracket", ".bks tr.go");
      }
    });
    if (view === "prospects") {   // the longest name still fits on its own page
      const who = longest(data.players, "name");
      visit(`${lg} prospect`, `/${lg}/prospects/?player=${who.pid || who.id}`, async (page) => {
        await page.waitForSelector(".lead", { timeout: 30000 });
        await whole(page, "prospects");
      });
    }
  }
  // a team and a player, the ones with the longest names. Most players have no file of their own: docs/404.html opens the app there.
  visit(`${lg} team`, `/${lg}/team/${longest(teams, "team").slug}/`, async (page) => {
    await whole(page, "team");
    for (const [what, sel] of [["ranks", ".strip"], ["players", ".wt .body tbody tr"], ["games", ".sched tbody tr"]]) await least(page, 1, what, sel);
  });
  const { players, ...list } = await json(lg, "data", "players.json"), p = longest(players.filter((x) => (x.pid || x.id) && slugOf(x.team)), "name");
  visit(`${lg} player`, `/${lg}/player/${slugOf(p.team)}/${p.pid || p.id}/`, async (page) => {
    await whole(page, "player");
    if (!/\d/.test(await page.locator(".lead .slab").first().innerText())) throw new Error("no number under the name");
  });
  // the list of players with every one of them hurt. Whoever gets hurt next, their name still fits beside the mark.
  if ("avail" in players[0]) visit(`${lg} players hurt`, at("players"), async (page) => {
    await whole(page, "players");
    await least(page, 1, "injury marks", ".wt .hurt");
  }, { players: { ...list, players: players.map((x) => ({ ...x, status: "Out (Knee)" })) } });
  // the top 25 fits on one phone screen; leagues without one, like any address in a league with no page, show their front page
  const t25 = await there(lg, "top25", "index.html");
  visit(`${lg} top 25`, `/${lg}/top25/`, async (page) => {
    if (!t25) { await page.waitForURL(base + at("ratings"), { timeout: 10000 }); await drawn(page, "ratings"); return; }
    await page.waitForSelector('#t25[data-view="top25"]', { timeout: 30000 });
    for (const [width, height] of [[375, 548], [390, 664], [430, 739]]) {
      await page.setViewportSize({ width, height });
      const [rows, wide, tall] = await page.evaluate(() => [document.querySelectorAll("#t25 li").length, document.documentElement.scrollWidth, document.documentElement.scrollHeight]);
      if (rows !== 25 || wide > width || tall > height) throw new Error(`${rows} rows, ${wide} by ${tall} on a screen of ${width} by ${height}`);
    }
  });
  // on a computer the lists of players and games stay open too, with the line for what's open marked
  visit(`${lg} open lists`, at("players"), async (page) => {
    await page.setViewportSize(COMPUTER);
    for (const list of ["players", "games"]) {
      if (list === "games") await page.goto(base + at("games"), { waitUntil: "load" });
      await drawn(page, list);
      const link = page.locator("#app tr.go .who[href]").nth(list === "games" ? 0 : 2);
      if (!(await link.count())) continue;   // a day without games
      const to = await link.getAttribute("href");
      await link.click();
      const on = page.locator('#side tr [aria-current="page"]');
      await on.waitFor({ timeout: 10000 });
      if (await on.getAttribute("href") !== to) throw new Error(`the list of ${list} marks another one`);
      const cut = await page.evaluate(() => ([...document.querySelectorAll("#side .nm")].find((el) => el.scrollWidth > el.clientWidth + 1) || {}).textContent);
      if (cut) throw new Error(`${cut} is cut off in the list of ${list}`);
    }
  });
  // a link from before each page had its own address still opens that page
  const old = teams[0].slug;
  visit(`${lg} old link`, `/${lg}/#/team/${old}`, async (page) => {
    await drawn(page, "team");
    const u = new URL(page.url());
    if (u.pathname !== `/${lg}/team/${old}/` || u.hash) throw new Error(`landed on ${u.pathname}${u.hash}`);
  });
  // a tap on a team opens its page without a reload, and the back button returns to the list
  visit(`${lg} tap a team`, at("ratings"), async (page) => {
    await drawn(page, "ratings");
    await page.evaluate(() => { window.sameDoc = true; });
    await page.locator(".wt .body tbody tr a").first().click();
    await page.waitForURL((u) => u.pathname.startsWith(`/${lg}/team/`), { timeout: 10000 });
    await drawn(page, "team");
    await page.goBack();
    await drawn(page, "ratings");
    if (!(await page.evaluate(() => window.sameDoc))) throw new Error("the page reloaded");
    // on a computer the list stays open beside the team, and follows the reader from one to the next
    await page.setViewportSize(COMPUTER);
    await page.waitForTimeout(300);
    await page.locator("#app .wt .body tbody tr a").nth(2).click();
    for (const i of [2, 4]) {
      const row = page.locator("#side tbody tr").nth(i);
      if (i > 2) await row.locator("a").click();
      await row.locator('[aria-current="page"]').waitFor({ timeout: 10000 });
      await drawn(page, "team");
      if (new URL(page.url()).pathname !== await row.locator("a").getAttribute("href")) throw new Error("the list marks another team");
    }
    const cut = await page.evaluate(() => ([...document.querySelectorAll("#side .nm")].find((el) => el.scrollWidth > el.clientWidth + 1) || {}).textContent);
    if (cut) throw new Error(`${cut} is cut off in the open list`);
    if (!(await page.evaluate(() => window.sameDoc))) throw new Error("the page reloaded");
  });
  // Opened from an iPhone's Home Screen, the menu, the tabs, and the column names stay put while a long table scrolls, and the
  // table still grows if it has more rows. The page itself can't scroll there: that's when an iPhone lets go of them.
  visit(`${lg} from the Home Screen`, at("players"), async (page) => {
    await drawn(page, "players");
    const rows = ".wt .body tr[data-row]", before = await page.locator(rows).count(), more = await page.locator(".wt + .rest").count();
    const spots = (y) => page.evaluate((to) => {
      document.querySelector("#pane").scrollTo(0, to);
      return ["#nav", ".tabs", ".wt .head"].map((s) => Math.round(document.querySelector(s).getBoundingClientRect().top)).join(", ");
    }, y);
    const high = await spots(600), low = await spots(2500);
    if (high !== low) throw new Error(`the menu, tabs, and column names were at ${high}, then ${low}`);
    if (await page.evaluate(() => document.documentElement.scrollHeight > innerHeight)) throw new Error("the page scrolls too");
    if (more) await page.waitForFunction(([sel, n]) => document.querySelectorAll(sel).length > n, [rows, before], { timeout: 5000 });
  }, { home: true });
  // search finds a team by its city or full name, and a tap opens its page
  const best = teams[0];
  visit(`${lg} search`, at("method"), async (page) => {
    await drawn(page, "method");
    await page.click(".top .search");
    await page.fill(".find input", best.location || best.name || best.team);
    await page.locator(".found a", { hasText: best.team }).first().click();
    await drawn(page, "team");
    if (new URL(page.url()).pathname !== `/${lg}/team/${best.slug}/`) throw new Error(`landed on ${page.url()}`);
  });
  // what a search engine, or a reader without JavaScript, gets
  visit(`${lg} without JavaScript`, at("ratings"), async (page) => {
    await least(page, Math.min(5, teams.length), "teams", ".basic table tr:visible a");
    await least(page, 5, "links to other pages", "nav.basic a:visible");
  }, { js: false });
  // Every game on at once, with made-up scores, is the most a list has to fit. When a filter leaves live games out, the page
  // says how many, and a tap shows them.
  const { upcoming } = await json(lg, "data", "games.json"), idOf = (name) => { const t = teams.find((x) => x.team === name) || {}; return String(t.espn_id || t.id); };
  const on = upcoming.filter((g) => g.id && (g.start || g.date)), most = ["nfl", "cfb"].includes(lg) ? 48 : 128;
  const events = on.map((g, i) => {
    const [away, home] = g.home ? [g.away, g.home] : g.loc === 1 ? [g.team_b, g.team_a] : [g.team_a, g.team_b], side = (homeAway, name, by) => ({ homeAway, score: String(most - ((i + by) % 28)), team: { id: idOf(name), abbreviation: "" } });
    return { id: String(g.id), status: { period: 2, displayClock: "10:44", type: { state: "in", name: "STATUS_IN_PROGRESS" } },
      competitions: [{ situation: { possession: idOf(i % 2 ? home : away), down: 2, distance: 10, possessionText: "WWW 38", shortDownDistanceText: "2nd & 10" }, competitors: [side("home", home, 0), side("away", away, 9)] }] };
  });
  if (on.length) visit(`${lg} live games`, at("games"), async (page) => {
    const live = page.locator("#app tr.in"), more = page.locator("#app .filters .on-air"), show = page.locator('#app .filters select[data-set="show"]');
    await live.first().waitFor({ timeout: 15000 });
    await whole(page, "games");
    if (!(await show.count())) return;
    const some = await live.count(), left = (await more.count()) ? parseInt(await more.innerText(), 10) : 0;
    if (left) await more.click(); else await show.selectOption("0");
    await page.waitForTimeout(400);
    const all = await live.count();
    if (all !== some + left) throw new Error(`${all} live games in all, and the page said ${some + left}`);
  }, { scores: { events }, now: Date.parse(on[0].start || on[0].date) + 30 * 60e3 });
  // a live game, from a recorded feed: its score, clock, chance to win, and plays
  const feed = await recorded(`${lg}_game`), model = await maybe(lg, "data", "live_model.json");
  if (feed) visit(`${lg} live game`, `/${lg}/game/${feed.header.id}/`, async (page) => {
    await whole(page, "game");
    const [clock, folds] = LIVE[lg], said = await page.locator(".line.in b").first().innerText();
    if (!clock.test(said)) throw new Error(`the clock reads "${said}"`);
    const want = feed.header.competitions[0].competitors.map((c) => c.score).sort(), got = (await page.locator(".versus .pts").allInnerTexts()).sort();
    if (String(want) !== String(got)) throw new Error(`the score reads ${got}, not ${want}`);
    await least(page, folds, "periods or drives", ".fold");
    if (model) await page.waitForSelector(".wp-line", { timeout: 10000 });
    if (model && model.fourth) await least(page, 5, "4th downs", ".sec:has(h2:text-is('4th downs')) .swings li");
    // the box score: both teams' players, and sorting one team's table sorts the other's
    await pick(page, "show", "box");
    await least(page, 6, "players", ".boxes tbody tr");
    await whole(page, "game");
    const main = await page.locator(".boxes thead .on button").first().getAttribute("data-v"), other = page.locator(`.boxes thead button[data-v^="${main.split(".")[0]}."]:not([data-v="${main}"])`).first(), to = await other.getAttribute("data-v");
    await other.click();
    await page.waitForFunction((v) => document.querySelectorAll(`.boxes thead .on [data-v="${v}"]`).length === 2, to, { timeout: 5000 });
  }, { feed });
}
await Promise.all([1, 2, 3].map(async () => { for (let job; (job = jobs.shift()); ) await job(); }));
await browser.close();

// ---------------------------------------------------------------- layout shift (CLS)
// Walks the pages on a slow connection and adds up the shifts the way Chrome scores them (the worst burst: shifts less than
// 1 s apart, at most 5 s long). Over 0.1 fails, as it does in Core Web Vitals. Real scrollbars matter here: Playwright hides
// them by default, and one that comes and goes as a page redraws moves everything on it.
const CLS_LIMIT = 0.1;
const SCREENS = { computer: { viewport: { width: 1366, height: 768 } }, phone: { viewport: { width: 412, height: 839 }, isMobile: true, hasTouch: true, deviceScaleFactor: 1 } };
const shifty = await chromium.launch({ ignoreDefaultArgs: ["--hide-scrollbars"] });
for (const lg of leagues) {
  const { teams } = await json(lg, "data", "ratings.json");
  for (const [screen, opts] of Object.entries(SCREENS)) {
    const label = `${lg} layout shift (${screen})`, errors = [];
    if (WHICH && !WHICH.test(label)) continue;
    const ctx = await shifty.newContext(opts), page = await ctx.newPage();
    await page.route((u) => !u.href.startsWith(base), (r) => r.abort());
    await page.route(/\/data\//, async (r) => { await new Promise((f) => setTimeout(f, 700)); await r.continue(); });
    await page.addInitScript(() => {
      window.__shifts = [];
      new PerformanceObserver((l) => {
        for (const e of l.getEntries()) {
          if (e.hadRecentInput) continue;
          const src = (e.sources || []).map((s) => (s.node && s.node.nodeType === 1 ? s.node.tagName.toLowerCase() + (s.node.id ? "#" + s.node.id : "") : "?"));
          window.__shifts.push({ t: e.startTime, v: e.value, src: src.join(", "), at: location.pathname });
        }
      }).observe({ type: "layout-shift", buffered: true });
    });
    try {
      await page.goto(`${base}/${lg}/`, { waitUntil: "load", timeout: 30000 });
      await drawn(page, "ratings");
      for (const [view, path] of [...["games", "players", "matchup", "record", "styles", "method"].map((v) => [v, `/${lg}/${v}/`]), ["team", `/${lg}/team/${teams[0].slug}/`], ["ratings", `/${lg}/`]]) {
        await page.evaluate(() => window.scrollTo(0, 600));
        await page.evaluate((x) => { history.pushState(null, "", x); dispatchEvent(new PopStateEvent("popstate")); }, path);
        await drawn(page, view);
        await page.waitForTimeout(150);
      }
      await page.waitForTimeout(300);
      let worst = { v: 0, list: [] }, cur = { v: 0, list: [] };
      for (const s of await page.evaluate(() => window.__shifts)) {
        const last = cur.list[cur.list.length - 1];
        if (last && (s.t - last.t >= 1000 || s.t - cur.list[0].t >= 5000)) cur = { v: 0, list: [] };
        cur.v += s.v; cur.list.push(s);
        if (cur.v > worst.v) worst = { v: cur.v, list: [...cur.list] };
      }
      if (worst.v > CLS_LIMIT) errors.push(`CLS ${worst.v.toFixed(3)} > ${CLS_LIMIT}: ` + worst.list.map((s) => `${s.at} ${s.v.toFixed(3)} [${s.src}]`).join("; "));
    } catch (e) {
      errors.push(e.message.split("\n")[0]);
    }
    report(label, errors);
    await ctx.close();
  }
}
await shifty.close();
server.close();
console.log(`\n${checked - failures.length}/${checked} passed`);
if (failures.length) {
  console.error("\nFailures:\n" + failures.map((f) => "  " + f).join("\n"));
  process.exit(1);
}
