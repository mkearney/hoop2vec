// Prospects (college): players' chances of being drafted, and how they'd do in the pros. A tap on one opens the past
// players and the pros they're most like.

import { esc, isNum, fmt, sgn, pct, ord } from "../js/util.js";
import { IS_W, PRO, RATE_SRC, seasonLabel, href } from "../js/league.js";
import { get, teams, TEAMS } from "../js/data.js";
import { strip as court } from "../js/court.js";
import { teamVars, css, TRAIL } from "./colors.js";
import { ICON, tabs, pick, lead, percent, whole, strip, sheet, say, fitSides } from "./parts.js";
import { facts } from "./profile.js";
import { keep } from "./shell.js";
import { col, table, settle, sortBy, opened } from "./table.js";
import { playerHref } from "./player.js";

const CLASS = { Fr: "Freshman", So: "Sophomore", Jr: "Junior", Sr: "Senior" }, YEARS = Object.keys(CLASS);
// a short position from the style role
const POS = { "Scoring PG": "PG", "Pure PG": "PG", "Combo G": "G", "Wing G": "G", "Wing F": "F", "Stretch 4": "F", "PF/C": "F/C", C: "C" };
const SAY = { PG: "point guard", G: "guard", F: "forward", "F/C": "big", C: "center" };
const inches = (h) => { const m = /^(\d+)-(\d+)/.exec(h || ""); return m ? 12 * +m[1] + +m[2] : null; };
const feet = (h) => h.replace("-", "'") + '"';
const MONTH = IS_W ? "April" : "June", NAMES = IS_W ? ["Top 4", "1st round", "Top 30", "Drafted"] : ["Top 5", "Lottery", "1st round", "Drafted"], FIRST = NAMES.indexOf("1st round");

// ---------------------------------------------------------------- the columns
function views(d) {
  const T = d.thresholds, seasons = `the first ${d.window} ${PRO} seasons`;
  const odds = T.map((t, i) => col(`p${t}`, NAMES[i], "%", 1, i === 3 ? `Chance of being drafted at all in ${MONTH}.` : `Chance of being one of the first ${t} picks in ${MONTH}.`)), first = odds[FIRST];
  const board = col("board", "Board", 0, -1, `Our projected order for the draft, which counts the chance of a high pick most.${IS_W ? "" : " It’s college players only. International and G League prospects push real picks later."}`);
  const success = col("p_success", "Success", "%", 1, `Chance of ${d.success_ws} or more Win Shares in ${seasons}: a steady rotation player.`);
  const stat = (k, label, tip = "", up = 1, more = {}) => col(k, label, 1, up, tip, more), bpm = stat("bpm", "BPM", `Box plus/minus this season: points per 100 possessions above an average player, from ${RATE_SRC}.`, 1, { sign: true });
  const line = [stat("pts", "Pts", "Points a game."), stat("reb", "Reb", "Rebounds a game."), stat("ast", "Ast", "Assists a game.")];
  const pos = col("role", "Pos", "word", 0, "Position, from how the player plays.", { val: (p) => POS[p.role] || p.role });
  return {
    draft: { label: "Draft", main: first.k, cols: [...odds, board, success, bpm, ...line, pos] },
    success: { label: `${PRO} success`, main: "p_success", cols: [col("p_star", "Star", "%", 1, `Chance of ${d.star_ws} or more Win Shares in ${seasons}.`), stat("exp_ws", "Win Shares", `Expected Win Shares in ${seasons}. Win Shares split a team’s wins among its players.`), success, first, odds[3], board, bpm, ...line, pos] },
    stats: { label: "Stats", main: "pts", cols: [line[1], line[2], line[0], bpm, stat("stl", "Stl", "Steals a game."), stat("blk", "Blk", "Blocks a game."), stat("mpg", "Min", "Minutes a game."), stat("obpm", "Off", "Box plus/minus on offense.", 1, { sign: true }), stat("dbpm", "Def", "Box plus/minus on defense.", 1, { sign: true }),
      stat("usg", "Usage", "Share of the team’s plays the player finishes while on the floor.", 0), stat("ts", "TS%", "True shooting percentage: points per shot, counting threes and free throws."), stat("ast_pct", "Ast%", "Share of teammates’ baskets the player assists while on the floor."), stat("to_pct", "TO%", "Turnovers per 100 plays. Lower is better.", -1),
      stat("blk_pct", "Blk%", "Share of opponents’ two-point shots the player blocks while on the floor."), stat("stl_pct", "Stl%", "Share of opponents’ possessions the player ends with a steal."), stat("tp_pct", "3P%", "Three-point percentage."), stat("tpa", "3PA", "Threes taken a game.", 0),
      stat("rec", "Recruit", "Recruiting score out of high school, out of 100."), col("cls", "Class", 0, 0, "", { val: (p) => YEARS.indexOf(p.cls) + 1 || null, show: (p) => p.cls }), col("ht", "Height", 1, 0, "", { val: (p) => inches(p.ht), show: (p) => feet(p.ht) }), ...(IS_W ? [] : [stat("age", "Age", "Age on draft day.", 0)]), col("role", "Role", "word", 0, "What the player does, from the stats.")] },
  };
}

// ---------------------------------------------------------------- one player
// the projected pro profile, as percentiles among pros: [key, name, 1 if a high one is good]
const PROFILE = [["usg_pct", "Usage"], ["ts_pct", "True shooting"], ["tpar", "Threes"], ["ftr", "Free throws"], ["ast_pct", "Assists"], ["tov_pct", "Ball security"], ["orb_pct", "Offensive rebounds"],
  ...(IS_W ? [["trb_pct", "Total rebounds"]] : [["drb_pct", "Defensive rebounds"]]), ["stl_pct", "Steals"], ["blk_pct", "Blocks"], IS_W ? ["ws_per_40", "Win Shares per 40 minutes"] : ["bpm", "Box plus/minus"]];
const line = (l) => (!l ? "" : `${fmt(l.pts)} points, ${fmt(l.trb)} rebounds, ${fmt(l.ast)} assists${isNum(l.fg3_pct) && l.fg3a >= 0.5 ? `, ${Math.round(100 * l.fg3_pct)} percent from three` : ""}`);
function one(d, p) {
  const T = d.thresholds, w = d.window, r = p.rate || {}, t = TEAMS[p.team], like = `${r.n || 25} most similar college careers at this stage`;
  // how much of the first seasons a comp's Win Shares cover, when it's not all of them
  const so = (c) => (c.seasons >= w ? "" : `<small>${c.done ? `${c.seasons} of ${w} years` : `${c.seasons} ${c.seasons === 1 ? "season" : "seasons"}`}</small>`);
  const years = (c) => { const [a, b] = c.years.split("–"); return a === b ? a : c.years; }, name = (c, note, tip) => `<span${say(tip)}><b>${esc(c.name)}</b><small>${esc(note)}</small></span>`;
  const floor = ([k, label]) => { const x = (p.proj_pct || {})[k], v = k === "tov_pct" && isNum(x) ? 1 - x : x; return isNum(v) ? strip(label, court(0, 1.5 + 91 * v), `${Math.max(1, Math.min(99, Math.round(100 * v)))}%`) : ""; };   // turnovers flip to ball security, so further is always better
  return `<div class="open"><div><div>${lead(t, { name: p.name, sub: esc([[CLASS[p.cls], SAY[POS[p.role]]].filter(Boolean).join(" "), p.team].filter(Boolean).join(", ")), num: `${whole(p[`p${T[FIRST]}`])}%`, cap: "First-round pick" })}
    ${facts([...T.map((t, i) => [NAMES[i], p[`p${t}`], i === 3 ? `Chance of being drafted at all in ${MONTH}.` : `Chance of being one of the first ${t} picks in ${MONTH}.`]).filter((x, i) => i !== FIRST).map(([k, v, tip]) => [k, pct(v), "", tip]), ["Board", ord(p.board), "", "Our projected order for the draft, among college players."],
      ["Success", pct(p.p_success), "", `Chance of ${d.success_ws} or more Win Shares in the first ${w} ${PRO} seasons: a steady rotation player.`], ["Star", pct(p.p_star), "", `Chance of ${d.star_ws} or more Win Shares in the first ${w} ${PRO} seasons.`], ["Win Shares", fmt(p.exp_ws), "", `Expected over the first ${w} ${PRO} seasons.`],
      ["Look-alikes", pct(r.nba), `made the ${PRO}`, `Of the ${like}, ${percent(r.nba)} reached the ${PRO}, and ${percent(r.success)} became rotation players.`]])}
    <div class="line"><a class="link" href="${playerHref(p.team, p.pid)}">This season’s stats ${ICON.right}</a></div></div>
    <section class="sec"><h2>College look-alikes</h2>${(p.college || []).length ? sheet(["", "Pick", `${PRO} Win Shares`], p.college.map((c) => [name(c, `${c.team}, ${seasonLabel(c.season)}`, `${line(c.line)}. Similarity ${c.sim} of 100.`), c.pick || "–", `${so(c)}<b>${fmt(c.ws, 1)}</b>`])) : `<p class="acc">Nobody in our records is close.</p>`}</section>
    <section class="sec"><h2>Plays like</h2>${sheet(["", IS_W ? "Win Shares per 40" : "BPM"], (p.style || []).map((c) => [name(c, [c.pos, years(c)].filter(Boolean).join(", "), line(c.line)), `<b>${IS_W ? fmt(c.ws_per_40, 3) : sgn(c.bpm)}</b>`]))}</section></div>
    <div><section class="sec"><div class="hd"><h2>${PRO} profile</h2><span>Ahead of this share of the ${PRO}</span></div><div class="strips wood" style="${css(teamVars(t, TRAIL))}">${PROFILE.map(floor).join("")}</div></section></div></div>`;
}

// ---------------------------------------------------------------- how the models work, and how they've done
function method(d) {
  const { draft: D, success: S, comps: C } = d.backtest, T = d.thresholds, n = (v) => v.toLocaleString();
  // the best number in each row is heavier. low: less is better
  const test = (label, xs, dp, low) => { const top = (low ? Math.min : Math.max)(...xs.filter(isNum)); return [label, ...xs.map((x) => (!isNum(x) ? "–" : x === top ? `<b>${fmt(x, dp)}</b>` : fmt(x, dp)))]; };
  const part = (title, body, under = "") => `<section class="sec"><h2>${title}</h2><div class="prose">${body}</div>${under}</section>`;
  const avg = (o) => { const xs = Object.values(o); return xs.reduce((a, b) => a + b, 0) / xs.length; }, learned = C ? avg(C.learned) : 0, raw = C ? avg(C.raw) : 0;
  return `<div class="two">
    ${part("The draft model", `<p>Two models give each player the chance of being picked in the top ${T.slice(0, 3).join(", ")}, or ${T[3]} that ${MONTH}, and we average them. One is gradient boosting, which builds a model out of 100 small decision trees. The other is a logistic regression, which adds up weighted stats. The chances are then scaled to add up to the usual number of college picks.</p>
      <p>The board orders players by expected draft value, which counts high picks most. Each draft from ${D.years[0]} to ${D.years[1]} was predicted by models trained only on earlier drafts.</p>`,
      sheet(["", "Model", "Baseline"], [test("Who gets drafted (AUC)", [D.model.auc_drafted, D.baseline.auc_drafted], 3), test(`${IS_W ? `Top ${T[0]}` : "Lottery"} picks (AUC)`, [D.model.auc_lottery, D.baseline.auc_lottery], 3),
        test("Order of the picks (Spearman)", [D.model.spearman_pick, D.baseline.spearman_pick], 2), test(`Real picks in our top ${IS_W ? T[1] : 30}`, [D.model.top30_hits, D.baseline.top30_hits], 1)])
      + `<p class="acc">AUC is the chance that a random drafted player ranks above a random undrafted one. Spearman measures how closely two orders match, up to 1. The baseline is a simple model on ${IS_W ? "class, BPM, and height" : "recruiting score, BPM, and age"}.</p>`)}
    ${part(`The ${PRO} success model`, `<p>Regularized regressions on the same stats. Regularized means the weights are pulled toward zero, so the model doesn’t chase noise. Success means ${S.success_ws} or more Win Shares in the first ${S.window} ${PRO} seasons ${IS_W ? "(the rookie season starts a month after the draft)" : "after college"}, and a star has ${S.star_ws} or more. A player who never reaches the ${PRO} counts as zero.</p>
      <p>We match ${PRO} careers to college players by draft pick, then by name${IS_W ? " and timing" : ", timing, and birthday"}. Each class from ${S.years[0]} to ${S.years[1]} was predicted at its final college season by a model trained on earlier classes.</p>`,
      sheet(["", "Model", "Baseline", "Draft slot"], [test("All players (log loss, lower is better)", [S.model.ll_all, S.baseline.ll_all, null], 4, true), test("Drafted players: success (AUC)", [S.model.auc_drafted, S.baseline.auc_drafted, S.draft_slot.auc_drafted], 3),
        test("Drafted players: Win Shares (Spearman)", [S.model.spearman_ws_drafted, null, S.draft_slot.spearman_ws_drafted], 2)])
      + `<p class="acc">${S.draft_slot.auc_drafted > S.model.auc_drafted ? `Draft position still predicts ${PRO} success better. Teams see workouts, medicals, and context that box scores don’t.` : `The model ranks drafted players' ${PRO} success at least as well as draft position does, though with few classes the gap is noisy.`} Together they score ${fmt(S.combined.auc_drafted, 3)}.</p>`)}
    ${part(`The ${D.last_draft.year} draft`, "<p>Our board before the draft, from models trained only on earlier drafts, and where players went.</p>", sheet(["", "Player", "1st round", "Pick"].slice(1), D.last_draft.board.map((r) => [`<span>${r.rank}. ${esc(r.name)}</span><small>${esc(r.team)}</small>`, pct(r[`p${T[FIRST]}`]), r.pick === null ? "–" : r.pick <= T[FIRST] ? `<b>${r.pick}</b>` : r.pick])))}
    ${part(`The ${S.last_class.year} class, ${S.window} years on`, "<p>The success model’s top 20 at draft time, and how they’ve done since.</p>", sheet(["Player", "Success", "Pick", "Win Shares"], S.last_class.board.map((r) => [`<span>${r.rank}. ${esc(r.name)}</span><small>${esc(r.team)}</small>`, pct(r.p_success), r.pick === null ? "–" : r.pick, r.success ? `<b>${fmt(r.ws, 1)}</b>` : fmt(r.ws, 1)])))}
    ${C ? part("Look-alikes", `<p>A translation model learns how a college profile turns into a ${PRO} profile over a player’s first ${S.window} seasons, from ${n(C.n_players)} college players who reached the ${PRO} (classes ${C.classes[0]} to ${C.classes[1]}). College look-alikes are past players at the same stage (same class${IS_W ? "" : ", and within a year and a half in age"}) whose projected profile and height are closest.</p>
      <p>The players someone "plays like" are established pros whose real style is closest to the projection. How good they are doesn’t count, only how they play. Every rate is measured against its own season, so a player from ${C.classes[0]} and one from today compare fairly.</p>
      <p>To test them, each player’s five look-alikes, chosen from earlier classes, predict the player’s real ${PRO} profile. The numbers are R², the share of the variation explained, up to 1. ${learned > raw + 0.01 ? "Ours beat" : learned < raw - 0.01 ? "Ours trail" : "Ours are about as good as"} ones picked on raw college stats (${fmt(learned, 2)} to ${fmt(raw, 2)} on average).${C.plays_like ? ` A player’s own ${PRO} career ranks among the 25 closest of ${n(C.plays_like.pool)} established pros ${percent(C.plays_like.top25)} of the time.` : ""}</p>`,
      sheet(["", "Projection", "Our look-alikes", "Raw stats"], Object.keys(C.translation_r2).map((k) => [esc(C.labels[k] || k), ...[C.translation_r2, C.learned, C.raw].map((o) => fmt(o[k], 2))]))
      + `<p class="acc">Rebounding, blocks, assists, and three-point volume carry over from college. Shooting efficiency and overall impact are much harder to see coming.</p>`) : ""}
    <div>${part("Chances against results", "<p>What the success model said, and what happened, for classes it hadn’t seen.</p>", sheet(["Chance", "Players", "We said", "Happened"], S.calibration.map((c) => [`${Math.round(100 * c.lo)} to ${Math.round(100 * c.hi)}%`, n(c.n), pct(c.pred, 1), pct(c.obs, 1)])))}
    ${part(`What matters for ${PRO} success`, `<p>Each number is a weight in the success model, for a player one standard deviation above average. ${IS_W ? "Class stands in for age: the same stats as a freshman or sophomore are worth far more than as a senior." : "Youth matters most: the same stats at 19 are worth far more than at 23."}</p>`, sheet(["", "Weight"], [...d.drivers.up, ...d.drivers.down.slice().reverse()].map((x) => [esc(x.f), sgn(x.w, 2)])))}
    ${part("By draft slot", `<p>College players drafted from ${d.train.success_classes[0]} to ${d.train.success_classes[1]}.</p>`, sheet(["Picks", "Players", "Success", "Star", "Median Win Shares"], Object.entries(d.by_slot).map(([k, v]) => [k.replace("-", " to "), v.n, pct(v.success), pct(v.star), fmt(v.median_ws)])))}</div>
  </div>`;
}

// ---------------------------------------------------------------- the page
async function viewProspects(args, params) {
  const [d] = await Promise.all([get("prospects.json"), teams()]), P = d.players.slice().sort((a, b) => a.board - b.board), title = `${d.draft_year} ${PRO} draft`;
  const p = P.find((x) => String(x.pid) === params.get("player"));
  if (p) return { title: `${p.name}, ${title}`, html: () => one(d, p), after: fitSides };
  const V = views(d), read = (k, xs) => (xs.includes(params.get(k)) ? params.get(k) : ""), confs = [...new Set(P.map((x) => x.conf).filter(Boolean))].sort();
  const S = { view: params.get("view") === "method" ? "method" : read("view", Object.keys(V)) || "draft", conf: read("conf", confs), class: read("class", YEARS), ...opened(params) };
  const list = () => {
    const rows = P.filter((x) => (!S.conf || x.conf === S.conf) && (!S.class || x.cls === S.class));
    return `<div class="filters" data-keep="filters">${pick("conf", [["", "All conferences"], ...confs.map((c) => [c, c])], S.conf, "Conference")}${pick("class", [["", "All classes"], ["Fr", "Freshmen"], ["So", "Sophomores"], ["Jr", "Juniors"], ["Sr", "Seniors"]], S.class, "Class")}</div>
      ${table({ id: S.view, all: P, rows, cols: V[S.view].cols, main: V[S.view].main, state: S, least: 142, first: `<b>${rows.length} ${rows.length === 1 ? "player" : "players"}</b>`, who: (x) => ({ id: x.pid, href: `${href("prospects")}?player=${x.pid}`, team: TEAMS[x.team], name: x.name }), empty: `<p class="none">No prospects match.</p>` })}`;
  };
  const set = (f, how = "glide") => (v) => { f(v); S.drawn = 0; keep({ view: S.view === "draft" ? "" : S.view, conf: S.conf, class: S.class, sort: S.sort, flip: S.flip }); return how; };
  return {
    title: `${title} prospects`, after: settle,
    html: () => `<h1 class="sr">${esc(title)} prospects</h1>${tabs("view", [...Object.entries(V).map(([k, v]) => [k, v.label]), ...(d.backtest ? [["method", "Method"]] : [])], S.view)}${S.view === "method" ? method(d) : list()}`,
    set: { view: set((v) => { S.view = v; S.sort = ""; S.flip = false; }, "fade"), conf: set((v) => { S.conf = v; }), class: set((v) => { S.class = v; }), sort: set((k) => sortBy(S, k, V[S.view].main)) },
  };
}

export { viewProspects };
