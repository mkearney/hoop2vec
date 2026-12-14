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

VERSIONING = ("MAJOR.MINOR.PATCH. Major: new method. Minor: better features or training. Patch: bug fix. "
              "Retraining doesn't change it.")
TESTING = ("Out-of-sample: scored on games the model never saw. Season-ahead: each season predicted by models trained "
           "on earlier seasons only.")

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
           {"k": "Picked right", "v": pct(m["accuracy"]), "h": "Share of games the favorite won."},
           {"k": "Brier", "v": f4(m["brier"]), "h": "Squared error of the win probability. Lower is better."}]
    if rmse and m.get("rmse") is not None:
        out.append({"k": "Margin RMSE", "v": f"{m['rmse']:.1f}", "h": "Typical margin miss, in points."})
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
        return {"kind": "none"}
    m, q = b["full"], b.get("by_quarter") or {}
    notes = [f"Pregame forecast alone: {f4(b['pre']['log_loss'])}. Without it: {f4(b['bare']['log_loss'])}."]
    if q.get("Q1") and q.get("Q4"):
        notes.append(f"First quarter {f4(q['Q1']['full'])}, fourth {f4(q['Q4']['full'])}.")
    elif q.get("H1") and q.get("H2"):
        notes.append(f"First half {f4(q['H1']['full'])}, second {f4(q['H2']['full'])}.")
    return {"kind": "oos", "tiles": [
        {"k": "Log loss", "v": f4(m["log_loss"]), "h": "Per moment of the game. Lower is better. A coin flip scores 0.6931."},
        {"k": "Brier", "v": f4(m["brier"]), "h": "Squared error of the win probability, per moment. Lower is better."},
        {"k": "Calibration gap", "v": f"{100 * b['ece']:.1f}%", "h": (
            "Average gap between predicted and actual win rates, in percentage points.")}], "notes": notes}


def eval_wp(c: Ctx):
    b = _wp(c)
    if not b.get("full"):
        return None
    return {"method": "Season-ahead backtest", "period": f"seasons {span(*b['seasons'])}",
            "n": f"{num(b['states'])} moments in {num(b['games'])} games", "run": c.run("wp_backtest")}


def perf_blend(c: Ctx):
    m = c.bt("all").get("blend")
    if not m:
        return None
    notes = []
    tv = c.bt("torvik_games")
    if tv.get("torvik") and tv.get("blend"):
        notes.append(f"Outside rating {f4(tv['torvik']['log_loss'])}, ours {f4(tv['blend']['log_loss'])} "
                     f"({num(tv['blend']['n'])} games).")
    bk = c.bt("book_line_games")
    if bk.get("market") and bk.get("blend"):
        notes.append(f"Sportsbook {f4(bk['market']['log_loss'])}, ours {f4(bk['blend']['log_loss'])} "
                     f"({num(bk['blend']['n'])} games).")
    acc = (c.D("meta.json") or {}).get("season_accuracy") or {}
    if acc.get("n"):
        season = (c.D("meta.json") or {}).get("season")
        notes.append(f"{season_label(c.lg, season)}: {pct(acc['accuracy'])} right, {f4(acc['log_loss'])} "
                     f"({num(acc['n'])} games).")
    if (t := track_note(c)):
        notes.append(t)
    return {"kind": "oos", "tiles": tiles(m), "notes": notes}


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def track_note(c: Ctx):
    """The Track record tab's headline, from the copy of track.json the deploy puts in docs/bets/data/ (bets.py)."""
    t = ((c._load(c.root / "docs" / "bets" / "data" / "track.json") or {}).get("leagues") or {}).get(c.lg) or {}
    s = t.get("summary") or {}
    if not s.get("n") or s.get("miss_model") is None:
        return None
    y, mo, d = (t.get("since") or "")[:10].split("-") if t.get("since") else (None, None, None)
    since = f" since {MONTHS[int(mo) - 1]} {int(d)}" if d else ""
    return (f"Track record{since}: closer than the line {pct(s['closer'], 0)} of the time. Average miss "
            f"{s['miss_model']:.1f}, line {s['miss_line']:.1f} ({num(s['n'])} games).")


def season_label(lg, s):
    if s is None:
        return "This season"
    return str(s) if lg == "wnba" else f"{s - 1}–{str(s)[2:]}"


def limits_blend(c: Ctx):
    bk = c.bt("book_line_games")
    if bk.get("market") and bk.get("blend"):
        gap = bk["blend"]["log_loss"] - bk["market"]["log_loss"]
        if gap > 0:
            return f"Sportsbook lines beat it by {gap:.4f}."
        return f"Ahead of sportsbook lines, but on only {num(bk['blend']['n'])} games."
    return "Doesn't see late injury news or line moves."


def perf_backtest(key):
    def f(c: Ctx):
        m = c.bt("all").get(key)
        if not m:
            return None
        notes = []
        v = m.get("vs_ref")
        if v and key != "linear":
            notes.append(f"vs linear: {sgn(v['delta'])} (95% CI {sgn(v['lo'])} to {sgn(v['hi'])}).")
        return {"kind": "oos", "tiles": tiles(m), "notes": notes}
    return f


def limits_net(c: Ctx):
    v = (c.bt("all").get("net") or {}).get("vs_ref")
    if v and v["delta"] > -0.005:
        return "Hard to interpret, for a small edge over the linear model."
    return "Hard to interpret."


def perf_none(text=None):
    return lambda c: {"kind": "none", **({"text": text} if text else {})}


def perf_player_pro(c: Ctx):
    b = c.A("box_rapm.json")
    if not b:
        return {"kind": "none"}
    return {"kind": "insample", "tiles": [
        {"k": "R² offense", "v": f"{b['r2_o']:.2f}", "h": "Share of offensive RAPM the box model explains."},
        {"k": "R² defense", "v": f"{b['r2_d']:.2f}", "h": "Share of defensive RAPM the box model explains."},
        {"k": "Player windows", "v": num(b["n"]), "h": "Three-season windows with 500+ possessions."}]}


AFTER_MISSES = {"mens": (0.52, 0.35, 0.05), "womens": (0.53, 0.37, 0.04), "nba": (0.55, 0.36, 0.12),
                "wnba": (0.49, 0.34, 0.12)}  # players.AVAIL_AFTER_MISSES: after 1, 2, and the longest absences


def perf_avail(c: Ctx):
    a1, a2, a3 = AFTER_MISSES[c.lg]
    last = "6+" if c.lg in COLLEGE else "3+"
    return {"kind": "insample", "tiles": [
        {"k": "Plays after 1 miss", "v": pct(a1, 0), "h": "Share of regulars who played after missing one game."},
        {"k": "After 2 misses", "v": pct(a2, 0), "h": "After two missed games in a row."},
        {"k": f"After {last} misses", "v": pct(a3, 0), "h": "After the longest absences."}]}


def perf_bracket(c: Ctx):
    m = c.bt("ncaa").get("blend")
    if not m:
        return {"kind": "none"}
    return {"kind": "partial", "tiles": tiles(m, rmse=False), "text": "Game forecasts only, not advancement odds."}


def eval_bracket(c: Ctx):
    m = c.bt("ncaa").get("blend")
    s = c.D("backtest.json") or {}
    if not m:
        return None
    return {"method": "Season-ahead backtest, tournament games",
            "period": f"tournaments {span(*s['seasons'])}" if s.get("seasons") else None,
            "n": f"{num(m['n'])} games", "run": c.run("game_backtest")}


def perf_upsets(c: Ctx):
    t = (c.A("upset_rates.json") or {}).get("test")
    if not t:
        return {"kind": "none"}
    return {"kind": "oos", "tiles": tiles(t, rmse=False),
            "text": f"Upsets: {num(t['upsets'])} won, {t['predicted']:.0f} predicted."}


def eval_upsets(c: Ctx):
    r = c.A("upset_rates.json") or {}
    t = r.get("test")
    if not t:
        return None
    s = r.get("seasons") or []
    return {"method": "Leave one tournament out",
            "period": f"tournaments {span(s[0], s[-1])}" if s else None,
            "n": f"{num(t['n'])} games", "run": c.run("upsets")}


def upsets_data(c: Ctx):
    s = r.get("seasons") if (r := c.A("upset_rates.json")) else None
    if not s:
        return "Past NCAA tournament games."
    return f"NCAA tournament games {s[0]}–{s[-1]}, after the Opening Round."


def _edge(c: Ctx):
    return (c.A("edge.json") or {}).get("spread") or {}


SIB_NAME = {"mens": "men's college", "nba": "the NBA"}
BREAK_EVEN = "Break-even at −110 is 52.4 percent."


def edge_approach(c: Ctx):
    e = _edge(c)
    if not e:
        return "Not fit yet."
    out = (f"Result minus line = b × (our margin minus line). b is {e['b']:.2f}. Gaps cap at {e['cap']:g} points. "
           "A pick is a bet when its expected return is positive.")
    if e.get("borrowed"):
        who = SIB_NAME.get(e["borrowed"], e["borrowed"])
        now = _sib_b(c, e)
        out += (f" Borrowed from {who}." if now is None or abs(now - e["b"]) < 0.005 else
                f" Borrowed from an earlier {who} fit, since refit to {now:.2f}.")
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
            return f"It borrows {who}'s fit. Its own: b = {e['own_b']:.2f} on {num(e['n'])} games."
        return f"It borrows {who}'s fit."
    return f"{num(e['n'])} games with a closing spread, {span(*e['seasons'])}."


def perf_edge(c: Ctx):
    e = _edge(c)
    r = e.get("replay")
    if not r:
        if e and not e.get("borrowed"):
            return {"kind": "none", "text": f"Not tested yet: only {span(*e['seasons'])} has closing lines."}
        return {"kind": "none"}
    b, p = r["bets"], r["picks"]
    return {"kind": "oos", "tiles": [
        {"k": "Bets won", "v": pct(b["win"]), "h": BREAK_EVEN},
        {"k": "Return per bet", "v": spct(b["roi"]), "h": "At −110."},
        {"k": "Bets", "v": num(b["n"])}],
        "notes": [f"Every pick: {num(p['w'])}-{num(p['l'])}, {spct(p['roi'])} per bet."]}


def eval_edge(c: Ctx):
    r = _edge(c).get("replay")
    if not r:
        return None
    return {"method": "Replay, b fit on earlier seasons", "period": f"seasons {span(*r['seasons'])}",
            "n": f"{num(r['picks']['n'])} games", "run": c.run("edge")}


def limits_edge(c: Ctx):
    e = _edge(c)
    out = "Fit on closing lines; picks lock 12 hours early. Spreads only."
    if e.get("b_se") and e["b"] - 1.96 * e["b_se"] <= 0:
        lo, hi = (f"{x:.2f}".replace("-", "−") for x in (e["b"] - 1.96 * e["b_se"], e["b"] + 1.96 * e["b_se"]))
        out = f"b could be zero (95% CI {lo} to {hi}). " + out
    return out


def perf_playoffs(c: Ctx):
    b = c.A("playoffs_backtest.json")
    if not b or "blend" not in b.get("models", {}):
        return {"kind": "none"}
    m, h = b["models"]["blend"], b["models"].get("home_court")
    notes = [f"Home court every time: {f4(h['log_loss'])}, {pct(h['accuracy'])} right."] if h else []
    return {"kind": "oos", "tiles": [
        {"k": "Log loss", "v": f4(m["log_loss"]), "h": "Per series. Lower is better."},
        {"k": "Picked right", "v": pct(m["accuracy"]), "h": "Share of series the favorite won."},
        {"k": "Brier", "v": f4(m["brier"]), "h": "Lower is better."}], "notes": notes}


def eval_playoffs(c: Ctx):
    b = c.A("playoffs_backtest.json")
    if not b or not b.get("n"):
        return None
    return {"method": "Series odds before game 1, season-ahead",
            "period": f"seasons {span(*b['seasons'])}", "n": f"{num(b['n'])} series", "run": c.run("playoffs_backtest")}


def _pb(c: Ctx):
    return c.A("prospects_backtest.json") or {}


def perf_draft(c: Ctx):
    d = _pb(c).get("draft")
    if not d:
        return {"kind": "none"}
    m, b = d["model"], d["baseline"]
    return {"kind": "oos", "tiles": [
        {"k": "AUC, drafted", "v": f"{m['auc_drafted']:.3f}", "h": "Ranks drafted above undrafted players. 1 is perfect, 0.5 is chance."},
        {"k": "Pick order (ρ)", "v": f"{m['spearman_pick']:.2f}", "h": "Rank correlation of board order with actual picks."},
        {"k": "Board top 30 drafted", "v": f"{m['top30_hits']:.1f}", "h": "Per draft."}],
        "notes": [f"Baseline: AUC {b['auc_drafted']:.3f}, ρ {b['spearman_pick']:.2f}, {b['top30_hits']:.1f} drafted."]}


def eval_draft(c: Ctx):
    d = _pb(c).get("draft")
    if not d:
        return None
    return {"method": "Forward-chained by draft",
            "period": f"drafts {span(*d['years'])}", "n": f"{num(d['n_rows'])} player-seasons",
            "run": c.run("prospects_backtest")}


def perf_success(c: Ctx):
    s = _pb(c).get("success")
    if not s:
        return {"kind": "none"}
    m, b, ds = s["model"], s["baseline"], s.get("draft_slot") or {}
    notes = [f"Baseline: AUC {b['auc_all']:.3f} all, {b['auc_drafted']:.3f} drafted."]
    if ds.get("auc_drafted"):
        notes.append(f"Draft slot alone: {ds['auc_drafted']:.3f} drafted.")
    return {"kind": "oos", "tiles": [
        {"k": "AUC, all players", "v": f"{m['auc_all']:.3f}", "h": "Ranks future successes above everyone else. 1 is perfect."},
        {"k": "AUC, drafted", "v": f"{m['auc_drafted']:.3f}", "h": "The same, among drafted players only."},
        {"k": "Successes", "v": num(s["n_success"]), "h": "Players in the test classes who met the bar."}], "notes": notes}


def eval_success(c: Ctx):
    s = _pb(c).get("success")
    if not s:
        return None
    return {"method": "Forward-chained by class",
            "period": f"classes {span(*s['years'])}", "n": f"{num(s['n'])} players",
            "run": c.run("prospects_backtest")}


def limits_success(c: Ctx):
    s = _pb(c).get("success") or {}
    m, ds = s.get("model", {}), s.get("draft_slot", {})
    if ds.get("auc_drafted") and m.get("auc_drafted") and ds["auc_drafted"] > m["auc_drafted"]:
        return "The real draft slot ranks drafted players better."
    if s.get("n_success", 99) < 40:
        return f"Only {s['n_success']} successes to learn from."
    return "Stats only."


def _comps(c: Ctx):
    return _pb(c).get("comps")


def perf_comps(c: Ctx):
    k = _comps(c)
    if not k:
        return {"kind": "none"}
    tr = list(k["translation_r2"].values())
    lr, rr = sum(k["learned"].values()) / len(k["learned"]), sum(k["raw"].values()) / len(k["raw"])
    tiles = [
        {"k": "Translation R²", "v": f"{median(tr):.2f}", "h": f"Median across {len(tr)} pro rates."},
        {"k": "Comps R²", "v": f"{lr:.2f}", "h": "How well five comps' real pro profiles predict a player's own."},
        {"k": "Raw-stat comps R²", "v": f"{rr:.2f}", "h": "The same, with comps picked on raw college stats."}]
    pl = k.get("plays_like")
    if pl:
        tiles.append({"k": "Plays like, top 25", "v": pct(pl["top25"], 0),
                      "h": f"A held-out player's own pro career ranks in the top 25 of {num(pl['pool'])} pros."})
    return {"kind": "oos", "tiles": tiles}


def eval_comps(c: Ctx):
    k = _comps(c)
    if not k:
        return None
    return {"method": "Held-out classes", "period": f"classes {span(*k['classes'])}",
            "n": f"{num(k['n_players'])} pro players", "run": c.run("prospects_backtest")}


def limits_comps(c: Ctx):
    k = _comps(c)
    if not k:
        return "More about role than level."
    tr = k["translation_r2"]
    lo = sorted(tr, key=tr.get)[:2]
    names = " and ".join(k["labels"].get(x, x).lower() for x in lo)
    return f"Weakest on {names}. More about role than level."


def perf_style(c: Ctx):
    p = c.A("style/persistence.json") or {}
    o = [v[0] for v in p.values() if v[0] > 0]
    d = [v[1] for v in p.values() if v[1] > 0]
    out = {"kind": "none", "text": "Descriptive. Not a game-model input."}
    if o and d:
        out["tiles"] = [{"k": "Persistence, offense", "v": f"{median(o):.2f}", "h": "Median year-to-year slope of a team's style rates."},
                        {"k": "Persistence, defense", "v": f"{median(d):.2f}", "h": "The same for defense."}]
        out["kind"] = "insample"
    return out


# ------------------------------------------------------------------------ dynamic text
def w_net(c: Ctx):
    b = c.A("blend.json") or {}
    return f"{round(100 * b['w_net'])}%" if "w_net" in b else "Part"


def win_rule(c: Ctx):
    b = c.A("blend.json") or {}
    s = b.get("win_scale", 1.0)
    rule = "Win chance = Φ(margin ÷ σ)." if abs(s - 1.0) < 1e-9 else f"Win chance = Φ(margin ÷ ({s:.2f} × σ))."
    return rule + (" Margins of 30+ corrected by game type." if b.get("margin_cal") else "")


def kal(c: Ctx, k, default):
    return (c.A("rating_params.json") or {}).get(k, default)


def elo(c: Ctx):
    p = {"k": 28.0, "hca": 75.0, "carry": 0.72, **(c.A("elo_params.json") or {})}  # ratings/elo.py defaults
    return p


def style_data(c: Ctx):
    s = c.A("style/style_model.json") or {}
    ts = s.get("train_seasons") or []
    return f"Play-by-play, {span(ts[0], ts[-1])}." if ts else "Play-by-play."


def style_feats(c: Ctx):
    s = c.A("style/style_model.json") or {}
    b = s.get("blocks") or {}
    no, nd = len((b.get("offense") or {}).get("cols", [])), len((b.get("defense") or {}).get("cols", []))
    base = "Transition, shot zones, assists, late clock, turnovers, blocks, fouls, putbacks, roster build"
    return f"{no} offensive and {nd} defensive rates: {base.lower()}." if no else base + "."


# ------------------------------------------------------------------------ the cards
D1 = {"college": "D-I", "nba": "NBA", "wnba": "WNBA"}
GAMES_SINCE = {"mens": "D-I games from 2008–09 on", "womens": "D-I games from 2019–20 on",
               "nba": "NBA games from 2008–09 on", "wnba": "WNBA games from 2009 on"}
RATINGS_SINCE = {"mens": "D-I games since 2007–08", "womens": "D-I games since 2018–19",
                 "nba": "NBA games since 2007–08", "wnba": "WNBA games since 2008"}
WP_SINCE = {"mens": "D-I play-by-play since 2014–15", "womens": "D-I play-by-play since 2021–22",
            "nba": "NBA play-by-play since 2011–12"}
SHOT_ZERO = "Missing shot locations count as missing, not zero."

CARDS = [
    # ------------------------------------------------------------- game forecasts
    {"id": "blend", "group": "game", "leagues": ALL, "name": "Game forecast",
     "purpose": "Every game's margin and win chance.",
     "approach": lambda c: f"{w_net(c)} network, the rest linear. " + win_rule(c),
     "data": "Both models' season-ahead forecasts.",
     "features": "Network and linear margins and spreads.",
     "perf": perf_blend,
     "eval": lambda c: game_eval(c, "blend", SEASON_AHEAD),
     "limits": limits_blend,
     "inputs": ["network", "linear"],
     "trained": ("run", "game_backtest", "weight re-picked monthly"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("patch", "2026-12-08", COLLEGE, "Upcoming NCAA tournament games get the tournament flag, as in training."),
                 ("patch", "2026-12-08", PRO, "Upcoming playoff games get the playoff flag, as in training."),
                 ("patch", "2026-12-08", ALL, "Graded forecasts use league averages known that day."),
                 ("minor", "2026-12-13", ("womens",), "Favorites' win chances less cautious (85 percent had won 88)."),
                 ("minor", "2026-12-13", ("womens",), "Margins of 30+ corrected by game type.")]},

    {"id": "network", "group": "game", "leagues": ALL, "name": "Matchup network",
     "purpose": "A game's margin and its uncertainty.",
     "approach": "Antisymmetric neural network, 5-seed ensemble.",
     "data": lambda c: f"{GAMES_SINCE[c.lg]}.",
     "features": ("43 per team: ratings, four factors, roster, availability, height, experience, Elo, form, rest, "
                  "back-to-backs, travel. Site and game type."),
     "perf": perf_backtest("net"),
     "eval": lambda c: game_eval(c, "net", SEASON_AHEAD),
     "limits": limits_net,
     "inputs": ["kalman", "efficiency", "elo", "player_value", "availability", "team_prior"],
     "trained": ("run", "game_models", "retrained monthly"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", ALL, "Trains on pre-game availability; centers on averages known that day."),
                 ("minor", "2026-12-05", ALL, "Adds back-to-backs. Upcoming games use real rest days."),
                 ("minor", "2026-12-13", ("womens",), "20 training passes (was 14).")]},

    {"id": "linear", "group": "game", "leagues": ALL, "name": "Linear game model",
     "purpose": "A game's margin from a few rating gaps.",
     "approach": "Regularized antisymmetric linear regression. σ grows with expected possessions.",
     "data": lambda c: f"{GAMES_SINCE[c.lg]}.",
     "features": "Kalman and efficiency margins, home court, travel, rest, back-to-backs, availability.",
     "perf": perf_backtest("linear"),
     "eval": lambda c: game_eval(c, "linear", SEASON_AHEAD),
     "limits": "No style matchups.",
     "inputs": ["kalman", "efficiency", "availability", "team_prior"],
     "trained": ("run", "game_models", "retrained monthly"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", ALL, "Trains on pre-game availability."),
                 ("minor", "2026-12-05", ALL, "Adds back-to-backs (about 1.8 points). Upcoming games use real rest days.")]},

    {"id": "wp", "group": "game", "leagues": ("mens", "womens", "nba"), "name": "In-game win probability",
     "purpose": {"nba": "Each team's win chance after every play.",
                 "*": "Each team's win chance after every play, in top 25 and tournament games."},
     "approach": lambda c: (f"Gradient-boosted trees, monotone in lead, forecast, and possession. Log-odds × "
                            f"{_wp(c).get('temp', 1.0):.2f}. Runs in the browser."),
     "data": lambda c: f"{WP_SINCE[c.lg]}, with each game's pregame forecast.",
     "features": "Score gap, pregame margin, time left, possession, home court, overtime.",
     "perf": perf_wp,
     "eval": eval_wp,
     "limits": "No fouls, timeouts, shot clock, or lineups.",
     "inputs": ["blend"],
     "trained": ("run", "wp", "retrained monthly"),
     "changes": [("new", "2026-12-04", ("nba",), "First release."),
                 ("minor", "2026-12-04", ("nba",), "Pulled toward 50-50 (85 percent had won 83)."),
                 ("new", "2026-12-05", ("mens", "womens"), "First release."),
                 ("patch", "2026-12-08", ("mens",), "About 1,900 games had another season's pregame forecast.")]},

    {"id": "total", "group": "game", "leagues": ALL, "name": "Projected score",
     "purpose": "Each game's predicted score and total.",
     "approach": ("A formula: adjusted offense plus the opponent's adjusted defense, minus league average, times "
                  "tempo. The forecast margin splits the total."),
     "data": "Current efficiency ratings and the game forecast.",
     "features": "Adjusted offense, defense, and tempo; forecast margin.",
     "perf": perf_none("Graded live on the Track record tab."),
     "eval": None,
     "limits": "Ignores home court and rest.",
     "inputs": ["efficiency", "blend"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("patch", "2026-12-08", ALL, "The total counts both teams' offense and defense.")]},

    # ------------------------------------------------------------- ratings
    {"id": "power", "group": "ratings", "leagues": ALL, "name": "Power",
     "purpose": lambda c: f"Points per 100 possessions better than an average {by(c.lg, D1)} team, on a neutral floor.",
     "approach": lambda c: ("Neutral-floor round robin through the game forecast. Average margin per 100 possessions "
                            + by(c.lg, {"college": "against the top 100, ", "pro": "against the league, "})
                            + "centered on 0."),
     "data": "Today's game forecast for every matchup.",
     "features": "Neutral-floor margins, adjusted tempo.",
     "perf": perf_none("Same model as the game forecast."),
     "eval": None,
     "limits": "A Power gap isn't quite a head-to-head forecast.",
     "inputs": ["blend", "efficiency"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release.")]},

    {"id": "kalman", "group": "ratings", "leagues": ALL, "name": "Dynamic rating (Kalman)",
     "purpose": "Offense, defense, and tempo after every game, with uncertainty.",
     "approach": lambda c: ("Kalman filter on points per 100 possessions. Blowouts capped; seasons start from the "
                            "prior. Ignores "
                            + (f"{round(100 * kal(c, 'shot_d', 0))}% of opponents' shot-location luck."
                               if kal(c, "shot_d", 0) > 0 else
                               f"{round(100 * kal(c, 'luck3_d', 0))}% of opponents' 3-point luck.")),
     "data": lambda c: f"{RATINGS_SINCE[c.lg]}.",
     "features": "Points, possessions, site, returning minutes, prior.",
     "perf": perf_backtest("kalman"),
     "eval": lambda c: game_eval(c, "kalman", SEASON_AHEAD),
     "limits": {"nba": "Default settings: tuning overfit.",
                "*": "Tuned on the backtest, so a little optimistic."},
     "inputs": ["team_prior"],
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", ALL, "Starts from the roster prior, ignores some 3-point luck, re-tuned."),
                 ("minor", "2026-12-01", ("mens",), "Re-tuned for the three-season prior."),
                 ("minor", "2026-12-09", ("nba",), "Ignores half of shot-location luck (was a quarter of 3-point "
                  "luck). Forecast log loss −0.0006.")]},

    {"id": "efficiency", "group": "ratings", "leagues": ALL, "name": "Adjusted efficiency",
     "purpose": "Opponent-adjusted offense, defense, tempo, and four factors.",
     "approach": lambda c: ("Recency-weighted ridge regression: 45-day half-life, old games at "
                            f"{by(c.lg, {'college': '70%', 'pro': '40%'})}. Prior counts as "
                            f"{3 if c.lg == 'womens' else 5} games."),
     "data": lambda c: f"{RATINGS_SINCE[c.lg]}, team box scores.",
     "features": "Points per possession, tempo, four factors, shooting splits, block, steal, and assist rates.",
     "perf": perf_backtest("efficiency"),
     "eval": lambda c: game_eval(c, "efficiency", SEASON_AHEAD),
     "limits": "Early in a season, mostly the prior.",
     "inputs": ["team_prior"],
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", COLLEGE, "Old games keep 70% weight (was 40%)."),
                 ("minor", "2026-12-13", ("womens",), "Prior counts as 3 games (was 5).")]},

    {"id": "elo", "group": "ratings", "leagues": ALL, "name": "Elo",
     "purpose": "A simple baseline rating.",
     "approach": lambda c: (f"Margin-of-victory Elo: K {elo(c)['k']:g}, "
                            + (f"home {elo(c)['hca']:g}, " if elo(c)["hca"] else "no home edge, ")
                            + f"{round(100 * elo(c)['carry'])}% carried over."),
     "data": lambda c: f"{RATINGS_SINCE[c.lg]}.",
     "features": "Winner, margin, site.",
     "perf": perf_backtest("elo"),
     "eval": lambda c: game_eval(c, "elo", SEASON_AHEAD),
     "limits": "No rosters or possessions.",
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-28", COLLEGE, "Tuned per league.")]},

    {"id": "team_prior", "group": "ratings", "leagues": ALL, "name": "Preseason team prior",
     "purpose": "Each team's offense and defense before its first game.",
     "approach": "Least-squares regression on past ratings and the returning roster.",
     "data": "Final ratings and opening rosters, earlier seasons only.",
     "features": {"mens": "Last three seasons' ratings, roster values.",
                  "womens": "Last three seasons' ratings, roster values.",
                  "*": "Last season's rating, roster values."},
     "perf": perf_none("Judged through the ratings built on it."),
     "eval": None,
     "limits": "No coaching changes or late transfers.",
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("patch", "2026-11-28", ALL, "Fit on earlier seasons only."),
                 ("minor", "2026-12-01", ("mens",), "Adds ratings from two and three seasons back."),
                 ("minor", "2026-12-13", ("womens",), "Adds ratings from two and three seasons back.")]},

    # ------------------------------------------------------------- players
    {"id": "player_value", "group": "players", "leagues": ALL, "name": "Player value",
     "purpose": lambda c: f"Points per 100 possessions above an average {by(c.lg, D1)} player.",
     "approach": {"mens": "Game box plus/minus against pre-game opponent ratings, shrunk toward a prior.",
                  "womens": "Box plus/minus fit to the women's game, plus a team residual, shrunk toward a prior.",
                  "pro": "Box model fit to lineup RAPM, plus a team residual, shrunk toward a prior."},
     "data": {"mens": "Player game logs since 2007–08.",
              "womens": "Box scores since 2018–19.",
              "pro": "Box scores and lineup RAPM since 2007–08."},
     "features": {"mens": "Game box plus/minus, minutes, last season, class, recruiting rank.",
                  "womens": "Box-score rates, minutes, last season, class, height.",
                  "pro": "Box-score rates, height, minutes, last season, years in the league."},
     "perf": lambda c: perf_player_pro(c) if c.lg in PRO else {"kind": "none"},
     "eval": None,
     "limits": "Defense and off-ball work measured poorly.",
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("major", "2026-11-25", PRO, "Box model fit to lineup RAPM, replacing a team-level fit."),
                 ("patch", "2026-11-28", ALL, "Prior fits use earlier seasons only."),
                 ("minor", "2026-11-28", COLLEGE, "Returning players shrink less (125 minutes, was 250)."),
                 ("patch", "2026-11-28", ("mens",), "Names match across the two box-score feeds."),
                 ("patch", "2026-12-12", ("womens",), "Box weights fit on earlier seasons only.")]},

    {"id": "rapm", "group": "players", "leagues": PRO, "name": "Lineup impact (RAPM)",
     "purpose": "Player impact from lineup results. The target for player value.",
     "approach": "Ridge regression on stints (penalty 3,000 possessions), three-season windows.",
     "data": "Play-by-play lineups since 2007–08.",
     "features": "Players on the floor, possessions, points, opponent rating.",
     "perf": perf_none(),
     "eval": None,
     "limits": "Noisy for low minutes and fixed pairings.",
     "trained": ("run", "rapm", "refit monthly"),
     "changes": [("new", "2026-11-25", PRO, "First release.")]},

    {"id": "availability", "group": "players", "leagues": ALL, "name": "Availability",
     "purpose": "Each player's chance of playing, and what an absence costs.",
     "approach": lambda c: ("Each injury status maps to a measured chance of playing. With no report, games missed "
                            "in a row set it. Missing minutes go to a "
                            f"{by(c.lg, {'college': '−4', 'pro': '−2'})} replacement."),
     "data": {"mens": "Injury reports, box scores, hand edits.",
              "womens": "Box scores, hand edits.",
              "nba": "Official injury reports from 2021–22 on, box scores, hand edits.",
              "pro": "Injury reports, box scores, hand edits."},
     "features": {"pro": "Report status, games missed, first playoff game, minutes share, player value.",
                  "*": "Report status, games missed, minutes share, player value."},
     "perf": perf_avail,
     "eval": None,
     "limits": {"womens": "No injury feed.",
                "mens": "Feeds miss many college absences.",
                "pro": "Rest days show up late."},
     "trained": ("data", "refit with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release."),
                 ("minor", "2026-11-25", PRO, "Measured odds after missed games, and for the first playoff game."),
                 ("minor", "2026-11-28", ("mens",), "Measured odds after missed games (were guesses)."),
                 ("minor", "2026-11-28", COLLEGE, "−4 replacement (was −2)."),
                 ("minor", "2026-11-28", ("womens",), "Measured odds after missed games."),
                 ("minor", "2026-11-28", ALL, "Archived injury reports set pre-game availability."),
                 ("patch", "2026-11-28", ("mens",), "Name matching fixes."),
                 ("minor", "2026-12-09", ("nba",), "Official injury reports for past seasons from 2021–22 on.")]},

    # ------------------------------------------------------------- bracket / playoffs
    {"id": "bracket", "group": "post", "leagues": COLLEGE, "name": "NCAA bracket odds",
     "purpose": "Each team's chance to reach every round, and three sets of picks.",
     "approach": "Projects the field until Selection Sunday, then exact round-by-round odds.",
     "data": "Game forecast, ratings, standings, bracket.",
     "features": "Win chance for every matchup at its site, seeds.",
     "perf": perf_bracket,
     "eval": eval_bracket,
     "limits": "Before Selection Sunday, the field is a guess.",
     "inputs": ["blend"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens",), "First release.")]},

    {"id": "upsets", "group": "post", "leagues": COLLEGE, "name": "Upset rates",
     "purpose": "How often the worse seed wins. Sets the upset count in Upsets mode.",
     "approach": ("Smoothed logistic curve over seed lines. An upset is a win by a team 2+ lines worse. The game "
                  "forecast picks which games."),
     "data": upsets_data,
     "features": "The two seeds.",
     "perf": perf_upsets,
     "eval": eval_upsets,
     "limits": "About 18 tournaments, so rare matchups lean on the curve.",
     "trained": ("run", "upsets", "refit after each tournament"),
     "changes": [("new", "2026-12-08", COLLEGE, "First release.")]},

    {"id": "playoffs", "group": "post", "leagues": PRO, "name": "Playoff odds",
     "purpose": {"nba": "Seeds, play-in, and series odds.", "wnba": "Seeds and series odds."},
     "approach": "10,000 simulated seasons with the game forecast. Series solved exactly.",
     "data": "Game forecast, standings, schedule.",
     "features": "Remaining games' win chances, records, series scores.",
     "perf": perf_playoffs,
     "eval": eval_playoffs,
     "limits": "Simplified tiebreakers.",
     "inputs": ["blend"],
     "trained": ("data", "recomputed with every update"),
     "changes": [("new", "2026-11-25", PRO, "First release."),
                 ("patch", "2026-12-08", PRO, "Simulated playoff games get the playoff flag.")]},

    # ------------------------------------------------------------- prospects
    {"id": "draft", "group": "prospects", "leagues": COLLEGE, "name": "Draft model",
     "purpose": {"mens": "Chance of going top 5, 14, 30, or 60 in the NBA draft.",
                 "womens": "Chance of going top 4, 12, 24, or at all in the WNBA draft."},
     "approach": "Gradient-boosted classifier per tier. Board ranked by expected draft value.",
     "data": {"mens": "Player seasons since 2007–08, with draft picks.",
              "womens": "Box scores since 2018–19, WNBA drafts since 2019."},
     "features": {"mens": "Age, height, class, recruiting, minutes, team strength, about 28 box and shooting rates, BPM, role.",
                  "womens": "Height, class, minutes, team strength, box and shooting rates, BPM, role."},
     "perf": perf_draft,
     "eval": eval_draft,
     "limits": "Stats only.",
     "trained": ("run", "prospects", "refit daily"),
     "changes": [("new", "2026-11-25", COLLEGE, "First release."),
                 ("minor", "2026-11-26", COLLEGE, "Board ranks by expected draft value."),
                 ("patch", "2026-12-01", COLLEGE, SHOT_ZERO)]},

    {"id": "success", "group": "prospects", "leagues": COLLEGE,
     "name": {"mens": "NBA success model", "womens": "WNBA success model"},
     "purpose": {"mens": "Chance of 8+ Win Shares in four NBA seasons (and 20+).",
                 "womens": "Chance of 2.5+ Win Shares in three WNBA seasons (and 5+)."},
     "approach": "Ridge logistic and Poisson regression, Platt-calibrated.",
     "data": {"mens": "College seasons since 2007–08, matched to NBA careers.",
              "womens": "College seasons since 2018–19, matched to WNBA careers."},
     "features": "The draft model's features.",
     "perf": perf_success,
     "eval": eval_success,
     "limits": limits_success,
     "trained": ("run", "prospects", "refit daily"),
     "changes": [("new", "2026-11-25", COLLEGE, "First release."),
                 ("patch", "2026-12-01", COLLEGE, SHOT_ZERO),
                 ("patch", "2026-12-08", COLLEGE, "Test trains only on classes with known outcomes. Men's log loss "
                  "0.0300 to 0.0315.")]},

    {"id": "comps", "group": "prospects", "leagues": COLLEGE, "name": {"mens": "NBA comps", "womens": "WNBA comps"},
     "purpose": "Past players and current pros most like each prospect.",
     "approach": ("Ridge regression projects a college season to a pro profile. Comps are the nearest past players "
                  "on it. \"Plays like\" is the nearest pros by style."),
     "data": {"mens": "College players who reached the NBA since 2009.",
              "womens": "College players who reached the WNBA since 2019."},
     "features": "Projected usage, shooting, rebounding, passing, defense, and turnover rates; value; height.",
     "perf": perf_comps,
     "eval": eval_comps,
     "limits": limits_comps,
     "trained": ("run", "prospects", "refit daily"),
     "changes": [("new", "2026-11-25", COLLEGE, "First release."),
                 ("minor", "2026-12-01", COLLEGE, "Rates measured against their own season. \"Plays like\" matches "
                  "style among established pros."),
                 ("patch", "2026-12-01", COLLEGE, SHOT_ZERO)]},

    # ------------------------------------------------------------- style
    {"id": "style", "group": "style", "leagues": ALL, "name": "Team style",
     "purpose": "How a team plays, apart from how good it is.",
     "approach": "Adjusted play-by-play rates, quality removed, factor analysis, mixture archetypes. Names by hand.",
     "data": style_data,
     "features": style_feats,
     "perf": perf_style,
     "eval": None,
     "limits": "Names are readings, not facts.",
     "trained": ("run", "style", "refit once a season"),
     "changes": [("new", "2026-11-24", ("mens",), "First release."),
                 ("new", "2026-11-25", ("womens", "nba", "wnba"), "First release.")]},

    # ------------------------------------------------------------- betting lines
    {"id": "edge", "group": "market", "leagues": ALL, "name": "Edge model",
     "purpose": "How much of our gap from the line shows up in results. Picks the simulated bets.",
     "approach": edge_approach,
     "data": edge_data,
     "features": "Our margin minus the closing spread.",
     "perf": perf_edge,
     "eval": eval_edge,
     "limits": limits_edge,
     "inputs": ["blend"],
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
