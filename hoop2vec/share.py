"""Link previews: page summaries and 1200x630 share images built from the day's data.

Crawlers (iMessage, Slack, X, Facebook, LinkedIn, Discord) read static <meta> tags and never run the app, so every
publish rewrites them. site.py puts the summary in the description and Open Graph / Twitter tags. This module gathers
the words and numbers for the pictures they point to, and cards.py draws them: docs/<league>/share.png (the top five
and their title odds), docs/share.png (No. 1 in all four leagues), and docs/<league>/team/<slug>/share.png for every
team (its Power, every game so far and to come, and a few more numbers). Each picture says when its data was updated.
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
from functools import lru_cache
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
    top = [{**t, "mid": "" if t.get("p") is None else cards.percent(t["p"]), "note": words if t["team"] == champion else ""} for t in S["top"]]
    return cards.league(_wordmark(), _logo, name=NAMES[league], at=f"Updated {S['at']}", top=top, mid="Title" if any(t["mid"] for t in top) else "")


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
    where = [t.get("location") if ctx["pro"] else "", f"{t.get('wins', 0)}–{t.get('losses', 0)}", conf]
    place = lambda k: cards.ordinal(int(t[k])) if t.get(k) else ""  # noqa: E731
    stats = [("Offense", cards.tenth(t.get("eff_o")), place("eff_o_rank")), ("Defense", cards.tenth(t.get("eff_d")), place("eff_d_rank"))]
    odds = ctx["odds"].get(t["team"])
    if odds:
        stats.append(("Title", cards.percent(odds[0]), odds[1]))
    return cards.team(_wordmark(), _logo, t, name=t["team"], sub=", ".join(x for x in where if x), what=NAMES[league],
                      at=f"Updated {ctx['at']}", cap=f"Power, {cards.ordinal(t['rank'])} of {n}", stats=stats,
                      games=season(league, t["slug"], ctx["teams"]))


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
    # Drawing stays on this thread (fonts aren't safe to share across threads). Compressing, which takes most of the
    # time, runs on the other cores while the next picture is drawn.
    from concurrent.futures import ThreadPoolExecutor
    jobs = {}
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 1)) as ex:
        for t in teams:
            try:
                jobs[t["slug"]] = ex.submit(_encode, team_card(league, t, ctx))
            except Exception as e:  # one odd team shouldn't cost the rest their pictures
                print(f"  team picture {league}/{t['slug']}: {e!r}")
    out = {}
    for slug, job in jobs.items():
        try:
            out[slug] = _write(job.result(), SITE_ROOT / league / "team" / slug / "share.png")
        except Exception as e:
            print(f"  team picture {league}/{slug}: {e!r}")
    return out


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
        S["home"]["v"] = _save(home_card(S), SITE_ROOT / "share.png")
        render_icons(SITE_ROOT / "assets")
    except Exception as e:  # missing Pillow or fonts: keep the text metadata, skip the images
        print(f"  share images skipped: {e!r}")
    return S
