// A reader's picks in both places they're kept: this browser, and their account once they sign in (account.js). It has the
// line on Your picks that says so. The browser's copy always comes first, so picking works when the account can't be reached.

import { esc } from "./util.js";
import { LEAGUE } from "./league.js";
import { isDark } from "./colors.js";
import { offered, blocked, signedIn, signIn, who, signOut, leaving, removeAccount, load, send, settle } from "./account.js";

const WAIT = 800;   // how long after the last tap the account hears about it, in ms

// Google's own button, to its rules: https://developers.google.com/identity/branding-guidelines
const button = () => { const [fill, edge, ink] = isDark() ? ["#131314", "#8e918f", "#e3e3e3"] : ["#ffffff", "#747775", "#1f1f1f"]; return `<button data-set="google" style="display:inline-flex;align-items:center;gap:10px;height:40px;padding:0 12px;border:1px solid ${edge};border-radius:20px;background:${fill};color:${ink};font-size:14px;font-weight:500;white-space:nowrap"><img src="/assets/google.png" alt="" width="20" height="20">Sign in with Google</button>`; };

// b: bracket.json. clean(saved): the picks in a saved copy that can still stand. now(): the picks on the page. label(picks):
// a few words that tell two brackets apart. take(picks, undo): puts other picks on the page. draw(): draws this line again.
// shut(): the reader is in a group and brackets have locked, so the picks can't change (challenge.js).
function saves(b, { clean, now, label, take, draw, shut }) {
  const KEY = `bracket-${LEAGUE}-${b.season}`, row = { league: LEAGUE, season: b.season, projected: !!b.projected };
  // state: "out", "wait" (asking the account), "in", "ask" (two different brackets), "sure" (about to delete it), or "off"
  // (the account can't be reached). closed: the account said that brackets have locked
  let mine = null, me = null, theirs = null, state = signedIn() ? "wait" : "out", timer = 0, line = Promise.resolve(), over = false, closed = false;
  try { mine = JSON.parse(localStorage.getItem(KEY)); } catch (e) { /* storage blocked, or not ours */ }
  if (mine && !!mine.projected !== row.projected) mine = null;   // from before the real field was set
  const write = () => { try { localStorage.setItem(KEY, JSON.stringify(mine)); } catch (e) { /* storage blocked */ } };
  const show = (to) => { if (over) return; state = to; draw(); };

  // One save at a time, each with the newest picks. It throws when the account can't be reached.
  const push = () => (line = line.catch(() => {}).then(async () => {
    clearTimeout(timer); timer = 0;
    const { by, ...copy } = mine;   // by is only for this browser
    me = await who();
    if (!me) return show("out");
    try { await send(me, row, copy); } catch (e) { if (e.why !== "locked") throw e; await close(); }
  }));
  // What the account has is what counts from here on, so this browser goes back to it.
  async function close() {
    const copy = await load(me, row); if (over) return;
    closed = true;
    if (copy) adopt(copy);
    shut(); show("in");
  }
  const later = () => { clearTimeout(timer); timer = setTimeout(() => push().then(() => state === "off" && show("in"), () => show("off")), WAIT); };
  // the picks changed. The time always moves ahead of the copy they came from, even when two devices' clocks disagree.
  function put(saved) {
    mine = { ...(mine && mine.total ? { total: mine.total } : {}), ...saved, at: Math.max(Date.now(), ((mine && mine.at) || 0) + 1), ...(mine && mine.by ? { by: mine.by } : {}) };
    write();
    if (state === "in" || state === "off" || state === "sure") later();
  }
  function adopt(copy, undo) {
    const same = JSON.stringify(Object.entries(clean(copy)).sort()) === JSON.stringify(Object.entries(now()).sort());
    mine = { ...copy, by: me.id }; write();
    if (!same) take(clean(copy), undo);
  }
  // asks the account for its copy, and puts the two in step
  async function sync() {
    if (over || state === "ask" || timer) return;
    if (!signedIn()) { if (state !== "out") show("out"); return; }
    try {
      me = await who();
      if (!me) return show("out");
      const copy = await load(me, row); if (over || timer) return;
      const what = settle(mine && { ...mine, picks: now() }, copy && { ...copy, picks: clean(copy) }, me.id);
      if (what === "ask") { theirs = copy; return show("ask"); }
      if (what === "down") adopt(copy);
      if (what === "up") { mine = { at: Date.now(), ...mine, by: me.id }; write(); await push(); }
      if (state !== "out" && state !== "sure") show("in");
    } catch (e) { console.warn(e); show("off"); }
  }

  // ---------------------------------------------------------------- the line on the page
  const row1 = (left, right = "") => `<div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:6px 20px;min-height:52px;margin:10px var(--pad) 0;font-size:var(--t2)"><span style="min-width:0;overflow-wrap:anywhere">${left}</span><span style="display:flex;flex-wrap:wrap;gap:6px 20px">${right}</span></div>`;
  const link = (key, words, v = "") => `<button class="link" data-set="${key}" data-v="${v}">${esc(words)}</button>`;
  function html() {
    if (!offered()) return "";
    if (state === "out") { const other = blocked(); return other ? row1(`Open this page in ${other} to save your picks to an account.`) : row1("Save your picks", button()); }
    if (state === "ask") return row1("Your account has a different bracket.", link("keep", `Keep this one (${label(now())})`, "mine") + link("keep", `Use the saved one (${label(clean(theirs))})`, "theirs"));
    if (state === "sure") return row1("Delete your account and its saved brackets?", link("remove", "Delete") + link("stay", "Cancel"));
    if (state === "off") return row1("Your account can’t be reached. Your picks are saved in this browser.", link("again", "Try again"));
    if (closed) return row1("Brackets are locked", link("signout", "Sign out") + link("sure", "Delete account"));
    return row1(state === "wait" ? "Signing in" : `Saved to ${esc(me.email)}`, state === "wait" ? "" : link("signout", "Sign out") + link("sure", "Delete account"));
  }
  const quiet = (f) => (v) => { Promise.resolve(f(v)).catch((e) => { console.warn(e); show("off"); }); return false; };   // each one draws its own line
  const set = {
    google: quiet(() => signIn()), again: quiet(() => { show("wait"); return sync(); }), sure: quiet(() => show("sure")), stay: quiet(() => show("in")),
    signout: quiet(signOut),
    remove: quiet(async () => { clearTimeout(timer); timer = 0; await removeAccount(); if (mine) { delete mine.by; write(); } }),
    keep: quiet(async (v) => {
      const copy = theirs; theirs = null; show("in");
      if (v === "theirs") return adopt(copy, true);
      mine = { ...mine, at: Math.max(Date.now(), (copy.at || 0) + 1), by: me.id }; write();
      return push();
    }),
  };
  // A page that's put away sends what it has. One that comes back asks what's new, since the reader may have been on another device.
  const seen = () => { if (document.hidden) { if (timer) push().catch(() => {}); } else sync(); };
  // The reader signed out, here or from the top bar (me.js). The last tap is saved first.
  const last = async () => { if (timer) await push(); }, left = () => { if (!signedIn() && state !== "out") { clearTimeout(timer); timer = 0; show("out"); } };
  let on = false;
  // total: the reader's guess at the points in the title game, which breaks ties in a group
  const total = (n) => { if (n !== undefined && !closed) put({ projected: row.projected, picks: {}, ...mine, total: n }); return (mine && mine.total) || null; };
  // sends what's waiting, for a page that's about to ask the account for it
  const flush = async () => { if (timer) await push(); };
  return { saved: mine, put, html, set, total, flush, closed: () => closed, asks: () => state === "ask", start() { if (on) return; on = true; document.addEventListener("visibilitychange", seen); addEventListener("account", left); leaving.add(last); sync(); },
    stop() { if (timer) push().catch(() => {}); over = true; document.removeEventListener("visibilitychange", seen); removeEventListener("account", left); leaving.delete(last); } };
}

export { saves, button };
