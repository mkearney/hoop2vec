// The bracket challenge, on the Bracket page: groups of readers whose brackets are scored against each other. The bracket is
// the one on Your picks (fill.js), and it counts in every group its reader is in. The database says who's in a group and
// keeps everyone's picks to itself until brackets lock (supabase/challenge.sql). After that they can't change, so the page
// scores them itself, live.

import { $, $$, esc, fmt, inTZ } from "./util.js";
import { LEAGUE, IS_W, app } from "./league.js";
import { logo } from "./colors.js";
import { pick, words, say, curly, fitNames } from "./parts.js";
import { facts } from "./profile.js";
import { blocked, signedIn, who, call } from "./account.js";
import { button as google } from "./saves.js";
import { ranked } from "./fillmodel.js";
import { poolModel, groupOdds } from "./poolmodel.js";
import { pct } from "./fill.js";

// Whether everyone sees the tab. When it's false, only people who open a link to it do, and their browser remembers.
const OPEN = true, SENT = "challenge", KEPT = "challenge-public", TOP = 100, OURS = -1;   // TOP: how many people the public challenge lists. OURS: the site's own bracket, where a person has a number
function offered(view) {
  try { if (view === "challenge") localStorage.setItem(SENT, "1"); return OPEN || view === "challenge" || !!localStorage.getItem(SENT); } catch (e) { return OPEN || view === "challenge"; }
}
const ROUNDS = [[1, "R64"], [2, "R32"], [3, "S16"], [4, "E8"], [5, "F4"], [6, "Final"]];
const WHY = { taken: "Someone in this group has that name.", name: "Use 1 to 24 letters.", gone: "This group is gone.", locked: "Brackets are locked.", host: "Only the person who runs the site can do that." };
const FIELD = "height:40px;min-width:0;padding:0 12px;border:1px solid var(--ink-4);border-radius:4px;background:var(--bg);color:var(--ink);font:inherit;font-size:16px";
const LINE = "display:flex;flex-wrap:wrap;align-items:center;gap:10px 20px;min-height:52px;margin:0 var(--pad);font-size:var(--t2)";

// mine: the reader's own bracket, from fill.js (entry). moved(): the page is on another group, so its address changes
function challenge(mine, params, moved) {
  const S = { group: Number(params.get("group")) || 0, join: params.get("join") || "", person: Number(params.get("person")) || 0, round: Number(params.get("look")) || 1 };
  // ask: what the page is asking about: "name", "leave", "link", "rename", "people", "delete", "make", or a member's number.
  // typed: what's in the fields, which outlives a drawing
  let info = null, rows = null, people = 0, invited, down = false, ask = "", note = "", typed = {}, busy = false, over = false, timer = 0, turn = 0;
  const which = () => ({ p_league: LEAGUE, p_season: mine.b.season, p_projected: !!mine.b.projected });
  const group = () => ((info && info.groups) || []).find((g) => g.id === S.group);

  // ---------------------------------------------------------------- the account
  async function load() {
    const now = ++turn, late = () => over || now !== turn;
    try {
      const me = await who(), found = S.join ? await call("group_named", { p_code: S.join }, me) : undefined;
      if (me) await mine.flush();
      const news = await call("my_groups", which(), me);
      if (found && found.id) { S.group = found.id; S.join = ""; }
      if (!news.groups.some((g) => g.id === S.group)) S.group = (news.groups.find((g) => g.me) || news.groups[0] || {}).id || 0;
      const all = S.group && !S.join ? await everyone(news, me) : null;
      if (late()) return;
      invited = found; info = news; rows = all && all.rows; people = all ? all.people : 0; down = false;
      clearTimeout(timer); if ($('[data-part="challenge"]', app)) moved();
      const wait = info && !info.locked && info.locks_at ? Date.parse(info.locks_at) - Date.now() : 0;
      if (wait > 0 && wait < 6 * 3600e3) timer = setTimeout(load, wait + 1500);   // everyone's picks show up at the lock
    } catch (e) { if (late()) return; console.warn(e); down = !info; }
    draw(true);
  }
  // Everyone in the group. The public challenge can be a long list, and its picks are final once brackets lock, so this
  // browser keeps that one for a while.
  async function everyone(news, me) {
    const ask = () => call("standings", { p_group: S.group, p_league: LEAGUE, p_projected: !!mine.b.projected }, me), g = news.groups.find((x) => x.id === S.group);
    if (!g.open || !news.locked || news.host) return ask();
    const key = [S.group, LEAGUE, me ? me.id : "", g.me || ""].join("|");
    try { const kept = JSON.parse(localStorage.getItem(KEPT)); if (kept.key === key && Math.abs(Date.now() - kept.at) < 3600e3) return kept.all; } catch (e) { /* nothing kept */ }
    const all = await ask();
    try { localStorage.setItem(KEPT, JSON.stringify({ key, at: Date.now(), all })); } catch (e) { /* storage blocked, or full */ }
    return all;
  }
  // Runs one of the database's functions, then asks for the group again. after(what it returned)
  async function act(name, args, after = () => {}) {
    if (busy) return;
    busy = true; note = "";
    try { after(await call(name, args, await who())); ask = ""; typed = {}; await load(); } catch (e) { console.warn(e); note = WHY[e.why] || "That didn’t work. Try again."; draw(true); }
    busy = false;
  }

  // ---------------------------------------------------------------- the group's brackets
  function entries() {
    const F = mine.F;
    const ours = info.locked && mine.b.entry ? [{ id: OURS, name: "hoop2vec", guest: true }] : [];
    return ranked([...rows, ...ours].map((r) => {
      const picks = r.guest ? F.clean(mine.b.entry) : r.entry ? F.load(r.entry) : {}, w = F.worth(picks), t = r.entry && r.entry.total;
      return { ...r, ...w, picks, total: Number.isInteger(t) && t > 0 && t < 1000 ? t : null, out: !w.count };
    }), mine.b.final_total);
  }
  // Each person's chance to win the group, from the same tournaments as the pool odds on Your picks. It takes a moment, so
  // the old numbers stay until the new ones are in.
  let odds = null, working = null;
  function simulate() {
    const F = mine.F;
    if (!info || !info.locked || !rows || F.won.Final || !rows.some((r) => r.entry)) { odds = null; return; }
    if (working && working.F === F && working.rows === rows) return;
    if (odds && odds.group !== S.group) odds = null;
    const job = working = { F, rows }, on = () => !over && working === job, all = entries().filter((r) => !r.out && !r.guest), model = poolModel(F, mine.M, {}, { strangers: 0 });
    model.ready(on).then((ok) => ok && groupOdds(model, all.map((r) => r.picks), on)).then((ps) => { if (ps && on()) { odds = { group: S.group, of: new Map(all.map((r, i) => [r.id, ps[i]])) }; draw(); } });
  }
  const chance = (r) => (odds && odds.of.has(r.id) ? `${pct(odds.of.get(r.id))}%` : "–");
  const champ = (picks) => logo(picks.Final ? mine.team(picks.Final) : null);
  const table = (heads, body, placed = false) => `<table class="tbl plain" style="--row:44px"><colgroup>${placed ? `<col style="width:32px">` : ""}<col>${heads.map(() => `<col style="width:62px">`).join("")}</colgroup><thead><tr>${placed ? `<th scope="col" class="k"><span class="sr">Place</span></th>` : ""}<th scope="col" class="l"><span class="sr">Name</span></th>${
    heads.map(([x, tip]) => `<th scope="col"><span${say(tip)}>${x}</span></th>`).join("")}</tr></thead><tbody>${body}</tbody></table>`;
  const person = (r, mark = "") => `${mark}<span class="id"><span class="nm">${esc(r.name)}</span>${r.me ? "<small>you</small>" : r.guest ? "<small>model</small>" : ""}</span>`;
  function standings(g) {
    const removing = ask === "people" || typeof ask === "number";
    if (removing) return table([[""]], rows.map((r) => `<tr><td class="l"><span class="who">${person(r)}</span></td><td>${link("ask", ask === r.id ? "Sure?" : "Remove", ask === r.id ? "remove" : r.id)}</td></tr>`).join(""));
    if (!info.locked) return table([["Picked", `Of ${mine.F.all.length} games.`]], rows.map((r) => `<tr><td class="l"><span class="who">${person(r)}</span></td><td class="main">${r.picked}</td></tr>`).join(""));
    const playing = !mine.F.won.Final;
    return table([["Points", "1, 2, 4, 8, 16, and 32 for each game, round by round."], ["Possible", "If every pick that’s left is right."], ...(playing ? [["Win %", "The chance to finish first. A tie for first is split."]] : [])], shown(entries(), g).map((r) => (r.out
      ? `<tr><td class="k"></td><td class="l"><span class="who">${person(r, champ({}))}</span></td><td>–</td><td>–</td>${playing ? "<td>–</td>" : ""}</tr>`
      : `<tr class="go"><td class="k">${r.place ?? ""}</td><td class="l"><button class="who" style="width:100%;height:100%;text-align:left" data-set="person" data-v="${r.id}"${r.picks.Final ? ` aria-description="Picked ${esc(mine.name(r.picks.Final))} to win"` : ""}>${person(r, champ(r.picks))}</button></td><td class="main">${r.points}</td><td>${r.most}</td>${playing ? `<td>${r.guest ? "" : chance(r)}</td>` : ""}</tr>`)).join(""), true);
  }
  // the top of the public challenge, with the reader at the end of it when they're further down
  const shown = (all, g) => (g.open ? all.filter((r, i) => i < TOP || r.me || r.guest) : all);
  // one person's bracket, a round at a time
  function bracket() {
    const all = entries(), r = all.find((x) => x.id === S.person);
    if (!r || r.out) return "";
    const tie = r.total ? [["Title game points", r.total, mine.b.final_total ? `${mine.b.final_total} scored` : "", "The closest guess breaks a tie."]] : [];
    return `<div class="hd" style="padding-top:20px"><h2>${esc(r.name)}</h2>${link("person", "Back", 0)}</div>
      ${facts([r.guest ? null : ["Place", r.place, `of ${all.filter((x) => !x.out && !x.guest).length}`], ["Points", r.points, `${r.most} possible`], ["Expected", fmt(r.expected, 1), "", "What these picks can expect to finish with."], ["Upsets", r.upsets], r.guest || !odds ? null : ["Win %", chance(r), "", "The chance to finish first. A tie for first is split."], ...tie])}
      <div class="filters">${words("look", ROUNDS, S.round)}</div>${mine.board(S.round, r.picks, true)}`;
  }

  // ---------------------------------------------------------------- the page
  const link = (key, label, v = "") => `<button class="link" data-set="${key}" data-v="${esc(v)}">${esc(label)}</button>`;
  const field = (k, label, more = "") => `<input data-in="${k}" aria-label="${esc(label)}" placeholder="${esc(label)}" value="${esc(typed[k] ?? "")}" maxlength="24" autocomplete="off" style="${FIELD};flex:1 1 160px;max-width:280px"${more}>`;
  const form = (fields, go, label, cancel = true) => `<form style="${LINE};padding:8px 0">${fields}<button class="btn" data-set="go" data-v="${go}">${label}</button>${cancel ? `<button type="button" class="link" data-set="ask" data-v="">Cancel</button>` : ""}</form>`;
  const sure = (words, go, label) => `<div style="${LINE}"><span>${words}</span>${link("go", label, go)}${link("ask", "Cancel")}</div>`;
  const said = () => (note ? `<p class="acc" role="status">${esc(note)}</p>` : "");
  const address = (g) => `${location.origin}/${LEAGUE}/bracket/?view=challenge&join=${g.code}`;

  function entry() {   // the reader's own bracket, before it locks
    if (mine.asks()) return `<div style="${LINE}"><span>Your account has a different bracket.</span>${link("view", "Choose one", "yours")}</div>`;
    const n = mine.F.worth(mine.picks).count, all = mine.F.all.length;
    return `<div style="${LINE};justify-content:space-between"><span style="display:flex;align-items:center;gap:8px">${mine.picks.Final ? `<span class="who">${champ(mine.picks)}</span>` : ""}${link("view", n === all ? "Your picks" : n ? "Finish your picks" : "Make your picks", "yours")}</span>
      <label style="display:flex;align-items:center;gap:10px"${say("How many points both teams score in the title game. The closest guess breaks a tie.")}>Title game points <input data-in="total" inputmode="numeric" maxlength="3" value="${esc(typed.total ?? mine.total() ?? "")}" style="${FIELD};width:64px;text-align:right"></label></div>`;
  }
  // the public challenge, for someone who isn't in it
  const start = () => { const other = blocked(); return other ? `<p>Open this page in ${other} to sign in.</p>` : google(); };
  const enter = (g) => (signedIn() ? form(field("me", "Your name"), "enter", "Join", false) : `<div class="none"><p>Fill out one bracket and see how it does against everyone else’s.</p><div style="margin-top:14px">${start()}</div></div>`);
  function own(g) {   // what someone can do about being in the group
    if (!g.me) return "";
    if (ask === "name") return form(field("me", "Your name"), "name", "Save");
    if (ask === "leave") return sure(`Leave ${esc(g.name)}?`, "leave", "Leave");
    return `<div style="${LINE}">${link("ask", "Change your name", "name")}${link("ask", "Leave", "leave")}</div>`;
  }
  function host(g) {   // and what the person who runs it can
    if (!info.host) return "";
    const make = ask === "make" ? form(field("group", "Group name") + field("me", "Your name in it"), "make", "Make it") : "";
    if (!g) return `<section class="sec"><h2>New group</h2>${form(field("group", "Group name") + field("me", "Your name in it"), "make", "Make it", false)}</section>`;
    const tools = ask === "rename" ? form(field("group", "Group name"), "rename", "Save") : ask === "delete" ? sure(`Delete ${esc(g.name)} for everyone?`, "delete", "Delete") : ask === "link" ? sure("The old link will stop working.", "link", "Make a new one")
      : `<div style="${LINE}">${link("ask", "Rename", "rename")}${link("ask", typeof ask === "number" || ask === "people" ? "Done" : "Remove people", typeof ask === "number" || ask === "people" ? "" : "people")}${g.open ? "" : link("ask", "New link", "link") + link("ask", "Delete", "delete")}${link("ask", "New group", "make")}</div>`;
    return `<section class="sec"><h2>Invite people</h2><div style="${LINE}"><input readonly data-in="address" aria-label="The group’s link" value="${esc(address(g))}" style="${FIELD};flex:1 1 200px;max-width:420px"><button class="btn" data-set="copy">Copy</button></div>${make || tools}</section>`;
  }
  function body() {
    if (down) return `<div class="none"><p>${signedIn() ? "Your account can’t be reached." : "This page didn’t load."}</p><button class="btn" data-set="reload">Try again</button></div>`;
    if (S.join && invited === null) return `<div class="none"><p>This link doesn’t work anymore. Ask for a new one.</p></div>`;
    const title = S.join && invited ? `<h2 style="padding:28px var(--pad) 0">Join ${esc(invited.name)}</h2>` : "";
    if (!info) return "";
    if (!signedIn() && (title || !group())) return `${title}<div class="none"${title ? ` style="padding-top:12px"` : ""}><p>You fill out one bracket, and it counts in every group you’re in.</p><div style="margin-top:14px">${start()}</div></div>`;
    if (title) return title + form(field("me", "Your name"), "join", "Join", false) + said();
    const g = group();
    if (!g || !rows) return `${info.host ? "" : `<div class="none"><p>You’re not in a group yet. Open the link someone sent you.</p></div>`}${host()}${said()}`;
    if (S.person && info.locked) { const one = bracket(); if (one) return one; }
    const several = info.groups.length > 1, at = info.locks_at && new Date(info.locks_at);
    return `<div class="hd" style="padding-top:20px"><h2>${several ? pick("group", info.groups.map((x) => [x.id, x.name]), g.id, "Group").replace(`class="pick"`, `class="pick" style="font-size:inherit;font-weight:inherit"`) : esc(g.name)}</h2><a href="/${IS_W ? "mens" : "womens"}/bracket/?view=challenge&group=${g.id}">${IS_W ? "NCAAB" : "NCAAW"}</a></div>
      ${mine.b.projected && !info.locked ? `<p class="acc" style="padding-top:0">This field is a projection. Your picks start over when the real one is set.</p>` : ""}
      ${!info.locked && at ? `<p class="acc" style="padding-top:0">Brackets lock ${esc(inTZ(at, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" }))}</p>` : ""}
      ${g.open && !info.locked ? `<div style="padding-top:8px">${facts([["People", people]])}</div>` : ""}${g.me || info.locked ? "" : g.open ? enter(g) : ""}${g.me && !info.locked ? entry() : ""}${!g.open || info.locked || typeof ask === "number" || ask === "people" ? standings(g) : ""}${own(g)}${host(g)}${said()}`;
  }

  // Draws the tab again, but never under someone who's typing, unless they asked for something (asked).
  function draw(asked = false) {
    simulate();
    const el = $('[data-part="challenge"]', app); if (!el || over) return;
    const f = document.activeElement, at = f && el.contains(f) && f.dataset ? [f.dataset.set, f.dataset.v, f.dataset.in] : null;
    if (!asked && at && at[2]) return;
    el.innerHTML = body(); wire(el); el.style.maxWidth = $(".bks", el) ? "" : "760px";   // one person's bracket takes the whole page
    const to = at && $$("[data-set], [data-in]", el).find((x) => (at[2] ? x.dataset.in === at[2] : x.dataset.set === at[0] && x.dataset.v === at[1]));
    if (to) to.focus({ preventScroll: true });
  }
  function wire(el) {
    $$("form", el).forEach((f) => f.addEventListener("submit", (e) => e.preventDefault()));   // return works like its button
    $$("input[data-in]", el).forEach((x) => x.addEventListener("input", () => { typed[x.dataset.in] = x.value; }));
    const total = $('[data-in="total"]', el);
    if (total) total.addEventListener("change", () => { const n = parseInt(total.value, 10); delete typed.total; mine.total(n > 0 && n < 1000 ? n : null); total.value = mine.total() ?? ""; });
    $$("tr.go", el).forEach((tr) => tr.addEventListener("click", (e) => { if (!e.target.closest("button")) $("button", tr).click(); }));
    fitNames();
  }

  const g = () => ({ p_group: S.group }), text = (k) => typed[k] || "";
  const GO = {
    enter: () => act("join_group", { p_code: group().code, p_name: text("me") }), join: () => act("join_group", { p_code: S.join, p_name: text("me") }, (id) => { S.join = ""; S.group = id; }),
    name: () => act("rename_me", { ...g(), p_name: text("me") }), leave: () => act("leave_group", g(), () => { S.group = 0; }),
    make: () => act("make_group", { p_season: mine.b.season, p_name: text("group"), p_me: text("me") }, (id) => { S.group = id; }),
    rename: () => act("rename_group", { ...g(), p_name: text("group") }), link: () => act("new_link", g()), delete: () => act("delete_group", g(), () => { S.group = 0; }),
  };
  const here = (f) => (v) => { f(v); return false; };   // each one draws the tab by itself
  const set = {
    group: here((v) => { S.group = Number(v); ask = note = ""; typed = {}; load(); }), look: here((v) => { S.round = Number(v); draw(true); }), reload: here(load), go: here((v) => GO[v]()),
    person: here((v) => { S.person = Number(v); S.round = 1; draw(true); }),
    ask: here((v) => {
      note = "";
      if (v === "remove") { const id = ask; act("remove_member", { p_member: id }, () => {}).then(() => { if (!note) { ask = "people"; draw(true); } }); return; }
      ask = /^\d+$/.test(v) ? Number(v) : v; typed = {};
      if (ask === "name") typed.me = group().me;
      if (ask === "rename") typed.group = group().name;
      draw(true);
      const first = $(`[data-part="challenge"] form input`, app); if (first && ask) first.focus();
    }),
    copy: here(async () => {
      const box = $('[data-in="address"]', app), b = $('[data-set="copy"]', app);
      try { await navigator.clipboard.writeText(box.value); b.textContent = "Copied"; } catch (e) { box.select(); }
    }),
    google: here(() => mine.signIn()),
  };
  // The account has caught up with this browser's picks, or the other way around.
  function news() {
    const own = info && !info.locked && rows && rows.find((r) => r.me);
    draw();
    if (own && own.picked !== Object.keys(mine.picks).length) load();
  }
  const seen = () => { if (!document.hidden) load(); };
  let on = false;
  return {
    html: () => `<div data-part="challenge" style="max-width:760px">${body()}</div>`, set,
    after() {
      wire($('[data-part="challenge"]', app)); mine.on(news);
      if (!on) { on = true; document.addEventListener("visibilitychange", seen); addEventListener("account", load); }
      mine.start(); load();
    },
    update: () => { if (info && info.locked) draw(); },   // the scoreboard has news
    keep: () => ({ group: S.group || "", join: S.join, person: S.person || "", look: S.person && S.round > 1 ? S.round : "" }),
    leave() { over = true; clearTimeout(timer); document.removeEventListener("visibilitychange", seen); removeEventListener("account", load); },
  };
}

export { challenge, offered };
