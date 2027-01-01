// Your picks, on the Bracket page: a round at a time, a tap picks a team, and its line lights up in its color. The picks
// stay in this browser, and in the reader's account if they sign in (js/saves.js). js/fillmodel.js has the rules and the math.

import { $, $$, esc, fmt } from "./util.js";
import { ROUND_NAMES, app } from "./league.js";
import { TEAMS } from "./data.js";
import { logo, teamVars, css } from "./colors.js";
import { ICON, words, pick, say, whole, curly, fold, fitNames, fitSides } from "./parts.js";
import { facts } from "./profile.js";
import { fillModel, POINTS } from "./fillmodel.js";
import { poolModel } from "./poolmodel.js";
import { saves } from "./saves.js";

const ROUNDS = [[1, "R64"], [2, "R32"], [3, "S16"], [4, "E8"], [5, "F4"], [6, "Final"]];
const pct = (p) => (p < 0.0005 ? "&lt;0.1" : p < 0.0095 ? fmt(100 * p, 1) : p < 0.015 ? "1" : whole(p));   // a big pool’s even share is under 1 percent
const SIZES = [5, 10, 25, 50, 100, 250];

// round: the one to open on. usual: how many upsets a tournament has, and a line that says so
function fill(b, M, round, usual) {
  let F = fillModel(b, M);
  const started = () => F.all.some((n) => F.won[n.slot] || F.live[n.slot]);
  let picks = {}, before = null, heard = () => {};   // before: the picks to go back to after filling in the rest or starting over. heard: tells the Challenge tab that the account has news
  const keeper = saves(b, { clean: (x) => F.load(x), now: () => picks, draw: () => { draw("account"); heard(); },
    shut() { before = null; if ($('[data-part="games"]', app)) { refresh(); draw("games"); taps(); } },
    label: (p) => (p.Final ? name(p.Final) : `${Object.keys(p).length} pick${Object.keys(p).length === 1 ? "" : "s"}`),
    take(to, undo) {   // the account's picks
      const fresh = !Object.keys(picks).length;
      before = undo ? picks : null; picks = to;
      if (fresh || (S.round === "all" && !full())) S.round = first();
      if (!$('[data-part="games"]', app)) return;   // on another tab, which draws it when it's opened
      refresh(); draw("games"); taps(); fitSides(); fitNames();
    } });
  picks = F.load(keeper.saved);
  const store = () => keeper.put(F.save(picks));
  const full = () => !F.open(picks), first = () => ROUNDS.map(([r]) => r).find((r) => F.open(picks, r)) || (full() ? "all" : 1);   // the first round with games to pick
  const S = { round: round === "all" ? (full() ? "all" : 1) : Number(round) || first() };
  const team = (k) => TEAMS[F.lines[k].teams[0].name], name = (k) => F.lines[k].teams.map((t) => curly(t.name)).join(" / ");
  const out = (n, k) => F.reach(n, k) === 0;

  // ---------------------------------------------------------------- a game
  // Someone's picks, which are the reader's own unless the Challenge tab is showing another person's (fixed: they can't change).
  // the end of a line: the chance against the other side (or to win the game at all, once that side is out), or what the
  // pick earned
  function end(n, k, other, mine = picks) {
    const on = mine[n.slot] === k, won = F.won[n.slot];
    const text = won ? (on ? (won === k ? `+${POINTS[n.round]}` : "0") : "") : out(n, k) ? "–" : other ? `${whole(out(n, other) ? F.reach(n, k) : F.beats(n, k, other))}%` : "";
    return `<span class="slab${on && !out(n, k) ? "" : " off"}" style="--high:28px;--end:12px">${text}</span>`;
  }
  const note = (n, k) => (F.won[n.slot] === k ? "won" : out(n, k) ? "out" : F.live[n.slot] ? "live" : "");
  function row(n, k, other, i, mine = picks, fixed = keeper.closed()) {
    if (!k) {   // waiting on a pick in the round before
      const from = fixed ? [] : F.sides(n.children[i], mine).filter(Boolean).map(name);
      return `<tr class="${i ? "next" : ""}"><td class="k"></td><td class="l"><span class="who"><span class="logo"></span><span class="nm" style="font-weight:var(--read);color:var(--ink-3)">${esc(from.join(" or ") || (fixed ? "No pick" : "No pick yet"))}</span></span></td><td></td></tr>`;
    }
    const L = F.lines[k], v = `${n.slot}>${k}`, small = note(n, k), still = fixed || F.locked(n, mine), who = `${logo(L.teams.length > 1 ? null : team(k))}<span class="id"><span class="nm">${esc(name(k))}</span>${small ? `<small>${small}</small>` : ""}</span>`;
    return `<tr data-line="${esc(v)}" class="${still ? "" : "go"}${i ? " next" : ""}" style="${css(teamVars(team(k)))}"><td class="k">${L.seed}</td><td class="l">${
      still ? `<span class="who">${who}</span>` : `<button class="who" style="width:100%;height:100%;text-align:left" data-set="team" data-v="${esc(v)}" aria-pressed="${mine[n.slot] === k}">${who}</button>`}</td><td class="r">${end(n, k, other, mine)}</td></tr>`;
  }
  const game = (n, mine, fixed) => { const [x, y] = F.sides(n, mine || picks); return row(n, x, y, 0, mine, fixed) + row(n, y, x, 1, mine, fixed); };
  const list = (title, gs, mine, fixed) => `<section class="bk" style="--row:38px;--c:88px"><h2>${esc(title)}</h2><table class="tbl plain"><thead><tr><th scope="col" class="k"><span class="sr">Seed</span></th><th scope="col" class="l"><span class="sr">Team</span></th><th scope="col" class="r"><span${
    say("The model’s chance to win this game if the two teams meet.")}>Chance</span></th></tr></thead><tbody>${gs.map((n) => game(n, mine, fixed)).join("")}</tbody></table></section>`;
  function board(round = S.round, mine = undefined, fixed = undefined) {
    const gs = F.all.filter((n) => n.round === round);
    return `<div class="bks">${round > 4 ? list(ROUND_NAMES[round], gs, mine, fixed) : b.regions.map((r) => list(r, gs.filter((n) => n.region === r), mine, fixed)).join("")}</div>`;
  }

  // ---------------------------------------------------------------- the pool
  // The chance to win it, on the champion's color. It takes a second to work out, so it shows up on its own, and when games
  // change it the old number stays until the new one is ready.
  let P = null, size = 10;
  try { const n = Number(localStorage.getItem("pool-size")); if (SIZES.includes(n)) size = n; } catch (e) { /* storage blocked */ }
  function simulate() {
    if (!b.public || !full() || over() || (P && P.F === F)) return;
    const mine = { F, model: poolModel(F, M, b.public.shares), done: false, was: P && (P.done ? P.model : P.was) };
    P = mine;
    mine.model.ready(() => P === mine).then((ok) => { if (ok) { mine.done = true; draw("chance"); } });
  }
  const over = () => F.all.every((n) => F.won[n.slot]);
  function chance() {
    if (!full()) return `<small style="color:var(--ink-3)">Pick every game first</small>`;
    const model = P && (P.done ? P.model : P.was), p = model ? model.odds(picks, size) : null, champ = picks.Final || F.won.Final;
    return `<small style="color:var(--ink-3)">${pct(1 / size)}% is even</small><span class="slab${p === null ? " off" : ""}" style="flex:none;width:88px;--high:36px;--end:12px;${css(teamVars(team(champ)))}">${p === null ? "–" : `${pct(p)}%`}</span>`;
  }
  const pool = () => (!b.public || over() ? "" : `<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;height:52px;margin:0 var(--pad)"><span${say("Against people who pick the way everyone does. A tie for first is split.")}>Win a pool of ${
    pick("size", SIZES.map((n) => [n, `${n} people`, String(n)]), size, "People in the pool")}</span><span data-part="chance" style="display:flex;align-items:center;gap:10px">${chance()}</span></div>`);
  const how = () => (!b.public || over() ? "" : `<section class="sec">${fold("How the pool odds work", `<p>The other brackets are drawn from how often people ${b.public.real ? "" : "in past years "}picked each team to win each round. The model plays out the rest of the tournament 3,000 times and compares your points with theirs. While games are on, it uses each team’s chance right now.</p>
    ${b.public.real ? "" : "<p>Until people fill out the real bracket, how they’ll pick is a guess from seeds and team ratings.</p>"}<p>Your own pool may pick differently, such as when most of it likes the same local team.</p>`)}</section>`);

  // ---------------------------------------------------------------- around the games
  function sums() {
    const w = F.worth(picks), scale = "A pool that pays 1, 2, 4, 8, 16, and 32 points for each game, round by round.";
    return facts([["Picked", w.count, `of ${F.all.length}`], ...(started() ? [["Points", w.points, `${w.most} possible`, `${scale} Possible is if every pick you have left is right.`]] : []),
      [started() ? "Expected" : "Expected points", fmt(w.expected, 1), started() ? "" : `${F.all.reduce((s, n) => s + POINTS[n.round], 0)} possible`, `What your picks can expect. ${scale}`], ["Upsets", w.upsets, usual.note, usual.tip]]);
  }
  const link = (key, label, tip = "") => `<button class="link" data-set="${key}"${say(tip)}>${label}</button>`;
  const tools = () => keeper.closed() ? "" : [full() ? "" : link("rest", "Fill in the rest", "Takes the better chance in every game you haven’t picked."), Object.keys(picks).length ? link("over", "Start over") : "", before ? link("undo", "Undo") : ""].join("");
  // on to the next round once this one is picked
  function next() {
    if (S.round === "all" || F.open(picks, S.round)) return "";
    const to = S.round < 6 ? S.round + 1 : full() ? "all" : 0;
    return to ? `<button class="btn" data-set="round" data-v="${to}">${to === "all" ? "Whole bracket" : ROUND_NAMES[to]}<span style="display:flex;margin-left:8px">${ICON.right}</span></button>` : "";
  }
  const rounds = () => words("round", [...ROUNDS, ...(full() ? [["all", "All"]] : [])], S.round);
  // everything a tap can change, besides the game itself
  const PARTS = { rounds, pool, chance, sums, tools, next, account: keeper.html, games: () => (S.round === "all" ? finish(F.tree(picks)) : board()) };
  const draw = (...keys) => keys.forEach((k) => { const el = $(`[data-part="${k}"]`, app); if (el) el.innerHTML = PARTS[k](); });
  const refresh = () => { simulate(); draw("rounds", "chance", "sums", "tools", "next"); };
  let finish = null;
  // finished(tree): the finished bracket, as the Bracket tab draws one
  const html = (finished) => ((finish = finished), `<div class="filters" data-keep="rounds" data-part="rounds">${rounds()}</div>
    <div data-part="pool" style="padding-top:8px">${pool()}</div>
    <div data-part="sums">${sums()}</div>
    <div class="line" data-part="tools" style="display:flex;justify-content:flex-start;gap:20px;padding:10px var(--pad) 0;font-size:var(--t2)">${tools()}</div>
    ${b.projected ? `<p class="acc" style="padding-bottom:12px">This field is a projection. Your picks start over when the real one is set.</p>` : ""}
    <div data-part="account">${keeper.html()}</div>
    <div data-part="games">${PARTS.games()}</div><div data-part="next" style="padding:20px var(--pad) 28px">${next()}</div>${how()}`);

  function choose(v) {
    if (keeper.closed()) return false;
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
  const swap = (to) => { if (keeper.closed()) return ""; const was = picks; picks = to; before = was; store(); if (S.round === "all" && !full()) S.round = 1; return ""; };
  // the whole line takes a tap, not only the name
  const taps = () => $$("tr[data-line].go", app).forEach((tr) => tr.addEventListener("click", (e) => { if (!e.target.closest("button")) $("button", tr).click(); }));
  const after = () => { simulate(); taps(); keeper.start(); };
  // The scoreboard has news: the same picks, on the bracket as it stands now. on: whether this tab is showing. Only what the
  // games change is drawn again, so an open menu stays open.
  function update(to, model, on) {
    b = to; M = model; F = fillModel(b, M);
    if (!on) return;
    if (over()) draw("pool");
    refresh(); draw("games"); taps();
  }
  function resize(v) {
    size = Number(v);
    try { localStorage.setItem("pool-size", size); } catch (e) { /* storage blocked */ }
    draw("pool"); $('[data-part="pool"] select', app).focus({ preventScroll: true });
    return false;
  }
  // what the Challenge tab needs from here (challenge.js)
  const entry = { get F() { return F; }, get M() { return M; }, get b() { return b; }, get picks() { return picks; }, board, team, name, total: keeper.total, flush: keeper.flush, start: keeper.start, closed: keeper.closed, asks: keeper.asks, signIn: keeper.set.google, on: (f) => { heard = f; } };
  return { S, entry, html, after, update, leave: keeper.stop, set: { ...keeper.set, size: resize, team: choose, round: (v) => { S.round = v === "all" ? v : Number(v); return "fade"; }, rest: () => swap(F.rest(picks)), over: () => swap({}), undo: () => { picks = before; before = null; store(); if (S.round === "all" && !full()) S.round = 1; return ""; } } };
}

export { fill, pct };
