// Your picks, on the Bracket page: a round at a time, a tap picks a team, and its line lights up in its color. The picks
// stay in this browser. js/fillmodel.js has the rules and the math.

import { $, $$, esc, fmt } from "./util.js";
import { LEAGUE, ROUND_NAMES, app } from "./league.js";
import { TEAMS } from "./data.js";
import { logo, teamVars, css } from "./colors.js";
import { ICON, words, say, whole, curly } from "./parts.js";
import { facts } from "./profile.js";
import { fillModel, POINTS } from "./fillmodel.js";

const ROUNDS = [[1, "R64"], [2, "R32"], [3, "S16"], [4, "E8"], [5, "F4"], [6, "Final"]];

// round: the one to open on. usual: how many upsets a tournament has, and a line that says so
function fill(b, M, round, usual) {
  const F = fillModel(b, M), KEY = `bracket-${LEAGUE}-${b.season}`, started = Object.keys(F.won).length > 0;
  let picks = {}, before = null;   // before: the picks to go back to after filling in the rest or starting over
  try { picks = F.load(JSON.parse(localStorage.getItem(KEY))); } catch (e) { /* storage blocked, or not ours */ }
  const store = () => { try { localStorage.setItem(KEY, JSON.stringify(F.save(picks))); } catch (e) { /* storage blocked */ } };
  const full = () => !F.open(picks), S = { round: round === "all" ? (full() ? "all" : 1) : Number(round) || ROUNDS.map(([r]) => r).find((r) => F.open(picks, r)) || (full() ? "all" : 1) };
  const team = (k) => TEAMS[F.lines[k].teams[0].name], name = (k) => F.lines[k].teams.map((t) => curly(t.name)).join(" / ");
  const out = (n, k) => F.reach(n, k) === 0;

  // ---------------------------------------------------------------- a game
  // the end of a line: the chance against the other side (or to win the game at all, once that side is out), or what the
  // pick earned
  function end(n, k, other) {
    const on = picks[n.slot] === k, won = F.won[n.slot];
    const text = won ? (on ? (won === k ? `+${POINTS[n.round]}` : "0") : "") : out(n, k) ? "–" : other ? `${whole(out(n, other) ? F.reach(n, k) : F.beats(n, k, other))}%` : "";
    return `<span class="slab${on && !out(n, k) ? "" : " off"}" style="--high:28px;--end:12px">${text}</span>`;
  }
  const note = (n, k) => (F.won[n.slot] === k ? "won" : out(n, k) ? "out" : "");
  function row(n, k, other, i) {
    if (!k) {   // waiting on a pick in the round before
      const from = F.sides(n.children[i], picks).filter(Boolean).map(name).join(" or ");
      return `<tr class="${i ? "next" : ""}"><td class="k"></td><td class="l"><span class="who"><span class="logo"></span><span class="nm" style="font-weight:var(--read);color:var(--ink-3)">${esc(from || "No pick yet")}</span></span></td><td></td></tr>`;
    }
    const L = F.lines[k], v = `${n.slot}>${k}`, small = note(n, k), who = `${logo(L.teams.length > 1 ? null : team(k))}<span class="id"><span class="nm">${esc(name(k))}</span>${small ? `<small>${small}</small>` : ""}</span>`;
    return `<tr data-line="${esc(v)}" class="${F.won[n.slot] ? "" : "go"}${i ? " next" : ""}" style="${css(teamVars(team(k)))}"><td class="k">${L.seed}</td><td class="l">${
      F.won[n.slot] ? `<span class="who">${who}</span>` : `<button class="who" style="width:100%;height:100%;text-align:left" data-set="team" data-v="${esc(v)}" aria-pressed="${picks[n.slot] === k}">${who}</button>`}</td><td class="r">${end(n, k, other)}</td></tr>`;
  }
  const game = (n) => { const [x, y] = F.sides(n, picks); return row(n, x, y, 0) + row(n, y, x, 1); };
  const list = (title, gs) => `<section class="bk" style="--row:38px;--c:88px"><h2>${esc(title)}</h2><table class="tbl plain"><thead><tr><th scope="col" class="k"><span class="sr">Seed</span></th><th scope="col" class="l"><span class="sr">Team</span></th><th scope="col" class="r"><span${
    say("The model’s chance to win this game if the two teams meet.")}>Chance</span></th></tr></thead><tbody>${gs.map(game).join("")}</tbody></table></section>`;
  function board() {
    const gs = F.all.filter((n) => n.round === S.round);
    return `<div class="bks">${S.round > 4 ? list(ROUND_NAMES[S.round], gs) : b.regions.map((r) => list(r, gs.filter((n) => n.region === r))).join("")}</div>`;
  }

  // ---------------------------------------------------------------- around the games
  function sums() {
    const w = F.worth(picks), scale = "A pool that pays 1, 2, 4, 8, 16, and 32 points for each game, round by round.";
    return facts([["Picked", w.count, `of ${F.all.length}`], ...(started ? [["Points", w.points, `${w.most} possible`, `${scale} Possible is if every pick you have left is right.`]] : []),
      [started ? "Expected" : "Expected points", fmt(w.expected, 1), started ? "" : `${F.all.reduce((s, n) => s + POINTS[n.round], 0)} possible`, `What your picks can expect. ${scale}`], ["Upsets", w.upsets, usual.note, usual.tip]]);
  }
  const link = (key, label, tip = "") => `<button class="link" data-set="${key}"${say(tip)}>${label}</button>`;
  const tools = () => [full() ? "" : link("rest", "Fill in the rest", "Takes the better chance in every game you haven’t picked."), Object.keys(picks).length ? link("over", "Start over") : "", before ? link("undo", "Undo") : ""].join("");
  // on to the next round once this one is picked
  function next() {
    if (S.round === "all" || F.open(picks, S.round)) return "";
    const to = S.round < 6 ? S.round + 1 : full() ? "all" : 0;
    return to ? `<button class="btn" data-set="round" data-v="${to}">${to === "all" ? "Whole bracket" : ROUND_NAMES[to]}<span style="display:flex;margin-left:8px">${ICON.right}</span></button>` : "";
  }
  const rounds = () => words("round", [...ROUNDS, ...(full() ? [["all", "All"]] : [])], S.round);
  // everything a tap can change, besides the game itself
  const refresh = () => { for (const [k, html] of [["rounds", rounds], ["sums", sums], ["tools", tools], ["next", next]]) { const el = $(`[data-part="${k}"]`, app); if (el) el.innerHTML = html(); } };
  // finished(tree): the finished bracket, as the Bracket tab draws one
  const html = (finished) => `<div class="filters" data-keep="rounds" data-part="rounds">${rounds()}</div>
    <div data-part="sums" style="padding-top:12px">${sums()}</div>
    <div class="line" data-part="tools" style="display:flex;justify-content:flex-start;gap:20px;padding:10px var(--pad) 0;font-size:var(--t2)">${tools()}</div>
    ${b.projected ? `<p class="acc" style="padding-bottom:12px">This field is a projection. Your picks start over when the real one is set.</p>` : ""}
    ${S.round === "all" ? finished(F.tree(picks)) : board()}<div data-part="next" style="padding:20px var(--pad) 28px">${next()}</div>`;

  function choose(v) {
    const [slot, k] = v.split(">");
    picks = F.choose(picks, slot, k); before = null; store();
    const n = F.all.find((x) => x.slot === slot), two = F.sides(n, picks);
    two.forEach((x, i) => {   // only the two lines change, so the page stays put under the finger
      const tr = x && $$("[data-line]", app).find((el) => el.dataset.line === `${slot}>${x}`); if (!tr) return;
      $(".r", tr).innerHTML = end(n, x, two[1 - i]); $("button", tr).setAttribute("aria-pressed", picks[slot] === x);
    });
    refresh();
    return false;
  }
  const swap = (to) => { const was = picks; picks = to; before = was; store(); if (S.round === "all" && !full()) S.round = 1; return ""; };
  // the whole line takes a tap, not only the name
  const after = () => $$("tr[data-line].go", app).forEach((tr) => tr.addEventListener("click", (e) => { if (!e.target.closest("button")) $("button", tr).click(); }));
  return { S, html, after, set: { team: choose, round: (v) => { S.round = v === "all" ? v : Number(v); return "fade"; }, rest: () => swap(F.rest(picks)), over: () => swap({}), undo: () => { picks = before; before = null; store(); if (S.round === "all" && !full()) S.round = 1; return ""; } } };
}

export { fill };
