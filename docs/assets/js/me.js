// The reader's picture in the top bar once they've signed in (account.js), on every page, and its menu: who they're signed
// in as, their picks, their school's logo, and signing out. app.js only loads this for someone who is.

import { $, $$, esc } from "./util.js";
import { LEAGUE } from "./league.js";
import { logo } from "./colors.js";
import { get } from "./data.js";
import { ICON, curly } from "./parts.js";
import { signedIn, known, refresh, setSchool, signOut } from "./account.js";

const root = document.documentElement, btn = document.getElementById("me");
// The picture: the school's logo in a ring, or the first letter of the email address.
const team = (s) => ({ logo: `https://a.espncdn.com/i/teamlogos/ncaa/500/${s.id}.png` });
const face = ({ email, school }, size) => `<span class="me-face${school ? "" : " me-letter"}" style="width:${size}px;height:${size}px;font-size:${size / 2}px" aria-hidden="true">${school ? logo(team(school)) : esc((email[0] || "").toUpperCase())}</span>`;
const STYLE = `.me-face { display: grid; place-items: center; flex: none; margin: 0 auto; border-radius: 50%; box-shadow: inset 0 0 0 1px var(--line); line-height: 1; font-weight: var(--bold); }
  .me-face .logo { width: 72%; height: 72%; } .me-letter { background: var(--ink); color: var(--bg); box-shadow: none; }
  .me-menu { max-width: calc(100vw - 16px); } .me-menu header { display: flex; align-items: center; gap: 12px; padding: 8px 12px 12px; } .me-menu header div { min-width: 0; overflow-wrap: anywhere; } .me-menu small { display: block; color: var(--ink-3); }
  .me-menu button { display: block; width: 100%; padding: 10px 12px; border-radius: 4px; text-align: left; font-weight: var(--mid); } .me-menu button:hover { background: var(--soft); } .me-menu [role=status] { padding: 0 12px 10px; color: var(--ink-2); }
  .me-schools a { cursor: pointer; }`;

let menu = null, drawn = "", waiting = null;   // waiting: a picture on its way to the account
function draw() {
  const me = known();
  btn.hidden = !me;
  if (!me) return shut();
  const now = face(waiting ? { ...me, ...waiting } : me, 28);
  if (now !== drawn) btn.innerHTML = drawn = now;
  btn.setAttribute("aria-label", `Account: ${me.email}`); btn.title = me.email;
}

// ---------------------------------------------------------------- the menu
function shut(focus = false) {
  if (!menu) return;
  menu.remove(); menu = null; btn.setAttribute("aria-expanded", "false");
  if (focus) btn.focus();
}
function show(note = "") {
  shut();
  const me = known(); if (!me) return;
  const pane = btn.closest("#pane"), r = btn.getBoundingClientRect();   // an iPhone's Home Screen app scrolls in a pane (shell.js)
  menu = document.createElement("div"); menu.className = "pop me-menu";
  menu.innerHTML = `<header>${face(me, 40)}<div><small>Signed in as</small>${esc(me.email)}</div></header>${note ? `<p role="status">${esc(note)}</p>` : ""}
    <a href="/${/^w/.test(LEAGUE) ? "womens" : "mens"}/bracket/?view=yours">Your picks</a><a href="/${/^w/.test(LEAGUE) ? "womens" : "mens"}/bracket/?view=challenge">Your groups</a><button data-me="school">${me.school ? "Change your logo" : "Choose your school’s logo"}</button><button data-me="out">Sign out</button>`;
  (pane || document.body).append(menu);
  menu.style.setProperty("--x", `${Math.max(8, Math.min(r.left - 14, innerWidth - menu.offsetWidth - 8))}px`);
  menu.style.setProperty("--y", `${r.bottom + (pane ? pane.scrollTop : scrollY)}px`);
  btn.setAttribute("aria-expanded", "true");
  if (btn.matches(":focus-visible")) $("a", menu).focus();
}
async function use(school) {
  waiting = { school }; draw();
  let note = "";
  try { await setSchool(school); } catch (e) { console.warn(e); note = "Your logo didn’t save. Try again."; }
  waiting = null; draw();
  if (note) show(note);
}

// ---------------------------------------------------------------- the list of schools
// Works like search (find in shell.js): type to narrow it, and arrows and return, or a tap, to choose.
const flat = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
async function choose() {
  const d = document.createElement("dialog"); d.className = "find me-schools"; document.body.append(d);
  d.innerHTML = `<form method="dialog"><input type="search" role="combobox" aria-expanded="true" aria-controls="schools" aria-autocomplete="list" enterkeyhint="go" placeholder="School" autocomplete="off" autocorrect="off" spellcheck="false" aria-label="Find your school">
    <button type="button" class="icon" aria-label="Close">${ICON.close}</button></form><div class="found" id="schools" role="listbox" aria-label="Schools"></div>`;
  const input = $("input", d), out = $(".found", d), none = known().school ? [{ name: "No logo" }] : [];
  let all = null, shown = [], on = -1, down = false;
  const mark = (i) => {
    on = i;
    $$("a", out).forEach((x, j) => { x.classList.toggle("on", j === on); x.setAttribute("aria-selected", j === on); });
    if (on < 0) input.removeAttribute("aria-activedescendant"); else input.setAttribute("aria-activedescendant", `school-${on}`);
  };
  const list = () => {
    const q = flat(input.value.trim()), starts = (s) => (` ${flat(s.name)}`.includes(` ${q}`) ? 0 : 1);
    shown = !all ? [] : q ? all.filter((s) => flat(`${s.name} ${s.also}`).includes(q)).sort((a, b) => starts(a) - starts(b)) : [...none, ...all];
    out.innerHTML = shown.map((s, i) => `<a id="school-${i}" role="option" tabindex="-1">${logo(s.id ? team(s) : null)}<b>${esc(curly(s.name))}</b></a>`).join("")
      || `<p class="none">${down ? "The list didn’t load." : all ? "Nothing by that name." : "Loading schools"}</p>`;
    mark(q && shown.length ? 0 : -1);
  };
  const pick = (i) => { const s = shown[i]; if (!s) return; d.close(); use(s.id ? { id: s.id, name: s.name } : null); };
  input.addEventListener("input", list);
  input.addEventListener("keydown", (e) => {
    const n = shown.length, by = { ArrowDown: 1, ArrowUp: -1 }[e.key]; if (!by || !n) return;
    e.preventDefault(); mark(on < 0 ? (by > 0 ? 0 : n - 1) : (on + by + n) % n); $$("a", out)[on].scrollIntoView({ block: "nearest" });
  });
  $("form", d).addEventListener("submit", (e) => { e.preventDefault(); pick(on); });
  out.addEventListener("click", (e) => { const a = e.target.closest("a"); if (a) pick($$("a", out).indexOf(a)); });
  $(".icon", d).addEventListener("click", () => d.close());
  d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
  d.addEventListener("close", () => { d.remove(); btn.focus({ preventScroll: true }); });
  list(); d.showModal(); input.focus();
  try {
    // every league's page has the same schools to pick from
    const { teams } = await get("/mens/data/ratings.json");
    all = teams.map((t) => ({ name: t.team, also: `${t.location || ""} ${t.abbr || ""}`, id: (/(\d+)\.png$/.exec(t.logo) || [])[1] })).filter((s) => s.id).sort((a, b) => a.name.localeCompare(b.name));
  } catch (e) { down = true; }
  list();
}

function account() {
  document.head.append(Object.assign(document.createElement("style"), { textContent: STYLE }));
  draw();
  btn.addEventListener("click", () => (menu ? shut() : show()));
  document.addEventListener("click", (e) => {
    if (!menu || btn.contains(e.target)) return;
    const b = e.target.closest("[data-me]"), inside = menu.contains(e.target);
    if (!inside || e.target.closest("a, button")) shut();
    if (inside && b) (b.dataset.me === "out" ? signOut : choose)();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") shut(true); });
  addEventListener("resize", () => shut());
  addEventListener("account", draw);
  addEventListener("storage", draw);   // another tab signed out, or changed the picture
  new MutationObserver(draw).observe(root, { attributeFilter: ["data-theme"] });   // logos have a dark version
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", draw);
  // the account may have a new picture from another device
  const ask = () => { if (!document.hidden && !waiting && signedIn()) refresh().catch((e) => console.warn(e)); };
  document.addEventListener("visibilitychange", ask); ask();
}

export { account };
