// Signing in with Google, and what an account keeps: brackets, and the school logo that stands for its reader (me.js).
// It's optional: picks always stay in the browser too, and an account only carries them to the reader's other devices.
//
// Google sends the reader back to /signin/ (signin.js) with a signed note that says who they are. Supabase checks it and
// opens the account. The addresses and the key below are meant to be public: what a reader can get to is decided by the
// rules in supabase/setup.sql. No page here, only the account.

const HOST = "https://oclxsdkiblqfjrslwdpe.supabase.co", KEY = "sb_publishable_UxKWeCkuz1VC-DrevV9TEQ_JrhxO5My";
const GOOGLE = "94492812829-00i5801k1bsq12jb27so1ktitg29j4jf.apps.googleusercontent.com";
// Whether readers can sign in. If something breaks, false hides the button, and people who are signed in stay that way.
const OPEN = true;

const SESSION = "account", GOING = "signing-in", SCHOOL = "account-school";   // what's kept in localStorage
const kept = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); return true; } catch (e) { return false; } },
  drop(k) { try { localStorage.removeItem(k); } catch (e) { /* storage blocked */ } },
};
const signedIn = () => !!kept.get(SESSION);
const offered = () => OPEN || signedIn();
// Hears about it when the account on this page changes or goes away. leaving: what to finish before it does.
const changed = () => dispatchEvent(new Event("account")), leaving = new Set();
// Google won't sign anyone in inside the browser an app opens links with. This names the one to use instead, or nothing.
function blocked(ua = navigator.userAgent, home = navigator.standalone) {
  const inside = /\b(FBAN|FBAV|Instagram|Twitter|Snapchat|LinkedInApp|Pinterest|musical_ly|BytedanceWebview|TikTok|Line\/)/i.test(ua);
  if (/Android/.test(ua)) return inside || /; wv\)/.test(ua) ? "Chrome" : "";
  return /iP(hone|ad|od)/.test(ua) && !home && (inside || !/Safari\//.test(ua)) ? "Safari" : "";
}

// The library that keeps a reader signed in. It only loads for someone who is, or is about to be.
let client = null;
const auth = () => (client ||= import("../vendor/auth-2.121.0.js").then(({ AuthClient }) => new AuthClient({
  url: `${HOST}/auth/v1`, headers: { apikey: KEY }, storageKey: SESSION, detectSessionInUrl: false })).catch((e) => { client = null; throw e; }));

// ---------------------------------------------------------------- in and out
const text = (bytes) => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const chance = () => text(crypto.getRandomValues(new Uint8Array(32)));
// Off to Google. to: the page to come back to. nonce ties Google's note to this request, and Google only sees its hash.
async function signIn(to = location.pathname + location.search) {
  const state = chance(), nonce = chance(), hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(nonce));
  if (!kept.set(GOING, JSON.stringify({ state, nonce, to, at: Date.now() }))) return false;   // there's nowhere to keep the account either
  location.assign(`https://accounts.google.com/o/oauth2/v2/auth?${new URLSearchParams({ client_id: GOOGLE, redirect_uri: `${location.origin}/signin/`,
    response_type: "id_token", scope: "openid email", prompt: "select_account", state, nonce: [...new Uint8Array(hash)].map((b) => b.toString(16).padStart(2, "0")).join("") })}`);
  return true;
}
// Back from Google. said: what came after the # in the address. Returns where to go next, and whether it went wrong.
async function finish(said) {
  const q = new URLSearchParams(said);
  let going = null;
  try { going = JSON.parse(kept.get(GOING)); } catch (e) { /* not ours */ }
  kept.drop(GOING);
  const to = going && /^\/(?![/\\])/.test(going.to) ? going.to : "/";
  if (q.get("error") === "access_denied") return { to };   // they changed their mind
  if (!going || !q.get("id_token") || q.get("state") !== going.state || Date.now() - going.at > 3600e3) return { to, failed: true };
  try {
    const { data, error } = await (await auth()).signInWithIdToken({ provider: "google", token: q.get("id_token"), nonce: going.nonce });
    if (error) console.error(error); else keepSchool(data.user);
    return { to, failed: !!error };
  } catch (e) { console.error(e); return { to, failed: true }; }
}
// Who's signed in: { id, email, token }, or nothing. It throws when the account can't be reached right now.
async function who() {
  if (!signedIn()) return null;
  const { data } = await (await auth()).getSession(), s = data && data.session;
  if (s) return { id: s.user.id, email: s.user.email, token: s.access_token };
  if (signedIn()) throw new Error("the account can't be reached");
  kept.drop(SCHOOL); changed();
  return null;   // it ran out, or was deleted on another device
}
async function signOut() {
  for (const f of leaving) await f().catch((e) => console.warn(e));
  try { await (await auth()).signOut({ scope: "local" }); } catch (e) { console.warn(e); }   // this browser forgets it either way
  kept.drop(SESSION); kept.drop(SCHOOL); changed();
}

// ---------------------------------------------------------------- the reader's school
// It's { id, name }, where id is the number in its logo's address. The account keeps it with the email address
// (user_metadata), and this browser has a copy, so the top bar can show it right away.
function keepSchool(user) {
  const s = user && user.user_metadata && user.user_metadata.school;
  if (s) kept.set(SCHOOL, JSON.stringify(s)); else kept.drop(SCHOOL);
}
// who this browser says is signed in, without asking the account: { email, school }, or nothing
function known() {
  try {
    const { email } = JSON.parse(kept.get(SESSION)).user, s = JSON.parse(kept.get(SCHOOL));
    return { email: String(email || ""), school: s && /^\d{1,9}$/.test(s.id) ? { id: String(s.id), name: String(s.name || "") } : null };
  } catch (e) { return null; }
}
// asks the account for the school, which may have changed on another device
async function refresh() {
  if (!(await who())) return;
  const { data, error } = await (await auth()).getUser();
  if (error && signedIn()) throw error;
  if (data.user) keepSchool(data.user);
  changed();
}
// school: { id, name }, or null for none. It throws when the account can't be reached.
async function setSchool(school) {
  const { data, error } = await (await auth()).updateUser({ data: { school } });
  if (error) throw error;
  keepSchool(data.user); changed();
}

// ---------------------------------------------------------------- the brackets
async function ask(path, me, opts = {}) {
  const r = await fetch(`${HOST}/rest/v1/${path}`, { ...opts, headers: { apikey: KEY, ...(me ? { authorization: `Bearer ${me.token}` } : {}), "content-type": "application/json", ...opts.headers } });
  if (r.ok) return r;
  const { code, message } = await r.json().catch(() => ({}));   // P0001: one of our own rules said no, in a word (supabase/challenge.sql)
  throw Object.assign(new Error(`account: HTTP ${r.status}`), { why: code === "P0001" ? message : "" });
}
// Runs one of the database's functions. A reader who hasn't signed in can only run the ones that are open to everyone.
async function call(name, args, me = null) {
  const r = await ask(`rpc/${name}`, me, { method: "POST", body: JSON.stringify(args) }), said = await r.text();
  return said ? JSON.parse(said) : null;
}
// row: { league, season, projected }, which bracket it is. saved: the picks, as the browser keeps them.
const load = async (me, row) => ((await (await ask(`brackets?select=saved&${Object.entries(row).map(([k, v]) => `${k}=eq.${v}`).join("&")}`, me, { cache: "no-store" })).json())[0] || {}).saved || null;
const send = (me, row, saved) => ask("brackets?on_conflict=user_id,league,season,projected", me, { method: "POST", keepalive: true, headers: { prefer: "resolution=merge-duplicates,return=minimal" }, body: JSON.stringify({ ...row, saved }) });
async function removeAccount() {
  const me = await who();
  if (me) await ask("rpc/delete_account", me, { method: "POST", body: "{}" });
  await signOut();
}

// Which copy of a bracket stands, this browser's or the account's. Each is { picks, at (when it last changed), by (the
// account this browser's copy has been in step with) }, or nothing. Returns "up", "down", "same", or "ask" when two different
// brackets meet for the first time.
function settle(here, there, id) {
  const some = (x) => !!x && Object.keys(x.picks || {}).length > 0, list = (x) => JSON.stringify(Object.entries(x.picks).sort());
  if (here && here.by === id) return !there || here.at > there.at ? "up" : here.at < there.at ? "down" : "same";
  if (!some(here)) return there ? "down" : "same";
  if (!some(there)) return "up";
  return list(here) === list(there) ? "down" : "ask";
}

export { offered, blocked, signedIn, signIn, finish, who, signOut, leaving, known, refresh, setSchool, removeAccount, load, send, settle, call };
