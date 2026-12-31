// Bracket (men's and women's): the tournament as the model picks it. Every team has a row, in the order they meet, with its
// chance to reach each round, in bold as far as it's picked to go. js/bracketmodel.js has the math.

import { esc, fmt, slugify } from "./util.js";
import { ROUND_NAMES, href } from "./league.js";
import { get, teams, TEAMS } from "./data.js";
import { UPSET_LEVELS, bracketModel, upsetBracket, poolScore } from "./bracketmodel.js";
import { logo } from "./colors.js";
import { tabs, pick, words, versus, sheet, fold, say, whole, curly, fitNames, fitSides } from "./parts.js";
import { facts } from "./profile.js";
import { fill } from "./fill.js";
import { challenge, offered } from "./challenge.js";
import { keep, roomy, showing } from "./shell.js";
import { SB, boardWP, sbTick } from "./scoreboard.js";
import { LIVE_ON, pregameFor } from "./live.js";
import { liveBracket } from "./bracketlive.js";
import { col, table, settle, sortBy, opened } from "./table.js";

const STEPS = [["r32", "R32", "reach the round of 32"], ["s16", "S16", "reach the Sweet 16"], ["e8", "E8", "reach the Elite Eight"], ["f4", "F4", "reach the Final Four"], ["final", "Final", "reach the title game"], ["champ", "Title", "win the title"]];
const ROUND = Object.fromEntries(STEPS.map(([k], i) => [k, i + 1]));
const LEVELS = UPSET_LEVELS.map((x) => x[0].toLowerCase());
const games = (n) => (n.children ? [...n.children.flatMap(games), n] : []);   // every game in a part of the bracket, the first ones first
const sides = (n) => n.children.map((x) => x.pick || x.team), loser = (n) => sides(n).find((t) => t !== n.pick);

async function viewBracket(args, params) {
  const [b] = await Promise.all([get("bracket.json"), teams()]), odds = Object.fromEntries(b.advancement.map((a) => [a.team, a]));
  const M = b.pairs && b.upsets && b.upsets.strength ? bracketModel(b) : null, gap = M ? b.upsets.upset_gap || 2 : 2;
  const views = [["", "Bracket"], ...(M ? [["yours", "Your picks"], ["upsets", "Upsets"]] : []), ["odds", "Odds"], ...(M && offered(params.get("view")) ? [["challenge", "Challenge"]] : [])], has = (k, xs, or) => (xs.includes(params.get(k)) ? params.get(k) : or);
  const S = { view: has("view", views.map((v) => v[0]), ""), picks: has("picks", ["likely"], "pool"), level: LEVELS.indexOf(has("level", LEVELS, "typical")), version: Number(has("version", ["2", "3", "4", "5"], "1")), region: has("region", b.regions, ""), ...opened(params) };
  const tree = () => (S.view === "upsets" ? upsetBracket(b, M, UPSET_LEVELS[S.level][1], S.version) : b[S.picks]);
  const seed = (t) => (odds[t] || {}).seed, upset = (n) => n.round > 0 && seed(n.pick) - seed(loser(n)) >= gap;
  const url = (t) => href("team", slugify(t));
  // the games that have been played: the last round each team has won, and the teams that are out
  const played = b.results || {}, through = {}, out = new Set();
  games(b.pool).filter((n) => played[n.slot]).forEach((n) => { through[played[n.slot]] = n.round; out.add(sides(n).find((t) => t !== played[n.slot])); });
  // a team's chance to win its game in a round (1 to 6): settled once it has won it, or is out
  const chance = (t, r, p) => ((through[t] || 0) >= r ? "100%" : out.has(t) ? "–" : `${whole(p)}%`);

  // ---------------------------------------------------------------- the picks
  // a team's line. far: how many of these steps it's picked to reach. won: the teams that win an upset. top: the first of the
  // two in a game
  const line = (steps, t, far, won, top) => `<tr data-row="${slugify(t)}" class="go${top ? "" : " next"}"><td class="k">${seed(t) ?? ""}</td><td class="l"><a class="who" href="${url(t)}">${logo(TEAMS[t])}<span class="id"><span class="nm">${esc(curly(t))}</span>${won.has(t) ? "<small>upset</small>" : ""}</span></a></td>${
    steps.map(([k], i) => `<td${i < far ? ` class="in"` : ""}>${k === "main" ? `${whole((odds[t] || {})[k])}%` : chance(t, ROUND[k], (odds[t] || {})[k])}</td>`).join("")}</tr>`;
  const pair = (steps, g, far, won) => sides(g).map((t, i) => line(steps, t, far(t), won, !i)).join("");
  // pods: [where they play, or nothing, and the lines of the games there]
  const grid = (steps, name, pods, at = "") => `<h2>${esc(name)}</h2><table class="tbl plain"><thead><tr><th scope="col" class="k"><span class="sr">Seed</span></th><th scope="col" class="l"><span class="sr">Team</span></th>${
    steps.map(([, label, what], i) => `<th scope="col" class="r"><span${say(`Chance to ${what}${at && i > 0 ? `, in ${at}` : ""}.`)}>${label}</span></th>`).join("")}</tr></thead>${pods.map(([site, body]) => `<tbody>${site ? `<tr class="site"><td class="l" colspan="${2 + steps.length}">${esc(site)}</td></tr>` : ""}${body}</tbody>`).join("")}</table>`;
  const upsetsIn = (n) => new Set(games(n).filter(upset).map((x) => x.pick));
  function region(root) {
    const first = games(root).filter((n) => n.round === 1), far = (t) => games(root).filter((n) => n.round >= 1 && n.pick === t).length, won = upsetsIn(root), steps = STEPS.slice(0, 4);
    const pods = [0, 1, 2, 3].map((i) => first.slice(2 * i, 2 * i + 2));   // four teams play the first two rounds in one place
    return `<section class="bk">${grid(steps, root.region, pods.map((gs) => [gs[0].site, gs.map((g) => pair(steps, g, far, won)).join("")]), root.site)}</section>`;
  }
  function finalFour(t) {
    const steps = STEPS.slice(3), semis = t.children, won = new Set([...semis, t].filter(upset).map((n) => n.pick));
    return `<section class="bk">${grid(steps, "Final Four", [["", semis.map((g) => pair(steps, g, (x) => 1 + (g.pick === x) + (t.pick === x), won)).join("")]], t.site)}</section>`;
  }
  // the games that decide the last seeds, by the region they lead to and where they're played
  function opening(t) {
    const gs = games(t).filter((n) => n.round === 0), at = (n) => `${n.region}, ${/\(/.test(n.site) ? "at" : "in"} ${n.site}`; if (!gs.length) return "";
    const step = [["main", "Win %", "win this game and reach the round of 64"]];
    return `<section class="bk">${grid(step, "Opening round", [...new Set(gs.map(at))].map((place) => [place, gs.filter((n) => at(n) === place).map((n) => pair(step, n, (x) => (n.pick === x ? 1 : 0), new Set())).join("")]))}</section>`;
  }

  const past = M ? Object.values(b.upsets.rounds).reduce((s, r) => s + r.mean, 0) : 0;
  function top(t, own = false) {
    const two = sides(t), done = two.includes(played[t.slot]) && played[t.slot], [x, y] = done && done !== two[0] ? [two[1], two[0]] : two, cx = (odds[x] || {}).champ || 0, cy = (odds[y] || {}).champ || 0, p = M ? M.prob(t, x, y) : cx / (cx + cy || 1), side = (name, q) => ({ t: TEAMS[name], name, url: url(name), p: played[t.slot] ? null : q, more: `<small>${seed(name)} seed${name === done ? ", champion" : ""}</small>` });
    const score = M ? poolScore(M, t) : (b.expected_points || {})[S.picks], all = M ? games(t).filter(upset).length : null;
    return `<div class="open"><div><div>${versus(side(x, p), side(y, 1 - p), { own: true })}<div class="line"><b${b.projected ? say(curly(b.note)) : ""}>${b.projected ? "Projected " : ""}${b.season} title game</b><span>${esc(t.site || "")}</span></div></div>
      ${own ? "" : facts([["Pool points", fmt(score, 1), "192 possible", "The points these picks can expect in a pool that pays 1, 2, 4, 8, 16, and 32 for each game, round by round."],
        ...(M ? [["Upsets", all, usual.note, usual.tip]] : [])])}</div><div>${finalFour(t)}</div></div>`;
  }

  // ---------------------------------------------------------------- upsets
  function upsets(t) {
    const all = games(t).filter(upset), rounds = [1, 2, 3, 4, 5, 6], U = b.upsets.rounds;
    const list = rounds.filter((r) => all.some((n) => n.round === r)).map((r) => `<tbody><tr class="cols"><th scope="col" colspan="2" class="l">${ROUND_NAMES[r]}</th><th scope="col" colspan="2" class="l">Over</th><th scope="col"><span${say("The model’s chance for this upset if the two teams meet.")}>Chance</span></th></tr>${
      all.filter((n) => n.round === r).map((n) => ({ w: n.pick, l: loser(n), p: played[n.slot] ? 1 : M.prob(n, n.pick, loser(n)), done: !!played[n.slot] })).sort((x, y) => y.p - x.p).map((x) => `<tr data-row="${slugify(x.w)}-${r}" class="go"><td class="k">${seed(x.w)}</td><td class="l"><a class="who" href="${url(x.w)}">${logo(TEAMS[x.w])}<span class="nm">${esc(curly(x.w))}</span></a></td><td class="k">${seed(x.l)}</td><td class="l"><span class="who"><span class="nm">${esc(curly(x.l))}</span></span></td><td class="main">${x.done ? "Won" : `${whole(x.p)}%`}</td></tr>`).join("")}</tbody>`).join("");
    return `<div class="both"><section class="sec"><h2>Upset picks</h2>${list ? `<table class="tbl plain ups"><colgroup><col><col><col><col><col></colgroup>${list}</table>` : `<p class="none">None at this level.</p>`}</section>
      <section class="sec"><h2>Upsets by round</h2>${sheet(["", "Picked", "Model", "Past"], rounds.map((r) => [ROUND_NAMES[r], all.filter((n) => n.round === r).length, fmt(M.expected[r], 1), fmt((U[r] || {}).mean, 1)]))}
        <p class="acc">Model is how many it expects in this bracket. Past is the average since ${b.upsets.seasons[0]}.</p></section></div>`;
  }

  // ---------------------------------------------------------------- your picks
  const usual = { note: `${fmt(past, 0)} is usual`, tip: M ? `Wins by a team seeded ${gap} or more lines worse. Tournaments since ${b.upsets.seasons[0]} have averaged ${fmt(past, 1)}.` : "" };
  const yours = M ? fill(b, M, params.get("round"), usual) : null, groups = yours ? challenge(yours.entry, params, () => address()) : null;
  const regions = (t) => { const roots = Object.fromEntries(games(t).filter((n) => n.round === 4).map((n) => [n.region, n])); return `<div class="bks">${b.regions.map((r) => region(roots[r])).join("")}${opening(t)}</div>`; };

  // ---------------------------------------------------------------- odds
  const step = Object.fromEntries(STEPS.map(([k, label, what]) => [k, col(k, label, "%", 1, `Chance to ${what}.`, { show: (a) => chance(a.team, ROUND[k], a[k]) })]));
  const seeds = col("seed", "Seed", 0, -1, "Seed in the region, 1 to 16."), where = col("region", "Region", "word", 0, "Where the first four rounds lead.");
  // in the order of the tournament, and on a phone with the first rounds last
  const cols = () => (roomy.matches ? [seeds, where, ...STEPS.map(([k]) => step[k])] : [seeds, step.e8, step.f4, step.final, step.champ, step.s16, step.r32, where]);
  const oddsTable = () => table({ id: "odds", all: b.advancement, rows: b.advancement.filter((a) => !S.region || a.region === S.region), cols: cols(), main: "champ", state: S, first: pick("region", [["", "All regions"], ...b.regions.map((r) => [r, r])], S.region, "Region"),
    who: (a) => ({ id: a.slug || slugify(a.team), href: url(a.team), team: TEAMS[a.team], name: a.team }) });

  // ---------------------------------------------------------------- the page
  const how = () => fold("How the picks are made", `<p>Best for a pool starts with the likeliest champion, then takes the likeliest team to reach each game given those picks. Every favorite takes the better chance in every game. Pool points are what a set of picks can expect in a pool that pays 1, 2, 4, 8, 16, and 32 points for each game, round by round.</p>
    ${M ? `<p>An upset is a win by a team seeded ${gap} or more lines worse. Past tournaments set how many there are in each round, and the model picks which games. ${UPSET_LEVELS.map(([name, , what]) => `${name}: ${what[0].toLowerCase()}${what.slice(1)}`).join(" ")} Version 1 takes the underdogs the model likes best. The others draw at random, weighted by the model’s odds.</p>` : ""}
    ${b.projected ? `<p>${esc(curly(b.note))}</p>` : ""}`);
  const filters = () => (S.view === "upsets" ? words("level", UPSET_LEVELS.map(([name], i) => [i, name]), S.level) + pick("version", [1, 2, 3, 4, 5].map((v) => [v, `Version ${v}`]), S.version, "Version") : words("picks", [["pool", "Best for a pool"], ["likely", "Every favorite"]], S.picks));
  const html = () => {
    const head = `<h1 class="sr">${b.season} bracket</h1>${tabs("view", views, S.view)}`;
    if (S.view === "odds") return head + oddsTable() + how();
    if (S.view === "challenge") return head + groups.html();
    if (S.view === "yours") return head + yours.html((t) => top(t, true) + regions(t));
    const t = tree();
    return `${head}<div class="filters">${filters()}</div>${top(t)}${S.view === "upsets" ? upsets(t) : ""}
      ${regions(t)}
      <section class="sec">${how()}</section>`;
  };
  const after = () => { if (S.view === "odds") settle(); else { fitSides(); fitNames(); } if (S.view === "yours") yours.after(); if (S.view === "challenge") groups.after(); };
  // every choice is in the address, so a reload or a shared link comes back to it
  function address() {
    keep({ view: S.view, picks: S.view === "" && S.picks !== "pool" ? S.picks : "", ...(S.view === "upsets" ? { level: S.level === 2 ? "" : LEVELS[S.level], version: S.version === 1 ? "" : S.version } : {}), ...(S.view === "odds" ? { region: S.region, sort: S.sort, flip: S.flip } : {}), ...(S.view === "yours" ? { round: yours.S.round } : {}), ...(S.view === "challenge" ? groups.keep() : {}) });
  }
  const set = (f, how = "fade") => (v) => {
    const to = f(v);
    address();
    return how ?? to;
  };
  const own = yours ? Object.fromEntries(Object.entries({ ...groups.set, ...yours.set }).map(([k, f]) => [k, set(f, null)])) : {};
  const page = { title: `${b.season} bracket`, html, after, leave: yours && (() => { yours.leave(); groups.leave(); }), set: {
    ...own, view: set((v) => { S.view = v; }), picks: set((v) => { S.picks = v; }), level: set((v) => { S.level = Number(v); }), version: set((v) => { S.version = Number(v); }),
    region: set((v) => { S.region = v; }, "glide"), sort: set((k) => sortBy(S, k, "champ"), "glide"),
  } };
  if (yours && LIVE_ON && b.advancement.some((a) => a.champ > 0 && a.champ < 1)) {   // until there's a champion
    const sched = await get("games.json", true).catch(() => null), id = (t) => (TEAMS[t] || {}).espn_id;
    const wp = (g) => boardWP(g, (pregameFor(sched, g.id, g.away.nick, g.home.nick, null, g.home.id) || {}).pre);
    const state = (x) => JSON.stringify([x.results || {}, Object.entries(x.live || {}).map(([k, v]) => [k, v.team, v.p.toFixed(2)])]);
    let was = state(b);
    const news = () => {
      const now = liveBracket(b, [...SB.map.values()], id, wp); if (state(now) === was) return;
      was = state(now); yours.update(now, bracketModel(now), S.view === "yours" && showing(page));
      if (S.view === "yours" && showing(page)) { fitSides(); fitNames(); }
      if (S.view === "challenge" && showing(page)) groups.update();
    };
    news(); SB.subs.add(news);
    if (Date.now() - SB.at > 25000) sbTick();
    page.leave = () => { SB.subs.delete(news); yours.leave(); groups.leave(); };
  }
  return page;
}

export { viewBracket };
