// Browser test for signing in (docs/assets/js/account.js, saves.js, signin.js): stands in for Google and for Supabase, and
// checks that a bracket follows its reader from one browser to another, that two different ones are never mixed up, and that
// picking still works when the account can't be reached. It also checks the picture in the top bar (me.js). It needs no network.
//
//   node tests/smoke/login.mjs [docs-dir]
//
// docs/ needs the published data first (scripts/site_data.sh pull) and the page shells (python -m hoop2vec site).
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { readFile, stat } from "node:fs/promises";
import { extname, join, resolve } from "node:path";

const { chromium } = createRequire(import.meta.url)("playwright"); // require() also honors NODE_PATH
const ROOT = resolve(process.argv[2] || "docs");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".woff2": "font/woff2", ".png": "image/png", ".webp": "image/webp" };
const server = createServer(async (req, res) => {
  let f = join(ROOT, decodeURIComponent(new URL(req.url, "http://x").pathname));
  try {
    if ((await stat(f)).isDirectory()) f = join(f, "index.html");
    const body = await readFile(f);
    res.writeHead(200, { "content-type": TYPES[extname(f)] || "application/octet-stream" }); res.end(body);
  } catch { res.writeHead(404); res.end("not found"); }
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://localhost:${server.address().port}`;   // localhost, so the page can use crypto.subtle
const real = JSON.parse(await readFile(join(ROOT, "mens/data/bracket.json"), "utf8")), schools = JSON.parse(await readFile(join(ROOT, "mens/data/ratings.json"), "utf8")).teams;

// ---------------------------------------------------------------- the stand-ins
const b64 = (x) => Buffer.from(typeof x === "string" ? x : JSON.stringify(x)).toString("base64url"), jwt = (x) => `${b64({ alg: "none" })}.${b64(x)}.${b64("signed")}`;
const open = (t) => JSON.parse(Buffer.from(t.split(".")[1], "base64url").toString());
const rows = new Map(), gone = new Set(), about = new Map();   // the database: "user|league|season|projected" to a saved bracket. about: what an account says about its user
const world = { down: false, cancel: false, sends: 0 };
async function supabase(route) {
  const r = route.request(), u = new URL(r.url()), cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
  const json = (status, body) => route.fulfill({ status, headers: { ...cors, "content-type": "application/json" }, body: body === undefined ? "" : JSON.stringify(body) });
  if (r.method() === "OPTIONS") return json(200);
  if (world.down) return route.abort();
  if (u.pathname === "/auth/v1/token") {
    const { id_token, nonce, provider } = r.postDataJSON(), note = open(id_token);
    if (provider !== "google" || note.nonce !== createHash("sha256").update(nonce).digest("hex")) return json(400, { error: "invalid nonce" });
    const user = { id: note.sub, email: note.email, aud: "authenticated", app_metadata: {}, user_metadata: about.get(note.sub) || {}, created_at: "2026-12-29T00:00:00Z" };
    return json(200, { access_token: jwt({ sub: note.sub, exp: Date.now() / 1000 + 3600 }), token_type: "bearer", expires_in: 3600, expires_at: Math.floor(Date.now() / 1000) + 3600, refresh_token: "r", user });
  }
  if (u.pathname === "/auth/v1/logout") return json(204);
  const me = open(r.headers().authorization.slice(7)).sub;
  if (u.pathname === "/auth/v1/user") {
    if (gone.has(me)) return json(403, { code: "user_not_found", msg: "User from sub claim in JWT does not exist" });
    if (r.method() === "PUT") about.set(me, Object.fromEntries(Object.entries({ ...about.get(me), ...r.postDataJSON().data }).filter(([, v]) => v !== null)));
    return json(200, { id: me, email: me.slice(3), aud: "authenticated", app_metadata: {}, user_metadata: about.get(me) || {}, created_at: "2026-12-29T00:00:00Z" });
  }
  if (u.pathname === "/rest/v1/rpc/delete_account") { for (const k of [...rows.keys()]) if (k.startsWith(me)) rows.delete(k); gone.add(me); return json(204); }
  if (u.pathname !== "/rest/v1/brackets") return json(404, {});
  if (r.method() === "POST") {
    const x = r.postDataJSON(); world.sends++;
    if (Object.keys(x).sort().join() !== "league,projected,saved,season" || "by" in x.saved) return json(400, { message: `unexpected columns: ${Object.keys(x)}` });
    rows.set([me, x.league, x.season, x.projected].join("|"), x.saved);
    return json(201);
  }
  const eq = (k) => u.searchParams.get(k).replace("eq.", ""), hit = rows.get([me, eq("league"), eq("season"), eq("projected")].join("|"));
  return json(200, hit ? [{ saved: hit }] : []);
}

const browser = await chromium.launch(), failures = [];
// a browser of its own, with someone's Google account in it
async function device(email, { bracket = null, ua } = {}) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, ...(ua ? { userAgent: ua } : {}) }), page = await ctx.newPage(), errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route((u) => !u.href.startsWith(base), (r) => r.abort());
  await page.route("https://*.supabase.co/**", supabase);
  await page.route("https://accounts.google.com/**", (r) => {
    const q = new URL(r.request().url()).searchParams, state = q.get("state");
    if (q.get("response_type") !== "id_token" || q.get("scope") !== "openid email" || q.get("redirect_uri") !== `${base}/signin/`) return r.fulfill({ status: 400, body: "bad request" });
    const said = world.cancel ? `error=access_denied&state=${state}` : new URLSearchParams({ state: world.forged ? "someone-else" : state, id_token: jwt({ sub: `id-${email}`, email, nonce: q.get("nonce") }) });
    return r.fulfill({ status: 302, headers: { location: `${q.get("redirect_uri")}#${said}` } });
  });
  const d = { page, errors, bracket };
  await page.route("**/mens/data/bracket.json", (r) => (d.bracket ? r.fulfill({ json: d.bracket }) : r.continue()));
  d.open = async (q = "&signin=1") => { await page.goto(`${base}/mens/bracket/?view=yours${q}`); await page.waitForSelector('[data-part="games"] tr'); };
  d.says = (re) => page.waitForFunction((s) => new RegExp(s).test((document.querySelector('[data-part="account"]') || {}).innerText), re.source, { timeout: 8000 })
    .catch(async () => { throw new Error(`the account line says "${await page.locator('[data-part="account"]').innerText()}", not ${re}`); });
  d.signIn = async () => { await page.click('[data-set="google"]'); await page.waitForURL(/\/mens\/bracket\//); await page.waitForSelector('[data-part="games"] tr'); };
  d.kept = () => page.evaluate((k) => JSON.parse(localStorage.getItem(k) || "null"), `bracket-mens-${real.season}`);
  d.count = async () => Number((await page.locator('[data-part="sums"]').innerText()).match(/Picked\s+(?:of 63\s+)?(\d+)/)[1]);   // what the page says
  d.tap = async (n) => page.locator("[data-line].go button").nth(n).click();
  d.click = (k, v) => page.click(`[data-set="${k}"]${v ? `[data-v="${v}"]` : ""}`);
  d.icon = page.locator("#me"); d.menu = async () => { await d.icon.click(); return page.locator(".me-menu"); };
  d.back = () => page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));   // the reader comes back to the tab
  return d;
}
const same = (what, got, want) => { if (JSON.stringify(got) !== JSON.stringify(want)) throw new Error(`${what}: ${JSON.stringify(got).slice(0, 200)}, not ${JSON.stringify(want).slice(0, 200)}`); };
const sorted = (o) => Object.fromEntries(Object.entries(o || {}).sort());
const until = async (what, f) => { for (let i = 0; i < 60; i++) { if (await f()) return; await new Promise((r) => setTimeout(r, 100)); } throw new Error(`${what} never happened`); };
const row = (email, projected = !!real.projected) => rows.get(`id-${email}|mens|${real.season}|${projected}`);
async function check(name, f) {
  Object.assign(world, { down: false, cancel: false, forged: false });
  try { await f(); console.log(`ok   ${name}`); } catch (e) { failures.push(name); console.log(`FAIL ${name}: ${e.message}`); }
}
const quiet = (...ds) => { for (const d of ds) same("errors on the page", d.errors, []); };

// ---------------------------------------------------------------- the checks
await check("a bracket follows its reader to another device, and changes come back", async () => {
  const phone = await device("a@x.com"), computer = await device("a@x.com");
  await phone.open(); await phone.click("rest"); await phone.signIn(); await phone.says(/Saved to a@x\.com/);
  same("the saved picks", sorted(row("a@x.com").picks), sorted((await phone.kept()).picks));
  same("Google's answer in the address", new URL(phone.page.url()).hash, "");
  await computer.open(); await computer.signIn(); await computer.says(/Saved to a@x\.com/);
  same("the picks on the computer", sorted((await computer.kept()).picks), sorted((await phone.kept()).picks));
  await computer.click("over"); await computer.tap(1);
  await until("the change on the computer being saved", () => Object.keys(row("a@x.com").picks).length === 1);
  await phone.back(); await until("the change reaching the phone", async () => Object.keys((await phone.kept()).picks).length === 1);
  same("the count on the phone", await phone.count(), 1);
  await phone.page.reload(); await phone.says(/Saved to/); same("the count after a reload", await phone.count(), 1);
  quiet(phone, computer);
});
await check("two different brackets: the reader picks one, and can undo it", async () => {
  const one = await device("b@x.com"), two = await device("b@x.com");
  await one.open(); await one.click("rest"); await one.signIn(); await one.says(/Saved to/);
  const first = sorted(row("b@x.com").picks);
  await two.open(); await two.tap(1); await two.tap(3); const local = sorted((await two.kept()).picks);
  await two.signIn(); await two.says(/different bracket[^]*2 picks/);
  same("the account while it asks", sorted(row("b@x.com").picks), first);
  await two.click("keep", "theirs"); await two.says(/Saved to/); same("the picks after using the saved one", sorted((await two.kept()).picks), first);
  await two.click("undo"); await until("the undo being saved", () => JSON.stringify(sorted(row("b@x.com").picks)) === JSON.stringify(local));
  const three = await device("b@x.com"); await three.open(); await three.click("rest"); await three.signIn(); await three.says(/different bracket/);
  await three.click("keep", "mine"); await until("this one being saved", () => Object.keys(row("b@x.com").picks).length === 63);
  await one.back(); await until("it reaching the first device", async () => Object.keys((await one.kept()).picks).length === 63);
  quiet(one, two, three);
});
await check("picks on the projected field never replace real ones", async () => {
  const early = await device("c@x.com", { bracket: { ...real, projected: true } }), late = await device("c@x.com", { bracket: { ...real, projected: false } });
  await early.open(); await early.tap(1); await early.signIn(); await early.says(/Saved to/);
  await late.open(); await late.click("rest"); await late.signIn(); await late.says(/Saved to/);
  await early.tap(3); await until("the old page saving", () => Object.keys(row("c@x.com", true).picks).length === 2);
  same("the real bracket", Object.keys(row("c@x.com", false).picks).length, 63);
  early.bracket = late.bracket; await early.page.reload(); await early.says(/Saved to/);
  await until("the real bracket reaching the old page", async () => Object.keys((await early.kept()).picks).length === 63);
  quiet(early, late);
});
await check("picking works while the account can't be reached, and catches up after", async () => {
  const d = await device("d@x.com"); await d.open(); await d.signIn(); await d.says(/Saved to/);
  world.down = true; await d.tap(1); await d.says(/can’t be reached/); await d.tap(3); same("the picks kept here", Object.keys((await d.kept()).picks).length, 2);
  await d.page.reload(); await d.says(/can’t be reached/); same("the picks after a reload", await d.count(), 2);
  world.down = false; await d.click("again"); await d.says(/Saved to/); same("the picks in the account", Object.keys(row("d@x.com").picks).length, 2);
  quiet(d);
});
await check("a last tap is saved when the page is left right away", async () => {
  const d = await device("e@x.com"); await d.open(); await d.signIn(); await d.says(/Saved to/);
  await d.tap(1); await d.page.click('#nav [data-route="games"]'); await until("the tap being saved", () => Object.keys((row("e@x.com") || {}).picks || {}).length === 1);
  quiet(d);
});
await check("signing out keeps the picks here, and deleting removes the account", async () => {
  const d = await device("f@x.com"); await d.open(); await d.tap(1); await d.signIn(); await d.says(/Saved to/);
  await d.click("signout"); await d.says(/Sign in with Google/); same("the picks after signing out", await d.count(), 1);
  const sends = world.sends; await d.tap(3); await d.page.waitForTimeout(1200); same("saves while signed out", world.sends, sends);
  await d.signIn(); await d.says(/Saved to/); same("the account after signing back in", Object.keys(row("f@x.com").picks).length, 2);
  await d.click("sure"); await d.click("stay"); await d.says(/Saved to/); same("the account after Cancel", !!row("f@x.com"), true);
  await d.click("sure"); await d.click("remove"); await d.says(/Sign in with Google/);
  same("the account after deleting", [row("f@x.com"), gone.has("id-f@x.com")], [undefined, true]); same("the picks after deleting", await d.count(), 2);
  same("what's left of the session", await d.page.evaluate(() => localStorage.getItem("account")), null);
  quiet(d);
});
await check("changing your mind at Google, or a forged answer, signs nobody in", async () => {
  const d = await device("g@x.com"); await d.open();
  world.cancel = true; await d.signIn(); await d.says(/Sign in with Google/);
  world.cancel = false; world.forged = true; await d.click("google"); await d.page.waitForSelector("text=Signing in didn’t work");
  same("the session", await d.page.evaluate(() => localStorage.getItem("account")), null);
  await d.page.goto("about:blank"); await d.page.goto(`${base}/signin/#id_token=x.y.z&state=s`); await d.page.waitForSelector("text=Signing in didn’t work"); same("the token in the address", new URL(d.page.url()).hash, "");
  quiet(d);
});
await check("the button is hidden without the link, and apps' own browsers get other words", async () => {
  const d = await device("h@x.com"); await d.open(""); const asked = await d.page.locator('[data-part="account"]').innerText();
  const early = /const OPEN = false/.test(await readFile(join(ROOT, "assets/js/account.js"), "utf8")); if (early) same("the account line", asked, "");
  const insta = await device("h@x.com", { ua: "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Instagram 390.0.0" });
  await insta.open(); await insta.says(/Open this page in Safari/);
  quiet(d, insta);
});
await check("the top bar shows who's signed in on every page, and signs out", async () => {
  const d = await device("j@x.com"); await d.open(); same("the icon before signing in", await d.icon.isVisible(), false);
  await d.signIn(); await d.says(/Saved to/); await d.icon.waitFor(); same("the icon", await d.icon.innerText(), "J");
  await d.page.goto(`${base}/nba/`); await d.page.waitForSelector("#app tr"); await (await d.menu()).getByText("j@x.com").waitFor();
  await d.page.keyboard.press("Escape"); same("the menu after Escape", await d.page.locator(".me-menu").count(), 0);
  await (await d.menu()).getByText("Your picks").click(); await d.says(/Saved to/); same("the menu after a tap", await d.page.locator(".me-menu").count(), 0);
  await d.tap(1); await (await d.menu()).getByText("Sign out").click(); await d.says(/Sign in with Google/);
  same("the icon after signing out", await d.icon.isVisible(), false); same("the last tap", Object.keys((row("j@x.com") || {}).picks || {}).length, 1);
  quiet(d);
});
await check("a school's logo follows its reader to another device", async () => {
  const phone = await device("k@x.com"), computer = await device("k@x.com"), src = (d) => d.icon.locator("img").getAttribute("src");
  const logo = (name) => `/logos/ncaa/${/(\d+)\.png$/.exec(schools.find((t) => t.team === name).logo)[1]}.webp`;
  await phone.open(); await phone.signIn(); await computer.open(); await computer.signIn(); await computer.icon.waitFor();
  const choose = async (d, words, q, by) => { await (await d.menu()).getByText(words).click(); await d.page.waitForSelector(".me-schools a"); if (q) await d.page.fill(".me-schools input", q); await by(); };
  await choose(phone, "Choose your school’s logo", "purdue", () => phone.page.keyboard.press("Enter"));
  await until("the logo on the phone", async () => await phone.icon.locator("img").count() && await src(phone) === logo("Purdue"));
  await until("the logo reaching the account", () => (about.get("id-k@x.com") || {}).school);
  await computer.back(); await until("the logo on the computer", async () => await computer.icon.locator("img").count() && await src(computer) === logo("Purdue"));
  await (await computer.menu()).getByText("Sign out").click(); await computer.says(/Sign in with Google/); await computer.signIn(); await computer.icon.locator("img").waitFor();
  world.down = true; await choose(phone, "Change your logo", "", () => phone.page.locator(".me-schools a").nth(5).click());
  await phone.page.getByText("Your logo didn’t save").waitFor(); same("the logo after a failed save", await src(phone), logo("Purdue"));
  world.down = false; await phone.page.keyboard.press("Escape"); await choose(phone, "Change your logo", "", () => phone.page.getByText("No logo").click());
  await until("the logo going away", async () => await phone.icon.innerText() === "K" && !about.get("id-k@x.com").school);
  quiet(phone, computer);
});
await check("the Privacy page says how to delete an account", async () => {
  const d = await device("i@x.com"); await d.page.goto(`${base}/`); await d.page.click('#app a[href="/privacy/"]');
  await d.page.waitForSelector("#app >> text=Delete account"); quiet(d);
});

await browser.close(); server.close();
if (failures.length) { console.error(`${failures.length} failed`); process.exit(1); }
