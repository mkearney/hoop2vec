// The bracket while games are on. bracket.json catches up a few minutes after a final, and the scoreboard is ahead of it:
// this puts today's finals and the chances in today's live games on top of it. No page here, only the merge.
const pairOf = (x, y) => [String(x), String(y)].sort().join("|");

// boards: the scoreboard's games. id(team): its id there. wp(board): the home team's chance right now, or nothing.
// Returns the same bracket when there's no news.
function liveBracket(b, boards, id, wp) {
  const on = new Map(boards.map((g) => [pairOf(g.home.id, g.away.id), g])), results = { ...(b.results || {}) }, live = {};
  let news = false;
  (function rec(n) {   // the team that comes out of this part of the bracket, once it's settled
    if (!n.children) return n.team;
    const [x, y] = n.children.map(rec);
    if (results[n.slot] || !x || !y) return results[n.slot];
    const g = on.get(pairOf(id(x), id(y))); if (!g) return undefined;
    const home = String(id(x)) === String(g.home.id) ? x : y;
    if (g.state === "post" && /FINAL/.test(g.name || "") && g.home.score !== g.away.score) {
      news = true;
      return (results[n.slot] = g.home.score > g.away.score ? home : home === x ? y : x);
    }
    const p = g.state === "in" ? wp(g) : null;
    if (typeof p === "number") { news = true; live[n.slot] = { team: home, p: Math.min(0.9999, Math.max(0.0001, p)) }; }
    return undefined;
  })(b.pool);
  return news ? { ...b, results, live } : b;
}

export { liveBracket };
