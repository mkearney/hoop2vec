"""Model cards: one compact card per model the site uses, shown on each league's Method page.

Every card follows one standard, shared with hike2vec. Five sections, always in this order and with these labels:

* Purpose: one plain sentence on what the model produces.
* Performance: how the model was tested and how it did. Results are grouped by what they measure (probability:
  log loss, Brier score, calibration; classification: accuracy; regression: RMSE, R²; ranking: AUC, rank
  correlation; betting: win rate, return). Each test names its method, period, and sample size. Benchmarks (betting
  lines, outside ratings, baselines, simpler models) and live tracking (forecasts locked before games) sit apart from
  the main results. A model with no out-of-sample test says so, in-sample numbers are labeled in-sample, and no model
  is called tested because a model built on it was.
* Method: the model type and what sets it apart (architecture, ensembles, regularization, constraints).
* Inputs: the history it learns from and its main input groups, in one line.
* Limitations: the caveat that matters most.

Version, last training run, update cadence, and version history sit outside the five sections.

Every card has a semantic version, MAJOR.MINOR.PATCH, worked out from its change log below:

* MAJOR: a new methodology, architecture, or redesign.
* MINOR: a meaningful improvement to the features, training, or modeling.
* PATCH: a bug fix or a small implementation correction.

Retraining on new data never changes a version, and neither does rewording a card. The last training run is shown on
its own: from artifacts/<league>/runs.json, which stamp() updates whenever a model is trained or backtested, or, for
models refit on every update (ratings, player values), from the published data's own update time.

Performance numbers are read from the stored backtests when the cards are built, never typed in here. When a model
(or one of its inputs) changed after its backtest ran, the card says the results predate that version.

``python -m hoop2vec site`` writes docs/<league>/data/models.json for every league (site.write), and backtest.json, the
full backtest tables on the same page. Standard library only: the Pages deploy runs it without numpy or pandas.

To change a model: add a line to its change log (bump, date, leagues, what changed) and update the card's text if the
method changed. The version follows from the log.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
LEAGUES = ("mens", "womens", "nba", "wnba")
COLLEGE = ("mens", "womens")
PRO = ("nba", "wnba")
ALL = LEAGUES
RUNS = "runs.json"
TABLES = "backtest_tables.json"   # the seasons, model names, and by-season results that go with backtest.json
LOCK_HOURS = 12   # bets.WINDOW_H for basketball: picks lock this long before tip-off

VERSIONING = ("MAJOR.MINOR.PATCH. Major: new method. Minor: better features or training. Patch: bug fix. "
              "Retraining doesn't change it.")
TESTING = ("Out-of-sample: scored on games the model never saw. Season-ahead: each season predicted by models trained "
           "on earlier seasons only. Live tracking: forecasts locked before each game.")

GROUPS = {"game": "Game forecasts", "ratings": "Team ratings", "players": "Players",
          "post": {"college": "NCAA tournament", "pro": "Playoffs"}, "prospects": "Prospects", "style": "Team style",
          "market": "Betting lines"}


# ------------------------------------------------------------------------ helpers
def by(lg: str, v):
    """Text that differs by league: a dict keyed by league, "college", "pro", or "*" (anything else is as is)."""
    if not isinstance(v, dict):
        return v
    for k in (lg, "college" if lg in COLLEGE else "pro", "*"):
        if k in v:
            return v[k]
    return None


def f4(x):
    return f"{x:.4f}"


def pct(x, d=1):
    return f"{100 * x:.{d}f}%"


def num(x):
    return f"{int(round(x)):,}"


def sgn(x, d=4):
    return f"{x:+.{d}f}".replace("-", "−")


def spct(x, d=1):
    return f"{100 * x:+.{d}f}%".replace("-", "−")


def span(a, b):
    return f"{a}–{b}" if a != b else f"{a}"


def season_label(lg, s):
    if s is None:
        return "This season"
    return str(s) if lg == "wnba" else f"{s - 1}–{str(s)[2:]}"


def season_span(lg, a, b):
    """A season range as readers know it: "2011–12 to 2025–26" (WNBA: "2012–2025")."""
    if lg == "wnba" or a == b:
        return span(season_label(lg, a), season_label(lg, b))
    return f"{season_label(lg, a)} to {season_label(lg, b)}"


def seasons(lg, a, b):
    return ("seasons " if a != b else "season ") + season_span(lg, a, b)


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def stamp(*keys: str, when: dt.date | None = None, league: str | None = None):
    """Record today's date as the last run of ``keys`` (e.g. "game_models") in artifacts/<league>/runs.json.
    Called by the training and backtest steps; the daily and retrain workflows commit artifacts/<league>/."""
    from .config import ARTIFACTS, today
    f = (ARTIFACTS.parent / league if league else ARTIFACTS) / RUNS
    d = json.loads(f.read_text()) if f.exists() else {}
    for k in keys:
        d[k] = str(when or today())
    f.write_text(json.dumps(dict(sorted(d.items())), indent=1) + "\n")


class Ctx:
    """Everything a league's cards read: artifacts/<league>/ and the published docs/<league>/data/."""

    def __init__(self, lg: str, root: Path = ROOT):
        self.lg = lg
        self.art = root / "artifacts" / lg
        self.data = root / "docs" / lg / "data"
        self.root = root
        self._cache = {}

    def _load(self, p: Path):
        if p not in self._cache:
            try:
                self._cache[p] = json.loads(p.read_text())
            except (OSError, ValueError):
                self._cache[p] = None
        return self._cache[p]

    def A(self, name):
        return self._load(self.art / name)

    def D(self, name):
        return self._load(self.data / name)

    def run(self, key):
        return (self.A(RUNS) or {}).get(key)

    def updated(self):
        u = (self.D("meta.json") or {}).get("updated")
        return u[:10] if u else None

    def bt(self, sub="all"):
        """Game backtest subset: {model: metrics} (artifacts/<league>/backtest.json)."""
        return (self.A("backtest.json") or {}).get(sub) or {}

    def bt_seasons(self):
        """The backtest's first and last season, or None."""
        return (self.A(TABLES) or {}).get("seasons")


# ------------------------------------------------------------------------ performance building blocks
# A card's "perf" is {"kind", "groups", "eval", "text", "also", "bench", "live"}:
#   kind    oos (out-of-sample), partial (part of the output tested out of sample), insample, or none
#   groups  the main results, grouped by what they measure: [{"g": "Probability", "tiles": [{"k", "v", "h"}]}]
#   eval    how they were tested: {"method", "period", "n", "run"}
#   text    one line on what was or wasn't tested, when the kind needs it
#   also    other results from the same test
#   bench   benchmarks, apart from the results: {"metric", "rows": [{"k", "v", "ours", "x"}]}
#   live    live tracking: forecasts locked before each game
H_LL = "Lower is better. A coin flip scores 0.6931."
H_BRIER = "Squared error of the win probability. Lower is better. A coin flip scores 0.25."
H_ACC = "Share of games the favorite won."
H_RMSE = "Root mean squared error of the predicted margin, in points."
H_ECE = "Average gap between predicted and actual win rates, in percentage points. Lower is better."
H_AUC = "1 is perfect, 0.5 is chance."
BREAK_EVEN = 110 / 210   # win rate that breaks even at −110


def T(k, v, h=None):
    return {"k": k, "v": v, **({"h": h} if h else {})}


def G(g, *tiles):
    return {"g": g, "tiles": list(tiles)}


def B(k, v, ours=None, x=None):
    """A benchmark row: its value, ours on the same games when they aren't the main result's games, and a note in
    parentheses (sample size, or the difference with its interval)."""
    return {"k": k, "v": v, **({"ours": ours} if ours else {}), **({"x": x} if x else {})}


def ci(d, lo, hi):
    """Difference with its 95 percent interval, model minus benchmark."""
    return f"{sgn(d)}, 95% CI {sgn(lo)} to {sgn(hi)}"


def bench(metric, rows):
    return {"metric": metric, "rows": rows} if rows else None


def game_groups(m: dict, rmse=True) -> list[dict]:
    out = [G("Probability", T("Log loss", f4(m["log_loss"]), H_LL), T("Brier score", f4(m["brier"]), H_BRIER)),
           G("Classification", T("Accuracy", pct(m["accuracy"]), H_ACC))]
    if rmse and m.get("rmse") is not None:
        out.append(G("Regression", T("Margin RMSE", f"{m['rmse']:.1f}", H_RMSE)))
    return out


def game_eval(c: Ctx, key: str, method="Season-ahead backtest") -> dict | None:
    allm = c.bt("all").get(key)
    if not allm:
        return None
    s = c.bt_seasons()
    return {"method": method, "period": seasons(c.lg, *s) if s else None, "n": f"{num(allm['n'])} games",
            "run": c.run("game_backtest")}


def vs_linear(c: Ctx, key: str) -> list[dict]:
    m, ref = c.bt("all").get(key) or {}, c.bt("all").get("linear")
    v = m.get("vs_ref")
    if key == "linear" or not v or not ref:
        return []
    return [B("Linear game model", f4(ref["log_loss"]), x=ci(v["delta"], v["lo"], v["hi"]))]


def track(c: Ctx) -> list[str]:
    """Live tracking: the Track record tab's headline, from the copy of track.json the deploy puts in docs/bets/data/
    (bets.py)."""
    t = ((c._load(c.root / "docs" / "bets" / "data" / "track.json") or {}).get("leagues") or {}).get(c.lg) or {}
    s = t.get("summary") or {}
    if not s.get("n") or s.get("miss_model") is None:
        return []
    since = ""
    if t.get("since"):
        _, mo, d = t["since"][:10].split("-")
        since = f"Since {MONTHS[int(mo) - 1]} {int(d)}, "
    return [f"{since}locked {LOCK_HOURS} hours before tip-off: closer to the final margin than the line "
            f"{pct(s['closer'], 0)} of the time. Average miss {s['miss_model']:.1f} points, line "
            f"{s['miss_line']:.1f} ({num(s['n'])} games)."]


# ------------------------------------------------------------------------ performance per card
def perf_blend(c: Ctx):
    m = c.bt("all").get("blend")
    if not m:
        return None
    rows, also = [], []
    bk = c.bt("book_line_games")
    if bk.get("market") and bk.get("blend"):
        rows.append(B("Closing line", f4(bk["market"]["log_loss"]), f4(bk["blend"]["log_loss"]),
                      f"{num(bk['blend']['n'])} games"))
    tv = c.bt("torvik_games")
    if tv.get("torvik") and tv.get("blend"):
        rows.append(B("Outside rating", f4(tv["torvik"]["log_loss"]), f4(tv["blend"]["log_loss"]),
                      f"{num(tv['blend']['n'])} games"))
    meta = c.D("meta.json") or {}
    acc = meta.get("season_accuracy") or {}
    if acc.get("n"):
        when = season_label(c.lg, meta.get("season"))
        also.append(f"{when} so far, same method: log loss {f4(acc['log_loss'])}, accuracy {pct(acc['accuracy'])} "
                    f"({num(acc['n'])} games).")
        if acc.get("market_n") and acc.get("market_log_loss") is not None:
            rows.append(B(f"Betting line, {when}", f4(acc["market_log_loss"]),
                          f4(acc["model_log_loss_on_market_games"]), f"{num(acc['market_n'])} games"))
    return {"kind": "oos", "groups": game_groups(m), "also": also, "bench": bench("Log loss", rows), "live": track(c)}


def limits_blend(c: Ctx):
    bk = c.bt("book_line_games")
    if bk.get("market") and bk.get("blend"):
        if bk["blend"]["log_loss"] > bk["market"]["log_loss"]:
            return "Closing lines still beat it: they price late injury news and market moves it can't see."
        return f"Its lead over closing lines rests on {num(bk['blend']['n'])} games."
    return "Doesn't see late injury news or line moves."


def perf_backtest(key):
    def f(c: Ctx):
        m = c.bt("all").get(key)
        if not m:
            return None
        return {"kind": "oos", "groups": game_groups(m), "bench": bench("Log loss", vs_linear(c, key))}
    return f


def limits_net(c: Ctx):
    v = (c.bt("all").get("net") or {}).get("vs_ref")
    if v and v["delta"] >= 0:
        return "Hard to interpret, and no better than the linear model in the backtest."
    if v and v["delta"] > -0.005:
        return "Hard to interpret, for a small edge over the linear model."
    return "Hard to interpret."


def perf_none(text=None):
    return lambda c: {"kind": "none", **({"text": text} if text else {})}


def _wp(c: Ctx):
    return c.A("wp_backtest.json") or {}


def perf_wp(c: Ctx):
    b = _wp(c)
    if not b.get("full"):
        return {"kind": "none"}
    m, q = b["full"], b.get("by_quarter") or {}
    (a, z), (an, zn) = (("Q1", "Q4"), ("first quarter", "fourth")) if q.get("Q1") else (("H1", "H2"), ("first half", "second"))
    also = []
    if q.get(a) and q.get(z):
        pre = f" (pregame forecast alone {f4(q[a]['pre'])})" if q[a].get("pre") is not None else ""
        also.append(f"Log loss in the {an} {f4(q[a]['full'])}{pre}, {zn} {f4(q[z]['full'])}.")
    return {"kind": "oos", "groups": [G(
        "Probability", T("Log loss", f4(m["log_loss"]), "Per moment of the game. " + H_LL),
        T("Brier score", f4(m["brier"]), "Per moment of the game. " + H_BRIER),
        T("Calibration gap", f"{100 * b['ece']:.1f}%", H_ECE))],
        "also": also,
        "bench": bench("Log loss", [B("Pregame forecast alone", f4(b["pre"]["log_loss"])),
                                    B("This model without the pregame forecast", f4(b["bare"]["log_loss"]))])}


def eval_wp(c: Ctx):
    b = _wp(c)
    if not b.get("full"):
        return None
    return {"method": "Season-ahead backtest", "period": seasons(c.lg, *b["seasons"]),
            "n": f"{num(b['states'])} moments in {num(b['games'])} games", "run": c.run("wp_backtest")}


H_LINEUP = ("Share of the variation in lineups' scoring margins it explains, in games it didn't see. A lineup plays about a "
            "minute at a time, so even a perfect number would explain little.")


def perf_wpa(c: Ctx):
    b = c.A("wpa_backtest.json")
    if not b:
        return {"kind": "none"}
    r2 = lambda m: f"{b['half'][m]:.2f}%"  # noqa: E731
    s, v = b.get("stay"), b.get("move")
    groups = [G("Regression", T("Lineup R²", r2("wpa"), H_LINEUP))]
    if s and v:
        groups.append(G("Year to year", T("Same team", f"{s['wpa']:.2f}", "Correlation with the next season's rate, for players who stayed."),
                        T("New team", f"{v['wpa']:.2f}", f"The same for the {num(v['n'])} players who changed teams.")))
    row = lambda k, m: B(k, f"R² {r2(m)}" + (f", same team {s[m]:.2f}, new team {v[m]:.2f}" if s and v else ""))  # noqa: E731
    return {"kind": "oos", "groups": groups, "bench": bench(None, [
        row("Team's change with the player on the floor, split five ways", "raw"),
        row("On the floor minus off it", "onoff"), row("Named plays alone", "plays")])}


def eval_wpa(c: Ctx):
    b = c.A("wpa_backtest.json")
    if not b:
        return None
    return {"method": "Half of each season's games predict the other half", "period": seasons(c.lg, *b["seasons"]),
            "n": f"{num(b['games'])} games", "run": c.run("wpa_backtest")}


def perf_player_pro(c: Ctx):
    b = c.A("box_rapm.json")
    if not b:
        return {"kind": "none"}
    return {"kind": "insample", "groups": [G(
        "Regression", T("R², offense", f"{b['r2_o']:.2f}", "Share of offensive RAPM the box model explains."),
        T("R², defense", f"{b['r2_d']:.2f}", "Share of defensive RAPM the box model explains."))]}


def eval_player_pro(c: Ctx):
    b = c.A("box_rapm.json")
    if not b:
        return None
    return {"method": "In-sample fit to lineup RAPM", "period": f"completed seasons {PRO_SINCE[c.lg]}",
            "n": f"{num(b['n'])} three-season player windows (500+ possessions)"}


AFTER_MISSES = {"mens": (0.52, 0.35, 0.05), "womens": (0.53, 0.37, 0.04), "nba": (0.55, 0.36, 0.12),
                "wnba": (0.49, 0.34, 0.12)}  # players.AVAIL_AFTER_MISSES: after 1, 2, and the longest absences


def avail_method(c: Ctx):
    a1, a2, a3 = (round(100 * x) for x in AFTER_MISSES[c.lg])
    last = "6 or more" if c.lg in COLLEGE else "3 or more"
    return ("Each injury status maps to a measured chance of playing. With no report, the streak of missed games sets "
            f"it: a regular plays {a1} percent of the time after 1 miss, {a2} after 2, and {a3} after {last}. Missing "
            f"minutes go to a {by(c.lg, {'college': '−4', 'pro': '−2'})} replacement."
            + (" Today's absences count half as much 12 days out." if c.lg == "mens" else ""))


def perf_bracket(c: Ctx):
    m = c.bt("ncaa").get("blend")
    if not m:
        return {"kind": "none"}
    return {"kind": "partial", "groups": game_groups(m, rmse=False),
            "text": "Only its tournament game forecasts are tested, not the odds of reaching each round."}


def eval_bracket(c: Ctx):
    m = c.bt("ncaa").get("blend")
    s = c.bt_seasons()
    if not m:
        return None
    return {"method": "Season-ahead backtest, tournament games", "period": seasons(c.lg, *s) if s else None,
            "n": f"{num(m['n'])} games", "run": c.run("game_backtest")}


def _upsets(c: Ctx):
    return c.A("upset_rates.json") or {}


def perf_upsets(c: Ctx):
    t = _upsets(c).get("test")
    if not t:
        return {"kind": "none"}
    return {"kind": "oos", "groups": game_groups(t, rmse=False),
            "also": [f"Upsets: {num(t['upsets'])} won, {t['predicted']:.0f} predicted."]}


def eval_upsets(c: Ctx):
    r = _upsets(c)
    t, s = r.get("test"), r.get("seasons") or []
    if not t:
        return None
    return {"method": "Leave one tournament out", "period": f"tournaments {span(s[0], s[-1])}" if s else None,
            "n": f"{num(t['n'])} games", "run": c.run("upsets")}


def upsets_inputs(c: Ctx):
    s = _upsets(c).get("seasons")
    games = f"NCAA tournament games {s[0]}–{s[-1]}, after the Opening Round" if s else "Past NCAA tournament games"
    return f"{games}: the two seeds."


def limits_upsets(c: Ctx):
    s = _upsets(c).get("seasons")
    return f"{len(s) if s else 'About 18'} tournaments, so rare matchups lean on the curve."


def _picks(c: Ctx):
    return c.A("public_picks.json") or {}


def perf_public_picks(c: Ctx):
    t = (_picks(c).get("test") or {}).get(c.lg)
    if not t:
        return {"kind": "none"}
    return {"kind": "oos", "groups": [G(
        "Regression", T("Average miss, first round", f"{100 * t['r1']:.1f} points", "Per team, on the percent of brackets picking it to win."),
        T("Average miss, Sweet 16", f"{100 * t['r3']:.1f} points", "Per team, on the percent of brackets picking it to win."),
        T("Average miss, title favorites", f"{100 * t['top']:.1f} points", "The four teams picked most often to win it all."))]}


def eval_public_picks(c: Ctx):
    s = (_picks(c).get("seasons") or {}).get(c.lg)
    return {"method": "Leave one tournament out", "period": f"tournaments {span(s[0], s[-1])}", "n": f"{len(s)} tournaments",
            "run": c.run("public_picks")} if s else None


def _edge(c: Ctx):
    return (c.A("edge.json") or {}).get("spread") or {}


SIB = {"mens": "men's college", "nba": "NBA"}


def _sib_b(c: Ctx, e: dict):
    """The borrowed-from league's current slope, from its own edge.json."""
    s = (c._load(c.root / "artifacts" / e["borrowed"] / "edge.json") or {}).get("spread") or {}
    return s.get("b")


def edge_method(c: Ctx):
    e = _edge(c)
    if not e:
        return "Not fit yet."
    out = (f"Regression through zero: result minus line = b × (our margin minus line). b is {e['b']:.2f}, with gaps "
           f"capped at {e['cap']:g} points. A pick is a bet when Φ(b × gap ÷ sd), with sd {e['sd']:.1f} points, gives "
           "it a positive expected return.")
    if e.get("borrowed"):
        who, now = SIB.get(e["borrowed"], e["borrowed"]), _sib_b(c, e)
        out += (f" b is the {who} fit." if now is None or abs(now - e["b"]) < 0.005 else
                f" b is an earlier {who} fit; that league's is now {now:.2f}.")
    return out


def edge_inputs(c: Ctx):
    e = _edge(c)
    if e.get("borrowed"):
        own = (f" Its own {num(e['n'])} games give b = {e['own_b']:.2f}." if e.get("own_b") is not None and e.get("n")
               else "")
        return "Our margin minus the closing spread." + own
    if not e:
        return "Our margin minus the closing spread."
    return f"Season-ahead forecasts for {num(e['n'])} games with a closing spread, {span(*e['seasons'])}: our margin minus the line."


def perf_edge(c: Ctx):
    e = _edge(c)
    r = e.get("replay")
    if not r:
        if e.get("borrowed"):
            return {"kind": "none", "text": "No replay: it uses another league's fit."}
        if e:
            return {"kind": "none", "text": f"No replay yet: only {span(*e['seasons'])} has single-book closing lines."}
        return {"kind": "none"}
    b, p = r["bets"], r["picks"]
    return {"kind": "oos", "groups": [G(
        "Betting", T("Bets won", pct(b["win"]), "Share of flagged bets that covered the closing spread."),
        T("Return per bet", spct(b["roi"]), "Profit per unit risked, at −110."))],
        "bench": bench(None, [B("Break-even at −110", f"{pct(BREAK_EVEN)} won"),
                              B("Every pick, not just bets", f"{pct(p['win'])} won, {spct(p['roi'])} per bet",
                                x=f"{num(p['w'])}-{num(p['l'])}")])}


def eval_edge(c: Ctx):
    r = _edge(c).get("replay")
    if not r:
        return None
    return {"method": "Season-by-season replay, b fit on earlier seasons", "period": seasons(c.lg, *r["seasons"]),
            "n": f"{num(r['picks']['n'])} games, {num(r['bets']['n'])} bets", "run": c.run("edge")}


def limits_edge(c: Ctx):
    e = _edge(c)
    out = f"Fit on closing lines, but picks lock {LOCK_HOURS} hours early. Spreads only."
    if e.get("b_se") and e["b"] - 1.96 * e["b_se"] <= 0:
        lo, hi = (f"{x:.2f}".replace("-", "−") for x in (e["b"] - 1.96 * e["b_se"], e["b"] + 1.96 * e["b_se"]))
        out = f"b could be zero (95% CI {lo} to {hi}). " + out
    return out


def perf_playoffs(c: Ctx):
    b = c.A("playoffs_backtest.json")
    if not b or "blend" not in b.get("models", {}):
        return {"kind": "none"}
    m, h = b["models"]["blend"], b["models"].get("home_court")
    rows = [B("Home court every time", f"log loss {f4(h['log_loss'])}, accuracy {pct(h['accuracy'])}")] if h else []
    return {"kind": "oos", "groups": [
        G("Probability", T("Log loss", f4(m["log_loss"]), "Per series. " + H_LL), T("Brier score", f4(m["brier"]), H_BRIER)),
        G("Classification", T("Accuracy", pct(m["accuracy"]), "Share of series the favorite won."))],
        "bench": bench(None, rows)}


def eval_playoffs(c: Ctx):
    b = c.A("playoffs_backtest.json")
    if not b or not b.get("n"):
        return None
    return {"method": "Season-ahead series odds, before game 1", "period": seasons(c.lg, *b["seasons"]),
            "n": f"{num(b['n'])} series", "run": c.run("playoffs_backtest")}


def _pb(c: Ctx):
    return c.A("prospects_backtest.json") or {}


def baseline_name(c: Ctx):
    """prospects.py's simple scout baseline: a logistic model on a few numbers a scout would check first."""
    return by(c.lg, {"mens": "Baseline on recruiting, BPM, and age", "womens": "Baseline on class, BPM, and height"})


def perf_draft(c: Ctx):
    d = _pb(c).get("draft")
    if not d:
        return {"kind": "none"}
    m, b, n = d["model"], d["baseline"], d.get("first_round", 30)
    return {"kind": "oos", "groups": [G(
        "Ranking", T("AUC, drafted", f"{m['auc_drafted']:.3f}", "Ranks drafted above undrafted players. " + H_AUC),
        T("Pick order (ρ)", f"{m['spearman_pick']:.2f}", "Rank correlation of board order with actual picks."),
        T(f"Top {n} drafted", f"{m['top30_hits']:.1f}", f"Players on the board's top {n} who were drafted, per draft."))],
        "bench": bench(None, [B(baseline_name(c), f"AUC {b['auc_drafted']:.3f}, ρ {b['spearman_pick']:.2f}, "
                                                  f"top {n} drafted {b['top30_hits']:.1f}")])}


def eval_draft(c: Ctx):
    d = _pb(c).get("draft")
    if not d:
        return None
    return {"method": "Forward-chained by draft", "period": f"drafts {span(*d['years'])}",
            "n": f"{num(d['n_rows'])} player-seasons", "run": c.run("prospects_backtest")}


def perf_success(c: Ctx):
    s = _pb(c).get("success")
    if not s:
        return {"kind": "none"}
    m, b, ds = s["model"], s["baseline"], s.get("draft_slot") or {}
    rows = [B(baseline_name(c), f"AUC {b['auc_all']:.3f} all, {b['auc_drafted']:.3f} drafted")]
    if ds.get("auc_drafted"):
        rows.append(B("Actual draft slot", f"AUC {ds['auc_drafted']:.3f} drafted"))
    return {"kind": "oos", "groups": [G(
        "Ranking", T("AUC, all players", f"{m['auc_all']:.3f}", "Ranks future successes above everyone else. " + H_AUC),
        T("AUC, drafted", f"{m['auc_drafted']:.3f}", "The same, among drafted players only."))],
        "bench": bench(None, rows)}


def eval_success(c: Ctx):
    s = _pb(c).get("success")
    if not s:
        return None
    return {"method": "Forward-chained by class", "period": f"classes {span(*s['years'])}",
            "n": f"{num(s['n'])} players, {num(s['n_success'])} successes", "run": c.run("prospects_backtest")}


def limits_success(c: Ctx):
    s = _pb(c).get("success") or {}
    m, ds = s.get("model", {}), s.get("draft_slot", {})
    if ds.get("auc_drafted") and m.get("auc_drafted") and ds["auc_drafted"] > m["auc_drafted"]:
        return "The actual draft slot ranks drafted players better than it does."
    if s.get("n_success", 99) < 40:
        return f"Only {s['n_success']} successes to learn from."
    return "Box-score stats and bio only: no workouts, interviews, or scouting."


def _comps(c: Ctx):
    return _pb(c).get("comps")


def perf_comps(c: Ctx):
    k = _comps(c)
    if not k:
        return {"kind": "none"}
    tr = list(k["translation_r2"].values())
    lr, rr = sum(k["learned"].values()) / len(k["learned"]), sum(k["raw"].values()) / len(k["raw"])
    groups = [G("Regression",
                T("Translation R²", f"{median(tr):.2f}".replace("-", "−"), f"How well a college season predicts each pro rate, median of {len(tr)}."),
                T("Comps R²", f"{lr:.2f}".replace("-", "−"), "How well five comps' real pro profiles predict a player's own."))]
    pl = k.get("plays_like")
    if pl:
        groups.append(G("Ranking", T("Plays like, top 25", pct(pl["top25"], 0),
                                     f"A held-out player's own pro career ranks in the top 25 of {num(pl['pool'])} pros.")))
    return {"kind": "oos", "groups": groups,
            "bench": bench(None, [B("Comps picked on raw college stats", f"R² {rr:.2f}".replace("-", "−"))])}


def eval_comps(c: Ctx):
    k = _comps(c)
    if not k:
        return None
    return {"method": "Held-out classes", "period": f"classes {span(*k['classes'])}",
            "n": f"{num(k['n_players'])} pro players", "run": c.run("prospects_backtest")}


def _lower(label: str) -> str:
    """"Usage" -> "usage", but "BPM" stays "BPM"."""
    return label if label[:2].isupper() else label[:1].lower() + label[1:]


def limits_comps(c: Ctx):
    k = _comps(c)
    if not k:
        return "More about role than level."
    tr = k["translation_r2"]
    names = " and ".join(_lower(k["labels"].get(x, x)) for x in sorted(tr, key=tr.get)[:2])
    return f"More about role than level, and weakest on {names}."


def perf_style(c: Ctx):
    p = c.A("style/persistence.json") or {}
    o = [v[0] for v in p.values() if v[0] > 0]
    d = [v[1] for v in p.values() if v[1] > 0]
    out = {"kind": "none", "text": "Descriptive, and not an input to the game models."}
    if o and d:
        out["groups"] = [G("Year to year",
                           T("Offense", f"{median(o):.2f}", "Median year-to-year slope of a team's offensive style rates."),
                           T("Defense", f"{median(d):.2f}", "The same for defense."))]
        out["kind"] = "insample"
    return out


def eval_style(c: Ctx):
    p = c.A("style/persistence.json") or {}
    ts = (c.A("style/style_model.json") or {}).get("train_seasons") or []
    if not p:
        return None
    return {"method": "Year-to-year persistence, in-sample",
            "period": seasons(c.lg, ts[0], ts[-1]) if ts else None}


# ------------------------------------------------------------------------ dynamic text
def blend_method(c: Ctx):
    b = c.A("blend.json") or {}
    w = round(100 * b["w_net"]) if "w_net" in b else None
    mix = (f"A weighted mix of the two game models' forecasts, {w} percent network and {100 - w} percent linear."
           if w is not None else "A weighted mix of the two game models' forecasts.")
    s = b.get("win_scale", 1.0)
    rule = (" Win probability = Φ(margin ÷ σ), where σ is the game's uncertainty from both models"
            + ("." if abs(s - 1.0) < 1e-9 else f", scaled by {s:.2f}."))
    return mix + rule + (" Margins of 30 or more get a correction by game type." if b.get("margin_cal") else "")


def kal(c: Ctx, k, default):
    return (c.A("rating_params.json") or {}).get(k, default)


def kalman_method(c: Ctx):
    luck = (f"{round(100 * kal(c, 'shot_d', 0))} percent of opponents' shot-location luck" if kal(c, "shot_d", 0) > 0
            else f"{round(100 * kal(c, 'luck3_d', 0))} percent of opponents' 3-point luck")
    home = " Each team has its own home edge, started from its crowds and altitude." if kal(c, "hv", 0) > 0 else ""
    return (f"Kalman filter on points per 100 possessions: blowouts are capped, each season starts from the prior, "
            f"and it ignores {luck}.{home}")


def elo(c: Ctx):
    return {"k": 28.0, "hca": 75.0, "carry": 0.72, **(c.A("elo_params.json") or {})}  # ratings/elo.py defaults


def elo_method(c: Ctx):
    e = elo(c)
    home = f"home edge {e['hca']:g} Elo points" if e["hca"] else "no home edge"
    return f"Margin-of-victory Elo: K {e['k']:g}, {home}, {round(100 * e['carry'])} percent carried over between seasons."


def style_inputs(c: Ctx):
    s = c.A("style/style_model.json") or {}
    ts = s.get("train_seasons") or []
    b = s.get("blocks") or {}
    no, nd = len((b.get("offense") or {}).get("cols", [])), len((b.get("defense") or {}).get("cols", []))
    what = "transition, shot zones, assists, late clock, turnovers, blocks, fouls, putbacks, and roster build"
    head = f"Play-by-play, {season_span(c.lg, ts[0], ts[-1])}" if ts else "Play-by-play"
    return f"{head}: {no} offensive and {nd} defensive rates ({what})." if no else f"{head}: {what}."


# ------------------------------------------------------------------------ the cards
D1 = {"college": "D-I", "nba": "NBA", "wnba": "WNBA"}
GAMES_SINCE = {"mens": "D-I games since 2008–09", "womens": "D-I games since 2019–20",
               "nba": "NBA games since 2008–09", "wnba": "WNBA games since 2009"}
RATINGS_SINCE = {"mens": "D-I games since 2007–08", "womens": "D-I games since 2018–19",
                 "nba": "NBA games since 2007–08", "wnba": "WNBA games since 2008"}
PRO_SINCE = {"nba": "since 2007–08", "wnba": "since 2008"}
WP_SINCE = {"mens": "D-I play-by-play since 2014–15", "womens": "D-I play-by-play since 2021–22",
            "nba": "NBA play-by-play since 2011–12"}
SHOT_ZERO = "Missing shot locations count as missing, not zero."

CARDS = [
    # ------------------------------------------------------------- game forecasts
    {"id": "blend", "group": "game", "leagues": ALL, "name": "Game forecast",
     "purpose": "Each game's predicted margin and win probability.",
     "method": blend_method,
     "inputs": "The network's and linear model's margins and spreads. The weight is picked on earlier seasons' forecasts.",
     "perf": perf_blend,
     "eval": lambda c: game_eval(c, "blend"),
     "limits": limits_blend,
     "deps": ["network", "linear"],
     "trained": ("run", "game_backtest", "weight re-picked monthly"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("patch", "2026-12-08", COLLEGE, "Upcoming NCAA tournament games get the tournament flag, as in training."),
                 ("patch", "2026-12-08", PRO, "Upcoming playoff games get the playoff flag, as in training."),
                 ("patch", "2026-12-08", ALL, "Graded forecasts use league averages known that day."),
                 ("minor", "2026-12-13", ("womens",), "Favorites' win chances less cautious (85 percent had won 88)."),
                 ("minor", "2026-12-13", ("womens",), "Margins of 30+ corrected by game type.")]},

    {"id": "network", "group": "game", "leagues": ALL, "name": "Matchup network",
     "purpose": "A game's predicted margin and its uncertainty.",
     "method": ("Neural network that encodes each team, then scores the pair, so matchup interactions count. "
                "Antisymmetric (swapping the teams flips the margin), fit by Gaussian likelihood, 5-seed ensemble."),
     "inputs": lambda c: (f"{GAMES_SINCE[c.lg]}: {by(c.lg, {'mens': 44, '*': 43})} inputs per team (ratings, four "
                          "factors, " + by(c.lg, {"nba": "tonight's lineup", "*": "roster"})
                          + ", availability, height, experience, Elo, form, rest, back-to-backs, travel"
                          + by(c.lg, {"mens": ", own home edge", "*": ""}) + "), plus site and game type."),
     "perf": perf_backtest("net"),
     "eval": lambda c: game_eval(c, "net"),
     "limits": limits_net,
     "deps": ["kalman", "efficiency", "elo", "player_value", "availability", "team_prior"],
     "trained": ("run", "game_models", "retrained monthly"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", ALL, "Trains on pre-game availability; centers on averages known that day."),
                 ("minor", "2026-12-05", ALL, "Adds back-to-backs. Upcoming games use real rest days."),
                 ("minor", "2026-12-13", ("womens",), "20 training passes (was 14)."),
                 ("minor", "2026-12-18", ("mens",), "Adds the home team's own home edge."),
                 ("patch", "2026-12-24", ("womens", "nba", "wnba"), "Postponed games don't count toward rest."),
                 ("patch", "2026-12-24", PRO, "2020's bubble games are at neutral sites, with no travel."),
                 ("minor", "2026-12-24", ("nba",), "Roster strength weights players by tonight's expected minutes (was the "
                  "season's).")]},

    {"id": "linear", "group": "game", "leagues": ALL, "name": "Linear game model",
     "purpose": "A game's predicted margin and its uncertainty, from the gaps between the two teams.",
     "method": ("Linear regression with no intercept, so swapping the teams flips the forecast. σ grows with expected "
                "possessions."),
     "inputs": lambda c: (f"{GAMES_SINCE[c.lg]}: Kalman and efficiency margins, home court, travel, rest, "
                          "back-to-backs, " + by(c.lg, {"nba": "tonight's lineup, ", "*": ""}) + "and availability."),
     "perf": perf_backtest("linear"),
     "eval": lambda c: game_eval(c, "linear"),
     "limits": "Effects add in straight lines, so no style matchups.",
     "deps": ["kalman", "efficiency", "player_value", "availability", "team_prior"],
     "trained": ("run", "game_models", "retrained monthly"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", ALL, "Trains on pre-game availability."),
                 ("minor", "2026-12-05", ALL, "Adds back-to-backs (about 1.8 points). Upcoming games use real rest days."),
                 ("minor", "2026-12-18", ("mens",), "The Kalman margin includes the home team's own home edge."),
                 ("patch", "2026-12-24", ("womens", "nba", "wnba"), "Postponed games don't count toward rest."),
                 ("patch", "2026-12-24", PRO, "2020's bubble games are at neutral sites, with no travel."),
                 ("minor", "2026-12-24", ("nba",), "Adds tonight's lineup strength.")]},

    {"id": "wp", "group": "game", "leagues": ("mens", "womens", "nba"), "name": "In-game win probability",
     "purpose": {"nba": "Each team's win probability after every play.",
                 "*": "Each team's win probability after every play, in top 25 and tournament games."},
     "method": lambda c: ("Gradient-boosted trees with monotonic constraints: a bigger lead, a better pregame "
                          "forecast, or the ball can only raise a team's chance. Log-odds scaled by "
                          f"{_wp(c).get('temp', 1.0):.2f} for calibration."),
     "inputs": lambda c: (f"{WP_SINCE[c.lg]}, with each game's pregame forecast: score gap, pregame margin, time left, "
                          "possession, home court, and overtime."),
     "perf": perf_wp,
     "eval": eval_wp,
     "limits": "Doesn't see fouls, timeouts, the shot clock, or lineups.",
     "deps": ["blend"],
     "trained": ("run", "wp", "retrained monthly"),
     "changes": [("new", "2026-12-04", ("nba",), "First release."),
                 ("minor", "2026-12-04", ("nba",), "Pulled toward 50-50 (85 percent had won 83)."),
                 ("new", "2026-12-05", ("mens", "womens"), "First release."),
                 ("patch", "2026-12-08", ("mens",), "About 1,900 games had another season's pregame forecast.")]},

    {"id": "total", "group": "game", "leagues": ALL, "name": "Projected score",
     "purpose": "Each game's predicted score and total.",
     "method": ("A formula, not a fitted model: each side's adjusted offense plus the opponent's adjusted defense, "
                "minus the league average, times tempo. The forecast margin splits the total."),
     "inputs": "Today's adjusted offense, defense, and tempo, and the game forecast's margin.",
     "perf": perf_none("Not graded against final scores or betting totals yet."),
     "eval": None,
     "limits": "Ignores home court and rest.",
     "deps": ["efficiency", "blend"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("patch", "2026-12-08", ALL, "The total counts both teams' offense and defense.")]},

    # ------------------------------------------------------------- ratings
    {"id": "power", "group": "ratings", "leagues": ALL, "name": "Power",
     "purpose": lambda c: f"Points per 100 possessions better than an average {by(c.lg, D1)} team on a neutral floor.",
     "method": lambda c: ("A neutral-floor round robin through the game forecast: each team's average margin per 100 "
                          "possessions "
                          + by(c.lg, {"college": "against the top 100, centered on 0.",
                                      "pro": "against the rest of the league, centered on 0."})),
     "inputs": "Today's game forecast for every matchup, and each team's adjusted tempo.",
     "perf": perf_none(),
     "eval": None,
     "limits": "A gap in Power isn't a head-to-head forecast: it averages out site and matchup effects.",
     "deps": ["blend", "efficiency"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release.")]},

    {"id": "kalman", "group": "ratings", "leagues": ALL, "name": "Dynamic rating (Kalman)",
     "purpose": "Each team's offense, defense, and tempo after every game, with its uncertainty.",
     "method": kalman_method,
     "inputs": lambda c: (f"{RATINGS_SINCE[c.lg]}: points, possessions, site, returning minutes, "
                          + by(c.lg, {"mens": "crowd sizes, arena altitude, coaching changes, ", "*": ""})
                          + "and the preseason prior."),
     "perf": perf_backtest("kalman"),
     "eval": lambda c: game_eval(c, "kalman", "Season-ahead backtest, rating alone"),
     "limits": {"nba": "Uses default settings, since tuning them overfit the backtest.",
                "*": "Its settings were tuned on the backtest, so its results are a little optimistic."},
     "deps": ["team_prior"],
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", ALL, "Starts from the roster prior, ignores some 3-point luck, re-tuned."),
                 ("minor", "2026-12-01", ("mens",), "Re-tuned for the three-season prior."),
                 ("minor", "2026-12-09", ("nba",), "Ignores half of shot-location luck (was a quarter of 3-point "
                  "luck). Forecast log loss −0.0006."),
                 ("minor", "2026-12-18", ("mens",), "Each team gets its own home edge. A new head coach widens the "
                  "team's uncertainty. Forecast log loss −0.0008."),
                 ("patch", "2026-12-24", ("nba",), "Fixes 2017–18 possessions, which were about 13 a game too low."),
                 ("patch", "2026-12-24", ALL, "A game with no box score counts through its score."),
                 ("patch", "2026-12-24", COLLEGE, "Returning minutes count players once they show up, not before."),
                 ("patch", "2026-12-24", PRO, "Returning minutes go by the opening roster, not players who joined later."),
                 ("patch", "2026-12-24", ("womens",), "Adds about 1,500 games it had skipped, and leaves out forfeits.")]},

    {"id": "efficiency", "group": "ratings", "leagues": ALL, "name": "Adjusted efficiency",
     "purpose": "Each team's opponent-adjusted offense, defense, tempo, and four factors.",
     "method": lambda c: ("Recency-weighted ridge regression: a 45-day half-life, older games kept at "
                          f"{by(c.lg, {'college': '70', 'pro': '40'})} percent weight, and a prior worth "
                          f"{3 if c.lg == 'womens' else 5} games."),
     "inputs": lambda c: (f"{RATINGS_SINCE[c.lg]}, team box scores: points per possession, tempo, four factors, "
                          "shooting splits, and block, steal, and assist rates."),
     "perf": perf_backtest("efficiency"),
     "eval": lambda c: game_eval(c, "efficiency", "Season-ahead backtest, rating alone"),
     "limits": "Early in a season it leans on the prior.",
     "deps": ["team_prior"],
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", COLLEGE, "Old games keep 70% weight (was 40%)."),
                 ("minor", "2026-12-13", ("womens",), "Prior counts as 3 games (was 5)."),
                 ("patch", "2026-12-24", ("nba",), "Fixes 2017–18 possessions, which were about 13 a game too low."),
                 ("patch", "2026-12-24", ALL, "Opening-day ratings start from the prior. They used to be blank."),
                 ("patch", "2026-12-24", ("womens",), "Adds about 1,500 games it had skipped, and leaves out forfeits.")]},

    {"id": "elo", "group": "ratings", "leagues": ALL, "name": "Elo",
     "purpose": "A simple baseline rating, and an input to the matchup network.",
     "method": elo_method,
     "inputs": lambda c: f"{RATINGS_SINCE[c.lg]}: winner, margin, and site.",
     "perf": perf_backtest("elo"),
     "eval": lambda c: game_eval(c, "elo", "Season-ahead backtest, rating alone"),
     "limits": "Knows nothing about rosters or possessions.",
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", COLLEGE, "Tuned per league."),
                 ("patch", "2026-12-24", ("womens",), "Adds about 1,500 games it had skipped, and leaves out forfeits.")]},

    {"id": "team_prior", "group": "ratings", "leagues": ALL, "name": "Preseason team prior",
     "purpose": "Each team's offense and defense before its first game.",
     "method": "Least-squares regression of final ratings on past ratings and the returning roster.",
     "inputs": {"mens": ("Earlier seasons' final ratings and opening rosters: the last three seasons' ratings and "
                         "roster values, plus the head coach's past results and seasons as a head coach."),
                "college": "Earlier seasons' final ratings and opening rosters: the last three seasons' ratings and roster values.",
                "pro": "Earlier seasons' final ratings and opening rosters: last season's rating and roster values."},
     "perf": perf_none(),
     "eval": None,
     "limits": {"mens": "Can't see late transfers.", "*": "Can't see coaching changes or late transfers."},
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("patch", "2026-11-28", ALL, "Fit on earlier seasons only."),
                 ("minor", "2026-12-01", ("mens",), "Adds ratings from two and three seasons back."),
                 ("minor", "2026-12-13", ("womens",), "Adds ratings from two and three seasons back."),
                 ("minor", "2026-12-18", ("mens",), "Adds head coaches: a new-coach flag, how the coach's teams beat "
                  "or missed expectations, and seasons as a head coach."),
                 ("patch", "2026-12-24", COLLEGE, "The roster starts with who played in the first game, and adds others as "
                  "they show up."),
                 ("patch", "2026-12-24", PRO, "The opening roster is who played in the first game, not everyone who joined "
                  "later.")]},

    # ------------------------------------------------------------- players
    {"id": "player_value", "group": "players", "leagues": ALL, "name": "Player value",
     "purpose": lambda c: f"Each player's points per 100 possessions above an average {by(c.lg, D1)} player.",
     "method": {"mens": "A box-score model with shot types, fit to lineup RAPM, shrunk toward a prior.",
                "womens": "Half of a box plus/minus fit to the women's game, plus play credit and a team residual, shrunk "
                          "toward a prior. Play credit is what a player's plays were worth in points.",
                "pro": lambda c: "A box-score model fit to lineup RAPM, plus play credit"
                       + (", lineup credit," if c.lg == "nba" else "")
                       + " and a team residual, shrunk toward a prior. Play credit is what a player's plays were worth "
                       "in points, garbage time aside."
                       + (" Lineup credit is what the player's lineups did beyond that." if c.lg == "nba" else "")},
     "inputs": lambda c: {"mens": "Play-by-play lineups and box scores since 2014–15: box-score rates, shot types, "
                                  "height, minutes, last season, class, and recruiting rank.",
                          "womens": "Box scores and play-by-play since 2018–19: box-score rates, assisted baskets, minutes, "
                                    "last season, class, recruiting rank, and height.",
                          }.get(c.lg) or (f"Box scores, play-by-play, and lineup RAPM {PRO_SINCE[c.lg]}: box-score rates, "
                                          "plays, height, minutes, last season, and years in the league."),
     "perf": lambda c: perf_player_pro(c) if c.lg in PRO else {"kind": "none"},
     "eval": lambda c: eval_player_pro(c) if c.lg in PRO else None,
     "limits": {"mens": "Game forecasts use game box plus/minus instead, which predicted games better.",
                "*": "Defense and off-ball work are measured poorly."},
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("major", "2026-11-25", PRO, "Box model fit to lineup RAPM, replacing a team-level fit."),
                 ("patch", "2026-11-28", ALL, "Prior fits use earlier seasons only."),
                 ("minor", "2026-11-28", COLLEGE, "Returning players shrink less (125 minutes, was 250)."),
                 ("patch", "2026-11-28", ("mens",), "Names match across the two box-score feeds."),
                 ("patch", "2026-12-12", ("womens",), "Box weights fit on earlier seasons only."),
                 ("minor", "2026-12-16", PRO, "0 is the league average again (values had drifted about 0.8 low)."),
                 ("minor", "2026-12-21", ("nba",), "Adds credit from lineup results the box score misses, such as help "
                  "defense. Each game uses lineups from before it."),
                 ("minor", "2026-12-22", PRO, "Adds play credit, what a player's plays were worth in points, garbage time "
                  "aside. Game forecasts are better with it."),
                 ("minor", "2026-12-22", ("womens",), "Adds play credit, what a player's plays were worth in points, and "
                  "counts box plus/minus half as much. Game forecasts are better with it."),
                 ("major", "2026-12-18", ("mens",), "Box model with shot types fit to lineup RAPM, replacing game box "
                  "plus/minus. It predicts next-season lineups better."),
                 ("minor", "2026-12-23", PRO, "Player pages show the regular season and postseason separately. A "
                  "postseason Value starts from the regular-season one. Forecasts still use every game."),
                 ("patch", "2026-12-24", ("nba",), "Fills in the box scores that were blank: every Bulls and Pelicans game "
                  "from 2012–13 to 2017–18."),
                 ("patch", "2026-12-24", ("wnba",), "Play credit gives free throws their points. Some had landed "
                  "on the foul before them."),
                 ("minor", "2026-12-24", ALL, "Players who missed all of last season start from the last one they played, "
                  "not as newcomers."),
                 ("minor", "2026-12-24", COLLEGE, "Newcomers with no recruiting rank start where past newcomers to teams like "
                  "theirs did. Forecasts keep the old start."),
                 ("minor", "2026-12-24", ("mens",), "Top recruits start higher, and the rest a little lower. The old fit was one "
                  "straight line, and it counted 2007–08's veterans as recruits."),
                 ("minor", "2026-12-24", ("womens",), "Ranked recruits start from their rank, like the men's. They'd started "
                  "where everyone else did."),
                 ("patch", "2026-12-24", PRO, "Box weights for past seasons fit on earlier seasons only. Career years count "
                  "seasons played (most were one too high).")]},

    {"id": "rapm", "group": "players", "leagues": PRO, "name": "Lineup impact (RAPM)",
     "purpose": "Each player's impact from lineup results, and the target player value is fit to.",
     "method": "Ridge regression on stints, with a penalty of 3,000 possessions, over three-season windows.",
     "inputs": lambda c: f"Play-by-play lineups {PRO_SINCE[c.lg]}: players on the floor, possessions, points, and opponent rating.",
     "perf": perf_none(),
     "eval": None,
     "limits": "Noisy for low minutes and for players who almost always share the floor.",
     "trained": ("run", "rapm", "refit monthly"),
     "changes": [("new", "2026-11-25", PRO, "First release.")]},

    {"id": "wpa", "group": "players", "leagues": ALL, "name": "Win probability added (WPA)",
     "purpose": lambda c: f"How much each player moved the team's chance to win, in wins above an average {by(c.lg, D1)} player.",
     "method": lambda c: ("Every play is scored as if the teams were even at tip-off, so a favorite's plays count as much "
                          "as an underdog's"
                          + (", with the women's college win probability model. " if c.lg == "wnba" else ". ")
                          + "Players split the credit for the plays that name them (half for a shot, all of a steal), "
                          "adjusted for opponents. A ridge regression on lineups adds what the plays miss."),
     "inputs": "This season's play-by-play: the score, the clock, who made each play, and all ten players on the floor.",
     "perf": perf_wpa,
     "eval": eval_wpa,
     "limits": "Players who almost always share the floor are hard to tell apart, and a few close games can move it a lot.",
     "deps": ["wp"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-12-21", ALL, "First release."),
                 ("patch", "2026-12-23", PRO, "The regular season and postseason are separate."),
                 ("patch", "2026-12-24", ("nba",), "Counts every game since 2007–08 (442 were left out). Free throw points "
                  "no longer land on the foul before them."),
                 ("patch", "2026-12-24", ("wnba",), "Free throw points no longer land on the foul before them. Charges "
                  "count as fouls.")]},

    {"id": "availability", "group": "players", "leagues": ALL, "name": "Availability",
     "purpose": "Each player's chance of playing, and what an absence costs.",
     "method": avail_method,
     "inputs": {"mens": "Injury reports, conference availability reports from 2025–26 on, box scores, and hand edits: "
                        "report status, games missed, minutes share, and player value.",
                "womens": "Conference availability reports from 2025–26 on, box scores, and hand edits: report status, "
                          "games missed, minutes share, and player value.",
                "nba": "Official injury reports from 2021–22 on, box scores, today's rosters, and hand edits: report "
                       "status, games missed, first playoff game, minutes share, and player value.",
                "wnba": "Injury reports, box scores, today's rosters, and hand edits: report status, games missed, first "
                        "playoff game, minutes share, and player value."},
     "perf": perf_none(),
     "eval": None,
     "limits": {"womens": "Seven conferences report who's out, and only for conference games. In other games it learns of "
                          "an absence from missed games.",
                "mens": "Seven conferences report who's out, and only for conference games. The injury list for other "
                        "games misses many absences and can go days without an update.",
                "pro": "News in the last half hour before tip-off can come too late."},
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-25", PRO, "Measured odds after missed games, and for the first playoff game."),
                 ("minor", "2026-11-28", ("mens",), "Measured odds after missed games (were guesses)."),
                 ("minor", "2026-11-28", COLLEGE, "−4 replacement (was −2)."),
                 ("minor", "2026-11-28", ("womens",), "Measured odds after missed games."),
                 ("minor", "2026-11-28", ALL, "Archived injury reports set pre-game availability."),
                 ("patch", "2026-11-28", ("mens",), "Name matching fixes."),
                 ("minor", "2026-12-09", ("nba",), "Official injury reports for past seasons from 2021–22 on."),
                 ("minor", "2026-12-20", ("mens",), "Today's absences fade for later games (were held all season)."),
                 ("patch", "2026-12-20", PRO, "Follows today's rosters, so a traded player counts for the new team "
                  "right away. The old team stops listing the player as injured."),
                 ("patch", "2026-12-24", ALL, "A player missing from a partial box score no longer counts as absent."),
                 ("minor", "2026-12-24", ("nba",), "Past seasons follow midseason trades, as this season does."),
                 ("minor", "2026-12-25", ("mens",), "A listing ends once the player gets back on the floor."),
                 ("minor", "2026-12-25", ("nba",), "Reads the league's official injury report before tonight's games."),
                 ("patch", "2026-12-25", PRO, "Updates shortly before tip-off, not just as games finish."),
                 ("minor", "2026-12-26", COLLEGE, "Reads seven conferences' availability reports, and updates once the "
                  "last one before a game is out.")]},

    # ------------------------------------------------------------- bracket / playoffs
    {"id": "bracket", "group": "post", "leagues": COLLEGE, "name": "NCAA bracket odds",
     "purpose": "Each team's chance to reach every round, and three sets of bracket picks.",
     "method": "Projects the field until Selection Sunday, then works out exact round-by-round odds from the game forecast.",
     "inputs": "The game forecast at each game's site, ratings, standings, seeds, and the bracket.",
     "perf": perf_bracket,
     "eval": eval_bracket,
     "limits": "Before Selection Sunday, the field is a guess.",
     "deps": ["blend"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens",), "First release.")]},

    {"id": "upsets", "group": "post", "leagues": COLLEGE, "name": "Upset rates",
     "purpose": "How often the worse seed wins, which sets the upset count in Upsets mode.",
     "method": ("One strength value per seed line on a smoothed, monotone logistic curve. An upset is a win by a team "
                "2 or more lines worse; the game forecast picks which games."),
     "inputs": upsets_inputs,
     "perf": perf_upsets,
     "eval": eval_upsets,
     "limits": limits_upsets,
     "trained": ("run", "upsets", "refit after each tournament"),
     "changes": [("new", "2026-12-08", COLLEGE, "First release.")]},

    {"id": "public_picks", "group": "post", "leagues": COLLEGE, "name": "How people pick",
     "purpose": "How often people pick each team to win each round, for the chance of winning a pool.",
     "method": ("A logistic pick between any two teams, on seed and adjusted efficiency, multiplied through the bracket. "
                "Once the official bracket is out and enough people have filled one out, their real picks replace it."),
     "inputs": "Pick shares from past bracket contests, men's and women's together: each team's seed and adjusted efficiency.",
     "perf": perf_public_picks,
     "eval": eval_public_picks,
     "limits": "Four tournaments per league. It doesn't know which teams are popular.",
     "trained": ("run", "public_picks", "refit after each tournament"),
     "changes": [("new", "2026-12-29", COLLEGE, "First release.")]},

    {"id": "playoffs", "group": "post", "leagues": PRO, "name": "Playoff odds",
     "purpose": {"nba": "Each team's seed, play-in, and series odds.", "wnba": "Each team's seed and series odds."},
     "method": "10,000 simulated seasons with the game forecast, with series odds solved exactly.",
     "inputs": "The game forecast, standings, and schedule: remaining games' win probabilities, records, and series scores.",
     "perf": perf_playoffs,
     "eval": eval_playoffs,
     "limits": "Simplified tiebreakers.",
     "deps": ["blend"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-25", PRO, "First release."),
                 ("patch", "2026-12-08", PRO, "Simulated playoff games get the playoff flag.")]},

    # ------------------------------------------------------------- prospects
    {"id": "draft", "group": "prospects", "leagues": COLLEGE, "name": "Draft model",
     "purpose": {"mens": "Each player's chance of going top 5, 14, 30, or 60 in the NBA draft.",
                 "womens": "Each player's chance of going top 4, 15, 30, or at all in the WNBA draft."},
     "method": "Boosted trees averaged with a logistic regression for each tier, scaled to the usual number of college "
               "picks. The board ranks players by expected draft value.",
     "inputs": {"mens": "Player seasons since 2007–08 with draft results: age, height, class, recruiting, minutes, team "
                        "strength, about 28 box and shooting rates, BPM, and role.",
                "womens": "Box scores since 2018–19 and WNBA drafts since 2019: height, class, minutes, team strength, "
                          "box and shooting rates, BPM, and role."},
     "perf": perf_draft,
     "eval": eval_draft,
     "limits": "Box-score stats and bio only: no workouts, interviews, or scouting.",
     "trained": ("run", "prospects", "refit daily"),
     "changes": [("new", "2026-11-25", COLLEGE, "First release."),
                 ("minor", "2026-11-26", COLLEGE, "Board ranks by expected draft value."),
                 ("patch", "2026-12-01", COLLEGE, SHOT_ZERO),
                 ("minor", "2026-12-24", COLLEGE, "Averages the trees with a logistic regression, and scales the chances to "
                  "a usual draft. The top tiers had come out too low."),
                 ("patch", "2026-12-24", COLLEGE, "Players who sat out a year keep the season before it."),
                 ("patch", "2026-12-24", ("mens",), "Picks come from the actual drafts. Birthdays we don't know count as "
                  "unknown, not October 15."),
                 ("patch", "2026-12-24", ("womens",), "Tiers fit today's three-round draft. Fills in heights under 5'6\", "
                  "and fixes shares of minutes.")]},

    {"id": "success", "group": "prospects", "leagues": COLLEGE,
     "name": {"mens": "NBA success model", "womens": "WNBA success model"},
     "purpose": {"mens": "Each player's chance of 8+ Win Shares in four NBA seasons (and of 20+).",
                 "womens": "Each player's chance of 2.5+ Win Shares in three WNBA seasons (and of 5+)."},
     "method": "Ridge logistic and Poisson regression, Platt-calibrated.",
     "inputs": {"mens": "College seasons since 2007–08 matched to NBA careers, with the draft model's features.",
                "womens": "College seasons since 2018–19 matched to WNBA careers, with the draft model's features."},
     "perf": perf_success,
     "eval": eval_success,
     "limits": limits_success,
     "trained": ("run", "prospects", "refit daily"),
     "changes": [("new", "2026-11-25", COLLEGE, "First release."),
                 ("patch", "2026-12-01", COLLEGE, SHOT_ZERO),
                 ("patch", "2026-12-08", COLLEGE, "Test trains only on classes with known outcomes. Men's log loss "
                  "0.0300 to 0.0315."),
                 ("patch", "2026-12-24", COLLEGE, "Players who sat out a year keep the season before it."),
                 ("patch", "2026-12-24", ("mens",), "Matches 154 more NBA careers. Birthdays we don't know count as unknown, "
                  "not October 15."),
                 ("patch", "2026-12-24", ("womens",), "Fills in heights under 5'6\", and fixes shares of minutes.")]},

    {"id": "comps", "group": "prospects", "leagues": COLLEGE, "name": {"mens": "NBA comps", "womens": "WNBA comps"},
     "purpose": "The past players and current pros most like each prospect.",
     "method": ("Ridge regression projects a college season onto a pro profile. Comps are the nearest past players on "
                "it, and \"Plays like\" the nearest established pros by style."),
     "inputs": {"mens": "College players who reached the NBA since 2009: projected usage, shooting, rebounding, passing, "
                        "defense, and turnover rates, value, and height.",
                "womens": "College players who reached the WNBA since 2019: projected usage, shooting, rebounding, "
                          "passing, defense, and turnover rates, value, and height."},
     "perf": perf_comps,
     "eval": eval_comps,
     "limits": limits_comps,
     "trained": ("run", "prospects", "refit daily"),
     "changes": [("new", "2026-11-25", COLLEGE, "First release."),
                 ("minor", "2026-12-01", COLLEGE, "Rates measured against their own season. \"Plays like\" matches "
                  "style among established pros."),
                 ("patch", "2026-12-01", COLLEGE, SHOT_ZERO),
                 ("patch", "2026-12-24", COLLEGE, "Test trains only on pro seasons played by each draft."),
                 ("minor", "2026-12-24", ("womens",), "Drops position labels, which threw off some projections.")]},

    # ------------------------------------------------------------- style
    {"id": "style", "group": "style", "leagues": ALL, "name": "Team style",
     "purpose": "How a team plays, apart from how good it is.",
     "method": ("Opponent-adjusted play-by-play rates with team quality removed, factor analysis into style "
                "scales. A team's styles are the scales where it's in the top or bottom 20 percent, up to two a side."),
     "inputs": style_inputs,
     "perf": perf_style,
     "eval": eval_style,
     "limits": "It sees shots, assists, turnovers, fouls, and timing, but not defensive schemes or play calls.",
     "trained": ("run", "style", "refit once a season"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("patch", "2026-12-24", ("nba",), "Past seasons use complete box scores."),
                 ("major", "2026-12-30", ALL, "Teams are labeled by their own numbers instead of sorted into groups named after schemes.")]},

    # ------------------------------------------------------------- betting lines
    {"id": "edge", "group": "market", "leagues": ALL, "name": "Edge model",
     "purpose": "How much of our gap from the betting line shows up in results; it picks which forecasts become simulated bets.",
     "method": edge_method,
     "inputs": edge_inputs,
     "perf": perf_edge,
     "eval": eval_edge,
     "limits": limits_edge,
     "deps": ["blend"],
     "trained": ("run", "edge", "refit after a backtest"),
     "changes": [("new", "2026-12-07", ALL, "First release."),
                 ("patch", "2026-12-08", ALL, "Fit on one sportsbook's 2026 closes only.")]},
]


# ------------------------------------------------------------------------ versions
def history(card: dict, lg: str) -> list[dict]:
    """The card's change log for one league, oldest first, each entry with the version it produced."""
    v, out = None, []
    for bump, date, leagues, note in card["changes"]:
        if lg not in leagues:
            continue
        if bump == "new":
            v = [1, 0, 0]
        elif v is None:
            raise ValueError(f"{card['id']}/{lg}: '{bump}' before 'new'")
        elif bump == "major":
            v = [v[0] + 1, 0, 0]
        elif bump == "minor":
            v = [v[0], v[1] + 1, 0]
        elif bump == "patch":
            v = [v[0], v[1], v[2] + 1]
        else:
            raise ValueError(f"{card['id']}: unknown bump {bump!r}")
        out.append({"v": ".".join(map(str, v)), "date": date, "note": note})
    return out


def cards_for(lg: str) -> list[dict]:
    return [c for c in CARDS if lg in c["leagues"]]


# ------------------------------------------------------------------------ build
def _val(v, c: Ctx):
    v = by(c.lg, v)
    return v(c) if callable(v) else v


def build(lg: str, root: Path = ROOT) -> dict:
    c = Ctx(lg, root)
    hist = {k["id"]: history(k, lg) for k in cards_for(lg)}
    out = []
    for k in cards_for(lg):
        h = hist[k["id"]]
        ev = _val(k.get("eval"), c)
        perf = dict(_val(k["perf"], c) or {"kind": "none"})
        perf["eval"] = ev
        trained = k["trained"]
        if trained[0] == "run":
            tr = {"label": "Last trained", "date": c.run(trained[1]), "cadence": trained[2]}
        else:
            tr = {"label": "Last refit" if "refit" in trained[1] else "Last run", "date": c.updated(), "cadence": trained[1]}
        if ev and ev.get("run"):  # results older than the model, or than anything it's built on
            newer = [(hist[i][-1]["date"], -n, i) for n, i in enumerate(upstream(k["id"]))
                     if i in hist and hist[i][-1]["date"] > ev["run"]]
            if newer:
                d, _, i = max(newer)  # the newest change; on a tie, the model's own, then its nearest input
                perf["stale"] = {"name": None if i == k["id"] else name_of(i, lg, c), "v": hist[i][-1]["v"], "date": d}
        out.append({"id": k["id"], "group": by(lg, GROUPS[k["group"]]), "name": _val(k["name"], c),
                    "version": h[-1]["v"], "released": h[-1]["date"],
                    "purpose": _val(k["purpose"], c), "perf": perf, "method": _val(k["method"], c),
                    "inputs": _val(k["inputs"], c), "limits": _val(k["limits"], c),
                    "trained": tr, "changelog": list(reversed(h))})
    return {"league": lg, "built": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "versioning": VERSIONING, "testing": TESTING, "groups": list(dict.fromkeys(x["group"] for x in out)), "models": out}


def upstream(card_id: str) -> list[str]:
    """The card and every model it's built on, through its dependencies' dependencies, nearest first."""
    seen, todo = [], [card_id]
    while todo:
        i = todo.pop(0)
        if i not in seen:
            seen.append(i)
            todo += next((x.get("deps", []) for x in CARDS if x["id"] == i), [])
    return seen


def name_of(card_id: str, lg: str, c: Ctx) -> str:
    k = next(x for x in CARDS if x["id"] == card_id)
    return _val(k["name"], c)


def backtest_page(lg: str, root: Path = ROOT) -> dict | None:
    """The Method page's full backtest tables. They're built from the same stored results as the cards, so a retrain
    that reaches main in a pull request updates both."""
    c = Ctx(lg, root)
    res, tables = c.A("backtest.json"), c.A(TABLES)
    return {**tables, "subsets": res} if res and tables else None


def write_all(root: Path = ROOT):
    """docs/<league>/data/models.json and backtest.json for every league with published data."""
    for lg in LEAGUES:
        d = root / "docs" / lg / "data"
        if d.is_dir():
            (d / "models.json").write_text(json.dumps(build(lg, root), ensure_ascii=False, separators=(",", ":")))
            if page := backtest_page(lg, root):
                (d / "backtest.json").write_text(json.dumps(page, separators=(",", ":")))
