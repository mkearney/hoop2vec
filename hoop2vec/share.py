"""Link previews: page summaries and 1200x630 share images built from the day's data.

Crawlers (iMessage, Slack, X, Facebook, LinkedIn, Discord) read static <meta> tags and never run the app, so every
publish rewrites them. site.py puts the summary in the description and Open Graph / Twitter tags. This module gathers
the words and numbers for the pictures they point to, and cards.py draws them. Each is called share.png and sits in its
page's folder: home (No. 1 in all four leagues), a league (the top five and their title odds), its Games, Players,
Prospects, and odds pages (the next games, or the top five), every team (its Power, every game so far and to come, and a
few more numbers), the latest games, and the best players. Each picture says when its data was updated.
The page's image URL ends in ?v= and a hash of the image's bytes, so the URL changes exactly when the picture does, and
apps that cache previews by image URL fetch the new one.

Team logos are downloaded once into data/logos (the Pages workflow keeps that folder in its cache). A team whose logo
can't be fetched gets its initials instead.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
from functools import lru_cache, partial
from pathlib import Path

from zoneinfo import ZoneInfo

from . import cards
from .config import ROOT, SITE_ROOT

SITE_URL = os.environ.get("HOOP2VEC_SITE_URL", "https://hoop2vec.net").rstrip("/")
NAMES = {"mens": "Men's college basketball", "womens": "Women's college basketball", "nba": "NBA", "wnba": "WNBA"}


# ------------------------------------------------------------------ summaries (text)
def _load(league: str, name: str):
    f = SITE_ROOT / league / "data" / name
    try:
        return json.loads(f.read_text())
    except Exception:
        return None


ET = ZoneInfo("America/Detroit")


def _utc(updated) -> dt.datetime | None:
    """'2026-12-02 01:10 UTC' (how the data stores update times) -> an aware datetime."""
    try:
        return dt.datetime.strptime(str(updated).replace(" UTC", ""), "%Y-%m-%d %H:%M").replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def et_time(updated) -> str:
    """'2026-12-02 01:10 UTC' -> 'Dec 1, 8:10 PM ET'. The sites show times in Eastern time (Detroit)."""
    t = _utc(updated)
    if t is None:
        return str(updated or "")
    t = t.astimezone(ET)
    return f"{t:%b} {t.day}, {t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'} ET"


def et_date(updated) -> dt.date | None:
    """The Eastern-time calendar date of an update time."""
    t = _utc(updated)
    if t is not None:
        return t.astimezone(ET).date()
    try:
        return dt.date.fromisoformat(str(updated)[:10])
    except ValueError:
        return None


def _iso(updated: str | None) -> str | None:
    """'2026-11-25 17:27 UTC' -> '2026-11-25T17:27:00Z' (the data's own update time, for structured data)."""
    try:
        return dt.datetime.strptime(str(updated).replace(" UTC", ""), "%Y-%m-%d %H:%M").strftime("%Y-%m-%dT%H:%M:00Z")
    except ValueError:
        return None


def summary(league: str) -> dict:
    """The day's facts for a league page: top teams, the headline line, the meta description."""
    r = _load(league, "ratings.json")
    out = {"league": league, "top": [], "headline": None, "updated": None}
    if not r or not r.get("teams"):
        out["desc"] = _desc(league, None)
        return out
    d = et_date(r.get("updated"))
    out["updated"] = f"{d:%b} {d.day}, {d.year}" if d else None
    out["iso"] = _iso(r.get("updated"))
    out["at"] = et_time(r.get("updated"))
    keys = ("rank", "team", "power", "logo", "color", "alt_color", "abbr")
    out["top"] = [{k: t.get(k) for k in keys} for t in sorted(r["teams"], key=lambda t: t["rank"])[:5]]
    no1 = out["top"][0]["team"]
    fact, chance = None, {}                                     # team -> its chance to win the title
    if league in ("nba", "wnba"):
        p = _load(league, "playoffs.json")
        if p and p.get("phase") == "complete" and p.get("champion"):
            out["headline"] = f"{p['season']} champion: {p['champion']}"
            out["champion"] = (p["champion"], f"{p['season']} champions")
            fact = f"The {p['season']} season is over: the {p['champion']} won the title."
        elif p and p.get("teams"):
            fav = max(p["teams"], key=lambda t: t["p_title"])
            out["headline"] = f"Title favorite: {fav['team']}, {cards.percent(fav['p_title'])}"
            chance = {t["team"]: t["p_title"] for t in p["teams"]}
            fact = _fact(no1, fav["team"], fav["p_title"])
    else:
        b = _load(league, "bracket.json")
        if b and b.get("advancement"):
            fav = max(b["advancement"], key=lambda a: a.get("champ") or 0)
            out["headline"] = f"Title favorite: {fav['team']}, {cards.percent(fav['champ'])}"
            chance = {a["team"]: a.get("champ") or 0 for a in b["advancement"]}
            fact = _fact(no1, fav["team"], fav["champ"])
    if not out["headline"]:
        out["headline"] = f"No. 1 today: {no1}"
        fact = f"No. 1 today: {no1}."
    for t in out["top"]:
        t["p"] = chance.get(t["team"], 0) if chance else None
    out["desc"] = _desc(league, fact)
    return out


def _fact(no1: str, fav: str, p: float) -> str:
    if fav == no1:
        return f"No. 1 today and the title favorite: {no1} ({cards.percent(p)})."
    return f"No. 1 today: {no1}. Title favorite: {fav} ({cards.percent(p)})."


def _desc(league: str, fact: str | None) -> str:
    base = {"mens": "Men's college basketball power ratings, game forecasts, player values, NBA prospects, and 2027 "
                    "NCAA tournament odds, updated as games finish.",
            "womens": "Women's college basketball power ratings, game forecasts, player values, WNBA prospects, and "
                      "2027 NCAA tournament odds, updated as games finish.",
            "nba": "NBA power ratings, game forecasts, player values, and playoff odds, updated as games finish.",
            "wnba": "WNBA power ratings, game forecasts, player values, and playoff odds, updated as games finish.",
            "home": "Power ratings, game forecasts, and player values for men's and women's college basketball, the "
                    "NBA, and the WNBA, updated as games finish. Free, no ads."}[league]
    return f"{base} {fact}" if fact else base


def build_summaries() -> dict:
    out = {lg: summary(lg) for lg in NAMES}
    newest = max((s for s in out.values() if s.get("iso")), key=lambda s: s["iso"], default={})
    out["home"] = {"desc": _desc("home", None), "iso": newest.get("iso"), "at": newest.get("at")}
    return out


# ------------------------------------------------------------------ pictures
# cards.py draws them. This is what it needs from the site: the logos, the words, and the numbers.
LOGO_H = 45                                     # how tall the brackets of the site's logo are
LOGO_CACHE = ROOT / "data" / "logos"


def _logo_file(url: str) -> Path:
    return LOGO_CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".png")


def fetch_logos(urls) -> None:
    """Download any team logos missing from the cache, several at a time. Failures are skipped: the picture has the
    team's initials instead."""
    from concurrent.futures import ThreadPoolExecutor
    need = sorted({u for u in urls if u and not _logo_file(u).exists()})
    if not need:
        return
    LOGO_CACHE.mkdir(parents=True, exist_ok=True)

    def one(u):                                 # the standard library, since the Pages job installs only Pillow
        import urllib.request
        from .config import USER_AGENT
        for _ in range(2):
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": USER_AGENT}),
                                            timeout=20) as r:
                    _logo_file(u).write_bytes(r.read())
                return
            except Exception:
                pass
    with ThreadPoolExecutor(12) as ex:
        list(ex.map(one, need))


@lru_cache(maxsize=2048)
def _logo(url: str | None, size: int):
    """A team logo scaled to fit a size x size box, from the on-disk cache (fetched if missing); None if unavailable."""
    if not url:
        return None
    from PIL import Image
    try:
        fetch_logos([url])
        im = Image.open(io.BytesIO(_logo_file(url).read_bytes())).convert("RGBA")
        box = im.getbbox()                     # trim transparent margins so every logo fills its box the same way
        if box:
            im = im.crop(box)
        im.thumbnail((size, size), Image.LANCZOS)
        return im
    except Exception:
        return None


@lru_cache(maxsize=1)
def _wordmark():
    """The site's logo, for the top of every picture."""
    from PIL import Image
    from .brand import LOGO_W, MARK_EM, draw_logo
    layer = Image.new("RGBA", (round(LOGO_H * LOGO_W / MARK_EM) + 8, LOGO_H + 8), (0, 0, 0, 0))
    draw_logo(layer, 0, 0, LOGO_H)
    return layer


def _encode(img) -> bytes:
    """The picture as PNG bytes. 256 colors, no dithering: it looks the same here and the file is about a third the
    size. The logo's ball is small, so six more copies of it sit below the picture while the colors are picked. Without
    them its edges, and the 2's, pick up a stray tint."""
    from PIL import Image
    w, h = img.size
    tall = Image.new("RGB", (w, h + LOGO_H), "#ffffff")
    tall.paste(img.convert("RGB"), (0, 0))
    x, y = cards.LOGO
    ball = tall.crop((x + LOGO_H // 4, y, x + LOGO_H // 4 + LOGO_H, y + LOGO_H))   # between the brackets
    for i in range(6):
        tall.paste(ball, (i * LOGO_H, h))
    buf = io.BytesIO()
    tall.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).crop((0, 0, w, h)).save(
        buf, "PNG", compress_level=9)
    return buf.getvalue()


def _write(data: bytes, path: Path) -> str:
    """Write a picture and return a short hash of its bytes (the version in the page's image URL)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return hashlib.sha1(data).hexdigest()[:10]


def _save(img, path: Path) -> str:
    return _write(_encode(img), path)


def version(path: Path) -> str | None:
    """The short hash of an image on disk, or None if it isn't there."""
    try:
        return hashlib.sha1(path.read_bytes()).hexdigest()[:10]
    except OSError:
        return None


SHORT = {"nba": "NBA", "mens": "Men's college", "womens": "Women's college", "wnba": "WNBA"}


def league_card(league: str, S: dict):
    champion, words = S.get("champion") or (None, "")
    top = [{"t": t, "last": cards.signed(t.get("power")), "mid": "" if t.get("p") is None else cards.percent(t["p"]),
            "note": words if t["team"] == champion else ""} for t in S["top"]]
    return cards.ranking(_wordmark(), _logo, title=f"{NAMES[league]} top 5", at=f"Updated {S['at']}", word="Power", mid="Title" if any(x["mid"] for x in top) else "", top=top)


def home_card(S: dict):
    return cards.home(_wordmark(), _logo, title="Basketball ratings and forecasts", at=f"Updated {S['home']['at']}",
                      leagues=[(name, S[lg]["top"][:1]) for lg, name in SHORT.items() if S[lg].get("top")])


def season(league: str, slug: str, teams: dict) -> list[dict]:
    """A team's games for its picture: who against, whether it's over, and the margin, or the one we expect."""
    d = _load(league, f"teams/{slug}.json") or {}
    return [{"t": teams.get(g["opp"]), "name": g["opp"], "done": g["played"], "v": g["pts"] - g["opp_pts"] if g["played"] else g.get("margin")}
            for g in d.get("schedule") or []]


def team_card(league: str, t: dict, ctx: dict):
    """A team's picture, with the words, numbers, and season at the top of its page."""
    n = ctx["n"]
    conf = {"E": "East", "W": "West"}.get(t.get("conf"), ctx["conf"](t.get("conf")))
    where = [t.get("location") if ctx["pro"] else "", record(t), conf]
    place = lambda k: cards.ordinal(int(t[k])) if t.get(k) else ""  # noqa: E731
    stats = [("Offense", cards.tenth(t.get("eff_o")), place("eff_o_rank")), ("Defense", cards.tenth(t.get("eff_d")), place("eff_d_rank"))]
    odds = ctx["odds"].get(t["team"])
    if odds:
        stats.append(("Title", cards.percent(odds[0]), odds[1]))
    return cards.team(_wordmark(), _logo, t, name=t["team"], sub=", ".join(x for x in where if x), what=NAMES[league],
                      at=f"Updated {ctx['at']}", cap=f"Power, {cards.ordinal(t['rank'])} of {n}", stats=stats,
                      games=season(league, t["slug"], ctx["teams"]))


def draw_all(folder: Path, cards_: dict) -> dict[str, str]:
    """Draws folder/<name>/share.png for each name: a function that returns its picture. Returns each one's version.
    Drawing stays on this thread (fonts aren't safe to share across threads). Compressing, which takes most of the time,
    runs on the other cores while the next picture is drawn."""
    from concurrent.futures import ThreadPoolExecutor
    jobs, out = {}, {}
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 1)) as ex:
        for name, draw in cards_.items():
            try:
                jobs[name] = ex.submit(_encode, draw())
            except Exception as e:  # one odd team shouldn't cost the rest their pictures
                print(f"  picture {folder.name}/{name}: {e!r}")
    for name, job in jobs.items():
        try:
            out[name] = _write(job.result(), folder / name / "share.png")
        except Exception as e:
            print(f"  picture {folder.name}/{name}: {e!r}")
    return out


def render_teams(league: str) -> dict[str, str]:
    """docs/<league>/team/<slug>/share.png for every team. Returns each slug's image version."""
    from .site import PRO_LEAGUES, conf_name
    r = _load(league, "ratings.json") or {}
    teams = [t for t in r.get("teams") or [] if t.get("slug") and t.get("team")]
    if not teams:
        return {}
    fetch_logos(t.get("logo") for t in teams)
    odds = {}                                   # team -> (title odds, the line under them)
    if league in PRO_LEAGUES:
        p = _load(league, "playoffs.json") or {}
        if p.get("phase") != "complete":
            odds = {x["team"]: (x["p_title"], f"{x['proj_w']:.0f} wins" if x.get("proj_w") is not None else "")
                    for x in p.get("teams") or [] if x.get("p_title") is not None}
    else:
        b = _load(league, "bracket.json") or {}
        odds = {x["team"]: (x["champ"], f"{x['seed']} seed" if x.get("seed") else "")
                for x in b.get("advancement") or [] if x.get("champ") is not None}
    ctx = {"at": et_time(r.get("updated")), "n": len(teams), "teams": {t["team"]: t for t in teams}, "odds": odds,
           "conf": conf_name, "pro": league in PRO_LEAGUES}
    return draw_all(SITE_ROOT / league / "team", {t["slug"]: partial(team_card, league, t, ctx) for t in teams})


# ------------------------------------------------------------------ what this site's data calls things
def record(t: dict) -> str:
    return f"{t.get('wins', 0)}–{t.get('losses', 0)}"


def games(league: str) -> tuple[list[dict], list[dict]]:
    """The games to come and the ones that are over: {"id", "start", "a": the visitors, "b": the home team, "neutral",
    "margin": how much we have the home team winning by, "p": its chance, "score": both teams', or nothing yet}."""
    def one(g: dict, done: bool) -> dict:
        flip = (g.get("loc") or 0) > 0                          # team_a is the home team
        m, p, pts = g.get("pred_margin" if done else "margin"), g.get("p_a"), [g.get("pts_a"), g.get("pts_b")]
        return {"id": str(g.get("id") or g.get("eid") or ""), "start": g.get("start"), "neutral": g.get("loc") == 0,
                "a": g["team_b" if flip else "team_a"], "b": g["team_a" if flip else "team_b"],
                "margin": None if m is None else m if flip else -m, "p": None if p is None else p if flip else 1 - p,
                "score": (pts[::-1] if flip else pts) if done and None not in pts else None}
    d = _load(league, "games.json") or {}
    return [one(g, False) for g in d.get("upcoming") or []], [one(g, True) for g in d.get("recent") or []]


ROLE = {"Scoring PG": "scoring point guard", "Pure PG": "pure point guard", "Combo G": "combo guard", "Wing G": "wing guard", "Wing F": "wing forward", "Stretch 4": "stretch four",
        "PF/C": "big", "PG": "point guard", "SG": "shooting guard", "G": "guard", "SF": "small forward", "PF": "power forward", "F": "forward", "C": "center"}   # DOES in player.js
FACTS = [("Points", "ppg", 1), ("Rebounds", "rpg", 1), ("Assists", "apg", 1), ("True shooting", "ts", 1), ("Value", "value", 1), ("WPA", "wpa", 2)]
MOST = {"nba": 200, "wnba": 100, "mens": 150, "womens": 100}    # how many players in each league get a picture


def best_players(league: str) -> list[dict]:
    """The best players by Impact, with the numbers at the top of their pages. Ranks are among everyone who plays 15 minutes
    a game, as they are there."""
    every = [p for p in (_load(league, "players.json") or {}).get("players") or [] if p.get("impact") is not None]
    pool = [p for p in every if (p.get("mpg") or 0) >= 15]
    nums = {k: sorted((p[k] for p in pool if p.get(k) is not None), reverse=True) for _, k, _ in FACTS}
    out = []
    for p in sorted((p for p in pool if p.get("impact_rank")), key=lambda p: p["impact_rank"])[:MOST[league]]:
        stats = [(word, cards.signed(p[k], d) if k in ("value", "wpa") else f"{p[k]:.{d}f}" + ("%" if k == "ts" else ""), cards.ordinal(1 + nums[k].index(p[k])))
                 for word, k, d in FACTS if p.get(k) is not None]
        role = ROLE.get(p.get("role")) or ROLE.get(p.get("pos")) or ""
        out.append({"id": str(p["pid"]), "name": p["name"], "team": p["team"], "sub": ", ".join(x for x in (p["team"], role) if x), "big": cards.signed(p["impact"]),
                    "cap": f"Impact, {cards.ordinal(int(p['impact_rank']))} of {len(every):,}", "stats": stats})
    return out


def view_cards(league: str, S: dict) -> dict:
    """The pictures for a league's own pages: {view: (a function that draws it, what it shows)}. The rest use the league's."""
    from .site import PRO_LEAGUES
    r = _load(league, "ratings.json") or {}
    teams, at, out = {t["team"]: t for t in r.get("teams") or []}, f"Updated {S['at']}", {}
    top = partial(cards.ranking, _wordmark(), _logo, at=at)
    out["games"] = (partial(slate_card, league, S, teams), "the next games, with our spreads")
    players = sorted((p for p in (_load(league, "players.json") or {}).get("players") or [] if p.get("impact_rank")), key=lambda p: p["impact_rank"])[:5]
    if players:
        out["players"] = (partial(top, title=f"{NAMES[league]} players", word="Impact", mid="Points", top=[
            _top_player(p, teams, cards.signed(p["impact"]), "" if p.get("ppg") is None else f"{p['ppg']:.1f}") for p in players]), "the top five by Impact: " + ", ".join(p["name"] for p in players))
    if league in PRO_LEAGUES:
        p = _load(league, "playoffs.json") or {}
        fav = sorted(p.get("teams") or [], key=lambda t: -(t.get("p_title") or 0))[:5]
        if fav and p.get("phase") != "complete":
            out["playoffs"] = (partial(top, title=f"{NAMES[league]} title odds", word="Title", mid="Playoffs", top=[
                {"t": _team(teams, t["team"]), "last": cards.percent(t["p_title"]), "mid": cards.percent(t.get("p_playoffs") or 0)} for t in fav]), "the five title favorites: " + ", ".join(t["team"] for t in fav))
        return out
    fav = sorted((_load(league, "bracket.json") or {}).get("advancement") or [], key=lambda t: -(t.get("champ") or 0))[:5]
    if fav:
        out["bracket"] = (partial(top, title=f"{NAMES[league]} title odds", word="Title", mid="Final Four", top=[
            {"t": _team(teams, t["team"]), "last": cards.percent(t.get("champ") or 0), "mid": cards.percent(t.get("f4") or 0)} for t in fav]), "the five title favorites: " + ", ".join(t["team"] for t in fav))
    d = _load(league, "prospects.json") or {}
    # each draft's own cutoffs, as on the page: the lottery, then the first round
    first, second, word = ("p14", "p30", "Lottery") if league == "mens" else ("p4", "p15", "Top 4")
    board = sorted(d.get("players") or [], key=lambda p: p["board"])[:5]
    if board:
        out["prospects"] = (partial(top, title=f"{d['draft_year']} {'NBA' if league == 'mens' else 'WNBA'} draft", word=word, mid="1st round", top=[
            _top_player(p, teams, cards.percent(p[first]), cards.percent(p[second])) for p in board]), "our top five prospects: " + ", ".join(p["name"] for p in board))
    return out


# ------------------------------------------------------------------ games
def _start(g: dict) -> dt.datetime | None:
    """When a game starts, in Eastern time."""
    try:
        return dt.datetime.fromisoformat(str(g["start"]).replace("Z", "+00:00")).astimezone(ET)
    except ValueError:
        return None


def et_day(g: dict) -> str:
    return f"{_start(g):%b} {_start(g).day}"


def _clock(t: dt.datetime) -> str:
    return f"{t.hour % 12 or 12}:{t:%M} {'AM' if t.hour < 12 else 'PM'}"


def slate_card(league: str, S: dict, teams: dict):
    """The Games page: the five best games of the next day that has any, by how high the two teams rank. A day with fewer
    than five takes in the days after it."""
    far = max((t["rank"] for t in teams.values()), default=0) + 1
    rank = lambda name: (teams.get(name) or {}).get("rank") or far  # noqa: E731
    days = {}
    for g in games(league)[0]:
        if g["margin"] is not None and _start(g):
            days.setdefault(_start(g).date(), []).append(g)
    picked, used = [], []
    for day in sorted(days):
        if len(picked) >= 5:
            break
        used.append(day)
        picked += sorted(days[day], key=lambda g: rank(g["a"]) + rank(g["b"]))[:5 - len(picked)]
    if not picked:
        return None
    one, rows = len(used) == 1, []
    for g in sorted(picked, key=_start):
        a, b, t = _team(teams, g["a"]), _team(teams, g["b"]), _start(g)
        best = b if g["margin"] > 0 else a
        rows.append({"when": _clock(t) if one else f"{t:%b} {t.day}", "a": a, "b": b, "at": "" if g["neutral"] else "@", "pick": best.get("abbr") or best["team"], "by": abs(g["margin"])})
    title = f"{NAMES[league]} games" + (f", {used[0]:%b} {used[0].day}" if one else "")
    return cards.slate(_wordmark(), _logo, title=title, at=f"Updated {S['at']}, times are Eastern" if one else f"Updated {S['at']}", games=rows)


def _team(teams: dict, name: str) -> dict:
    return teams.get(name) or {"team": name}


def recent_games(league: str) -> list[dict]:
    """The games that get a page of their own: the last three days' and the next day and a half's. People share a game while it's on
    or just after, and there are too many to draw them all."""
    now = dt.datetime.now(ET)
    ahead, done = games(league)
    return [g for g in done + ahead if g["id"] and _start(g) and now - dt.timedelta(days=3) < _start(g) < now + dt.timedelta(hours=36)]


def game_card(league: str, g: dict, teams: dict, at: str):
    t, done, sides = _start(g), g["score"] is not None, []
    for i, name in enumerate((g["a"], g["b"])):
        x = _team(teams, name)
        up = (g["score"][i] > g["score"][1 - i]) if done else g["margin"] is not None and (g["margin"] > 0) == bool(i) and abs(g["margin"]) >= 0.05
        n = f"{g['score'][i]:.0f}" if done else f"−{abs(g['margin']):.1f}" if up else ""
        sub = ", ".join(w for w in (cards.ordinal(x["rank"]) if x.get("rank") else "", record(x) if x.get("rank") else "") if w)
        sides.append({"t": x, "sub": sub, "p": None if g["p"] is None else g["p"] if i else 1 - g["p"], "n": n, "best": up})
    return cards.game(_wordmark(), _logo, what=f"{NAMES[league]}, {t:%b} {t.day}" + ("" if done else f", {_clock(t)} ET"), at=f"Updated {at}", sides=sides, done=done)


def render_games(league: str) -> list[tuple[dict, str | None]]:
    """docs/<league>/game/<id>/share.png for the latest games. Returns the games, each with its picture's version."""
    r, xs = _load(league, "ratings.json") or {}, recent_games(league)
    teams = {t["team"]: t for t in r.get("teams") or []}
    v = draw_all(SITE_ROOT / league / "game", {g["id"]: partial(game_card, league, g, teams, et_time(r.get("updated"))) for g in xs})
    return [(g, v.get(g["id"])) for g in xs]


# ------------------------------------------------------------------ players
def _top_player(p: dict, teams: dict, last: str, mid: str = "") -> dict:
    """A player's row in a list."""
    t = _team(teams, p["team"])
    return {"t": t, "name": p["name"], "note": t.get("abbr") or p["team"], "last": last, "mid": mid}


def render_players(league: str) -> list[tuple[dict, str | None]]:
    """docs/<league>/player/<team>/<id>/share.png for the best players. Returns the players, each with its picture's
    version and what the picture says."""
    r, xs = _load(league, "ratings.json") or {}, best_players(league)
    teams = {t["team"]: t for t in r.get("teams") or []}
    at = f"Updated {et_time(r.get('updated'))}"
    xs = [x for x in xs if (teams.get(x["team"]) or {}).get("slug")]
    v = draw_all(SITE_ROOT / league / "player", {f"{teams[x['team']]['slug']}/{x['id']}": partial(
        cards.player, _wordmark(), _logo, teams[x["team"]], name=x["name"], sub=x["sub"], what=NAMES[league], at=at, cap=x["cap"], big=x["big"], stats=x["stats"]) for x in xs})
    return [({**x, "slug": teams[x["team"]]["slug"]}, v.get(f"{teams[x['team']]['slug']}/{x['id']}")) for x in xs]


def render_icons(out_dir: Path):
    """PNG icons for the platforms that ignore SVG favicons (iOS home screen, Safari, older browsers), drawn by
    brand.icons. They are committed, so this only draws them when one is missing: delete them to redraw."""
    from .brand import ICONS, icons
    if not all((out_dir / name).exists() for name in ICONS):
        out_dir.mkdir(parents=True, exist_ok=True)
        icons(out_dir)


def build() -> dict:
    """Summaries for every page, and their share images. Never raises (link previews must not break a publish)."""
    S = build_summaries()
    try:
        fetch_logos(t.get("logo") for lg in NAMES for t in S[lg].get("top", []))
        for lg in NAMES:
            if S[lg].get("top"):
                S[lg]["v"] = _save(league_card(lg, S[lg]), SITE_ROOT / lg / "share.png")
                S[lg]["views"] = {}
                for view, (draw, says) in view_cards(lg, S[lg]).items():
                    img = draw()
                    if img is not None:
                        S[lg]["views"][view] = (_save(img, SITE_ROOT / lg / view / "share.png"), says)
        S["home"]["v"] = _save(home_card(S), SITE_ROOT / "share.png")
        render_icons(SITE_ROOT / "assets")
    except Exception as e:  # missing Pillow or fonts: keep the text metadata, skip the images
        print(f"  share images skipped: {e!r}")
    return S
