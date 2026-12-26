// Bracket (men's and women's): the tournament as the model picks it. Every team has a row, in the order they meet, and its
// color runs as far as it's picked to go. js/bracketmodel.js has the math.

import { $$, esc, fmt, slugify } from "../js/util.js";
import { app, ROUND_NAMES, href } from "../js/league.js";
import { get, teams, TEAMS } from "../js/data.js";
import { UPSET_LEVELS, bracketModel, upsetBracket, poolScore } from "../js/bracketmodel.js";
import { logo, teamVars, css } from "./colors.js";
import { tabs, pick, words, versus, slab, sheet, fold, say, whole, curly, fitNames, fitSides } from "./parts.js";
import { facts } from "./profile.js";
import { keep, roomy } from "./shell.js";
import { col, table, settle, sortBy, opened } from "./table.js";

const STEPS = [["r32", "R32", "reach the round of 32"], ["s16", "S16", "reach the Sweet 16"], ["e8", "E8", "reach the Elite Eight"], ["f4", "F4", "reach the Final Four"], ["final", "Final", "reach the title game"], ["champ", "Title", "win the title"]];
const LEVELS = UPSET_LEVELS.map((x) => x[0].toLowerCase());
const games = (n) => (n.children ? [...n.children.flatMap(games), n] : []);   // every game in a part of the bracket, the first ones first
const sides = (n) => n.children.map((x) => x.pick || x.team), loser = (n) => sides(n).find((t) => t !== n.pick);

async function viewBracket(args, params) {
  const [b] = await Promise.all([get("bracket.json"), teams()]), odds = Object.fromEntries(b.advancement.map((a) => [a.team, a]));
  const M = b.pairs && b.upsets && b.upsets.strength ? bracketModel(b) : null, gap = M ? b.upsets.upset_gap || 2 : 2;
  const views = [["", "Bracket"], ...(M ? [["upsets", "Upsets"]] : []), ["odds", "Odds"]], has = (k, xs, or) => (xs.includes(params.get(k)) ? params.get(k) : or);
  const S = { view: has("view", views.map((v) => v[0]), ""), picks: has("picks", ["likely"], "pool"), level: LEVELS.indexOf(has("level", LEVELS, "typical")), version: Number(has("version", ["2", "3", "4", "5"], "1")), region: has("region", b.regions, ""), ...opened(params) };
  const tree = () => (S.view === "upsets" ? upsetBracket(b, M, UPSET_LEVELS[S.level][1], S.version) : b[S.picks]);
  const seed = (t) => (odds[t] || {}).seed, upset = (n) => n.round > 0 && seed(n.pick) - seed(loser(n)) >= gap;
  const url = (t) => href("team", slugify(t));

  // ---------------------------------------------------------------- the picks
  // rows: [team, how many of these steps it's picked to reach]
  const line = (steps, [t, far], won) => `<a class="bk-r${far ? "" : " out"}" href="${url(t)}" data-field style="${css(teamVars(TEAMS[t]))}"><i>${seed(t) ?? ""}</i><span class="who">${logo(TEAMS[t])}<span class="nm">${esc(curly(t))}</span>${won.has(t) ? "<small>upset</small>" : ""}</span>
    <span class="bk-n">${far ? `<b class="far${far === steps.length ? " all" : ""}" style="--go:${far}"></b>` : ""}${steps.map(([k], i) => `<span class="${i < far ? "in" : ""}">${whole((odds[t] || {})[k])}</span>`).join("")}</span></a>`;
  const heads = (steps, name, at = "") => `<div class="bk-h"><h2>${esc(name)}</h2><span class="bk-n">${steps.map(([, label, what], i) => `<span${say(`Chance to ${what}${at && i > 0 ? `, in ${at}` : ""}.`)}>${label}</span>`).join("")}</span></div>`;
  const upsetsIn = (n) => new Set(games(n).filter(upset).map((x) => x.pick));
  function region(root) {
    const first = games(root).filter((n) => n.round === 1), far = (t) => games(root).filter((n) => n.round >= 1 && n.pick === t).length, won = upsetsIn(root), steps = STEPS.slice(0, 4);
    const pods = [0, 1, 2, 3].map((i) => first.slice(2 * i, 2 * i + 2));   // four teams play the first two rounds in one place
    return `<section class="bk">${heads(steps, root.region, root.site)}${pods.map((gs) => `<div class="pod">${gs[0].site ? `<p>${esc(gs[0].site)}</p>` : ""}${gs.map((g) => `<div>${sides(g).map((t) => line(steps, [t, far(t)], won)).join("")}</div>`).join("")}</div>`).join("")}</section>`;
  }
  function finalFour(t) {
    const steps = STEPS.slice(3), semis = t.children, won = new Set([...semis, t].filter(upset).map((n) => n.pick));
    return `<section class="bk">${heads(steps, "Final Four", t.site)}<div class="pod">${semis.map((g) => `<div>${sides(g).map((x) => line(steps, [x, 1 + (g.pick === x) + (t.pick === x)], won)).join("")}</div>`).join("")}</div></section>`;
  }
  // the games that decide the last seeds, by the region they lead to and where they're played
  function opening(t) {
    const gs = games(t).filter((n) => n.round === 0), at = (n) => `${n.region}, ${/\(/.test(n.site) ? "at" : "in"} ${n.site}`; if (!gs.length) return "";
    const step = [["main", "Win %", "win this game and reach the round of 64"]];
    return `<section class="bk play-in">${heads(step, "Opening round")}<div class="pods">${[...new Set(gs.map(at))].map((place) => `<div class="pod"><p>${esc(place)}</p>${gs.filter((n) => at(n) === place).map((n) => `<div>${sides(n).map((x) => line(step, [x, n.pick === x ? 1 : 0], new Set())).join("")}</div>`).join("")}</div>`).join("")}</div></section>`;
  }

  const past = M ? Object.values(b.upsets.rounds).reduce((s, r) => s + r.mean, 0) : 0;
  function top(t) {
    const [x, y] = sides(t), cx = (odds[x] || {}).champ || 0, cy = (odds[y] || {}).champ || 0, p = M ? M.prob(t, x, y) : cx / (cx + cy || 1), side = (name, q) => ({ t: TEAMS[name], name, url: url(name), p: q, more: `<small>${seed(name)} seed</small>` });
    const score = M ? poolScore(M, t) : (b.expected_points || {})[S.picks], all = M ? games(t).filter(upset).length : null;
    return `<div class="open"><div><div>${versus(side(x, p), side(y, 1 - p), { own: true })}<div class="line"><b${b.projected ? say(curly(b.note)) : ""}>${b.projected ? "Projected " : ""}${b.season} title game</b><span>${esc(t.site || "")}</span></div></div>
      ${facts([["Champion", `${whole((odds[t.pick] || {}).champ)}%`, "to win it all", `The chance that ${t.pick} wins the title.`], ["Pool points", fmt(score, 1), "192 possible", "The points these picks can expect in a pool that pays 1, 2, 4, 8, 16, and 32 for each game, round by round."],
        ...(M ? [["Upsets", all, `${fmt(past, 0)} is usual`, `Wins by a team seeded ${gap} or more lines worse. Tournaments since ${b.upsets.seasons[0]} have averaged ${fmt(past, 1)}.`]] : [])])}</div><div>${finalFour(t)}</div></div>`;
  }

  // ---------------------------------------------------------------- upsets
  function upsets(t) {
    const all = games(t).filter(upset), rounds = [1, 2, 3, 4, 5, 6], U = b.upsets.rounds;
    let i = 0;
    const list = rounds.filter((r) => all.some((n) => n.round === r)).map((r) => `<div class="ups"><div class="ups-h"><b>${ROUND_NAMES[r]}</b><span>Over</span><span${say("The model’s chance for this upset if the two teams meet.")}>Chance</span></div>${
      all.filter((n) => n.round === r).map((n) => ({ w: n.pick, l: loser(n), p: M.prob(n, n.pick, loser(n)) })).sort((x, y) => y.p - x.p).map((x) => `<a class="ups-r" href="${url(x.w)}" data-field style="${css(teamVars(TEAMS[x.w]))}"><i>${seed(x.w)}</i><span class="who">${logo(TEAMS[x.w])}<span class="nm">${esc(curly(x.w))}</span></span><i>${seed(x.l)}</i><span class="who"><span class="nm">${esc(curly(x.l))}</span></span>${slab(whole(x.p), Math.min(1, 2 * x.p), i++)}</a>`).join("")}</div>`).join("");
    return `<div class="both"><section class="sec"><h2>Upset picks</h2>${list || `<p class="none">None at this level.</p>`}</section>
      <section class="sec"><h2>Upsets by round</h2>${sheet(["", "Picked", "Model", "Past"], rounds.map((r) => [ROUND_NAMES[r], all.filter((n) => n.round === r).length, fmt(M.expected[r], 1), fmt((U[r] || {}).mean, 1)]))}
        <p class="acc">Model is how many it expects in this bracket. Past is the average since ${b.upsets.seasons[0]}.</p></section></div>`;
  }

  // ---------------------------------------------------------------- odds
  const step = Object.fromEntries(STEPS.map(([k, label, what]) => [k, col(k, label, "%", 1, `Chance to ${what}.`)]));
  const opens = col("open", "Opening", "%", 0, "Chance to win the opening round game, for teams that have to play one.", { val: (a) => (a.main < 0.999 ? a.main : null) });
  const seeds = col("seed", "Seed", 0, -1, "Seed in the region, 1 to 16."), where = col("region", "Region", "word", 0, "Where the first four rounds lead.");
  // in the order of the tournament where there's room for it all, and on a phone with what matters most first
  const cols = () => (roomy.matches ? [seeds, where, opens, ...STEPS.map(([k]) => step[k])] : [seeds, step.f4, step.final, step.champ, step.e8, step.s16, step.r32, where, opens]);
  const oddsTable = () => table({ id: "odds", all: b.advancement, rows: b.advancement.filter((a) => !S.region || a.region === S.region), cols: cols(), main: "champ", state: S, first: pick("region", [["", "All regions"], ...b.regions.map((r) => [r, r])], S.region, "Region"),
    who: (a) => ({ id: a.slug || slugify(a.team), href: url(a.team), team: TEAMS[a.team], name: a.team }) });

  // ---------------------------------------------------------------- the page
  const how = () => fold("How the picks are made", `<p>Pool-optimal starts with the likeliest champion, then takes the likeliest team to reach each game given those picks. Every favorite takes the better chance in every game. The pool score is what a set of picks can expect in a pool that pays 1, 2, 4, 8, 16, and 32 points for each game, round by round.</p>
    ${M ? `<p>An upset is a win by a team seeded ${gap} or more lines worse. Past tournaments set how many there are in each round, and the model picks which games. ${UPSET_LEVELS.map(([name, , what]) => `${name}: ${what[0].toLowerCase()}${what.slice(1)}`).join(" ")} Version 1 takes the underdogs the model likes best. The others draw at random, weighted by the model’s odds.</p>` : ""}
    ${b.projected ? `<p>${esc(curly(b.note))}</p>` : ""}`);
  const filters = () => (S.view === "upsets" ? words("level", UPSET_LEVELS.map(([name], i) => [i, name]), S.level) + pick("version", [1, 2, 3, 4, 5].map((v) => [v, `Version ${v}`]), S.version, "Version") : words("picks", [["pool", "Pool-optimal"], ["likely", "Every favorite"]], S.picks));
  const html = () => {
    const head = `<h1 class="sr">${b.season} bracket</h1>${tabs("view", views, S.view)}`;
    if (S.view === "odds") return head + oddsTable() + how();
    const t = tree(), roots = Object.fromEntries(games(t).filter((n) => n.round === 4).map((n) => [n.region, n]));
    return `${head}<div class="filters">${filters()}</div>${top(t)}${S.view === "upsets" ? upsets(t) : ""}
      <div class="bks">${b.regions.map((r) => region(roots[r])).join("")}</div>${opening(t)}
      <section class="sec">${how()}</section>`;
  };
  const after = () => { if (S.view === "odds") settle(); else { fitSides(); fitNames($$(".bk .who, .ups .who", app)); } };
  const set = (f, how = "fade") => (v) => {
    f(v);
    keep({ view: S.view, picks: S.view === "" && S.picks !== "pool" ? S.picks : "", ...(S.view === "upsets" ? { level: S.level === 2 ? "" : LEVELS[S.level], version: S.version === 1 ? "" : S.version } : {}), ...(S.view === "odds" ? { region: S.region, sort: S.sort, flip: S.flip } : {}) });
    return how;
  };
  return { title: `${b.season} bracket`, html, after, set: {
    view: set((v) => { S.view = v; }), picks: set((v) => { S.picks = v; }), level: set((v) => { S.level = Number(v); }), version: set((v) => { S.version = Number(v); }),
    region: set((v) => { S.region = v; }, "glide"), sort: set((k) => sortBy(S, k, "champ"), "glide"),
  } };
}

export { viewBracket };
