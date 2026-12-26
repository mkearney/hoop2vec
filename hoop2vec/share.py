"""Link previews: page summaries and 1200x630 share images built from the day's data.

Crawlers (iMessage, Slack, X, Facebook, LinkedIn, Discord) read static <meta> tags and never run the app, so every
publish rewrites them: site.py puts the summary in the description and Open Graph / Twitter tags, and this module
draws the cards they point to: docs/<league>/share.png (the league, the title favorite or champion, and the top five
with bars for Power), docs/share.png (all four leagues), and docs/<league>/team/<slug>/share.png for every team (its
numbers, their ranks, title odds, and rank by day). Each card shows when its data was updated. The page's image URL
ends in ?v= and a hash of the image's bytes, so the URL changes exactly when the picture does, and apps that cache
previews by image URL fetch the new one.

Fonts are bundled (hoop2vec/fonts: Inter, and JetBrains Mono for the logo; SIL OFL) so local runs and CI draw the
same image. Team logos are downloaded once into data/logos (the Pages workflow keeps that folder in its cache); a team
whose logo can't be fetched gets its initials in a circle of its color.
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
from .brand import BRAND
from .config import ROOT, SITE_ROOT

SITE_URL = os.environ.get("HOOP2VEC_SITE_URL", "https://hoop2vec.net").rstrip("/")
W, H = 1200, 630
FONTS = Path(__file__).resolve().parent / "fonts"
C = {"bg": "#f6f6f4", "surface": "#fcfcfb", "line": "#e3e2de", "text": "#111111", "text2": "#52514e",
     "text3": "#8e8d86", "accent": "#2a78d6", "hot": "#eb6834"}
NAMES = {"mens": ("Men's", "college basketball"), "womens": ("Women's", "college basketball"),
         "nba": ("NBA", "power ratings"), "wnba": ("WNBA", "power ratings")}
FULL = {"mens": "Men's college basketball", "womens": "Women's college basketball", "nba": "NBA", "wnba": "WNBA"}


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


def _date(updated: str | None) -> dt.date | None:
    return et_date(updated)


def _iso(updated: str | None) -> str | None:
    """'2026-11-25 17:27 UTC' -> '2026-11-25T17:27:00Z' (the data's own update time, for structured data)."""
    try:
        return dt.datetime.strptime(str(updated).replace(" UTC", ""), "%Y-%m-%d %H:%M").strftime("%Y-%m-%dT%H:%M:00Z")
    except ValueError:
        return None


def _pct(p: float) -> str:
    return "<1%" if p < 0.005 else f"{round(100 * p)}%"


def summary(league: str) -> dict:
    """The day's facts for a league page: top teams, the headline line, the meta description."""
    r = _load(league, "ratings.json")
    out = {"league": league, "top": [], "headline": None, "updated": None, "stamp": None}
    if not r or not r.get("teams"):
        out["desc"] = _desc(league, None)
        return out
    d = _date(r.get("updated"))
    out["updated"] = f"{d:%b} {d.day}, {d.year}" if d else None
    out["stamp"] = f"{d:%Y%m%d}" if d else None
    out["iso"] = _iso(r.get("updated"))
    out["at"] = et_time(r.get("updated"))
    keys = ("rank", "team", "power", "logo", "color", "alt_color", "abbr")
    out["top"] = [{k: t.get(k) for k in keys} for t in sorted(r["teams"], key=lambda t: t["rank"])[:5]]
    no1 = out["top"][0]["team"]
    by_name = {t["team"]: t for t in r["teams"]}
    lead = lambda name, **kw: {**{k: by_name.get(name, {}).get(k) for k in keys}, "team": name, **kw}  # noqa: E731
    fact = None
    if league in ("nba", "wnba"):
        p = _load(league, "playoffs.json")
        if p and p.get("phase") == "complete" and p.get("champion"):
            out["headline"] = f"{p['season']} champion: {p['champion']}"
            out["fav"] = lead(p["champion"], label=f"{p['season']} champion")
            fact = f"The {p['season']} season is over: the {p['champion']} won the title."
        elif p and p.get("teams"):
            fav = max(p["teams"], key=lambda t: t["p_title"])
            out["headline"] = f"Title favorite: {fav['team']}, {_pct(fav['p_title'])}"
            out["fav"] = lead(fav["team"], p=fav["p_title"], label="Title favorite")
            fact = _fact(no1, fav["team"], fav["p_title"])
    else:
        b = _load(league, "bracket.json")
        if b and b.get("advancement"):
            fav = max(b["advancement"], key=lambda a: a.get("champ") or 0)
            out["headline"] = f"Title favorite: {fav['team']}, {_pct(fav['champ'])}"
            out["fav"] = lead(fav["team"], p=fav["champ"], label="Title favorite")
            fact = _fact(no1, fav["team"], fav["champ"])
    if not out["headline"]:
        out["headline"] = f"No. 1 today: {no1}"
        fact = f"No. 1 today: {no1}."
    out["desc"] = _desc(league, fact)
    return out


def _fact(no1: str, fav: str, p: float) -> str:
    if fav == no1:
        return f"No. 1 today and the title favorite: {no1} ({_pct(p)})."
    return f"No. 1 today: {no1}. Title favorite: {fav} ({_pct(p)})."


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
    out["home"] = {"desc": _desc("home", None),
                   "stamp": max((s["stamp"] for s in out.values() if s.get("stamp")), default=None),
                   "iso": max((s["iso"] for s in out.values() if s.get("iso")), default=None)}
    newest = max((s for s in out.values() if s.get("iso")), key=lambda s: s["iso"], default={})
    out["home"]["at"] = newest.get("at")
    return out


# ------------------------------------------------------------------ drawing
# One look for every card: the page's off-white background, the logo top left, the update time top right, the
# address bottom left, and a thin band of brand color along the bottom edge. Text is big enough to read in a phone's
# preview (about 500 pixels wide, so 24 pixels here end up around 10). Everything stays at least M pixels from the
# edges, since some apps crop the card a little or show only its middle.
M = 64
BAND = 10
LOGO_Y, LOGO_H = 51, 45     # the logo sits at (M, LOGO_Y), its brackets LOGO_H tall
LOGO_CACHE = ROOT / "data" / "logos"


@lru_cache(maxsize=None)
def _font(weight: str, size: int):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(str(FONTS / f"Inter-{weight}.otf"), size)
    except OSError:
        return ImageFont.load_default(size)


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _lum(h: str) -> float:
    """Relative luminance (WCAG), 0 for black to 1 for white."""
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    r, g, b = (f(c / 255) for c in _rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _mix(a: str, b: str, t: float) -> str:
    """a blended toward b by t (0 = a, 1 = b)."""
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(_rgb(a), _rgb(b)))


def team_color(t: dict) -> str:
    """The team's color, or its second color, whichever reads on the light background (about a 3:1 contrast at
    least). Dark gray if neither does."""
    for k in ("color", "alt_color"):
        c = str(t.get(k) or "")
        if len(c) == 6 and all(x in "0123456789abcdefABCDEF" for x in c) and _lum(c) < 0.3:
            return "#" + c.lower()
    return C["text2"]


def _fit(d, text: str, font, width: float) -> str:
    if d.textlength(text, font=font) <= width:
        return text
    while text and d.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def _sized(d, text: str, weight: str, size: int, width: float, smallest: int):
    """The largest font from size down to smallest that fits text in width (None if even the smallest doesn't)."""
    for s in range(size, smallest - 1, -2):
        if d.textlength(text, font=_font(weight, s)) <= width:
            return _font(weight, s)
    return None


def _signed(v: float, digits: int = 1) -> str:
    x = round(v, digits)
    return f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x):.{digits}f}"


def _logo_file(url: str) -> Path:
    return LOGO_CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".png")


def fetch_logos(urls) -> None:
    """Download any team logos missing from the cache, several at a time. Failures are skipped (the card draws the
    team's initials instead)."""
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


def _team_mark(img, d, t: dict, cx: float, cy: float, size: int):
    """The team's logo centred on (cx, cy), or its initials in a circle of its color."""
    lg = _logo(t.get("logo"), size)
    if lg is not None:
        img.alpha_composite(lg, (round(cx - lg.width / 2), round(cy - lg.height / 2)))
        return
    r = size * 0.46
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=team_color(t))
    ab = (t.get("abbr") or "".join(w[0] for w in str(t.get("team", "?")).split()[:3])).upper()[:4]
    f = _sized(d, ab, "ExtraBold", round(size * 0.42), 1.5 * r, 8) or _font("ExtraBold", 8)
    d.text((cx, cy), ab, font=f, fill="#ffffff", anchor="mm")


@lru_cache(maxsize=4)
def _brand_layer(height: int):
    from PIL import Image
    from .brand import LOGO_W, MARK_EM, draw_logo
    layer = Image.new("RGBA", (round(height * LOGO_W / MARK_EM) + 8, height + 8), (0, 0, 0, 0))
    draw_logo(layer, 0, 0, height, ink=C["text"])
    return layer


def _canvas(at: str | None, url_path: str):
    """A blank card: background, logo, update time, address and the brand band. Returns (image, draw)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), C["bg"])
    d = ImageDraw.Draw(img)
    img.alpha_composite(_brand_layer(LOGO_H), (M, LOGO_Y))
    if at:
        f = _font("Medium", 24)
        text = f"Updated {at}"
        x = W - M - d.textlength(text, font=f)
        d.ellipse((x - 26, 73 - 6, x - 14, 73 + 6), fill=BRAND)
        d.text((W - M, 73), text, font=f, fill=C["text2"], anchor="rm")
    d.text((M, H - BAND - 46), SITE_URL.split("://", 1)[-1] + url_path, font=_font("Medium", 24), fill=C["text3"],
           anchor="ls")
    d.rectangle((0, H - BAND, W, H), fill=BRAND)
    return img, d


def _encode(img) -> bytes:
    """The card as PNG bytes. 256 colors, no dithering: it looks the same here and the file is about a third the
    size. The logo's ball is small, so six more copies of it sit below the card while the colors are picked. Without
    them its edges, and the 2's, pick up a stray tint."""
    from PIL import Image
    tall = Image.new("RGB", (W, H + LOGO_H), C["bg"])
    tall.paste(img.convert("RGB"), (0, 0))
    x, y = cards.LOGO if NEW_LOOK else (M, LOGO_Y)
    ball = tall.crop((x + LOGO_H // 4, y, x + LOGO_H // 4 + LOGO_H, y + LOGO_H))   # between the brackets
    for i in range(6):
        tall.paste(ball, (i * LOGO_H, H))
    buf = io.BytesIO()
    tall.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).crop((0, 0, W, H)).save(
        buf, "PNG", compress_level=9)
    return buf.getvalue()


def _write(data: bytes, path: Path) -> str:
    """Write a card and return a short hash of its bytes (the version in the page's image URL)."""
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


def _top_panel(img, d, top: list, box: tuple, rows: int = 5, title: str = "TOP 5 TODAY"):
    """A card of the top teams: rank, logo, name, a bar for Power, and the number."""
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=28, fill=C["surface"], outline=C["line"], width=2)
    pad = 34
    d.text((x0 + pad, y0 + 50), title, font=_font("SemiBold", 21), fill=C["text3"], anchor="ls")
    d.text((x1 - pad, y0 + 50), "POWER", font=_font("SemiBold", 21), fill=C["text3"], anchor="rs")
    top = top[:rows]
    hi = max([t["power"] for t in top if t.get("power") is not None] + [1e-9])
    row_h = (y1 - y0 - 76) / max(rows, 1)
    logo = min(52, round(row_h * 0.62))
    name_f = _font("SemiBold", 31 if row_h > 80 else 27)
    val_f = _font("SemiBold", 29 if row_h > 80 else 25)
    for i, t in enumerate(top):
        top_y = y0 + 70 + i * row_h
        cy = top_y + row_h / 2 - 6
        if i:
            d.line((x0 + pad, top_y, x1 - pad, top_y), fill=C["line"], width=2)
        d.text((x0 + pad + 10, cy), str(t["rank"]), font=_font("SemiBold", 26), fill=C["text3"], anchor="mm")
        _team_mark(img, d, t, x0 + pad + 30 + logo / 2 + 14, cy + 4, logo)
        nx = x0 + pad + 30 + logo + 34
        val = _signed(t["power"]) if t.get("power") is not None else ""
        vw = d.textlength("+00.0", font=val_f)
        d.text((nx, cy - 4), _fit(d, t["team"], name_f, x1 - pad - vw - 24 - nx), font=name_f, fill=C["text"],
               anchor="ls")
        d.text((x1 - pad, cy + 6), val, font=val_f, fill=C["text"], anchor="rm")
        if t.get("power") is not None and t["power"] > 0:
            bw = (x1 - pad - vw - 28 - nx) * t["power"] / hi
            d.rounded_rectangle((nx, cy + 10, nx + max(bw, 10), cy + 20), radius=5, fill=team_color(t))


def _pct_big(p: float) -> str:
    return "<1%" if p < 0.005 else f"{round(100 * p)}%"


def render_league(league: str, S: dict, path: Path) -> str:
    img, d = _canvas(S.get("at"), f"/{league}")
    big, small = NAMES[league]
    d.text((M - 4, 236), big, font=_font("ExtraBold", 112), fill=C["text"], anchor="ls")
    f = _sized(d, small, "SemiBold", 34, 520, 26) or _font("SemiBold", 26)
    d.text((M, 290), _fit(d, small, f, 520), font=f, fill=C["text2"], anchor="ls")
    fav = S.get("fav")
    lead = fav or (S.get("top") or [None])[0]
    if lead:                                    # the title favorite and their odds (or the champion, or No. 1)
        label = fav["label"] if fav else "No. 1 today"
        d.text((M, 392), label.upper(), font=_font("SemiBold", 21), fill=C["text3"], anchor="ls")
        _team_mark(img, d, lead, M + 34, 446, 68)
        num = _pct_big(fav["p"]) if fav and fav.get("p") is not None else ""
        nf = _font("ExtraBold", 56)
        nw = d.textlength(num, font=nf) if num else 0
        room = 560 - (M + 88) - nw - 22
        tf = _sized(d, lead["team"], "ExtraBold", 56, room, 34) or _font("ExtraBold", 34)
        name = _fit(d, lead["team"], tf, room)
        d.text((M + 88, 466), name, font=tf, fill=C["text"], anchor="ls")
        if num:
            d.text((M + 88 + d.textlength(name, font=tf) + 20, 466), num, font=nf, fill=BRAND, anchor="ls")
    _top_panel(img, d, S.get("top", []), (630, 124, W - M, 544))
    return _save(img, path)


def render_home(S: dict, path: Path) -> str:
    img, d = _canvas(S["home"].get("at"), "")
    d.text((M - 3, 182), "Basketball ratings and forecasts", font=_font("ExtraBold", 58), fill=C["text"], anchor="ls")
    d.text((M, 226), "Men's and women's college, the NBA, and the WNBA, updated as games finish",
           font=_font("Medium", 27), fill=C["text2"], anchor="ls")
    gap = 20
    cw = (W - 2 * M - 3 * gap) / 4
    y0, y1 = 256, 524
    for k, lg in enumerate(("mens", "womens", "nba", "wnba")):
        x = M + k * (cw + gap)
        d.rounded_rectangle((x, y0, x + cw, y1), radius=24, fill=C["surface"], outline=C["line"], width=2)
        d.text((x + 24, y0 + 52), NAMES[lg][0], font=_font("ExtraBold", 38), fill=C["text"], anchor="ls")
        d.text((x + 24, y0 + 84), ("COLLEGE" if lg in ("mens", "womens") else "PRO") + " · TOP 3",
               font=_font("SemiBold", 18), fill=C["text3"], anchor="ls")
        for i, t in enumerate(S.get(lg, {}).get("top", [])[:3]):
            cy = y0 + 132 + i * 50
            if i:
                d.line((x + 24, cy - 25, x + cw - 24, cy - 25), fill=C["line"], width=2)
            _team_mark(img, d, t, x + 24 + 17, cy, 34)
            f = _sized(d, t["team"], "SemiBold", 23, cw - 92, 19) or _font("SemiBold", 19)
            d.text((x + 72, cy), _fit(d, t["team"], f, cw - 92), font=f, fill=C["text"], anchor="lm")
    return _save(img, path)


def render_team(league: str, t: dict, ctx: dict):
    """A team's card (the image, not yet saved): logo, name, rank and record, four numbers with their ranks, and rank
    by day."""
    img, d = _canvas(ctx.get("at"), f"/{league}/team/{t['slug']}")
    col = team_color(t)
    tile = (M, 128, M + 340, 468)
    d.rounded_rectangle(tile, radius=32, fill=_mix(col, C["bg"], 0.88))
    _team_mark(img, d, t, (tile[0] + tile[2]) / 2, (tile[1] + tile[3]) / 2, 236)
    x, right = 452, W - M
    name = t["team"]
    f = _sized(d, name, "ExtraBold", 72, right - x, 40) or _font("ExtraBold", 40)
    d.text((x - 3, 192), _fit(d, name, f, right - x), font=f, fill=C["text"], anchor="ls")
    bits = [f"#{t['rank']} in {ctx['where']}", f"{t.get('wins', 0)}-{t.get('losses', 0)}"]
    if ctx["conf"](t.get("conf")):
        bits.append(ctx["conf"](t.get("conf")))
    d.text((x, 240), _fit(d, " · ".join(bits), _font("SemiBold", 30), right - x), font=_font("SemiBold", 30),
           fill=C["text2"], anchor="ls")
    rk = lambda k: f"#{int(t[k])} of {ctx['n']}" if t.get(k) else None  # noqa: E731
    stats = [("POWER", _signed(t["power"]) if t.get("power") is not None else "–", f"#{t['rank']} of {ctx['n']}"),
             ("OFFENSE", f"{t['eff_o']:.1f}" if t.get("eff_o") is not None else "–", rk("eff_o_rank")),
             ("DEFENSE", f"{t['eff_d']:.1f}" if t.get("eff_d") is not None else "–", rk("eff_d_rank"))]
    odds = ctx["odds"].get(t["team"])
    if odds:
        stats.append(("TITLE ODDS", _pct_big(odds[0]), odds[1]))
    gap = 16
    tw = (right - x - gap * (len(stats) - 1)) / len(stats)
    for i, (lab, val, sub) in enumerate(stats):
        tx = x + i * (tw + gap)
        d.rounded_rectangle((tx, 272, tx + tw, 392), radius=20, fill=C["surface"], outline=C["line"], width=2)
        d.text((tx + 20, 304), lab, font=_font("SemiBold", 18), fill=C["text3"], anchor="ls")
        d.text((tx + 18, 352), val, font=_sized(d, val, "ExtraBold", 44, tw - 36, 28) or _font("ExtraBold", 28),
               fill=col if lab == "POWER" else C["text"], anchor="ls")
        if sub:
            d.text((tx + 20, 378), _fit(d, sub, _font("Medium", 18), tw - 36), font=_font("Medium", 18),
                   fill=C["text3"], anchor="ls")
    ranks = ctx["history"].get(t["team"]) or []
    dates = ctx["dates"][-len(ranks):] if ranks else []
    pts = [(i, r) for i, r in enumerate(ranks) if r is not None]
    if len(pts) >= 3 and dates:
        span = f"{_md(dates[0])} to {_md(dates[-1])}"
        _spark(d, pts, (x, 420, right, 540), col, "RANK BY DAY", span, lambda v: f"#{v}", invert=True)
    return img


def _md(iso: str) -> str:
    try:
        x = dt.date.fromisoformat(iso)
        return f"{x:%b} {x.day}"
    except ValueError:
        return iso


def _spark(d, pts: list, box: tuple, col: str, title: str, span: str, fmt, invert: bool = False):
    """A small line chart scaled to its own range, with a dot on the latest point. ``invert`` puts low values on top
    (ranks). Otherwise a faint dashed line marks 0 (an average team) when it's in range. The first and last values
    are labeled, written by ``fmt``."""
    x0, y0, x1, y1 = box
    d.text((x0, y0 + 14), title, font=_font("SemiBold", 18), fill=C["text3"], anchor="ls")
    d.text((x1, y0 + 14), span, font=_font("Medium", 18), fill=C["text3"], anchor="rs")
    top, bot = y0 + 40, y1 - 8
    vals = [v for _, v in pts]
    lo, hi = min(vals), max(vals)
    pad = max((hi - lo) * 0.12, 1.0)
    lo, hi = lo - pad, hi + pad
    k0, k1 = pts[0][0], pts[-1][0]
    X = lambda k: x0 + 8 + (x1 - x0 - 16) * (k - k0) / max(k1 - k0, 1)  # noqa: E731
    def Y(v):
        f = (v - lo) / (hi - lo)
        return top + (bot - top) * f if invert else bot - (bot - top) * f
    if not invert and lo < 0 < hi:
        for xx in range(round(x0), round(x1), 14):
            d.line((xx, Y(0), xx + 6, Y(0)), fill=C["line"], width=2)
    line = [(X(k), Y(v)) for k, v in pts]
    d.line(line, fill=col, width=5, joint="curve")
    for x, y in line[:-1]:
        d.ellipse((x - 3, y - 3, x + 3, y + 3), fill=col)
    ex, ey = line[-1]
    d.ellipse((ex - 9, ey - 9, ex + 9, ey + 9), fill=col, outline=C["bg"], width=3)
    f = _font("SemiBold", 19)
    for (x, y), v, side in ((line[0], pts[0][1], "l"), (line[-1], pts[-1][1], "r")):
        up = y - top > 22                       # above the point, or below it when it's near the top
        d.text((x - 4 if side == "l" else x + 4, y - 14 if up else y + 16), fmt(v), font=f,
               fill=C["text"] if side == "r" else C["text3"], anchor=side + ("s" if up else "t"))


# ------------------------------------------------------------------ the new look's pictures
# cards.py draws these from the same numbers. They're off until the new look is on for everyone. To see them now, build
# with NEW_LOOK=1.
NEW_LOOK = os.environ.get("NEW_LOOK") == "1"
SHORT = {"nba": "NBA", "mens": "Men's college", "womens": "Women's college", "wnba": "WNBA"}


def league_card(league: str, S: dict):
    fav = S.get("fav")
    lead = fav or S["top"][0]
    odds = fav is not None and fav.get("p") is not None
    return cards.league(_brand_layer(LOGO_H), _logo, name=FULL[league], at=f"Updated {S['at']}", lead=lead,
                        label=fav["label"] if fav else "No. 1 today", top=S["top"],
                        number=_pct_big(fav["p"]) if odds else cards.signed(lead.get("power")), cap="" if odds else "Power")


def home_card(S: dict):
    return cards.home(_brand_layer(LOGO_H), _logo, title=("Basketball ratings", "and forecasts"), at=f"Updated {S['home']['at']}",
                      leagues=[(name, S[lg]["top"][0]) for lg, name in SHORT.items() if S[lg].get("top")])


def team_card(league: str, t: dict, ctx: dict):
    """A team's picture, with the words and numbers at the top of its page."""
    n = ctx["n"]
    conf = {"E": "East", "W": "West"}.get(t.get("conf"), ctx["conf"](t.get("conf")))
    where = [t.get("location") if ctx["pro"] else "", f"{t.get('wins', 0)}–{t.get('losses', 0)}", conf]
    place = lambda k: cards.ordinal(int(t[k])) if t.get(k) else ""  # noqa: E731
    stats = [("Offense", cards.tenth(t.get("eff_o")), place("eff_o_rank")), ("Defense", cards.tenth(t.get("eff_d")), place("eff_d_rank"))]
    odds = ctx["odds"].get(t["team"])
    if odds:
        stats.append(("Title", _pct_big(odds[0]), (odds[1] or "").removeprefix("Proj. ")))
    ranks = ctx["history"].get(t["team"]) or []
    pts = [(i, r) for i, r in enumerate(ranks) if r is not None]
    line = {"title": "Rank by day", "points": pts, "last": cards.ordinal(pts[-1][1]), "down": True} if len(pts) >= 3 else None
    return cards.team(_brand_layer(LOGO_H), _logo, t, name=t["team"], sub=", ".join(x for x in where if x), what=FULL[league],
                      at=f"Updated {ctx['at']}", cap=f"Power, {cards.ordinal(t['rank'])} of {n}", stats=stats, line=line)


def render_teams(league: str) -> dict[str, str]:
    """docs/<league>/team/<slug>/share.png for every team. Returns each slug's image version."""
    from .site import LEAGUES, PRO_LEAGUES, conf_name
    r = _load(league, "ratings.json") or {}
    teams = [t for t in r.get("teams") or [] if t.get("slug") and t.get("team")]
    if not teams:
        return {}
    fetch_logos(t.get("logo") for t in teams)
    hist = _load(league, "power_history.json") or {}
    odds = {}                                   # team -> (title odds, the line under them)
    if league in PRO_LEAGUES:
        p = _load(league, "playoffs.json") or {}
        if p.get("phase") != "complete":
            odds = {x["team"]: (x["p_title"], f"Proj. {x['proj_w']:.0f} wins" if x.get("proj_w") is not None else None)
                    for x in p.get("teams") or [] if x.get("p_title") is not None}
    else:
        b = _load(league, "bracket.json") or {}
        odds = {x["team"]: (x["champ"], f"Proj. {x['seed']} seed" if x.get("seed") else None)
                for x in b.get("advancement") or [] if x.get("champ") is not None}
    ctx = {"at": et_time(r.get("updated")), "n": len(teams), "history": hist.get("ranks") or {},
           "dates": hist.get("dates") or [], "odds": odds, "conf": conf_name, "pro": league in PRO_LEAGUES,
           "where": "the " + LEAGUES[league]["name"] if league in PRO_LEAGUES else "Division I"}
    # Drawing stays on this thread (fonts aren't safe to share across threads). Compressing, which takes most of the
    # time, runs on the other cores while the next card is drawn.
    from concurrent.futures import ThreadPoolExecutor
    jobs = {}
    with ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 1)) as ex:
        for t in teams:
            try:
                jobs[t["slug"]] = ex.submit(_encode, (team_card if NEW_LOOK else render_team)(league, t, ctx))
            except Exception as e:  # one odd team shouldn't cost the rest their cards
                print(f"  team card {league}/{t['slug']}: {e!r}")
    out = {}
    for slug, job in jobs.items():
        try:
            out[slug] = _write(job.result(), SITE_ROOT / league / "team" / slug / "share.png")
        except Exception as e:
            print(f"  team card {league}/{slug}: {e!r}")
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
        fetch_logos(t.get("logo") for lg in NAMES for t in S[lg].get("top", []) + [S[lg].get("fav") or {}])
        for lg in NAMES:
            if S[lg].get("top"):
                S[lg]["v"] = _save(league_card(lg, S[lg]), SITE_ROOT / lg / "share.png") if NEW_LOOK else render_league(lg, S[lg], SITE_ROOT / lg / "share.png")
        S["home"]["v"] = _save(home_card(S), SITE_ROOT / "share.png") if NEW_LOOK else render_home(S, SITE_ROOT / "share.png")
        render_icons(SITE_ROOT / "assets")
    except Exception as e:  # missing Pillow or fonts: keep the text metadata, skip the images
        print(f"  share images skipped: {e!r}")
    return S
