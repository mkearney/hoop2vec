// Players: everyone who plays, with a tab for each position. The menus under the tabs pick the numbers and narrow the list,
// and the address remembers them all.

import { $, esc, isNum } from "./util.js";
import { IS_PRO, ESPN_ONLY, PDEF } from "./league.js";
import { get, teams, TEAMS, playerHref, injury, injuryText } from "./data.js";
import { tabs, pick, hurt } from "./parts.js";
import { keep, isHere } from "./shell.js";
import { col, table, settle, sortBy, opened } from "./table.js";

// ---------------------------------------------------------------- the columns
const feet = (v) => `${Math.floor(Math.round(v) / 12)}'${Math.round(v) % 12}"`;
const CLASS = { R: 1, Fr: 1, So: 2, Jr: 3, Sr: 4 };   // R is a rookie
const pc = (k, label, d, up = 1, more = {}) => col(k, label, d, up, PDEF[k] || "", more);
const plus = { sign: true };
const VIEWS = {
  overview: { label: "Overview", main: "impact", cols: [pc("ppg", "Pts", 1), pc("wpa", "WPA", 2, 1, plus), pc("impact", "Impact", 1, 1, plus), pc("mpg", "Min", 1), pc("value", "Value", 1, 1, plus), pc("o", "Off", 1, 1, plus),
    pc("d", "Def", 1, 1, plus), pc("rpg", "Reb", 1), pc("apg", "Ast", 1), pc("usg", "Usage", 1, 0), pc("ts", "TS%", 1), pc("avail", "Plays", "%", 0)] },
  scoring: { label: "Scoring", main: "ppg", cols: [pc("fg_pct", "FG%", 1), pc("tp_pct", "3P%", 1), pc("ppg", "Pts", 1), pc("tpm", "3PM", 1), pc("ft_pct", "FT%", 1), pc("ts", "TS%", 1), pc("efg", "eFG%", 1), pc("usg", "Usage", 1, 0),
    ...(ESPN_ONLY ? [] : [pc("ortg", "Off rtg", 1)])] },
  passing: { label: "Passing", main: "apg", cols: [pc("ast_pct", "Ast%", 1), pc("to_pct", "TO%", 1, -1), pc("apg", "Ast", 1), pc("tpg", "TO", 1, -1)] },
  rebounding: { label: "Rebounding", main: "rpg", cols: [pc("orb_pct", "OR%", 1), pc("drb_pct", "DR%", 1), pc("rpg", "Reb", 1)] },
  defense: { label: "Defense", main: "d", cols: [pc("spg", "Stl", 1), pc("bpg", "Blk", 1), pc("d", "Def", 1, 1, plus), pc("stl_pct", "Stl%", 1), pc("blk_pct", "Blk%", 1)] },
  profile: { label: "Profile", main: "mpg", cols: [pc("cls", IS_PRO ? "Years" : "Class", 0, 0, { val: (p) => (p.cls ? CLASS[p.cls] || Number(p.cls) : null), show: (p) => esc(p.cls) }), pc("ht", "Height", 1, 0, { show: (p) => feet(p.ht) }), pc("mpg", "Min", 1),
    pc("g", "Games", 0), pc("gs", "Starts", 0), pc("min_pct", "Min%", 1), pc("pos", "Pos", "word", 0), ...(ESPN_ONLY ? [] : [pc("role", "Role", "word", 0)]), ...(IS_PRO ? [] : [pc("rec", "Recruit", 1)]), pc("team", "Team", "word", 0, { wide: true })] },
};
// a few playoff games say less, so some numbers start from the regular season
const POST = { value: "It starts from the player’s regular-season Value, so a few games only move it so far.", wpa: "Over the playoffs." };

// ---------------------------------------------------------------- the menus
const POSITIONS = [["", "All"], ["G", "Guards"], ["F", "Forwards"], ["C", "Centers"]];
const group = (p) => ({ PG: "G", SG: "G", G: "G", SF: "F", PF: "F", F: "F", C: "C" }[p.pos] || "");
const MINUTES = [["25", "25+ minutes"], ["15", "15+ minutes"], ["8", "8+ minutes"], ["0", "Any minutes"]];
const CLASSES = IS_PRO ? [["", "Any experience"], ["R", "Rookies"], ["2-4", "Years 2 to 4"], ["5", "5 years or more"]] : [["", "All classes"], ["Fr", "Freshmen"], ["So", "Sophomores"], ["Jr", "Juniors"], ["Sr", "Seniors"]];
const inClass = (p, c) => !c || p.cls === c || (c === "2-4" ? Number(p.cls) >= 2 && Number(p.cls) <= 4 : c === "5" && Number(p.cls) >= 5);
const FULL = { E: "East", W: "West" };
const WHO = ["pid", "name", "team", "conf", "cls", "ht", "pos", "role", "rec", "avail", "status"];

// aside: the list that stays open beside a player (shell.js). It leaves the address alone.
async function viewPlayers(args, params, aside = false) {
  const [d] = await Promise.all([get("players.json"), teams()]), P = d.players;
  // the regular season, or the playoffs once anyone has been in them, with the same numbers
  const parts = { "": P.filter((p) => p.g > 0 || !p.post), post: P.filter((p) => p.post).map((p) => ({ ...Object.fromEntries(WHO.map((k) => [k, p[k]])), ...p.post })) };
  // Everyone's list starts with the players who get real minutes. A team's list is its whole roster, and a few playoff
  // games are all anyone gets.
  const usual = () => ({ min: S.team ? "0" : "15", games: S.team || S.phase ? "0" : "3" });
  const read = (k, ok) => { const v = params.get(k) || ""; return ok(v) ? v : ""; };
  const S = { pos: read("pos", (v) => POSITIONS.some((x) => x[0] === v)), view: read("view", (v) => VIEWS[v]) || "overview", conf: read("conf", (v) => P.some((p) => p.conf === v)), team: read("team", (v) => TEAMS[v]),
    class: read("class", (v) => CLASSES.some((x) => x[0] === v)), phase: read("phase", (v) => parts[v] && parts[v].length), ...opened(params) };
  Object.assign(S, usual(), Object.fromEntries(["min", "games"].filter((k) => /^\d+$/.test(params.get(k) || "")).map((k) => [k, params.get(k)])));
  const here = aside && P.find((p) => p.pid && isHere(playerHref(p.team, p.pid)));
  if (here && group(here) !== S.pos) S.pos = "";   // the list has to have the player it's beside
  const own = () => { const u = usual(); return { pos: S.pos, view: S.view === "overview" ? "" : S.view, conf: S.conf, team: S.team, min: S.min === u.min ? "" : S.min, games: S.games === u.games ? "" : S.games, class: S.class, phase: S.phase }; };
  const names = [...new Set(P.map((p) => p.team))].sort(), confs = [...new Set(P.map((p) => p.conf).filter(Boolean))].sort();

  const html = () => {
    const V = VIEWS[S.view], pool = parts[S.phase], most = Math.max(0, ...pool.map((p) => p.g || 0));
    const all = pool.filter((p) => (p.mpg || 0) >= S.min && (p.g || 0) >= S.games && (!S.pos || group(p) === S.pos) && inClass(p, S.class));
    const rows = all.filter((p) => (!S.conf || p.conf === S.conf) && (!S.team || p.team === S.team));
    const cols = V.cols.filter((c) => c.k !== "wpa" || pool.some((p) => isNum(p.wpa))).map((c) => (S.phase && POST[c.k] ? { ...c, tip: `${c.tip} ${POST[c.k]}` } : c));
    const who = [["", "All teams"], { label: "Conferences", opts: confs.map((c) => [`c:${c}`, FULL[c] || c]) }, { label: S.conf ? `${FULL[S.conf] || S.conf} teams` : "Teams", opts: names.filter((n) => !S.conf || (TEAMS[n] || {}).conf === S.conf).map((n) => [`t:${n}`, n]) }];
    const games = [0, 3, 5, 8, 10, 15, 20, 30, 40, 50, 60, 70].filter((g) => g <= Math.max(most, S.games)).map((g) => [String(g), g ? `${g}+ games` : "Any games"]);
    const off = Object.entries(own()).some(([k, v]) => v && k !== "view" && k !== "phase" && k !== "pos");
    return `${aside ? "" : `<h1 class="sr">${esc(S.team)} Players</h1>`}${tabs("pos", POSITIONS, S.pos)}
      <div class="filters" data-keep="filters">${pick("who", who, S.team ? `t:${S.team}` : S.conf ? `c:${S.conf}` : "", "Team or conference")}${pick("view", Object.entries(VIEWS).map(([k, v]) => [k, v.label]), S.view, "Numbers to show")}${
        parts.post.length ? pick("phase", [["", "Regular season"], ["post", "Playoffs"]], S.phase, "Part of the season") : ""}${pick("min", MINUTES, S.min, "Minutes a game")}${pick("games", games, S.games, "Games played")}${pick("class", CLASSES, S.class, IS_PRO ? "Experience" : "Class")}${off ? `<button class="link" data-set="reset" data-v="">Reset</button>` : ""}</div>
      ${table({ id: S.view, aside: aside && $("#side"), all, rows, cols, main: V.main, state: S, least: 136, first: `<b>${rows.length.toLocaleString()} ${rows.length === 1 ? "player" : "players"}</b>`,
        who: (p) => ({ id: p.pid, href: playerHref(p.team, p.pid), team: TEAMS[p.team], name: p.name, mark: p.status ? hurt(injury(p).maybe, injuryText(p)) : "" }), empty: `<p class="none">No players match.</p>` })}`;
  };
  // every choice goes in the address, and all but the sort start the list over
  const set = (f, how = "glide") => (v) => { f(v); S.drawn = 0; if (!aside) keep({ ...own(), sort: S.sort, flip: S.flip }); return how; };
  const unsort = () => { S.sort = ""; S.flip = false; };
  return {
    title: S.team ? `${S.team} players` : "Players", html, after: () => settle(aside ? $("#side") : undefined),
    set: {
      pos: set((v) => { S.pos = v; }, "fade"), view: set((v) => { S.view = v; unsort(); }, "fade"), class: set((v) => { S.class = v; }), min: set((v) => { S.min = v; }), games: set((v) => { S.games = v; }),
      phase: set((v) => { S.phase = v; S.games = usual().games; }, "fade"), sort: set((k) => sortBy(S, k, VIEWS[S.view].main)),
      who: set((v) => { S.conf = v.startsWith("c:") ? v.slice(2) : ""; S.team = v.startsWith("t:") ? v.slice(2) : ""; Object.assign(S, usual()); }),
      reset: set(() => { Object.assign(S, { conf: "", team: "", class: "" }); Object.assign(S, usual()); }),
    },
  };
}

export { viewPlayers };
