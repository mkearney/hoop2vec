// Browser test for the bracket challenge (docs/assets/js/challenge.js, supabase/challenge.sql). It sets up a real Postgres
// database from the files in supabase/, stands in for the rest of Supabase, and plays a tournament with a few people in a
// group: who can see what before brackets lock, what can change after, and how they're scored. It needs no network.
//
//   node tests/smoke/challenge.mjs [docs-dir] [pictures-dir]
//
// docs/ needs the published data first (scripts/site_data.sh pull) and the page shells (python -m hoop2vec site). Postgres
// has to be installed, but not running.
import { execFile, execFileSync } from "node:child_process";
import { existsSync, readdirSync } from "node:fs";
import { chown, mkdtemp, readFile, rm, stat } from "node:fs/promises";
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { tmpdir, userInfo } from "node:os";
import { extname, join, resolve } from "node:path";
import { promisify } from "node:util";

const { chromium } = createRequire(import.meta.url)("playwright"); // require() also honors NODE_PATH
const ROOT = resolve(process.argv[2] || "docs"), PICTURES = process.argv[3], REPO = resolve(import.meta.dirname, "../..");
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
const base = `http://localhost:${server.address().port}`;

// ---------------------------------------------------------------- the database
const versions = existsSync("/usr/lib/postgresql") ? readdirSync("/usr/lib/postgresql").sort((a, b) => b - a) : [], BIN = versions.length ? `/usr/lib/postgresql/${versions[0]}/bin/` : "";
const dir = await mkdtemp(join(tmpdir(), "challenge-")), root = userInfo().uid === 0;   // Postgres won't run as root
const id = root ? { uid: Number(execFileSync("id", ["-u", "postgres"])), gid: Number(execFileSync("id", ["-g", "postgres"])) } : {};
if (root) await chown(dir, id.uid, id.gid);
const pg = (cmd, ...args) => execFileSync(BIN + cmd, args, { ...id, cwd: dir, stdio: ["ignore", "ignore", "pipe"] });
pg("initdb", "-D", `${dir}/db`, "-U", "postgres", "-A", "trust", "--no-sync"); pg("pg_ctl", "-D", `${dir}/db`, "-o", `-k ${dir} -c listen_addresses= -c fsync=off`, "-l", `${dir}/log`, "-w", "start");
const psql = promisify(execFile);
async function sql(text) {
  const { stdout } = await psql(`${BIN}psql`, ["-h", dir, "-U", "postgres", "-qtAX", "-v", "ON_ERROR_STOP=1", "-v", "VERBOSITY=verbose", "-c", text], { maxBuffer: 1e8 });
  return stdout.trim();
}
const q = (v) => (v === null || v === undefined ? "null" : `'${(typeof v === "object" ? JSON.stringify(v) : String(v)).replace(/'/g, "''")}'`);
// what Supabase's own database has before ours: accounts, who's asking, and its habit of opening every new function to everyone
await sql(`create role anon; create role authenticated; create schema auth; create table auth.users (id uuid primary key, email text);
  create function auth.uid() returns uuid language sql stable as 'select nullif(current_setting(''request.me'', true), '''')::uuid';
  grant usage on schema auth, public to anon, authenticated;
  alter default privileges in schema public grant all on tables to anon, authenticated; alter default privileges in schema public grant execute on functions to anon, authenticated;`);
const files = await Promise.all(["setup.sql", "challenge.sql"].map((f) => readFile(join(REPO, "supabase", f), "utf8")));
for (const f of [...files, ...files]) await sql(f);   // twice, since they say it's safe to run them again
const people = {};
async function account(name) {
  const n = Object.keys(people).length + 1;
  people[name] = `00000000-0000-0000-0000-${String(n).padStart(12, "0")}`;
  await sql(`insert into auth.users values (${q(people[name])}, ${q(`${name}@x.com`)})`);
}
// someone (or nobody) asks the database for something, with only the rights a page has
const as = (uid, text) => sql(`begin; set local role ${uid ? "authenticated" : "anon"}; set local request.me = ${q(uid || "")}; ${text}; commit`);
async function rpc(uid, name, args) { return JSON.parse((await as(uid, `select to_jsonb(x) from public.${name}(${Object.entries(args).map(([k, v]) => `${k} => ${q(v)}`).join(", ")}) x`)) || "null"); }
const refused = async (what, f, why) => { try { await f(); } catch (e) { if (new RegExp(why).test(e.stderr || e.message)) return; throw e; } throw new Error(`${what} was allowed`); };

// ---------------------------------------------------------------- the stand-in for the rest of Supabase
const b64 = (x) => Buffer.from(JSON.stringify(x)).toString("base64url"), world = { down: false };
async function supabase(route) {
  const r = route.request(), u = new URL(r.url()), cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
  const json = (status, body) => route.fulfill({ status, headers: { ...cors, "content-type": "application/json" }, body: body ?? "" });
  if (r.method() === "OPTIONS") return json(200);
  if (world.down) return route.abort();
  const token = (r.headers().authorization || "").slice(7), me = token ? JSON.parse(Buffer.from(token.split(".")[1], "base64url")).sub : null;
  if (u.pathname === "/auth/v1/user") return json(200, JSON.stringify(user(Object.keys(people).find((k) => people[k] === me))));
  try {
    const f = /^\/rest\/v1\/rpc\/(\w+)$/.exec(u.pathname);
    if (f) return json(200, JSON.stringify(await rpc(me, f[1], r.postDataJSON())));
    if (r.method() === "POST") {
      const x = r.postDataJSON();
      await as(me, `insert into public.brackets (league, season, projected, saved) values (${q(x.league)}, ${x.season}, ${x.projected}, ${q(x.saved)}) on conflict (user_id, league, season, projected) do update set saved = excluded.saved`);
      return json(201);
    }
    const eq = (k) => q(u.searchParams.get(k).replace("eq.", ""));
    return json(200, await as(me, `select coalesce(jsonb_agg(jsonb_build_object('saved', saved)), '[]') from public.brackets where league = ${eq("league")} and season = ${eq("season")} and projected = ${eq("projected")}`));
  } catch (e) {
    const [, code, message] = /ERROR:\s+(\w+): (.*)/.exec(e.stderr || "") || [];
    return json(code === "42501" ? 403 : 400, JSON.stringify({ code, message: message || String(e) }));
  }
}
const user = (name) => ({ id: people[name], email: `${name}@x.com`, aud: "authenticated", app_metadata: {}, user_metadata: {}, created_at: "2026-12-29T00:00:00Z" });
const session = (name) => ({ access_token: `${b64({ alg: "none" })}.${b64({ sub: people[name], exp: Date.now() / 1000 + 36000 })}.x`, token_type: "bearer", expires_in: 36000, expires_at: Math.floor(Date.now() / 1000) + 36000, refresh_token: "r", user: user(name) });

// ---------------------------------------------------------------- the bracket
const drawn = JSON.parse(await readFile(join(ROOT, "mens/data/bracket.json"), "utf8")), SEASON = 2027;
let bracket = { ...drawn, season: SEASON, projected: false, results: {}, final_total: null, entry: null };
const browser = await chromium.launch(), failures = [];
async function device(name, { width = 390 } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height: width < 600 ? 844 : 900 }, deviceScaleFactor: PICTURES ? 2 : 1 }), page = await ctx.newPage(), errors = []; page.setDefaultTimeout(8000);
  await ctx.grantPermissions(["clipboard-read", "clipboard-write"], { origin: base });
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route((u) => !u.href.startsWith(base), (r) => r.abort());
  await page.route("https://*.supabase.co/**", supabase);
  await page.route("**/mens/data/bracket.json", (r) => r.fulfill({ json: bracket }));
  if (name) await ctx.addInitScript((s) => { if (!localStorage.getItem("account")) localStorage.setItem("account", s); }, JSON.stringify(session(name)));
  const d = { page, errors, name };
  d.open = async (q = "view=challenge") => { await page.goto(`${base}/mens/bracket/?${q}`); await page.waitForSelector(q.includes("yours") ? '[data-part="games"] tr' : q === "view=" ? ".tabs" : '[data-part="challenge"]'); };
  d.text = () => page.locator('[data-part="challenge"]').innerText();
  d.says = (re) => page.waitForFunction((s) => new RegExp(s).test((document.querySelector('[data-part="challenge"]') || {}).innerText), re.source, { timeout: 8000 })
    .catch(async () => { throw new Error(`the tab says "${await d.text()}", not ${re}`); });
  d.click = (k, v) => page.click(`[data-set="${k}"]${v !== undefined ? `[data-v="${v}"]` : ""}`);
  d.type = (k, v) => page.fill(`[data-in="${k}"]`, v);
  d.rows = () => page.$$eval('[data-part="challenge"] .tbl.plain tbody tr', (rs) => rs.map((r) => r.innerText.replace(/\s+/g, " ").trim()));
  d.points = () => page.$$eval('[data-part="challenge"] .tbl.plain tbody tr', (rs) => rs.map((r) => [...r.cells].slice(0, 3).map((c) => c.innerText.replace(/\s+/g, " ").trim()).join(" ").trim()));   // place, name, and points
  d.odds = () => page.$$eval('[data-part="challenge"] .tbl.plain tbody tr', (rs) => rs.map((r) => r.cells[4].innerText));
  d.picture = async (file) => { if (PICTURES) await page.screenshot({ path: join(PICTURES, `${file}.png`), fullPage: true }); };
  d.saved = async () => JSON.parse((await sql(`select saved from public.brackets where user_id = ${q(people[name])} and not projected`)) || "null");
  return d;
}
const same = (what, got, want) => { if (JSON.stringify(got) !== JSON.stringify(want)) throw new Error(`${what}: ${JSON.stringify(got).slice(0, 400)}, not ${JSON.stringify(want).slice(0, 400)}`); };
const until = async (what, f) => { for (let i = 0; i < 60; i++) { if (await f()) return; await new Promise((r) => setTimeout(r, 100)); } throw new Error(`${what} never happened`); };
async function check(name, f) {
  world.down = false;
  try { await f(); console.log(`ok   ${name}`); } catch (e) { failures.push(name); console.log(`FAIL ${name}: ${e.stderr || e.message}`); }
}
const quiet = (...ds) => { for (const d of ds) same("errors on the page", d.errors, []); };
const lock = (when) => sql(`update public.contests set locks_at = ${when} where league = 'mens' and season = ${SEASON} and not projected`);
const mine = { p_league: "mens", p_season: SEASON, p_projected: false }, group = (n) => ({ p_group: n, p_league: "mens", p_projected: false });

for (const n of ["kay", "ann", "bob", "cy", "dee", "eve"]) await account(n);
await sql(`insert into public.hosts select id from auth.users where email = 'kay@x.com'`); await lock("now() + interval '1 day'");
const kay = await device("kay"), ann = await device("ann"), bob = await device("bob", { width: 1280 }), cy = await device(null);
let link = "";
const PUBLIC = Number(await sql("select id from public.groups where open")), FAMILY = PUBLIC + 1;

// ---------------------------------------------------------------- the checks, in the order a tournament goes
await check("everyone sees the public challenge, and signing in is what it takes to join", async () => {
  await cy.open("view="); await cy.click("view", "challenge"); await cy.says(/Public challenge[^]*Brackets lock[^]*People\s+0[^]*Sign in with Google/); await cy.picture("public-signed-out");
  const d = await device("eve"); await d.open(); await d.type("me", "Eve"); await d.click("go", "enter"); await d.says(/People\s+1[^]*Make your picks/);
  same("a form to make a group", await d.page.locator("text=New group").count(), 0); same("the list of people", await d.rows(), []); await d.picture("public-joined");
  await cy.open(); await cy.says(/People\s+1/); same("what it says without an account", (await rpc(null, "standings", { ...group(PUBLIC) })).rows, []);
  quiet(d, cy);
});
await check("the host makes a group and copies its link", async () => {
  await kay.open(); await kay.click("ask", "make"); await kay.type("group", "Family"); await kay.page.locator('[data-in="me"]').last().fill("Kay"); await kay.click("go", "make");
  await kay.says(/^Family[^]*Brackets lock [^]*Invite people/); same("the people", await kay.rows(), ["Kay you 0"]);
  await kay.picture("host"); await kay.click("copy"); await kay.page.waitForSelector("text=Copied"); link = await kay.page.evaluate(() => navigator.clipboard.readText());
  if (!new RegExp(`^${base}/mens/bracket/\\?view=challenge&join=[0-9a-f]{20}$`).test(link)) throw new Error(`the link is ${link}`);
  await kay.click("view", "yours"); await kay.click("rest"); await until("the picks being saved", async () => Object.keys(((await kay.saved()) || {}).picks || {}).length === 63);
});
await check("the link names the group, and people join it with a name of their own", async () => {
  await cy.page.goto(link); await cy.says(/Join Family[^]*Sign in with Google/); await cy.picture("join-signed-out");
  await ann.page.goto(link); await ann.says(/Join Family/); await ann.click("go", "join"); await ann.says(/1 to 24 letters/);
  await ann.type("me", "kay"); await ann.click("go", "join"); await ann.says(/has that name/); await ann.type("me", "Ann <b>"); await ann.page.keyboard.press("Enter");
  await ann.says(/Make your picks/); same("the people", await ann.rows(), ["Kay 63", "Ann <b> you 0"]);
  same("the host's tools on someone else's page", await ann.page.locator('[data-set="copy"]').count(), 0);
  await ann.click("ask", "name"); await ann.type("me", "Ann"); await ann.click("go", "name"); await until("the new name", async () => (await ann.rows())[1] === "Ann you 0");
  await bob.page.goto(link); await bob.type("me", "Bob"); await bob.click("go", "join"); await bob.says(/Make your picks/);
  await bob.page.goto(link); await bob.says(/Make your picks/);   // the link still works for someone who's in
  quiet(ann, bob, cy);
});
await check("picks and the tiebreaker are saved, and stay hidden before the lock", async () => {
  await ann.click("view", "yours"); await ann.click("rest"); await ann.click("view", "challenge"); await ann.says(/Your picks/); await until("the count", async () => (await ann.rows())[1] === "Ann you 63");
  await ann.type("total", "141"); await ann.page.keyboard.press("Tab"); await until("the tiebreaker being saved", async () => ((await ann.saved()) || {}).total === 141);
  await bob.click("view", "yours"); await bob.page.locator("[data-line].go button").nth(1).click(); await bob.click("rest"); await until("the picks being saved", async () => Object.keys(((await bob.saved()) || {}).picks || {}).length === 63);
  const seen = await rpc(people.ann, "standings", group(FAMILY)); same("what Ann can see", seen.rows.map((r) => [r.name, r.picked, !!r.entry]), [["Kay", 63, false], ["Ann", 63, true], ["Bob", 63, false]]);
  same("what the host can see", (await rpc(people.kay, "standings", group(FAMILY))).rows.map((r) => !!r.entry), [true, false, false]);
  await ann.picture("before-the-lock"); quiet(ann, bob);
});
await check("the database keeps strangers out", async () => {
  await refused("a stranger's look at the group", () => rpc(people.eve, "standings", group(FAMILY)), "gone");
  await refused("a look without an account", () => rpc(null, "standings", group(FAMILY)), "gone");
  for (const x of [people.eve, null]) same("a stranger's groups", (await rpc(x, "my_groups", mine)).groups.map((g) => g.name), ["Public challenge"]);
  await refused("joining without an account", () => rpc(null, "join_group", { p_code: "x", p_name: "x" }), "permission denied");
  for (const t of ["hosts", "contests", "groups", "members"]) await refused(`reading ${t}`, () => as(people.ann, `select * from public.${t}`), "permission denied");
  same("other people's brackets", await as(people.ann, "select count(*) from public.brackets"), "1");
  for (const [f, a] of [["make_group", { p_season: SEASON, p_name: "x", p_me: "x" }], ["rename_group", { p_group: 1, p_name: "x" }], ["new_link", { p_group: 1 }], ["remove_member", { p_member: 1 }], ["delete_group", { p_group: 1 }]])
    await refused(`${f} by a member`, () => rpc(people.ann, f, a), "host");
  for (const f of ["challenge_host()", `challenge_lock('mens', ${SEASON}, false)`, "challenge_name('x')"]) await refused(f, () => as(people.ann, `select public.${f}`), "permission denied");
  same("a member's groups", (await rpc(people.ann, "my_groups", mine)).groups.map((g) => [g.name, g.me, !!g.code]), [["Family", "Ann", false], ["Public challenge", null, true]]);
});
await check("a new link stops the old one, and the host can remove someone", async () => {
  await rpc(people.eve, "join_group", { p_code: link.split("join=")[1], p_name: "Eve" });
  await kay.open(); await kay.says(/Eve/); await kay.click("ask", "people"); const eve = await sql(`select id from public.members where name = 'Eve' and group_id = ${FAMILY}`);
  await kay.click("ask", eve); await kay.click("ask", "remove"); await until("Eve leaving", async () => (await kay.rows()).length === 3 && !(await kay.text()).includes("Eve"));
  await kay.click("ask", ""); await kay.click("ask", "link"); await kay.click("go", "link"); await until("the new link", async () => (await kay.page.inputValue('[data-in="address"]')) !== link);
  await cy.page.goto(link); await cy.says(/doesn’t work anymore/); link = await kay.page.inputValue('[data-in="address"]');
  quiet(kay, cy);
});
await check("after the lock, everyone's picks show and nobody's can change", async () => {
  await ann.open("view=yours"); await ann.page.waitForSelector("text=Saved to ann@x.com"); const before = await ann.saved();
  // Dee fills out a bracket without joining, so nothing stops it from changing later
  const dee = await device("dee"); await dee.open("view=yours"); await dee.click("rest"); await until("Dee's picks", async () => !!(await dee.saved()));
  await lock("now()");
  await ann.click("over"); await ann.page.waitForSelector("text=Brackets are locked");
  same("the bracket in the account", await ann.saved(), before); same("the picks on the page", await ann.page.evaluate((k) => Object.keys(JSON.parse(localStorage.getItem(k)).picks).length, `bracket-mens-${SEASON}`), 63);
  same("lines that still take a tap", await ann.page.locator("[data-line].go").count(), 0);
  await dee.click("over"); await dee.page.locator("[data-line].go button").first().click(); await until("Dee's late picks", async () => Object.keys((await dee.saved()).picks).length === 1);
  await dee.page.goto(link); await dee.type("me", "Dee"); await dee.click("go", "join"); await dee.says(/Dee/); await until("the standings", async () => (await dee.points()).at(-1) === "Dee you –");
  same("everyone's picks", (await rpc(people.dee, "standings", group(FAMILY))).rows.map((r) => [r.name, r.picked, !!r.entry]), [["Kay", 63, true], ["Ann", 63, true], ["Bob", 63, true], ["Dee", 0, false]]);
  quiet(ann, dee);
});
await check("the standings follow the games, and the closest guess breaks a tie", async () => {
  // The tournament goes the way Kay and Ann picked it. Bob is wrong about at least one game.
  const picks = (await kay.saved()).picks, bobs = (await bob.saved()).picks, games = [];
  (function rec(n) { if (n.children) { n.children.forEach(rec); if (n.round) games.push(n); } })(drawn.pool);
  const lineTeams = {}; (function rec(n) { if (n.children && n.round) return n.children.forEach(rec); const t = n.children ? n.children[0] : n; lineTeams[`${n.region}|${t.seed}`] = t.team; })(drawn.pool);
  const opening = []; (function rec(n) { if (n.children) { n.children.forEach(rec); if (!n.round) opening.push([n.slot, n.children[0].team]); } })(drawn.pool);
  const play = (rounds) => ({ ...bracket, results: Object.fromEntries([...opening, ...games.filter((g) => g.round <= rounds).map((g) => [g.slot, lineTeams[picks[g.slot]]])]) });
  const worth = (p, rounds) => games.filter((g) => g.round <= rounds && p[g.slot] === picks[g.slot]).reduce((s, g) => s + 2 ** (g.round - 1), 0);
  bracket = play(2); await ann.open(); await ann.says(/Points/); const two = await ann.points();
  same("the points after two rounds", two, ["1 Ann you 64", "1 Kay 64", `3 Bob ${worth(bobs, 2)}`, "Dee –"]); await until("the chances to win", async () => /^\d+%$/.test((await ann.odds())[0]));
  const odds = (await ann.odds()).map((x) => parseInt(x, 10)); if (odds[0] !== odds[1] || Math.abs(odds[0] + odds[1] + odds[2] - 100) > 2 || !Number.isNaN(odds[3])) throw new Error(`the chances to win are ${odds}`);
  // our own bracket goes by its points and takes nobody's place
  bracket = { ...bracket, entry: bobs }; await ann.open(); await until("our bracket", async () => (await ann.points()).length === 5);
  same("the points with ours", (await ann.points()).slice(2, 4), [`3 Bob ${worth(bobs, 2)}`, `hoop2vec model ${worth(bobs, 2)}`]); await until("the chances", async () => /%/.test((await ann.odds())[0])); await ann.picture("standings");
  await ann.click("person", "-1"); await ann.says(/hoop2vec[^]*Back/); same("a place for ours", /Place/.test(await ann.text()), false); await ann.click("person", "0");
  await ann.click("person", String((await rpc(people.ann, "standings", group(FAMILY))).rows.find((r) => r.name === "Bob").id)); await ann.says(/Bob[^]*Back/); await ann.says(new RegExp(`Points\\s+${worth(bobs, 2)}`)); await ann.picture("person");
  await ann.click("look", "2"); if (await ann.page.locator('[data-part="challenge"] [data-line].go').count()) throw new Error("Bob's picks take a tap");
  bracket = { ...play(6), final_total: 145 }; await bob.open(); await bob.says(/Points/);
  bracket.entry = null; await bob.open(); await bob.says(/Points/); same("the columns at the end", /Win %/.test(await bob.text()), false);
  same("the points at the end", await bob.points(), ["1 Ann 192", "2 Kay 192", `3 Bob you ${worth(bobs, 6)}`, "Dee –"]); await bob.picture("standings-computer");
  quiet(ann, bob);
});
await check("the public challenge lists the best 100 and the reader, and the host can take a name off it", async () => {
  // 120 strangers with Bob's picks, one with nothing, and one whose name has to go. Dee is in it with one pick made too late.
  await sql(`insert into auth.users select gen_random_uuid(), 'stranger' || i from generate_series(1, 122) i;
    insert into public.brackets (user_id, league, season, projected, saved) select u.id, b.league, b.season, false, b.saved from auth.users u, public.brackets b where u.email ~ '^stranger' and u.email <> 'stranger122' and b.user_id = ${q(people.bob)};
    alter table public.brackets disable trigger touch; update public.brackets b set updated_at = now() - interval '1 day' from auth.users u where u.id = b.user_id and u.email ~ '^stranger'; alter table public.brackets enable trigger touch;
    insert into public.members (group_id, user_id, name) select ${PUBLIC}, id, case email when 'stranger121' then 'Rude' else replace(email, 'stranger', 'S') end from auth.users where email ~ '^stranger'`);
  await rpc(people.kay, "join_group", { p_code: await sql(`select code from public.groups where open`), p_name: "Kay" });
  await cy.open(); await cy.says(/Points/); const rows = await cy.rows(); same("the list", [rows.length, rows[0].startsWith("1 Kay 192"), rows.some((r) => /S122|Eve/.test(r))], [100, true, false]); await cy.picture("public-standings");
  await kay.open(`view=challenge&group=${PUBLIC}`); await kay.says(/Rude/); const rude = await sql("select id from public.members where name = 'Rude'"), uid = await sql("select user_id from public.members where name = 'Rude'");
  await kay.click("ask", "people"); await kay.click("ask", rude); await kay.click("ask", "remove"); await until("the name going", async () => !(await kay.text()).includes("Rude"));
  await rpc(uid, "leave_group", { p_group: PUBLIC }); await rpc(uid, "join_group", { p_code: await sql(`select code from public.groups where open`), p_name: "Rude again" });
  same("what others see after they try to come back", (await rpc(null, "standings", group(PUBLIC))).rows.filter((r) => /Rude/.test(r.name)), []);
  // Eve has no bracket, so she's at the end, on her own page only
  const eve = await device("eve"); await eve.open(); await eve.says(/Points/); same("the reader's own line", (await eve.points()).at(-1), "Eve you –"); same("the length of the list", (await eve.rows()).length, 101);
  quiet(cy, kay, eve);
});
await check("a page that can't reach the account says so, and people can leave", async () => {
  const d = await device("dee"); world.down = true; await d.open(); await d.says(/can’t be reached/); world.down = false; await d.click("reload"); await d.says(/Family/);
  await d.click("ask", "leave"); await d.click("go", "leave"); await d.says(/^Public challenge/); quiet(d);
});
await check("a bracket that was tampered with only hurts its owner", async () => {
  await lock("now() + interval '1 day'");
  await as(people.bob, `update public.brackets set saved = '{"picks": 7, "code": "${"?".repeat(63)}", "total": "<b>"}'`); await lock("now()");
  await ann.open(); await ann.says(/Points/); same("the standings", await ann.points(), ["1 Ann you 192", "2 Kay 192", "Bob –"]); quiet(ann);
});
await check("a practice run on the projected field locks and opens again", async () => {
  const real = bracket, practice = (when) => sql(`update public.contests set locks_at = ${when} where season = ${SEASON} and projected`);
  bracket = { ...bracket, projected: true, results: {}, final_total: null };
  await kay.open("view=yours"); await kay.click("rest"); await until("the projected picks", async () => (await sql(`select count(*) from public.brackets where user_id = ${q(people.kay)} and projected`)) === "1");
  await kay.open(); await kay.says(/Kay you 63|Kay\s+you\s+63/); same("a lock time", /lock/.test(await kay.text()), false);
  await practice("now()"); await kay.open(); await until("the standings", async () => (await kay.rows())[0] === "1 Kay you 0 192 >99%");
  await practice("'infinity'"); await kay.open(); await kay.says(/Kay\s+you\s+63/); same("the real bracket", Object.keys((await kay.saved()).picks).length, 63);
  bracket = real; quiet(kay);
});
await check("deleting an account takes its place in the group with it", async () => {
  await rpc(people.bob, "delete_account", {}); same("the people", await sql(`select string_agg(name, ',' order by id) from public.members where group_id = ${FAMILY}`), "Kay,Ann");
});

await browser.close(); server.close(); pg("pg_ctl", "-D", `${dir}/db`, "-m", "immediate", "stop"); await rm(dir, { recursive: true, force: true });
if (failures.length) { console.error(`${failures.length} failed`); process.exit(1); }
