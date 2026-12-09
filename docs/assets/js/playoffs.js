// Pro playoffs: seeds and series odds.

import { esc, fmt, etTime, pct, ord } from "./util.js";
import { app, LEAGUE, seasonLabel } from "./league.js";
import { logo } from "./colors.js";
import { get, TEAMS, teams, teamLink } from "./data.js";

// ================================================================ PLAYOFFS (NBA / WNBA)
async function viewPlayoffs() {
  const [d] = await Promise.all([get("playoffs.json"), teams()]);
  const R = d.rounds, nR = R.length, done = d.phase === "complete", inPost = d.phase === "postseason";
  const byConf = !!d.format.by_conference, playIn = !!d.format.play_in;
  const usePre = done && d.teams.some((t) => t.pre_title != null);
  const P = (t) => (usePre ? { title: t.pre_title, round: t.pre_round } : { title: t.p_title, round: t.p_round });
  const heat = (v) => `<span class="heat num" style="background:color-mix(in srgb, var(--accent) ${Math.round(Math.min(1, v || 0) * 45)}%, transparent)">${v == null ? "–" : v < 0.005 ? (v > 0 ? "<1%" : "–") : v > 0.995 && v < 1 ? ">99%" : pct(v)}</span>`;
  const short = (n) => (/^W?NBA Finals$/.test(n) ? "Finals" : n.replace("Conference ", "Conf. "));
  const head = `<thead><tr><th class="l nosort">Team</th><th class="nosort" title="Wins and losses.">Record</th>${done || inPost ? "" : `<th class="nosort" title="Average final record in 10,000 simulated seasons. The small numbers are the 10th to 90th percentile in wins.">Projected</th>`}
      ${playIn && !(done || inPost) ? `<th class="nosort" title="Chance of seeds 1 to 6, which go straight into the playoffs.">Top 6</th><th class="nosort" title="Chance of seeds 7 to 10, which go to the play-in.">Play-in</th>` : ""}
      <th class="nosort" title="Chance to make the playoffs.">Playoffs</th>${R.slice(1).map((r) => `<th class="nosort" title="${esc(`Chance to reach the ${/NBA/.test(r) ? r : r.toLowerCase()}.`)}">${esc(short(r))}</th>`).join("")}<th class="nosort" title="Chance to win the title.">Title</th></tr></thead>`;
  const row = (t) => {
    const x = P(t), ch = d.champion === t.team;
    const proj = `${Math.round(t.proj_w)}–${Math.round(t.g_total - t.proj_w)}<div class="small faint">${Math.round(t.w_lo)}–${Math.round(t.w_hi)} W</div>`;
    return `<tr><td class="l">${teamLink(t.team)}${ch ? ` <span class="pill good">champion</span>` : ""}</td><td class="num">${t.w}–${t.l}</td>
        ${done || inPost ? "" : `<td class="num">${proj}</td>`}
        ${playIn && !(done || inPost) ? `<td>${heat(t.p_top6)}</td><td>${heat(t.p_playin)}</td>` : ""}
        ${x.round.map((v) => `<td>${heat(v)}</td>`).join("")}<td>${heat(x.title)}</td></tr>`;
  };
  const groups = byConf ? [...new Set(d.teams.map((t) => t.conf))].sort() : [null];
  const tables = groups.map((g) => {
    const ts = d.teams.filter((t) => g == null || t.conf === g)
      .sort((a, b) => (P(b).round[0] - P(a).round[0]) || (P(b).title - P(a).title) || (b.proj_w - a.proj_w));
    return `<div class="card flush tbl-wrap section">${g ? `<h2 style="padding:14px 16px 0">${esc(g)}</h2>` : ""}<table class="ratings-table">${head}<tbody>${ts.map(row).join("")}</tbody></table></div>`;
  }).join("");
  const fav = d.teams.slice().sort((a, b) => P(b).title - P(a).title).slice(0, 8);
  const mx = Math.max(...fav.map((t) => P(t).title), 0.01);
  const odds = `<div class="card"><h2>${usePre ? "Title odds before the playoffs" : "Title odds"}</h2>${fav.map((t, i) => `
      <div class="odds-row lb-row"><span class="faint num">${i + 1}</span><span class="teamcell" style="font-weight:500">${logo(TEAMS[t.team])}<span class="nm">${esc(t.team)}${d.champion === t.team ? " 🏆" : ""}</span></span>
        <div class="pbar lb-bar"><span style="width:${(100 * P(t).title / mx).toFixed(1)}%"></span></div><div class="num" style="text-align:right;font-weight:600">${pct(P(t).title, 1)}</div></div>`).join("")}</div>`;
  const champCard = done ? `<div class="card champ-card">${logo(TEAMS[d.champion], "lg")}<div><div class="kind">${esc(seasonLabel(d.season))} champion</div><h2 style="font-size:28px;margin:2px 0">${esc(d.champion)}</h2>
      <p class="muted small">Before the playoffs the model gave them ${pct((d.teams.find((t) => t.team === d.champion) || {}).pre_title, 1)} to win the title${(() => { const o = d.teams.slice().sort((a, b) => (b.pre_title || 0) - (a.pre_title || 0)); const r = o.findIndex((t) => t.team === d.champion) + 1; return r ? `, ${ord(r)} best in the league` : ""; })()}.</p></div></div>` : "";
  const ser = d.series || [];
  const serRounds = [...new Set(ser.map((x) => x.round))].sort((a, b) => a - b);
  const serHtml = ser.length ? `<div class="section"><h2>Series</h2>${serRounds.map((r) => `<h3 style="margin:14px 0 8px">${esc(R[r - 1] || "Round " + r)}</h3><div class="grid g3">${ser.filter((x) => x.round === r).map((x) => {
      const win = x.done ? (x.w_hi > x.w_lo ? x.hi : x.lo) : null;
      const line = (t, w, p) => `<div class="row ${win === t ? "w" : ""}" style="display:flex;align-items:center;gap:8px;padding:4px 0">${logo(TEAMS[t])}<span class="ellip" style="flex:1">${teamLink(t)}</span><b class="num">${w}</b><span class="num small faint" style="width:52px;text-align:right">${p == null ? "" : pct(p)}</span></div>`;
      return `<div class="card">${x.conf ? `<div class="small faint">${esc(x.conf)}</div>` : ""}${line(x.hi, x.w_hi, x.done ? null : x.p_hi)}${line(x.lo, x.w_lo, x.done ? null : 1 - x.p_hi)}
          <div class="small muted" style="margin-top:6px">Best of ${x.n}${x.done ? ` · ${esc(win)} won ${Math.max(x.w_hi, x.w_lo)}–${Math.min(x.w_hi, x.w_lo)}` : " · live odds at right"}${x.p_hi_pre != null ? ` · before game 1: ${esc(x.hi)} ${pct(x.p_hi_pre)}` : ""}</div></div>`;
    }).join("")}</div>`).join("")}</div>` : "";
  const bt = d.backtest;
  const lab = { home_court: "Home-court team wins (base rate from earlier seasons)", blend: "hoop2vec blend (live model)", net: "Matchup network", net_mmai: "Matchup network (core features)",
    linear: "Linear game model", kalman: "Dynamic (Kalman) rating", efficiency: "Adjusted efficiency", elo: "Elo" };
  const btHtml = bt && bt.models ? (() => {
    const ks = Object.keys(bt.models), best = Math.min(...ks.map((k) => bt.models[k].log_loss));
    return `<div class="section card"><h2>Backtest: ${bt.n} playoff series, ${bt.seasons[0]}–${bt.seasons[1]}</h2>
        <p class="note" style="margin-top:-4px">Each series predicted before game 1 by models trained only on earlier seasons, with each game priced at its arena. The team with home court won ${pct(bt.home_court_won)} of these series.</p>
        <div class="tbl-wrap"><table><thead><tr><th class="l nosort">Model</th><th class="nosort">Log loss ↓</th><th class="nosort">Brier ↓</th><th class="nosort">Accuracy ↑</th></tr></thead><tbody>
        ${ks.sort((a, b) => bt.models[a].log_loss - bt.models[b].log_loss).map((k) => `<tr><td class="l">${esc(lab[k] || k)}</td><td class="num ${bt.models[k].log_loss === best ? "best" : ""}">${fmt(bt.models[k].log_loss, 3)}</td><td class="num">${fmt(bt.models[k].brier, 3)}</td><td class="num">${pct(bt.models[k].accuracy, 1)}</td></tr>`).join("")}</tbody></table></div></div>`;
  })() : "";
  const phaseTxt = done ? `The ${esc(seasonLabel(d.season))} season is over. Odds below are what the model expected before the first round, with the same models the site uses now (trained on earlier seasons).`
    : inPost ? "The playoffs are under way. Every game played is locked in, and each series is priced from its current score."
    : `${d.remaining_games.toLocaleString()} regular-season games left. Each one is priced by the game model at its arena, and the rest of the season is played out ${d.n_sims.toLocaleString()} times.`;
  app.innerHTML = `<div class="page-head"><div><h1>${esc(seasonLabel(d.season))} ${LEAGUE.toUpperCase()} Playoffs</h1>
      <p class="sub">${phaseTxt} ${byConf ? "Seeds come from each conference's standings, with a play-in for seeds 7 to 10." : "The top eight teams make the playoffs, regardless of conference."} Series are best-of-${[...new Set(d.format.rounds)].join("/")}, with home court to the better seed. Each series is solved exactly from its home and away game odds. Updated ${esc(etTime(d.updated))}.</p></div></div>
      ${done ? `<div class="grid g2">${champCard}${odds}</div>` : odds}
      ${tables}
      ${serHtml}
      ${btHtml}
      <div class="section prose" style="max-width:none"><h2>How the playoff odds work</h2>
        <p>Each simulation plays out every remaining regular-season game with the game model's win probability. Team strength isn't fixed: each simulated season shifts every team up or down by a random amount, sized from history (how much ratings moved between this point of a season and its end). Early in the season that spread is wide; by April it's small.</p>
        <p>Ties in the standings go to head-to-head record among the tied teams, then ${byConf ? "conference record, then" : ""} a coin flip. The official rules have a few more steps, which rarely decide anything. Once the regular season ends, the official seeds replace the simulated ones.</p>
        <p>${byConf ? "The play-in is three single games: 7 hosts 8 (winner is the 7 seed), 9 hosts 10, and the loser of 7-8 hosts the winner of 9-10 for the 8 seed. " : ""}A series is priced from two numbers: the chance the home-court team wins a game it hosts, and a game on the road. Those go through the series home pattern (${Object.entries(d.format.patterns || {}).map(([n, pt]) => `best-of-${n}: ${pt.map((x) => (x ? "H" : "A")).join("")}`).join(", ")}) to give the exact chance of winning the series from any score.</p></div>`;
}

export { viewPlayoffs };
