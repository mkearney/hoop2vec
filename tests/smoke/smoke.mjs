// Browser smoke test: serves docs/ locally the way GitHub Pages does (docs/404.html for any missing path), opens every
// league in Chromium, and walks the main views at their own addresses.
//
//   node tests/smoke/smoke.mjs [docs-dir]
//
// docs/ needs the published data first (scripts/site_data.sh pull) and the page shells (python -m <pkg> site).
// A view fails if the page throws, if the app shows its "Could not load data" card, or if it never finishes loading.
// Each league also gets a layout-shift pass (desktop and phone) that fails if its CLS goes over 0.1.
// Requests to other hosts (fonts, analytics, logos) are blocked so the test needs no network.
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { readFile, readdir, stat } from "node:fs/promises";
import { extname, join, normalize, resolve } from "node:path";

const { chromium } = createRequire(import.meta.url)("playwright"); // require() also honors NODE_PATH
const ROOT = resolve(process.argv[2] || "docs");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".png": "image/png", ".svg": "image/svg+xml", ".txt": "text/plain", ".xml": "application/xml" };
const VIEWS = ["ratings", "games", "players", "matchup", "record", "styles", "method"];

const server = createServer(async (req, res) => {
  let p = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname)).replace(/^(\.\.[/\\])+/, "");
  let f = join(ROOT, p);
  try {
    if ((await stat(f)).isDirectory()) f = join(f, "index.html");
    res.writeHead(200, { "content-type": TYPES[extname(f)] || "application/octet-stream" });
    res.end(await readFile(f));
  } catch {
    let page = "not found";
    try { page = await readFile(join(ROOT, "404.html")); } catch { /* no fallback page */ }
    res.writeHead(404, { "content-type": "text/html" }); res.end(page);
  }
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}`;

const leagues = [];
for (const d of await readdir(ROOT)) {
  try { await stat(join(ROOT, d, "data", "ratings.json")); leagues.push(d); } catch { /* not a league */ }
}
if (!leagues.length) { console.error(`no league data under ${ROOT}: run scripts/site_data.sh pull first`); process.exit(1); }

// Letters rounded to whole pixels, the way some computers draw them. It's when names are hardest to fit.
const browser = await chromium.launch({ args: ["--font-render-hinting=full"] });
const failures = [];
let checked = 0;

async function visit(label, url, check, setup) {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(`uncaught: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource|ERR_|net::/.test(m.text())) errors.push(`console: ${m.text()}`); });
  await page.route((u) => !u.href.startsWith(base), (r) => r.abort());
  if (setup) await setup(page);   // routes added later take precedence
  try {
    await page.goto(url, { waitUntil: "load", timeout: 30000 });
    await check(page);
  } catch (e) {
    errors.push(e.message.split("\n")[0]);
  }
  checked++;
  if (errors.length) failures.push(`${label}: ${errors.join("; ")}`);
  console.log(`${errors.length ? "FAIL" : "ok  "} ${label}`);
  await page.close();
}

// the app has rendered a view: the loading spinner is gone and no error card replaced it
async function appRendered(page) {
  await page.waitForFunction(() => {
    const app = document.querySelector("#app");
    return app && !app.querySelector(".loading") && app.textContent.trim().length > 50;
  }, null, { timeout: 30000 });
  const text = await page.locator("#app").innerText();
  if (/Could not load data/.test(text)) throw new Error(`error card: ${text.slice(0, 160)}`);
}

await visit("home", `${base}/`, async (page) => {
  await page.waitForSelector("a.choice", { timeout: 10000 });
});

for (const lg of leagues) {
  const ratings = JSON.parse(await readFile(join(ROOT, lg, "data", "ratings.json"), "utf8"));
  const team = ratings.teams?.[0]?.slug;
  for (const v of VIEWS) {
    const path = v === "ratings" ? `/${lg}/` : `/${lg}/${v}/`;
    await visit(`${lg} ${path}`, `${base}${path}`, async (page) => {
      await appRendered(page);
      if (v === "ratings") {
        const rows = await page.locator("#app table tbody tr").count();
        if (rows < Math.min(5, ratings.teams.length)) throw new Error(`ratings table has ${rows} rows`);
      }
      if (v === "method") {
        const cards = await page.locator("#app .mc").count();
        if (cards < 5) throw new Error(`method page has ${cards} model cards`);
      }
    });
  }
  // bracket (college only): each mode renders, and the upset mode answers its level slider and version buttons
  let bracket = null;
  try { bracket = JSON.parse(await readFile(join(ROOT, lg, "data", "bracket.json"), "utf8")); } catch { /* pro league */ }
  if (bracket) {
    await visit(`${lg} /${lg}/bracket/`, `${base}/${lg}/bracket/`, async (page) => {
      await appRendered(page);
      if (!bracket.pairs || !bracket.upsets) return;   // data published before the upset mode
      await page.click('#mode button[data-v="upset"]');
      await page.waitForSelector("#upsum .card", { timeout: 10000 });
      const picked = async () => (await page.locator("#upsum table tbody td:last-child").allInnerTexts()).reduce((a, x) => a + +x, 0);
      await page.$eval("#uplevel", (el) => { el.value = 0; el.dispatchEvent(new Event("input")); });
      const calm = await picked();
      await page.$eval("#uplevel", (el) => { el.value = el.max; el.dispatchEvent(new Event("input")); });
      const wild = await picked();
      if (!(wild > calm)) throw new Error(`upset level doesn't change the picks (${calm} vs ${wild} upsets)`);
      await page.click('#upver button[data-v="2"]');
      if (!(await page.locator("#bk .mu").count())) throw new Error("upset bracket has no games");
    });
  }
  if (team) {
    await visit(`${lg} /${lg}/team/${team}/`, `${base}/${lg}/team/${team}/`, async (page) => {
      await appRendered(page);
      if (!(await page.locator("#app h1").first().innerText()).trim()) throw new Error("team page has no heading");
    });
    // a link from before views had their own addresses opens the same view at its new one
    await visit(`${lg} old link #/team/${team}`, `${base}/${lg}/#/team/${team}`, async (page) => {
      await appRendered(page);
      const u = new URL(page.url());
      if (u.pathname !== `/${lg}/team/${team}/` || u.hash) throw new Error(`landed on ${u.pathname}${u.hash}`);
    });
  }
  // a player page has no file of its own: the 404 page opens the app there
  const players = JSON.parse(await readFile(join(ROOT, lg, "data", "players.json"), "utf8"));
  const pl = (players.players || []).find((p) => p.team && p.pid && ratings.teams.some((t) => t.team === p.team));
  if (pl) {
    const slug = ratings.teams.find((t) => t.team === pl.team).slug;
    await visit(`${lg} /${lg}/player/${slug}/${pl.pid}/`, `${base}/${lg}/player/${slug}/${pl.pid}/`, async (page) => {
      await appRendered(page);
      if (/not found/i.test(await page.locator("#app").innerText())) throw new Error("player not found");
    });
  }
  // a click on a team opens its page without reloading, and the back button returns to the list
  await visit(`${lg} click through`, `${base}/${lg}/`, async (page) => {
    await appRendered(page);
    await page.evaluate(() => { window.sameDoc = true; });
    await page.locator("#app table tbody a.teamcell").first().click();
    await page.waitForURL((u) => u.pathname.startsWith(`/${lg}/team/`), { timeout: 10000 });
    await appRendered(page);
    await page.goBack();
    await page.waitForURL((u) => u.pathname === `/${lg}/`, { timeout: 10000 });
    await page.waitForSelector("#app table tbody tr", { timeout: 10000 });
    if (!(await page.evaluate(() => window.sameDoc))) throw new Error("the page reloaded");
  });
}

// live game pages, with the game feed answered from recorded snapshots: an NBA game in the third quarter and a men's
// college game (two halves) in the second half
const LIVE_GAMES = [["nba", "nba_game.json", ["73", "62"], 3, "3rd quarter"], ["mens", "mens_game.json", ["54", "64"], 2, "2nd half"]];
for (const [lg, file, scores, nPer, perName] of LIVE_GAMES) {
  if (!leagues.includes(lg)) continue;
  const GAME = JSON.parse(await readFile(new URL(`fixtures/${file}`, import.meta.url), "utf8"));
  const id = GAME.header.id;
  await visit(`${lg} /${lg}/game/${id}/`, `${base}/${lg}/game/${id}/`, async (page) => {
    await page.waitForSelector("#lg-hero .lg-score", { timeout: 30000 });
    const score = (await page.locator("#lg-hero .lg-score").allInnerTexts()).join(" ");
    if (!scores.every((x) => score.includes(x))) throw new Error(`hero score reads "${score}"`);
    const periods = await page.locator("#lg-plays details.per").count();
    if (periods !== nPer) throw new Error(`${periods} periods in the play-by-play`);
    const clock = await page.locator("#lg-hero .lg-clock").innerText();
    if (!clock.toLowerCase().includes(perName)) throw new Error(`clock reads "${clock}"`);
    try { await stat(join(ROOT, lg, "data", "live_model.json")); } catch { return; }   // no model: no chart
    await page.waitForSelector("#lg-chart svg.wp-svg path.wp-line", { timeout: 10000 });
    const wp = await page.locator("#lg-hero .lg-wp-nums").innerText();
    if (!/\d+%/.test(wp)) throw new Error(`win probability reads "${wp}"`);
  }, (page) => page.route(/site\.api\.espn\.com\/.*\/summary/, (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify(GAME) })));
}

// The new look (docs/assets/next/), which ?look=new turns on: every page it has draws on a phone, upright and on its
// side, with nothing hanging off, and a live game draws its score, chart, and plays from the recorded feed.
const TABLES = ["ratings", "players", "playoffs", "prospects", "compare"], NEXT = ["games", "matchup", ...TABLES, "bracket", "record", "styles", "method"];
const NEEDS = { playoffs: "playoffs.json", prospects: "prospects.json", compare: "compare.json", bracket: "bracket.json" };   // not every league has these
const newLook = (feed) => async (page) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.addInitScript(() => localStorage.setItem("look", "new"));
  if (feed) await page.route(/site\.api\.espn\.com\/.*\/summary/, (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify(feed) }));
};
async function newRendered(page, view) {
  await page.waitForSelector(`#app[data-view="${view}"] h1`, { state: "attached", timeout: 30000 });
  if (await page.locator('#app [data-set="again"]').count()) throw new Error("the page says it didn't load");
  await fits(page, "upright");
  // The margins an iPhone's camera needs in Safari, which this browser can't report. A phone has them by the time it
  // tells the page it turned, so they're set first: the page fits its names to the room it has at that moment.
  await page.evaluate(() => document.documentElement.style.setProperty("--clear", "59px"));
  await page.setViewportSize({ width: 852, height: 393 });
  await page.waitForTimeout(300);
  await fits(page, "sideways");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.evaluate(() => document.documentElement.style.removeProperty("--clear"));
  await page.waitForTimeout(300);
  await fits(page, "a computer");
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.waitForTimeout(300);
  await fits(page, "a small laptop");
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.waitForTimeout(300);
  if (view === "games") await addsUp(page);
  if (TABLES.includes(view) && !(await page.locator(".wt .body tbody tr").count())) throw new Error("an empty table");
  const tie = await page.evaluate(() => {
    const cells = [...document.querySelectorAll("#app .tape > *")];
    const i = cells.findIndex((c, n) => n % 3 === 0 && c.textContent === cells[n + 2].textContent && (c.className || cells[n + 2].className));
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
await visit("new look: home", `${base}/`, async (page) => {
  await newRendered(page, "home");
  const rows = await page.locator(".five tbody tr[data-row]").count();
  if (rows < 5 * leagues.length) throw new Error(`${rows} teams in the top fives`);
  const { width } = await page.locator(".top .home svg").boundingBox();   // the bar has the mark, and no name beside it
  if (width > 40) throw new Error(`the logo in the top bar is ${width} wide`);
}, newLook());
const BETS = await readFile(new URL("fixtures/bets.json", import.meta.url), "utf8").catch(() => null);
if (BETS) await visit("new look: simulated bets", `${base}/bets/`, async (page) => {
  await newRendered(page, "bets");
  if ((await page.locator(".run-now").count()) < 2) throw new Error("no totals");
  const { open, settled } = JSON.parse(BETS), slips = await page.locator(".slips tr:not(.cols)").count();
  if (slips !== open.length + Math.min(settled.length, 25)) throw new Error(`${slips} bets listed`);
  await page.locator(".fold summary").first().click();   // how it works
  await page.waitForSelector(".fold[open] p");
  await fits(page, "a fold");
}, async (page) => { await newLook()(page); await page.route(/\/bets\.json$/, (r) => r.fulfill({ contentType: "application/json", body: BETS })); });
for (const lg of leagues) {
  for (const v of NEXT) {
    let data = null;
    if (NEEDS[v]) try { data = JSON.parse(await readFile(join(ROOT, lg, "data", NEEDS[v]), "utf8")); } catch { continue; }
    await visit(`${lg} new look: ${v}`, `${base}/${lg}/${v === "ratings" ? "" : `${v}/`}`, (page) => newRendered(page, v), newLook());
    if (v === "prospects") {   // the longest name still fits on its own page
      const who = data.players.reduce((a, p) => (p.name.length > a.name.length ? p : a));
      await visit(`${lg} new look: a prospect`, `${base}/${lg}/prospects/?player=${who.pid || who.id}`, async (page) => {
        await page.waitForSelector(".lead", { timeout: 30000 });
        await fits(page, "upright");
        await page.setViewportSize({ width: 852, height: 393 });
        await page.waitForTimeout(200);
        await fits(page, "sideways");
      }, newLook());
    }
  }
  // the top 25 fits on one phone screen; leagues without one, like any address with no page, show their front page
  let t25 = true;
  try { await stat(join(ROOT, lg, "top25", "index.html")); } catch { t25 = false; }
  await visit(`${lg} new look: top 25`, `${base}/${lg}/top25/`, async (page) => {
    if (!t25) { await page.waitForURL(`${base}/${lg}/`, { timeout: 10000 }); await newRendered(page, "ratings"); return; }
    await page.waitForSelector('#t25[data-view="top25"]', { timeout: 30000 });
    for (const [width, height] of [[375, 548], [390, 664], [430, 739]]) {
      await page.setViewportSize({ width, height });
      const [rows, wide, tall] = await page.evaluate(() => [document.querySelectorAll("#t25 li").length, document.documentElement.scrollWidth, document.documentElement.scrollHeight]);
      if (rows !== 25 || wide > width || tall > height) throw new Error(`${rows} rows, ${wide} by ${tall} on a screen of ${width} by ${height}`);
    }
  }, newLook());
  // a team and a player, the ones with the longest names
  const read = async (f) => JSON.parse(await readFile(join(ROOT, lg, "data", f), "utf8")), longest = (xs, k) => xs.reduce((a, x) => (x[k].length > a[k].length ? x : a));
  const { teams } = await read("ratings.json"), slugOf = (name) => (teams.find((t) => t.team === name) || {}).slug;
  const pl = longest((await read("players.json")).players.filter((p) => (p.pid || p.id) && slugOf(p.team)), "name");
  await visit(`${lg} new look: a team`, `${base}/${lg}/team/${longest(teams, "team").slug}/`, async (page) => {
    await newRendered(page, "team");
    for (const [what, sel] of [["ranks", ".strip"], ["players", ".wt .body tbody tr"], ["games", ".sched tbody tr"]]) if (!(await page.locator(sel).count())) throw new Error(`no ${what}`);
  }, newLook());
  await visit(`${lg} new look: a player`, `${base}/${lg}/player/${slugOf(pl.team)}/${pl.pid || pl.id}/`, async (page) => {
    await newRendered(page, "player");
    if (!/\d/.test(await page.locator(".lead .slab").first().innerText())) throw new Error("no number under the name");
  }, newLook());
  // Every game on at once, with made-up scores, is the most a list has to fit. When a filter leaves live games out, the page
  // says how many, and a tap shows them.
  const { upcoming } = await read("games.json"), idOf = (name) => { const t = teams.find((x) => x.team === name) || {}; return String(t.espn_id || t.id); };
  const on = upcoming.filter((g) => g.id && (g.start || g.date)), most = ["nfl", "cfb"].includes(lg) ? 48 : 128;
  const events = on.map((g, i) => {
    const [away, home] = g.home ? [g.away, g.home] : g.loc === 1 ? [g.team_b, g.team_a] : [g.team_a, g.team_b], side = (homeAway, name, by) => ({ homeAway, score: String(most - ((i + by) % 28)), team: { id: idOf(name), abbreviation: "" } });
    return { id: String(g.id), status: { period: 2, displayClock: "10:44", type: { state: "in", name: "STATUS_IN_PROGRESS" } },
      competitions: [{ situation: { possession: idOf(i % 2 ? home : away), down: 2, distance: 10, possessionText: "WWW 38", shortDownDistanceText: "2nd & 10" }, competitors: [side("home", home, 0), side("away", away, 9)] }] };
  });
  if (on.length) await visit(`${lg} new look: live games`, `${base}/${lg}/games/`, async (page) => {
    const live = page.locator("#app tr.in"), more = page.locator("#app .filters .on-air"), show = page.locator('#app .filters select[data-set="show"]');
    await live.first().waitFor({ timeout: 15000 });
    await newRendered(page, "games");
    if (!(await show.count())) return;
    const some = await live.count(), left = (await more.count()) ? parseInt(await more.innerText(), 10) : 0;
    if (left) await more.click(); else await show.selectOption("0");
    await page.waitForTimeout(400);
    const all = await live.count();
    if (all !== some + left) throw new Error(`${all} live games in all, and the page said ${some + left}`);
  }, async (page) => {
    await newLook()(page);
    await page.clock.setFixedTime(Date.parse(on[0].start || on[0].date) + 30 * 60e3);
    await page.route(/site\.api\.espn\.com\/.*\/scoreboard/, (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify({ events }) }));
  });
  let feed = null;
  try { feed = JSON.parse(await readFile(new URL(`fixtures/${lg}_game.json`, import.meta.url), "utf8")); } catch { continue; }
  await visit(`${lg} new look: a live game`, `${base}/${lg}/game/${feed.header.id}/`, async (page) => {
    await newRendered(page, "game");
    const want = feed.header.competitions[0].competitors.map((c) => c.score).sort(), got = (await page.locator(".versus .pts").allInnerTexts()).sort();
    if (String(want) !== String(got)) throw new Error(`score reads ${got}, not ${want}`);
    if (!(await page.locator(".fold").count())) throw new Error("no plays");
    try { await stat(join(ROOT, lg, "data", "live_model.json")); } catch { return; }   // no model: no chart
    await page.waitForSelector(".wp-line", { timeout: 10000 });
  }, newLook(feed));
}

await browser.close();

// Layout shift (CLS): walk the views on a slow connection, the way a phone or a busy laptop sees them, and add up the
// shifts the way Chrome scores them (the worst burst: shifts less than 1 s apart, at most 5 s long). Over 0.1 fails, as
// it does in Core Web Vitals. Real scrollbars matter here: Playwright hides them by default, and a scrollbar that comes
// and goes as the page shrinks to "Loading…" and grows back was once the worst shift on the site (#app, 0.5 to 0.9).
const CLS_LIMIT = 0.1;
const SIZES = { desktop: { viewport: { width: 1366, height: 768 } },
  phone: { viewport: { width: 412, height: 839 }, isMobile: true, hasTouch: true, deviceScaleFactor: 1 } };
const shiftBrowser = await chromium.launch({ ignoreDefaultArgs: ["--hide-scrollbars"] });
for (const lg of leagues) {
  const ratings = JSON.parse(await readFile(join(ROOT, lg, "data", "ratings.json"), "utf8"));
  const team = ratings.teams?.[0]?.slug;
  for (const [size, opts] of Object.entries(SIZES)) {
    const label = `${lg} layout shift (${size})`;
    const ctx = await shiftBrowser.newContext(opts);
    const page = await ctx.newPage();
    await page.route((u) => !u.href.startsWith(base), (r) => r.abort());
    await page.route(/\/data\//, async (r) => { await new Promise((f) => setTimeout(f, 700)); await r.continue(); });
    await page.addInitScript(() => {
      window.__shifts = [];
      new PerformanceObserver((l) => {
        for (const e of l.getEntries()) {
          if (e.hadRecentInput) continue;
          const src = (e.sources || []).map((s) => s.node && s.node.nodeType === 1 ? s.node.tagName.toLowerCase() + (s.node.id ? "#" + s.node.id : "") : "?");
          window.__shifts.push({ t: e.startTime, v: e.value, src: src.join(", "), at: location.pathname });
        }
      }).observe({ type: "layout-shift", buffered: true });
    });
    const errors = [];
    try {
      await page.goto(`${base}/${lg}/`, { waitUntil: "load", timeout: 30000 });
      await appRendered(page);
      for (const h of [...VIEWS.filter((v) => v !== "ratings").map((v) => `/${lg}/${v}/`), ...(team ? [`/${lg}/team/${team}/`] : []), `/${lg}/`]) {
        await page.evaluate(() => window.scrollTo(0, 600));
        await page.evaluate((x) => { history.pushState(null, "", x); dispatchEvent(new PopStateEvent("popstate")); }, h);
        await page.waitForTimeout(150);
        await appRendered(page);
      }
      await page.waitForTimeout(300);
      const shifts = await page.evaluate(() => window.__shifts);
      let worst = { v: 0, list: [] }, cur = { v: 0, list: [] };
      for (const s of shifts) {
        const last = cur.list[cur.list.length - 1];
        if (last && (s.t - last.t >= 1000 || s.t - cur.list[0].t >= 5000)) cur = { v: 0, list: [] };
        cur.v += s.v; cur.list.push(s);
        if (cur.v > worst.v) worst = { v: cur.v, list: [...cur.list] };
      }
      if (worst.v > CLS_LIMIT) {
        errors.push(`CLS ${worst.v.toFixed(3)} > ${CLS_LIMIT}: ` + worst.list.map((s) => `${s.at} ${s.v.toFixed(3)} [${s.src}]`).join("; "));
      }
    } catch (e) {
      errors.push(e.message.split("\n")[0]);
    }
    checked++;
    if (errors.length) failures.push(`${label}: ${errors.join("; ")}`);
    console.log(`${errors.length ? "FAIL" : "ok  "} ${label}`);
    await ctx.close();
  }
}
await shiftBrowser.close();
server.close();
console.log(`\n${checked - failures.length}/${checked} passed`);
if (failures.length) {
  console.error("\nFailures:\n" + failures.map((f) => "  " + f).join("\n"));
  process.exit(1);
}
