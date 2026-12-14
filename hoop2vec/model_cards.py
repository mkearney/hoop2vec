"""Model cards: one compact card per model the site uses, shown on each league's Method page.

Every card has a semantic version, MAJOR.MINOR.PATCH, worked out from its change log below:

* MAJOR: a new methodology, architecture, or redesign.
* MINOR: a meaningful improvement to the features, training, or modeling.
* PATCH: a bug fix or a small implementation correction.

Retraining on new data never changes a version. The last training run is shown on its own: from
artifacts/<league>/runs.json, which stamp() updates whenever a model is trained or backtested, or, for models refit
on every update (ratings, player values), from the published data's own update time.

Performance numbers are read from the stored backtests when the cards are built, never typed in here. A card whose
model has no out-of-sample test says so, and in-sample numbers are labeled as such. When a model (or one of its
inputs) changed after its backtest ran, the card says the results predate that version.

``python -m hoop2vec site`` writes docs/<league>/data/models.json for every league (site.write). Standard library
only: the Pages deploy runs it without numpy or pandas.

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

VERSIONING = ("Versions are MAJOR.MINOR.PATCH. Major: a new method or architecture. Minor: a meaningful feature, "
              "training, or modeling improvement. Patch: a bug fix. Retraining on new data doesn't change a version; "
              "each card shows its last training run separately.")
TESTING = ("Out-of-sample means scored on games the model never saw. A season-ahead backtest predicts each season with "
           "models trained only on earlier seasons, from data available the day before; forward-chained tests do the "
           "same one draft or class at a time. When a model changes after its backtest, its card says so until the "
           "next monthly rerun.")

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


def stamp(*keys: str, when: dt.date | None = None):
    """Record today's date as the last run of ``keys`` (e.g. "game_models") in artifacts/<league>/runs.json.
    Called by the training and backtest steps; the daily and retrain workflows commit artifacts/<league>/."""
    from .config import ARTIFACTS, today
    f = ARTIFACTS / RUNS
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


def tiles(m: dict, rmse=True) -> list[dict]:
    out = [{"k": "Log loss", "v": f4(m["log_loss"]), "h": "Lower is better. A coin flip scores 0.6931."},
           {"k": "Picked right", "v": pct(m["accuracy"]), "h": "Share of games where the favorite won."},
           {"k": "Brier", "v": f4(m["brier"]), "h": "Mean squared error of the win probability. Lower is better."}]
    if rmse and m.get("rmse") is not None:
        out.append({"k": "Margin RMSE", "v": f"{m['rmse']:.1f}", "h": "Root mean squared error of the predicted margin, in points."})
    return out


def game_eval(c: Ctx, key: str, what: str) -> dict | None:
    allm = c.bt("all").get(key)
    if not allm:
        return None
    seasons = (c.D("backtest.json") or {}).get("seasons")  # the published copy of the same backtest
    return {"method": what, "period": f"seasons {span(*seasons)}" if seasons else None,
            "n": f"{num(allm['n'])} games", "run": c.run("game_backtest")}


SEASON_AHEAD = "Season-ahead backtest"


# ------------------------------------------------------------------------ performance per card
def _wp(c: Ctx):
    return c.A("wp_backtest.json") or {}


def perf_wp(c: Ctx):
    b = _wp(c)
    if not b.get("full"):
        return {"kind": "none", "text": "Not backtested yet."}
    m, q = b["full"], b.get("by_quarter") or {}
    worst = max(b.get("calibration") or [], key=lambda x: abs(x["pred"] - x["obs"]), default=None)
    notes = [f"The pregame forecast alone, held all game: {f4(b['pre']['log_loss'])}. The same model without the "
             f"pregame forecast: {f4(b['bare']['log_loss'])}."]
    if q.get("Q1") and q.get("Q4"):
        notes.append(f"By quarter: {f4(q['Q1']['full'])} in the first (pregame forecast alone "
                     f"{f4(q['Q1']['pre'])}), {f4(q['Q4']['full'])} in the fourth.")
    elif q.get("H1") and q.get("H2"):
        notes.append(f"By half: {f4(q['H1']['full'])} in the first (pregame forecast alone "
                     f"{f4(q['H1']['pre'])}), {f4(q['H2']['full'])} in the second.")
    if worst:
        notes.append(f"Its widest miss: moments given {round(100 * worst['pred'])} percent were won "
                     f"{round(100 * worst['obs'])} percent of the time.")
    return {"kind": "oos", "tiles": [
        {"k": "Log loss", "v": f4(m["log_loss"]), "h": "Per moment of the game. Lower is better. A coin flip scores 0.6931."},
        {"k": "Brier", "v": f4(m["brier"]), "h": "Mean squared error of the win probability, per moment. Lower is better."},
        {"k": "Calibration gap", "v": f"{100 * b['ece']:.1f}%", "h": (
            "Moments grouped by their win probability in tenths: the average gap between the predicted and actual win "
            "rate, in percentage points.")}], "notes": notes}


def eval_wp(c: Ctx):
    b = _wp(c)
    if not b.get("full"):
        return None
    return {"method": "Season-ahead backtest, moment by moment", "period": f"seasons {span(*b['seasons'])}",
            "n": f"{num(b['states'])} game moments in {num(b['games'])} games", "run": c.run("wp_backtest")}


def perf_blend(c: Ctx):
    m = c.bt("all").get("blend")
    if not m:
        return None
    notes = []
    tv = c.bt("torvik_games")
    if tv.get("torvik") and tv.get("blend"):
        notes.append(f"An outside rating system's stored pre-game odds: {f4(tv['torvik']['log_loss'])} log loss on the same "
                     f"{num(tv['blend']['n'])} games (this model {f4(tv['blend']['log_loss'])}).")
    bk = c.bt("book_line_games")
    if bk.get("market") and bk.get("blend"):
        notes.append(f"Sportsbook lines: {f4(bk['market']['log_loss'])} on {num(bk['blend']['n'])} games "
                     f"(this model {f4(bk['blend']['log_loss'])}).")
    acc = (c.D("meta.json") or {}).get("season_accuracy") or {}
    if acc.get("n"):
        season = (c.D("meta.json") or {}).get("season")
        notes.append(f"Live, {season_label(c.lg, season)}: {num(acc['n'])} games, {pct(acc['accuracy'])} right, "
                     f"log loss {f4(acc['log_loss'])}.")
    if (t := track_note(c)):
        notes.append(t)
    return {"kind": "oos", "tiles": tiles(m), "notes": notes}


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def track_note(c: Ctx, hours=12):
    """The Track record tab's headline, from the copy of track.json the deploy puts in docs/bets/data/ (bets.py)."""
    t = ((c._load(c.root / "docs" / "bets" / "data" / "track.json") or {}).get("leagues") or {}).get(c.lg) or {}
    s = t.get("summary") or {}
    if not s.get("n") or s.get("miss_model") is None:
        return None
    y, mo, d = (t.get("since") or "")[:10].split("-") if t.get("since") else (None, None, None)
    since = f" since {MONTHS[int(mo) - 1]} {int(d)}" if d else ""
    out = (f"Track record{since}: {num(s['n'])} forecast{'' if s['n'] == 1 else 's'} locked {hours} hours before the game, next to the line "
           f"posted then. Ours was closer to the final margin {pct(s['closer'], 0)} of the time. Its average miss "
           f"was {s['miss_model']:.1f} points; the line's was {s['miss_line']:.1f}.")
    return out + (" That's too few games to say much yet." if s["n"] < 500 else "")


def season_label(lg, s):
    if s is None:
        return "this season"
    return str(s) if lg == "wnba" else f"{s - 1}–{str(s)[2:]}"


def limits_blend(c: Ctx):
    bk = c.bt("book_line_games")
    if bk.get("market") and bk.get("blend"):
        gap = bk["blend"]["log_loss"] - bk["market"]["log_loss"]
        if gap > 0:
            return f"Sportsbook lines still beat it, by {gap:.4f} log loss on the games with a line."
        return (f"It edges the sportsbook lines it has been checked against, but on only {num(bk['blend']['n'])} "
                "games, mostly bigger ones. That's too few to call it a real edge.")
    return "Doesn't see late injury news, lineups, or market moves."


def perf_backtest(key):
    def f(c: Ctx):
        m = c.bt("all").get(key)
        if not m:
            return None
        notes = []
        v = m.get("vs_ref")
        if v and key != "linear":
            notes.append(f"vs the linear model, same games: {sgn(v['delta'])} log loss "
                         f"(95% CI {sgn(v['lo'])} to {sgn(v['hi'])}).")
        return {"kind": "oos", "tiles": tiles(m), "notes": notes}
    return f


def limits_net(c: Ctx):
    v = (c.bt("all").get("net") or {}).get("vs_ref")
    if v and v["delta"] > -0.005:
        return "Hard to interpret, for a small edge over the much simpler linear model."
    return "Hard to interpret: the Matchups page shows a forecast's parts, not its reasons."


def perf_none(text):
    return lambda c: {"kind": "none", "text": text}


def perf_player_pro(c: Ctx):
    b = c.A("box_rapm.json")
    if not b:
        return {"kind": "none", "text": "No out-of-sample test of player values."}
    return {"kind": "insample", "tiles": [
        {"k": "R² offense", "v": f"{b['r2_o']:.2f}", "h": "How much of offensive RAPM the box model explains, on its own training data."},
        {"k": "R² defense", "v": f"{b['r2_d']:.2f}", "h": "How much of defensive RAPM the box model explains, on its own training data."},
        {"k": "Player windows", "v": num(b["n"]), "h": "Player three-season windows with 500+ possessions."}],
        "text": "In-sample fit of the box model to lineup RAPM. Player values have no out-of-sample test."}


AFTER_MISSES = {"mens": (0.52, 0.35, 0.05), "womens": (0.53, 0.37, 0.04), "nba": (0.55, 0.36, 0.12),
                "wnba": (0.49, 0.34, 0.12)}  # players.AVAIL_AFTER_MISSES: after 1, 2, and the longest absences


def perf_avail(c: Ctx):
    a1, a2, a3 = AFTER_MISSES[c.lg]
    last = "6+" if c.lg in COLLEGE else "3+"
    return {"kind": "insample", "tiles": [
        {"k": "Plays after 1 miss", "v": pct(a1, 0), "h": "Measured share of regulars who played after missing one game."},
        {"k": "After 2 misses", "v": pct(a2, 0), "h": "Measured share after two missed games in a row."},
        {"k": f"After {last} misses", "v": pct(a3, 0), "h": "Measured share after the longest absences."}],
        "text": "Measured frequencies from past seasons (in-sample). The availability estimates have no out-of-sample test."}


def perf_bracket(c: Ctx):
    m = c.bt("ncaa").get("blend")
    if not m:
        return {"kind": "none", "text": "Not backtested."}
    return {"kind": "partial", "tiles": tiles(m, rmse=False),
            "text": "Game forecasts on past NCAA tournament games (season-ahead). The advancement odds and the field "
                    "projection themselves have not been backtested."}


def eval_bracket(c: Ctx):
    m = c.bt("ncaa").get("blend")
    s = c.D("backtest.json") or {}
    if not m:
        return None
    return {"method": "Season-ahead backtest, tournament games only",
            "period": f"tournaments {span(*s['seasons'])}" if s.get("seasons") else None,
            "n": f"{num(m['n'])} games", "run": c.run("game_backtest")}


def perf_upsets(c: Ctx):
    t = (c.A("upset_rates.json") or {}).get("test")
    if not t:
        return {"kind": "none", "text": "Not tested."}
    return {"kind": "oos", "tiles": tiles(t, rmse=False),
            "text": (f"Each tournament priced by a curve fit without it. The better seed is the favorite. Worse seeds "
                     f"won {num(t['upsets'])} of these games, and the curve predicted {t['predicted']:.0f}. The upset "
                     "picks themselves (which games, and how many) have not been backtested.")}


def eval_upsets(c: Ctx):
    r = c.A("upset_rates.json") or {}
    t = r.get("test")
    if not t:
        return None
    s = r.get("seasons") or []
    return {"method": "Leave one tournament out, games between different seed lines",
            "period": f"tournaments {span(s[0], s[-1])}" if s else None,
            "n": f"{num(t['n'])} games", "run": c.run("upsets")}


def upsets_data(c: Ctx):
    r = c.A("upset_rates.json") or {}
    s = r.get("seasons") or []
    if not s:
        return "Past NCAA tournament games."
    return (f"Every NCAA tournament game from {s[0]} to {s[-1]} after the Opening Round: round, seeds, and winner. "
            "There was no 2020 tournament.")


def _edge(c: Ctx):
    return (c.A("edge.json") or {}).get("spread") or {}


SIB_NAME = {"mens": "men's college", "nba": "the NBA"}
BREAK_EVEN = "At −110 a bet has to win 52.4 percent of the time to break even."


def edge_approach(c: Ctx):
    e = _edge(c)
    if not e:
        return "Not fit yet."
    out = ("One slope, fit through zero: result minus line = b × (our margin minus line). "
           f"b is {e['b']:.2f}, so about {round(100 * e['b'])} percent of the gap between our forecast and the line "
           f"shows up in results. The chance our side covers is Φ(b × gap ÷ {e['sd']:.1f}). Gaps past {e['cap']:g} "
           "points count as that size, since a bigger gap more often means news the forecast missed. A pick is a bet "
           "when its expected return at the posted price is above zero. The game models never see a line.")
    if e.get("borrowed"):
        who = SIB_NAME.get(e["borrowed"], e["borrowed"])
        now = _sib_b(c, e)
        if now is None or abs(now - e["b"]) < 0.005:
            out = f"Uses {who}'s fit, since this league has fewer than 2,000 games with a sportsbook line. " + out
        else:
            out = (f"Uses an earlier fit from {who}, since this league has fewer than 2,000 games with a sportsbook "
                   f"line. {who[0].upper() + who[1:]} has since been refit, to {now:.2f}. " + out)
    return out


def _sib_b(c: Ctx, e: dict):
    """The borrowed-from league's current slope, from its own edge.json."""
    s = (c._load(c.root / "artifacts" / e["borrowed"] / "edge.json") or {}).get("spread") or {}
    return s.get("b")


def edge_data(c: Ctx):
    e = _edge(c)
    if not e or e.get("borrowed"):
        who = SIB_NAME.get(e.get("borrowed"), "a sibling league")
        if e.get("own_b") is not None and e.get("n"):
            return (f"It borrows {who}'s fit. This league's own {num(e['n'])} games with a sportsbook line give "
                    f"b = {e['own_b']:.2f}, too few to rely on.")
        return f"None of its own yet: it borrows {who}'s fit."
    return (f"The season-ahead backtest's forecasts for {num(e['n'])} games with a sportsbook's closing spread, "
            f"seasons {span(*e['seasons'])}.")


def perf_edge(c: Ctx):
    e = _edge(c)
    r = e.get("replay")
    if not r:
        if e and not e.get("borrowed"):
            return {"kind": "none", "text": ("Not tested yet. The replay fits b on three earlier seasons, and only "
                                             f"{span(*e['seasons'])} has a sportsbook's closing line.")}
        return {"kind": "none", "text": "Not tested on this league: it has too few games with a sportsbook line."}
    b, p = r["bets"], r["picks"]
    return {"kind": "oos", "tiles": [
        {"k": "Bets won", "v": pct(b["win"]), "h": "Share of flagged bets that covered the closing spread. " + BREAK_EVEN},
        {"k": "Return per bet", "v": spct(b["roi"]), "h": "Profit per unit risked, at −110."},
        {"k": "Bets", "v": num(b["n"]), "h": "Picks the replay flagged as bets."}],
        "text": "Each season replayed with b fit on earlier seasons only, graded against the closing spread. " + BREAK_EVEN,
        "notes": [f"Our side of every line: {num(p['w'])}-{num(p['l'])}, {pct(p['win'])} right, "
                  f"{spct(p['roi'])} per bet."]}


def eval_edge(c: Ctx):
    r = _edge(c).get("replay")
    if not r:
        return None
    return {"method": "Season-by-season replay, b fit on earlier seasons only, at −110",
            "period": f"seasons {span(*r['seasons'])}",
            "n": f"{num(r['picks']['n'])} games, {num(r['bets']['n'])} flagged as bets", "run": c.run("edge")}


def limits_edge(c: Ctx):
    e = _edge(c)
    out = ("It's fit on closing lines, but picks lock 12 hours before the game at the line posted then. Spreads only: "
           "there's no edge model for totals yet. The bets are simulated; no money is involved.")
    if e.get("b_se") and e["b"] - 1.96 * e["b_se"] <= 0:
        lo, hi = (f"{x:.2f}".replace("-", "−") for x in (e["b"] - 1.96 * e["b_se"], e["b"] + 1.96 * e["b_se"]))
        out = f"b isn't clearly above zero (95 percent interval {lo} to {hi}). " + out
    return out


def perf_playoffs(c: Ctx):
    b = c.A("playoffs_backtest.json")
    if not b or "blend" not in b.get("models", {}):
        return {"kind": "none", "text": "Not backtested yet."}
    m, h = b["models"]["blend"], b["models"].get("home_court")
    notes = []
    if h:
        notes.append(f"Picking the home-court team every time: log loss {f4(h['log_loss'])}, {pct(h['accuracy'])} right.")
    return {"kind": "oos", "tiles": [
        {"k": "Log loss", "v": f4(m["log_loss"]), "h": "Per series. Lower is better."},
        {"k": "Picked right", "v": pct(m["accuracy"]), "h": "Share of series the favorite won."},
        {"k": "Brier", "v": f4(m["brier"]), "h": "Lower is better."}], "notes": notes,
        "text": "Series odds before game 1. The regular-season simulation and seeding are not backtested."}


def eval_playoffs(c: Ctx):
    b = c.A("playoffs_backtest.json")
    if not b or not b.get("n"):
        return None
    return {"method": "Every past series predicted before game 1 by season-ahead models",
            "period": f"seasons {span(*b['seasons'])}", "n": f"{num(b['n'])} series", "run": c.run("playoffs_backtest")}


def _pb(c: Ctx):
    return c.A("prospects_backtest.json") or {}


def perf_draft(c: Ctx):
    d = _pb(c).get("draft")
    if not d:
        return {"kind": "none", "text": "Not backtested yet."}
    m, b = d["model"], d["baseline"]
    return {"kind": "oos", "tiles": [
        {"k": "AUC, drafted", "v": f"{m['auc_drafted']:.3f}", "h": "Ranks drafted above undrafted players. 1 is perfect, 0.5 is chance."},
        {"k": "Pick order (ρ)", "v": f"{m['spearman_pick']:.2f}", "h": "Spearman correlation of board rank with actual pick, among drafted players."},
        {"k": "Board top 30 drafted", "v": f"{m['top30_hits']:.1f}", "h": "Players from the model's top 30 who were drafted, per draft."}],
        "notes": [f"Baseline logistic model on {'recruiting, BPM, and age' if c.lg == 'mens' else 'class, BPM, and height'}: "
                  f"AUC {b['auc_drafted']:.3f}, pick order {b['spearman_pick']:.2f}, {b['top30_hits']:.1f} of its top 30 drafted."]}


def eval_draft(c: Ctx):
    d = _pb(c).get("draft")
    if not d:
        return None
    return {"method": "Forward-chained by draft",
            "period": f"drafts {span(*d['years'])}", "n": f"{num(d['n_rows'])} player-seasons, {num(d['n_drafted'])} drafted",
            "run": c.run("prospects_backtest")}


def perf_success(c: Ctx):
    s = _pb(c).get("success")
    if not s:
        return {"kind": "none", "text": "Not backtested yet."}
    m, b, ds = s["model"], s["baseline"], s.get("draft_slot") or {}
    notes = [f"Baseline logistic model: AUC {b['auc_all']:.3f} overall, {b['auc_drafted']:.3f} among drafted players."]
    if ds.get("auc_drafted"):
        notes.append(f"Actual draft slot alone, among drafted players: AUC {ds['auc_drafted']:.3f}.")
    return {"kind": "oos", "tiles": [
        {"k": "AUC, all players", "v": f"{m['auc_all']:.3f}", "h": "Ranks future successes above everyone else. 1 is perfect."},
        {"k": "AUC, drafted", "v": f"{m['auc_drafted']:.3f}", "h": "The same, among drafted players only: the hard part."},
        {"k": "Successes", "v": num(s["n_success"]), "h": "Players in the test classes who met the bar."}], "notes": notes}


def eval_success(c: Ctx):
    s = _pb(c).get("success")
    if not s:
        return None
    return {"method": "Forward-chained by class",
            "period": f"classes {span(*s['years'])}", "n": f"{num(s['n'])} players, {num(s['n_success'])} successes",
            "run": c.run("prospects_backtest")}


def limits_success(c: Ctx):
    s = _pb(c).get("success") or {}
    m, ds = s.get("model", {}), s.get("draft_slot", {})
    lim = []
    if ds.get("auc_drafted") and m.get("auc_drafted") and ds["auc_drafted"] > m["auc_drafted"]:
        lim.append(f"Among drafted players, the real draft slot ranks them better (AUC {ds['auc_drafted']:.3f} vs "
                   f"{m['auc_drafted']:.3f}).")
    if s.get("n_success", 99) < 40:
        lim.append(f"Only {s['n_success']} successes to learn from.")
    return " ".join(lim) or "Stats only: no workouts, measurements, or scouting."


def _comps(c: Ctx):
    return _pb(c).get("comps")


def perf_comps(c: Ctx):
    k = _comps(c)
    if not k:
        return {"kind": "none", "text": "Not validated yet."}
    tr = list(k["translation_r2"].values())
    lr, rr = sum(k["learned"].values()) / len(k["learned"]), sum(k["raw"].values()) / len(k["raw"])
    tiles = [
        {"k": "Translation R²", "v": f"{median(tr):.2f}", "h": f"Median out-of-sample R² across {len(tr)} pro rates."},
        {"k": "Comps R²", "v": f"{lr:.2f}", "h": "How well the average real pro profile of a player's five comps predicts that player's own."},
        {"k": "Raw-stat comps R²", "v": f"{rr:.2f}", "h": "The same with comps picked on raw college stats."}]
    pl = k.get("plays_like")
    if pl:
        tiles.append({"k": "Plays like, top 25", "v": pct(pl["top25"], 0),
                      "h": f"How often a held-out player's own pro career ranks in the top 25 of the {num(pl['pool'])} "
                           "established pros matched to that player's projection."})
    return {"kind": "oos", "tiles": tiles,
            "notes": ["Comps beat raw-stat comps." if lr > rr else "Comps don't beat raw-stat comps here."]}


def eval_comps(c: Ctx):
    k = _comps(c)
    if not k:
        return None
    return {"method": "Held-out classes; comps drawn from earlier classes only",
            "period": f"classes {span(*k['classes'])}", "n": f"{num(k['n_players'])} pro players",
            "run": c.run("prospects_backtest")}


def limits_comps(c: Ctx):
    k = _comps(c)
    if not k:
        return "Comps describe a role more than a level."
    tr = k["translation_r2"]
    lo = sorted(tr, key=tr.get)[:2]
    names = " and ".join(k["labels"].get(x, x).lower() for x in lo)
    return f"Weakest on {names} (R² {tr[lo[0]]:.2f}, {tr[lo[1]]:.2f}): comps say more about role than quality."


def perf_style(c: Ctx):
    p = c.A("style/persistence.json") or {}
    o = [v[0] for v in p.values() if v[0] > 0]
    d = [v[1] for v in p.values() if v[1] > 0]
    out = {"kind": "none", "text": "Descriptive, not predictive: no out-of-sample test, and not an input to the game model."}
    if o and d:
        out["tiles"] = [{"k": "Persistence, offense", "v": f"{median(o):.2f}", "h": "Median year-to-year slope of a team's style rates (in-sample)."},
                        {"k": "Persistence, defense", "v": f"{median(d):.2f}", "h": "The same for defense."}]
        out["kind"] = "insample"
        out["text"] += " Persistence: how much of a team's style carries into the next season."
    return out


# ------------------------------------------------------------------------ dynamic text
def w_net(c: Ctx):
    b = c.A("blend.json") or {}
    return f"{round(100 * b['w_net'])}%" if "w_net" in b else "a backtest-chosen share"


def win_rule(c: Ctx):
    b = c.A("blend.json") or {}
    s = b.get("win_scale", 1.0)
    cal = (" Lopsided margins are then corrected by game type, a fit on the backtest: big favorites win by more "
           "outside their conference than inside it.") if b.get("margin_cal") else ""
    if abs(s - 1.0) < 1e-9:
        return cal.strip() + (" " if cal else "") + "Win probability = Φ(margin ÷ σ)."
    return (cal.strip() + (" " if cal else "") + f"Win probability = Φ(margin ÷ ({s:.2f} × σ)), where σ is the "
            "spread of final margins. Blowouts widen that spread without making favorites lose more often, so the "
            "scale is fit on the backtest.")


def kal(c: Ctx, k, default):
    return (c.A("rating_params.json") or {}).get(k, default)


def elo(c: Ctx):
    p = {"k": 28.0, "hca": 75.0, "carry": 0.72, **(c.A("elo_params.json") or {})}  # ratings/elo.py defaults
    return p


def style_data(c: Ctx):
    s = c.A("style/style_model.json") or {}
    ts = s.get("train_seasons") or []
    src = "Play-by-play"
    return f"{src}, team-seasons {span(ts[0], ts[-1])}." if ts else f"{src}."


def style_feats(c: Ctx):
    s = c.A("style/style_model.json") or {}
    b = s.get("blocks") or {}
    no, nd = len((b.get("offense") or {}).get("cols", [])), len((b.get("defense") or {}).get("cols", []))
    base = "Transition, shot zones, assisted shares, late-clock shots, turnover types, blocks, fouls drawn, putbacks"
    return f"{base} ({no} offensive and {nd} defensive rates), plus roster build." if no else base + "."


# ------------------------------------------------------------------------ the cards
D1 = {"college": "D-I", "nba": "NBA", "wnba": "WNBA"}
GAMES_SINCE = {"mens": "Every D-I game from 2008–09 on", "womens": "Every D-I game from 2019–20 on",
               "nba": "Every NBA game from 2008–09 on", "wnba": "Every WNBA game from 2009 on"}
RATINGS_SINCE = {"mens": "Every D-I game since 2007–08", "womens": "Every D-I game since 2018–19",
                 "nba": "Every NBA game since 2007–08", "wnba": "Every WNBA game since 2008"}
WP_SINCE = {"mens": "D-I game with play-by-play since 2014–15", "womens": "D-I game with play-by-play since 2021–22",
            "nba": "NBA game since 2011–12"}

CARDS = [
    # ------------------------------------------------------------- game forecasts
    {"id": "blend", "group": "game", "leagues": ALL, "name": "Game forecast",
     "purpose": "The live forecast: every game's predicted margin and win probability, and the Power ratings.",
     "approach": lambda c: (f"Weighted average of the network and linear margins ({w_net(c)} network, chosen by "
                            "backtest). " + win_rule(c)),
     "data": "Both models' season-ahead forecasts, to pick the weight.",
     "features": "The network's and the linear model's margins and spreads.",
     "perf": perf_blend,
     "eval": lambda c: game_eval(c, "blend", SEASON_AHEAD + "; each season's weight picked on earlier seasons"),
     "limits": limits_blend,
     "inputs": ["network", "linear"],
     "trained": ("run", "game_backtest", "weight re-picked at each monthly backtest"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("patch", "2026-12-08", COLLEGE, "Upcoming NCAA tournament games are marked as tournament games, as "
                  "they are in training. They had looked like other postseason games, which moved some forecasts by "
                  "a point or more. The bracket already marked them."),
                 ("patch", "2026-12-08", PRO, "Upcoming playoff games are marked as playoff games, as they are in "
                  "training. They had been given a mix of flags the model never saw."),
                 ("patch", "2026-12-08", ALL, "This season's graded forecasts use the league averages known on each "
                  "game's date, as training does, instead of the season's averages so far."),
                 ("minor", "2026-12-13", ("womens",), "Win chances for favorites are less cautious. Teams given 85 percent "
                  "had won about 88 percent of the time, so the win probability now uses 0.9 times the margin's "
                  "spread, a factor fit on earlier seasons."),
                 ("minor", "2026-12-13", ("womens",), "Margins of 30 points and up are corrected by game type. Big "
                  "favorites had won by 1.5 points more than forecast outside their conference and 1.1 less inside "
                  "it. Close games barely move.")]},

    {"id": "network", "group": "game", "leagues": ALL, "name": "Matchup network",
     "purpose": "Predicts a game's margin and its uncertainty from both teams' full profiles.",
     "approach": "Antisymmetric neural network (PyTorch): team embeddings, a matchup head, and a σ head. 5-seed ensemble.",
     "data": lambda c: f"{GAMES_SINCE[c.lg]}. The live model sees completed seasons only.",
     "features": ("43 per team: both ratings, four factors, roster strength, availability, height, experience, Elo, "
                  "form, rest, whether the team played the day before, travel. Plus site and game type."),
     "perf": perf_backtest("net"),
     "eval": lambda c: game_eval(c, "net", SEASON_AHEAD + " (3 seeds per season; the live model uses 5)"),
     "limits": limits_net,
     "inputs": ["kalman", "efficiency", "elo", "player_value", "availability", "team_prior"],
     "trained": ("run", "game_models", "retrained monthly"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", ALL, "Trains on the pre-game availability estimate it's run on, and centers "
                  "each game with league averages known that day."),
                 ("minor", "2026-12-05", ALL, "Adds whether each team played the day before. Days of rest alone missed "
                  "it: those teams lost by about 1.6 points more than forecast in men's college and 1.1 in the NBA. "
                  "Upcoming games now use real days of rest (they were all counted as 4)."),
                 ("minor", "2026-12-13", ("womens",), "Trains for 20 passes over the data instead of 14. The women's "
                  "game has fewer seasons to learn from.")]},

    {"id": "linear", "group": "game", "leagues": ALL, "name": "Linear game model",
     "purpose": "Predicts the margin from a few rating gaps and the game's setting. The network's steadier partner.",
     "approach": "Regularized antisymmetric linear regression. Margin ~ Normal(μ, σ), with σ growing with expected possessions.",
     "data": lambda c: f"{GAMES_SINCE[c.lg]}. The live model sees completed seasons only.",
     "features": ("Kalman margin, efficiency margin (tempo-scaled), home court, travel distance, rest days, whether "
                  "each team played the day before, availability."),
     "perf": perf_backtest("linear"),
     "eval": lambda c: game_eval(c, "linear", SEASON_AHEAD),
     "limits": ("Effects add in straight lines, so it can't see style matchups. Players who rise in big games were "
                "tested as an input: no player's big-game bump carried over to the next season, so it isn't one."),
     "inputs": ["kalman", "efficiency", "availability", "team_prior"],
     "trained": ("run", "game_models", "retrained monthly"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", ALL, "Trains on the pre-game availability estimate it's run on."),
                 ("minor", "2026-12-05", ALL, "Adds whether each team played the day before, worth about 1.8 points "
                  "against the team that did. Upcoming games now use real days of rest (they were all counted as 4).")]},

    {"id": "wp", "group": "game", "leagues": ("mens", "womens", "nba"), "name": "In-game win probability",
     "purpose": {"nba": "The live game page: after every play, the chance that each team wins.",
                 "*": ("The live game page: after every play, the chance that each team wins. Games get a page when "
                       "either team is in the top 25 by Power, and in conference and NCAA tournaments.")},
     "approach": lambda c: ("Gradient-boosted classifier (scikit-learn HistGradientBoosting, 200 trees). A bigger lead, "
                            "a better pregame forecast, and having the ball can only raise a team's chance. On seasons "
                            "they hadn't seen, the trees alone were too sure of themselves, so every forecast is pulled "
                            "toward 50-50 by one factor fitted on the season-ahead backtest (log-odds times "
                            f"{_wp(c).get('temp', 1.0):.2f}). It runs in the reader's browser, on the same plays the "
                            "page shows."),
     "data": lambda c: (f"Every {WP_SINCE[c.lg]}, one row for each moment something happened, each with that "
                        "game's pregame forecast from the season-ahead backtest."),
     "features": ("Score difference, the pregame predicted margin, seconds left, who has the ball, home court, "
                  "overtime, and two combinations: the expected final margin over the square root of the time left, "
                  "and the ball's worth on the same scale."),
     "perf": perf_wp,
     "eval": eval_wp,
     "limits": {"nba": ("Doesn't see fouls, the bonus, timeouts, the shot clock, or who's on the floor. Who has the ball "
                        "comes from the play-by-play, so it can be a beat behind after a jump ball or a held ball."),
                "*": ("Doesn't see fouls, the bonus, timeouts, the shot clock, or who's on the floor. Who has the ball "
                      "comes from the play-by-play. A half or quarter starts with nobody's ball until its first play, "
                      "since college uses a possession arrow that held balls also turn.")},
     "inputs": ["blend"],
     "trained": ("run", "wp", "retrained monthly"),
     "changes": [("new", "2026-12-04", ("nba",), "First release."),
                 ("minor", "2026-12-04", ("nba",), "Forecasts pulled toward 50-50 by a factor fitted on the "
                  "season-ahead backtest. Before, a team given 85 percent won about 83 percent of the time."),
                 ("new", "2026-12-05", ("mens", "womens"), "First release, with its own model for the college game."),
                 ("patch", "2026-12-08", ("mens",), "Each game gets its own season's pregame forecast. About 1,900 games "
                  "since 2014–15 had been given the forecast from another season's game between the same two teams on "
                  "the same date.")]},

    {"id": "total", "group": "game", "leagues": ALL, "name": "Projected score",
     "purpose": "Each game's predicted final score, and the total that the Track record grades against the betting total.",
     "approach": ("A formula, not a fitted model. Each team's expected points per 100 possessions is its adjusted "
                  "offense plus the opponent's adjusted defense minus the league average. The two add up to the total, "
                  "scaled by the teams' average tempo. The game forecast's margin splits it into two scores."),
     "data": "Current adjusted efficiency ratings and the game forecast.",
     "features": "Both teams' adjusted offense, defense, and tempo, the league's average efficiency, and the forecast margin.",
     "perf": perf_none("Not backtested. Its totals are graded live against the betting total on the Track record tab."),
     "eval": None,
     "limits": "The total ignores home court and rest, and tempo is a plain average of the two teams'.",
     "inputs": ["efficiency", "blend"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("patch", "2026-12-08", ALL, "The total counts both teams' offense and defense. It had used one team's "
                  "offense against the other's defense, doubled, so a lopsided matchup could be off by 10 points or "
                  "more. The Matchups page already used the full formula.")]},

    # ------------------------------------------------------------- team ratings
    {"id": "power", "group": "ratings", "leagues": ALL, "name": "Power",
     "purpose": lambda c: (f"The rating teams are ranked by: how many points per 100 possessions a team would beat an "
                           f"average {by(c.lg, D1)} team by on a neutral floor."),
     "approach": lambda c: ("Every team plays every other team on a neutral floor through the game forecast. Each "
                            "margin is divided by the two teams' average tempo. "
                            + by(c.lg, {"college": "A team's Power is its average margin against the top 100 teams, ",
                                        "pro": "A team's Power is its average margin against the rest of the league, "})
                            + "shifted so the average team is 0."),
     "data": "Today's game forecast for every possible matchup.",
     "features": "Neutral-floor forecast margins and each team's adjusted tempo.",
     "perf": perf_none("No separate test. Power is the game forecast's view of each team, so the Game forecast card's "
                       "results cover it."),
     "eval": None,
     "limits": ("The gap between two teams' Power is close to their neutral-floor forecast, not equal to it. Real "
                "games also depend on site, rest, and travel."),
     "inputs": ["blend", "efficiency"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release.")]},

    {"id": "kalman", "group": "ratings", "leagues": ALL, "name": "Dynamic rating (Kalman)",
     "purpose": "Tracks each team's offense, defense, and tempo after every game, with an uncertainty.",
     "approach": lambda c: ("Kalman filter on points per 100 possessions. Blowouts are capped, each season starts from "
                            "last season pulled toward the preseason prior, and it ignores "
                            + (f"{round(100 * kal(c, 'shot_d', 0))}% of opponents' shooting luck: their field-goal "
                               "points above or below what their shot locations usually yield. Where a game has no "
                               f"shot locations, it ignores {round(100 * kal(c, 'luck3_d', 0))}% of their 3-point luck."
                               if kal(c, "shot_d", 0) > 0 else
                               f"{round(100 * kal(c, 'luck3_d', 0))}% of opponents' 3-point luck.")),
     "data": lambda c: f"{RATINGS_SINCE[c.lg]}: scores, possessions, and sites.",
     "features": "Points, possessions, home or neutral site, returning minutes, preseason prior.",
     "perf": perf_backtest("kalman"),
     "eval": lambda c: game_eval(c, "kalman", SEASON_AHEAD + " of the rating alone"),
     "limits": {"nba": "Runs on default settings: tuning for the NBA overfit and lost on held-out seasons.",
                "*": "Its settings were tuned on most backtest seasons (checked on the last three), so its score is "
                     "a little optimistic."},
     "inputs": ["team_prior"],
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", ALL, "Seasons start from the roster-based prior instead of the league average, "
                  "part of opponents' 3-point luck is ignored, and settings were re-tuned per league."),
                 ("minor", "2026-12-01", ("mens",), "Re-tuned for the new three-season preseason prior."),
                 ("minor", "2026-12-09", ("nba",), "Ignores half of opponents' shooting luck, judged by shot location, "
                  "instead of a quarter of their 3-point luck. Forecast log loss improved by 0.0006 in the backtest. "
                  "The rating alone got a little worse; the gain comes through the linear model, which uses it.")]},

    {"id": "efficiency", "group": "ratings", "leagues": ALL, "name": "Adjusted efficiency",
     "purpose": "Opponent-adjusted offense, defense, tempo, and four factors, re-solved before every game day.",
     "approach": lambda c: ("Recency-weighted ridge regression: 45-day half-life, with old games kept at "
                            f"{by(c.lg, {'college': '70%', 'pro': '40%'})} weight. The preseason prior counts as "
                            f"{3 if c.lg == 'womens' else 5} games."),
     "data": lambda c: f"{RATINGS_SINCE[c.lg]} with team box scores.",
     "features": ("Points per possession, tempo, eFG%, turnover, offensive rebound, and free-throw rates, 3-point rate "
                  "and %, 2P%, block, steal, and assist rates."),
     "perf": perf_backtest("efficiency"),
     "eval": lambda c: game_eval(c, "efficiency", SEASON_AHEAD + " of the rating alone"),
     "limits": "Early in a season it mostly reflects the preseason prior.",
     "inputs": ["team_prior"],
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", COLLEGE, "Old games keep 70% weight (was 40%)."),
                 ("minor", "2026-12-13", ("womens",), "The preseason prior counts as 3 games (was 5).")]},

    {"id": "elo", "group": "ratings", "leagues": ALL, "name": "Elo",
     "purpose": "A simple, transparent baseline rating, and one input to the network.",
     "approach": lambda c: (f"Margin-of-victory Elo: K {elo(c)['k']:g}, "
                            + (f"home edge {elo(c)['hca']:g} Elo points, " if elo(c)["hca"] else "no home edge, ")
                            + f"{round(100 * elo(c)['carry'])}% of a rating carried into the next season."),
     "data": lambda c: f"{RATINGS_SINCE[c.lg]}: winners, margins, and sites.",
     "features": "Winner, margin, site.",
     "perf": perf_backtest("elo"),
     "eval": lambda c: game_eval(c, "elo", SEASON_AHEAD + " of the rating alone"),
     "limits": "The least accurate rating here: it knows nothing about rosters or possessions.",
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", COLLEGE, "Settings tuned for each league.")]},

    {"id": "team_prior", "group": "ratings", "leagues": ALL, "name": "Preseason team prior",
     "purpose": "Estimates each team's offense and defense before its first game.",
     "approach": {"mens": ("Least-squares regression of a season's final offense and defense on the three previous "
                           "seasons' ratings and the returning roster's strength."),
                  "womens": ("Least-squares regression of a season's final offense and defense on the three previous "
                             "seasons' ratings and the returning roster's strength."),
                  "*": ("Least-squares regression of a season's final offense and defense on last season's rating "
                        "and the returning roster's strength.")},
     "data": "Final efficiency ratings and season-opening roster values for every completed season. Each season's fit uses earlier seasons only.",
     "features": {"mens": "Ratings from the last three seasons, roster offense and defense values.",
                  "womens": "Ratings from the last three seasons, roster offense and defense values.",
                  "*": "Last season's rating, roster offense and defense values."},
     "perf": perf_none("No standalone out-of-sample score. It's judged through the Kalman and efficiency ratings that start from it."),
     "eval": None,
     "limits": "Sees only past ratings and roster values: not coaching changes, schemes, or late transfers.",
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("patch", "2026-11-28", ALL, "Each season's fit now uses earlier seasons only (it had learned from its own season)."),
                 ("minor", "2026-12-01", ("mens",), "Adds ratings from two and three seasons back."),
                 ("minor", "2026-12-13", ("womens",), "Adds ratings from two and three seasons back. Every women's "
                  "game model scored better with them in the backtest.")]},

    # ------------------------------------------------------------- players
    {"id": "player_value", "group": "players", "leagues": ALL, "name": "Player value",
     "purpose": lambda c: (f"Rates each player in points per 100 possessions above an average {by(c.lg, D1)} player. "
                           "Minute-weighted, it sums to roster strength."),
     "approach": {"mens": ("Game box plus/minus, re-based on pre-game opponent ratings to remove end-of-season "
                           "leakage, then shrunk toward a prior worth 300 minutes."),
                  "womens": ("A box plus/minus fitted for the women's game: opponent-adjusted team results regressed on "
                             "minute-weighted box rates. Each player gets a share plus the team residual, shrunk "
                             "toward a prior."),
                  "pro": ("A box-score model fitted to lineup RAPM (the BPM recipe), plus a team adjustment so each "
                          "game's values add up to the result. Shrunk toward a prior.")},
     "data": {"mens": "Player game logs since 2007–08, with box scores filling in the newest games.",
              "womens": "Box scores since 2018–19.",
              "pro": "Box scores and lineup RAPM since 2007–08."},
     "features": {"mens": "Game box plus/minus, minutes, last season's value, class, recruiting rank.",
                  "womens": "Box-score rates per 40 minutes, minutes, last season's value, class, height.",
                  "pro": "Box-score rates per 100 possessions, height, minutes, last season's value, years in the league."},
     "perf": lambda c: perf_player_pro(c) if c.lg in PRO else {
         "kind": "none", "text": "No direct out-of-sample test of player values. Their settings were chosen by game-forecast backtests."},
     "eval": None,
     "limits": "Box-score based: defense and off-ball work are measured poorly.",
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("major", "2026-11-25", PRO, "Values now come from a box model fitted to lineup RAPM, replacing a "
                  "team-level fit that overrated rebounders and shot blockers."),
                 ("patch", "2026-11-28", ALL, "Prior fits (class progression, recruiting, newcomers) use earlier seasons only."),
                 ("minor", "2026-11-28", COLLEGE, "Returning players' values shrink less (last season counts as 125 extra minutes, was 250)."),
                 ("patch", "2026-11-28", ("mens",), "Player names from the two box-score feeds now match across commas, nicknames, and short "
                  "first names, so no player is split in two."),
                 ("patch", "2026-12-12", ("womens",), "The box-score weights and the height adjustment are fit on earlier "
                  "seasons only. They had been fit on every season at once, so past seasons' values had seen later ones. "
                  "Backtest log loss moved by 0.0001.")]},

    {"id": "rapm", "group": "players", "leagues": PRO, "name": "Lineup impact (RAPM)",
     "purpose": "Measures each player's impact from lineup results. It's the target the player-value box model learns.",
     "approach": ("Ridge regression (penalty 3,000 possessions) of every stint's opponent-adjusted offense and "
                  "defense on the players on the floor, over rolling three-season windows."),
     "data": "Play-by-play lineups, every completed season since 2007–08.",
     "features": "Who was on the floor, possessions, points for and against, the opponent's pre-game rating.",
     "perf": perf_none("Not evaluated out of sample."),
     "eval": None,
     "limits": "Noisy for low-minute players and for players who almost always share the floor.",
     "trained": ("run", "rapm", "refit at the monthly retrain"),
     "changes": [("new", "2026-11-25", PRO, "First release.")]},

    {"id": "availability", "group": "players", "leagues": ALL, "name": "Availability",
     "purpose": "Each player's chance of playing the next game, and what an absence costs the team.",
     "approach": lambda c: ("Injury status becomes a chance of playing, measured from archived reports once a status "
                            "has 30 cases. Without a report, the odds come from games missed in a row. Missing minutes "
                            f"go to a replacement worth {by(c.lg, {'college': '−4', 'pro': '−2'})}."),
     "data": {"mens": "Injury reports, a daily report archive, box scores, hand edits.",
              "womens": "Box scores and hand-edited reports.",
              "nba": "The league's official injury report (archived from 2021–22 on), a daily report archive, box "
                     "scores, hand edits.",
              "pro": "The league injury report, a daily report archive, box scores, hand edits."},
     "features": {"pro": "Report status, games missed in a row, first playoff game, usual minutes share, player value.",
                  "*": "Report status, games missed in a row, usual minutes share, player value."},
     "perf": perf_avail,
     "eval": None,
     "limits": {"womens": "No injury feed: an absence shows up only after games are missed, or by hand.",
                "mens": "Injury feeds miss many college absences; those show up only after games are missed.",
                "pro": "Rest days are hard to see coming before the report."},
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-25", PRO, "Odds of playing after missed games measured for the pros, with a "
                  "separate rate for the first playoff game."),
                 ("minor", "2026-11-28", ("mens",), "Odds of playing after missed games measured from history (were guesses)."),
                 ("minor", "2026-11-28", COLLEGE, "Missing minutes go to a −4 replacement (was −2)."),
                 ("minor", "2026-11-28", ("womens",), "Odds of playing after missed games measured from history."),
                 ("minor", "2026-11-28", ALL, "Archived injury reports set pre-game availability, and each status's "
                  "chance of playing is measured once it has 30 cases."),
                 ("patch", "2026-11-28", ("mens",), "Name matching fixes: players split by spelling no longer look absent."),
                 ("minor", "2026-12-09", ("nba",), "Past seasons from 2021–22 on use the league's official pre-game "
                  "injury report, the last one posted at least 30 minutes before tip-off. Training and backtests had "
                  "guessed those games' availability from games missed in a row.")]},

    # ------------------------------------------------------------- bracket / playoffs
    {"id": "bracket", "group": "post", "leagues": COLLEGE, "name": "NCAA bracket odds",
     "purpose": lambda c: (f"Each team's chance to reach every round of the {(c.D('meta.json') or {}).get('season') or 'next'} "
                           "tournament, plus three sets of picks: pool-optimal, most likely, and upsets."),
     "approach": ("Projects the field (conference champions, best at-larges, S-curve seeds) until Selection Sunday. "
                  "Then exact round-by-round odds, from each game's win probability at its venue."),
     "data": "The game forecast, current ratings, conference standings, and the bracket (from a feed or entered by hand).",
     "features": "Win probability for every possible matchup at its site, seeds, travel.",
     "perf": perf_bracket,
     "eval": eval_bracket,
     "limits": "Before Selection Sunday the field is a rough stand-in for the committee.",
     "inputs": ["blend"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens",), "First release.")]},

    {"id": "upsets", "group": "post", "leagues": COLLEGE, "name": "Upset rates",
     "purpose": ("How often a worse seed wins each seed matchup. The bracket's Upsets mode uses it to decide how many "
                 "upsets to pick in each round."),
     "approach": ("One strength value per seed line, fit by logistic regression on past tournament games. The curve "
                  "can't go up from one line to the next, and a penalty on its bends keeps rare matchups sensible. "
                  "Leaving out one tournament at a time chose that penalty. In Upsets mode, an upset is a win by a team "
                  "seeded 2 or more lines worse. The curve sets how many upsets a round gets at the chosen level, and "
                  "the game forecast picks which games."),
     "data": upsets_data,
     "features": "The two seeds. Round doesn't enter: a round term didn't help on held-out tournaments.",
     "perf": perf_upsets,
     "eval": eval_upsets,
     "limits": ("About 18 tournaments, so matchups that rarely happen, like a 1 seed against a 3, rest on the curve's "
                "shape more than on their own games. Opening Round games pair teams on the same line, so they never "
                "count. Past Opening Round winners did as well as their seed line predicts, so the 76-team field "
                "uses the same curve."),
     "trained": ("run", "upsets", "refit by hand after each tournament"),
     "changes": [("new", "2026-12-08", COLLEGE, "First release.")]},

    {"id": "playoffs", "group": "post", "leagues": PRO, "name": "Playoff odds",
     "purpose": {"nba": "Seeds, play-in, and series odds from 10,000 simulated seasons.",
                 "wnba": "Seeds and series odds from 10,000 simulated seasons."},
     "approach": ("Plays out the rest of the season with the game forecast, shifting team strength by a history-sized "
                  "amount each run. Tiebreakers, then each series solved exactly from home and away game odds."),
     "data": "The game forecast, standings, schedule, and the playoff format.",
     "features": "Every remaining game's win probability at its arena, current records, series scores.",
     "perf": perf_playoffs,
     "eval": eval_playoffs,
     "limits": "Simplified tiebreakers (head-to-head, then conference record, then a coin flip).",
     "inputs": ["blend"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-25", PRO, "First release."),
                 ("patch", "2026-12-08", PRO, "Simulated playoff games are marked as playoff games, as they are in "
                  "the game forecast's training.")]},

    # ------------------------------------------------------------- prospects
    {"id": "draft", "group": "prospects", "leagues": COLLEGE, "name": "Draft model",
     "purpose": {"mens": "Each player's chance of going top 5, top 14, top 30, or top 60 in the next NBA draft.",
                 "womens": "Each player's chance of going top 4, top 12, top 24, or at all in the next WNBA draft."},
     "approach": ("Gradient-boosted classifiers (scikit-learn HistGradientBoosting), one per draft tier. The board ranks "
                  "players by expected draft value."),
     "data": {"mens": "Aggregated player seasons since 2007–08, with each player's draft pick.",
              "womens": "Box scores since 2018–19, WNBA drafts since 2019."},
     "features": {"mens": ("Age, height, class, recruiting, minutes, team and conference strength, about 28 box-score "
                           "and shooting rates, last season's BPM, role."),
                  "womens": ("Height, class, minutes, team and conference strength, box-score and shooting rates, last "
                             "season's BPM, role.")},
     "perf": perf_draft,
     "eval": eval_draft,
     "limits": "Stats only: no workouts, measurements, interviews, or mock drafts.",
     "trained": ("run", "prospects", "refit each morning"),
     "changes": [("new", "2026-11-25", COLLEGE, "First release."),
                 ("minor", "2026-11-26", COLLEGE, "The board ranks by expected draft value instead of the sum of tier chances."),
                 ("patch", "2026-12-01", COLLEGE, "Seasons with no shot locations now count as missing. They had read as "
                  "zero rim, mid-range, and dunk rates.")]},

    {"id": "success", "group": "prospects", "leagues": COLLEGE,
     "name": {"mens": "NBA success model", "womens": "WNBA success model"},
     "purpose": {"mens": "Chance of 8+ Win Shares in the first four NBA seasons (and 20+), plus expected Win Shares.",
                 "womens": "Chance of 2.5+ Win Shares in the first three WNBA seasons (and 5+), plus expected Win Shares."},
     "approach": ("Ridge logistic regression for the two chances, Poisson regression for Win Shares, on standardized "
                  "features. Probabilities are softened by a Platt fit on past predictions."),
     "data": {"mens": "College player seasons since 2007–08, matched to NBA seasons since 2009.",
              "womens": "College player seasons since 2018–19, matched to WNBA seasons since 2018."},
     "features": "The draft model's college features.",
     "perf": perf_success,
     "eval": eval_success,
     "limits": limits_success,
     "trained": ("run", "prospects", "refit each morning"),
     "changes": [("new", "2026-11-25", COLLEGE, "First release."),
                 ("patch", "2026-12-01", COLLEGE, "Seasons with no shot locations now count as missing. They had read as "
                  "zero rim, mid-range, and dunk rates."),
                 ("patch", "2026-12-08", COLLEGE, "The test trains only on classes whose pro results were in by the "
                  "draft it scores. It had also trained on the two or three classes just before, whose results came "
                  "after that draft. On the men's side, log loss went from 0.0300 to 0.0315 and the lead over the "
                  "baseline about halved.")]},

    {"id": "comps", "group": "prospects", "leagues": COLLEGE, "name": {"mens": "NBA comps", "womens": "WNBA comps"},
     "purpose": "Past college players and current pros most like each prospect.",
     "approach": ("Multi-output ridge regression translates a college season into the pro profile that followed, every "
                  "rate measured against its own season. College comps are the nearest past college players on that "
                  "projected profile, plus height. \"Plays like\" finds established pros with the nearest style, with "
                  "level left out and the projection rescaled to the spread of real careers."),
     "data": {"mens": "College players who reached the NBA (500+ minutes) since 2009.",
              "womens": "College players who reached the WNBA since 2019."},
     "features": ("Projected usage, true shooting, 3-point and free-throw rates, rebound, assist, steal, block, and turnover "
                  "rates, value; height. \"Plays like\" drops value and adds position."),
     "perf": perf_comps,
     "eval": eval_comps,
     "limits": limits_comps,
     "trained": ("run", "prospects", "refit each morning"),
     "changes": [("new", "2026-11-25", COLLEGE, "First release."),
                 ("minor", "2026-12-01", COLLEGE, "College and pro rates are measured against their own season, so comps "
                  "no longer lean toward recent classes. \"Plays like\" matches style only, among established pros, on a "
                  "projection rescaled to the spread of real careers: comps had been the league's most ordinary, "
                  "below-average players."),
                 ("patch", "2026-12-01", COLLEGE, "Seasons with no shot locations now count as missing. They had read as "
                  "zero rim, mid-range, and dunk rates.")]},

    # ------------------------------------------------------------- style
    {"id": "style", "group": "style", "leagues": ALL, "name": "Team style",
     "purpose": "Describes how a team plays, separate from how good it is.",
     "approach": ("Play-by-play rates adjusted for opponent and venue, team quality regressed out, varimax factor "
                  "analysis into dimensions, and Gaussian-mixture archetypes. Names written by hand."),
     "data": style_data,
     "features": style_feats,
     "perf": perf_style,
     "eval": None,
     "limits": "Dimension and archetype names are readings of statistical factors, not facts.",
     "trained": ("run", "style", "refit once a season"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release.")]},

    # ------------------------------------------------------------- betting lines
    {"id": "edge", "group": "market", "leagues": ALL, "name": "Edge model",
     "purpose": ("How much of the gap between our forecast and the betting line shows up in results. The simulated "
                 "bets use it to decide which picks count as bets."),
     "approach": edge_approach,
     "data": edge_data,
     "features": "Our predicted margin minus the closing spread.",
     "perf": perf_edge,
     "eval": eval_edge,
     "limits": limits_edge,
     "inputs": ["blend"],
     "trained": ("run", "edge", "refit by hand after a backtest"),
     "changes": [("new", "2026-12-07", ALL, "First release."),
                 ("patch", "2026-12-08", ALL, "Fit on a single sportsbook's own closing lines only, from 2026 on. "
                  "It had also used the books' median close for 2014 to 2023. On those seasons the men's forecasts "
                  "beat the close, which they don't do against the 2026 closes, so b came out too big.")]},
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
        trained = k["trained"]
        if trained[0] == "run":
            tr = {"label": "Last trained", "date": c.run(trained[1]), "cadence": trained[2]}
        else:
            tr = {"label": "Last refit" if "refit" in trained[1] else "Last run", "date": c.updated(), "cadence": trained[1]}
        card = {"id": k["id"], "group": by(lg, GROUPS[k["group"]]), "name": _val(k["name"], c),
                "version": h[-1]["v"], "released": h[-1]["date"],
                "purpose": _val(k["purpose"], c), "approach": _val(k["approach"], c), "data": _val(k["data"], c),
                "features": _val(k["features"], c), "perf": _val(k["perf"], c), "eval": ev,
                "limits": _val(k["limits"], c), "trained": tr, "changelog": list(reversed(h))}
        if ev and ev.get("run"):  # results older than the model, or than anything it's built on
            newer = [(hist[i][-1]["date"], -n, i) for n, i in enumerate(upstream(k["id"]))
                     if i in hist and hist[i][-1]["date"] > ev["run"]]
            if newer:
                d, _, i = max(newer)  # the newest change; on a tie, the model's own, then its nearest input
                card["stale"] = {"name": None if i == k["id"] else name_of(i, lg, c), "v": hist[i][-1]["v"], "date": d}
        out.append(card)
    return {"league": lg, "built": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "versioning": VERSIONING, "testing": TESTING, "groups": list(dict.fromkeys(x["group"] for x in out)), "models": out}


def upstream(card_id: str) -> list[str]:
    """The card and every model it's built on, through its inputs' inputs, nearest first."""
    seen, todo = [], [card_id]
    while todo:
        i = todo.pop(0)
        if i not in seen:
            seen.append(i)
            todo += next((x.get("inputs", []) for x in CARDS if x["id"] == i), [])
    return seen


def name_of(card_id: str, lg: str, c: Ctx) -> str:
    k = next(x for x in CARDS if x["id"] == card_id)
    return _val(k["name"], c)


def write_all(root: Path = ROOT):
    """docs/<league>/data/models.json for every league with published data."""
    for lg in LEAGUES:
        d = root / "docs" / lg / "data"
        if d.is_dir():
            (d / "models.json").write_text(json.dumps(build(lg, root), ensure_ascii=False, separators=(",", ":")))
