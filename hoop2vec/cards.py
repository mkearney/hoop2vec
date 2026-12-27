"""The 1200x630 pictures people see when a page is shared, drawn the way the pages look: the logo on white, then the
page's own list or chart. A list is plain, with the number it goes by in bold. Only a team's own picture has its color, on
its Power and its wins. Both sites share this file (scripts/share_ui.py). Each site's share.py gathers the words and
numbers and hands them over.

The type is Google Sans, from the same file the pages load. Team colors follow the rules in docs/assets/js/colors.js for a
light page.

Most people see these about 350 pixels wide, so 24 pixels here end up around 7. What matters is 40 or more, and labels are
30. X also covers the bottom left of a picture with the page's title, so nothing below FLOOR matters: only the time of the
update goes there.
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

W, H = 1200, 630
M = 56                      # the side margins
BAR = 104                   # the height of the bar on top
CUT = 0.65                  # across per 1 down, the slope of the logo's brackets
FLOOR = 540                 # where a picture's content ends. X puts the page's title over what's below
LOGO = (M, 29)              # where the site's logo goes in the bar
INK, INK2, INK3, LINE, LOST = "#0b0c0e", "#545b65", "#6a727c", "#e5e7ea", "#a3a9b2"
FONT = Path(__file__).resolve().parents[1] / "docs/assets/fonts/google-sans.woff2"


# ------------------------------------------------------------------ team colors, as in colors.js
def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def _ok(h) -> str | None:
    h = str(h or "").lstrip("#").lower()
    return h if len(h) == 6 and all(x in "0123456789abcdef" for x in h) else None


def _rgb(h: str) -> list[float]:
    return [_lin(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4)]


def _cbrt(x: float) -> float:
    return math.copysign(abs(x) ** (1 / 3), x)


def _lab(rgb) -> list[float]:
    r, g, b = rgb
    x = _cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = _cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = _cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return [0.2104542553 * x + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * x - 2.428592205 * m + 0.4505937099 * s,
            0.0259040371 * x + 0.7827717662 * m - 0.808675766 * s]


def _unlab(lab) -> list[float]:
    L, a, b = lab
    x, m, s = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, (L - 0.0894841775 * a - 1.291485548 * b) ** 3
    return [4.0767416621 * x - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * x + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * x - 0.7034186147 * m + 1.707614701 * s]


def _lum(rgb) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _white(rgb) -> float:
    """The contrast between a color and white."""
    return 1.05 / (_lum(rgb) + 0.05)


def _at(lab, L: float) -> list[float]:
    k = 1.0
    while True:
        rgb = _unlab([L, lab[1] * k, lab[2] * k])
        if k < 0.01 or all(-1e-4 < v < 1.0001 for v in rgb):
            return rgb
        k *= 0.92


def _fit(rgb, least: float) -> tuple[list[float], float]:
    """The closest color with at least this contrast against white, and how far its lightness moved."""
    if _white(rgb) >= least:
        return rgb, 0.0
    lab = _lab(rgb)
    lo, hi = lab[0], 0.0
    for _ in range(24):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if _white(_at(lab, mid)) >= least else (mid, hi)
    return _at(lab, hi), abs(hi - lab[0])


def _fill(rgb) -> tuple[str, str]:
    """A color with words on it: the color, a little darker if that lets the words be white, and the words' color."""
    w = _white(rgb)
    if w < 4.5:
        _, x, y = _lab(rgb)
        gold = 33 < math.degrees(math.atan2(y, x)) < 115 and math.hypot(x, y) > 0.1
        if w >= 3.9 or (w >= 3 and not gold):
            rgb = _fit(rgb, 4.62)[0]
        else:
            return _hex(rgb), "#101113"
    return _hex(rgb), "#ffffff"


def _hex(rgb) -> str:
    return "#" + "".join(f"{math.floor(_gam(min(1, max(0, v))) * 255 + 0.5):02x}" for v in rgb)


def one_color(t: dict) -> tuple[str, str]:
    """A team's color for a slab, and the color of the words on it."""
    best, first = None, _ok(t.get("color"))
    for i, h in enumerate(dict.fromkeys(x for x in (first, _ok(t.get("alt_color"))) if x)):
        rgb, moved = _fit(_rgb(h), 1.6)
        lab = _lab(_rgb(h))
        bland = (2 if lab[0] > 0.85 else 0.35) if math.hypot(lab[1], lab[2]) < 0.04 else 0
        cost = 2 * moved + (0.6 if i else 0) + bland
        if best is None or cost < best[0]:
            best = (cost, rgb)
    return _fill(best[1] if best else _rgb("6b6a65"))


# ------------------------------------------------------------------ type and shapes
READ, MID, BOLD, NARROW = 410, 560, 660, 80     # the weights, and the width of numbers, as in style.css


@lru_cache(maxsize=None)
def font(size: int, weight: int = READ, width: int = 100):
    """Google Sans at a weight (400 to 700) and a width (40 to 100 percent)."""
    from PIL import ImageFont
    try:
        f = ImageFont.truetype(str(FONT), size)
        f.set_variation_by_axes([width, weight])
        return f
    except OSError:
        return ImageFont.load_default(size)


def _steps(text: str, f, track: float, even: bool = False) -> list[float]:
    """Where each letter starts, and where the last one ends. track: letter spacing, as a share of the size. even: every
    digit takes the same room, so that numbers line up in a column."""
    slot, out, x = max(f.getlength(c) for c in "0123456789") if even else 0, [], 0.0
    for a, b in zip(text, [*text[1:], ""]):
        w = f.getlength(a)
        if even and a.isdigit():
            out.append(x + (slot - w) / 2)
            x += slot
        else:
            out.append(x)
            x += (f.getlength(a + b) - f.getlength(b) if b and not even else w) + (track * f.size if b else 0)
    return [*out, x]


def write(d, xy, text: str, f, fill: str, anchor: str = "ls", track: float = 0.0, even: bool = False) -> float:
    """Text with letter spacing, which Pillow doesn't have. Returns its width."""
    text = text.replace("'", "’")
    at = _steps(text, f, track, even)
    x = xy[0] - (at[-1] if anchor[0] == "r" else at[-1] / 2 if anchor[0] == "m" else 0)
    for ch, dx in zip(text, at):
        d.text((x + dx, xy[1]), ch, font=f, fill=fill, anchor="l" + anchor[1])
    return at[-1]


def fitted(text: str, room: float, size: int, weight: int, track: float = 0.0, narrowest: int = 50):
    """A font whose letters get narrower, and then smaller, until the text fits."""
    for w in range(100, narrowest - 1, -2):
        if _steps(text, font(size, weight, w), track)[-1] <= room:
            return font(size, weight, w)
    while size > 12 and _steps(text, font(size, weight, narrowest), track)[-1] > room:
        size -= 2
    return font(size, weight, narrowest)


@lru_cache(maxsize=64)
def _mask(points: tuple, w: int, h: int):
    """A polygon's shape with smooth edges, drawn at four times the size."""
    from PIL import Image, ImageDraw
    m = Image.new("L", (4 * w, 4 * h), 0)
    ImageDraw.Draw(m).polygon([(4 * x, 4 * y) for x, y in points], fill=255)
    return m.resize((w, h), Image.BOX)


def shape(img, box: tuple, points, fill: str) -> None:
    """Fills a polygon. box: the part of the picture it's in (x, y, w, h). points: inside that box."""
    x, y, w, h = box
    img.paste(fill, (x, y), _mask(tuple(points), w, h))


def slab(img, d, top: float, bottom: float, text: str, colors: tuple[str, str], size: int) -> float:
    """A number on a team's color, out to the picture's right edge. Returns where it starts."""
    f, y, h = font(size, BOLD, NARROW), round(top), round(bottom) - round(top)
    w = round(M + _steps(text, f, 0)[-1] + 26 + CUT * h)
    shape(img, (W - w, y, w, h), ((h * CUT, 0), (w, 0), (w, h), (0, h)), colors[0])
    write(d, (W - M, y + h / 2 + 0.358 * size), text, f, colors[1], "rs")
    return W - w


def mark(img, d, t: dict, cx: float, cy: float, size: int, logo, fill: str = INK) -> None:
    """A team's logo, or its initials when the logo can't be fetched."""
    im = logo(t.get("logo"), size)
    if im is not None:
        img.alpha_composite(im, (round(cx - im.width / 2), round(cy - im.height / 2)))
        return
    ab = str(t.get("abbr") or "".join(w[0] for w in str(t.get("team", "?")).split()[:3])).upper()[:4]
    write(d, (cx, cy + 0.17 * size), ab, fitted(ab, size, round(size * 0.48), BOLD), fill, "ms")


def bar(brand, what: str, at: str | None):
    """What every picture starts with: the site's logo, what the picture is about, and, at the bottom, when its numbers are
    from. Returns the image and its draw."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), "#ffffff")
    d = ImageDraw.Draw(img)
    img.alpha_composite(brand, LOGO)
    room = W - 2 * M - brand.width - 40
    write(d, (W - M, 66), what, fitted(what, room, 42, BOLD, -0.012), INK, "rs", -0.012)
    if at:
        write(d, (M, H - 30), at, font(24), INK3)
    return img, d


# ------------------------------------------------------------------ the pictures
MIDDLE = 950                # where the plain number in a list ends, unless the bold ones need the room


def heads(d, y: float, *names: tuple[float, str]) -> None:
    """The names of the columns, each ending where its numbers do."""
    for x, name in names:
        write(d, (x, y), name, font(28), INK3, "rs")


def rows(img, d, logo, xs: list[dict], top: float, middle: float = MIDDLE) -> None:
    """A list, a line for each team. xs: {"t": team, "first": what's before its logo, "name": what to call it, if not the
    team's name, "note": a few words after that, "mid": a plain number, "last": the one in bold, "same": no line above it,
    for another team in the same league}."""
    h, small, plain = min(110, (FLOOR - top) / len(xs)), font(28), font(34)
    art, lead = round(min(70, 0.76 * h)), max(_steps(x["first"], plain, 0)[-1] for x in xs) + 28
    for i, x in enumerate(xs):
        y, t, left = top + i * h, x["t"], M + lead
        mid, base = y + h / 2 + 1, round(y + h / 2 + 18)
        if not x.get("same"):
            d.line((M, round(y), W - M - 1, round(y)), fill=LINE, width=2)
        write(d, (M, base), x["first"], plain, INK2)
        mark(img, d, t, left + art / 2, mid, art, logo)
        end = W - M - write(d, (W - M, base), x["last"], font(54, BOLD, NARROW), INK, "rs", even=True) - 24
        if x.get("mid"):
            wide = write(d, (middle, base), x["mid"], font(46, READ, NARROW), INK2, "rs", even=True)
            end = middle - max(wide, 92) - 24
        left += art + 24
        name, note = x.get("name") or t["team"], x.get("note") or ""
        f = fitted(name, end - left - (_steps(note, small, 0)[-1] + 16 if note else 0), 50, MID, -0.01)
        wide = write(d, (left, base), name, f, INK, "ls", -0.01)
        if note:
            write(d, (left + wide + 16, base), note, small, INK3)


def ranking(brand, logo, *, title: str, at: str | None, top: list[dict], word: str, mid: str = ""):
    """The top five of anything, best first: teams, players, prospects, or a title's favorites. word: what the number in bold is.
    mid: what the plain one is. top: see rows."""
    img, d = bar(brand, title, at)
    middle = min(MIDDLE, W - M - 44 - max(_steps(x["last"], font(54, BOLD, NARROW), 0, True)[-1] for x in top))
    heads(d, BAR + 28, (W - M, word), *([(middle, mid)] if mid else []))
    rows(img, d, logo, [{"first": str(i), **x, "mid": x.get("mid") if mid else ""} for i, x in enumerate(top, 1)], BAR + 44, middle)
    return img


def home(brand, logo, *, title: str, at: str | None, leagues: list[tuple[str, list[dict]]]):
    """The home page: what the site is, and the best teams in every league."""
    img, d = bar(brand, "", at)
    write(d, (M - 3, BAR + 62), title, fitted(title, W - 2 * M, 74, BOLD, -0.022), INK, "ls", -0.022)
    rows(img, d, logo, [{"t": t, "first": "" if i else name, "same": i > 0, "last": signed(t.get("power"))} for name, teams in leagues for i, t in enumerate(teams)], BAR + 96)
    return img


def slate(brand, logo, *, title: str, at: str | None, games: list[dict]):
    """The next games, a line each: when, who, and our spread. games: {"when", "a": the visitors, "b": the home team,
    "at": "@", or nothing at a neutral site, "pick": the favorite's initials, "by": how many points it's favored by}."""
    img, d = bar(brand, title, at)
    heads(d, BAR + 28, (W - M, "Our spread"))
    top, small, bold = BAR + 44, font(30), font(48, BOLD, NARROW)
    h = min(110, (FLOOR - top) / len(games))
    art, lead = round(min(58, 0.7 * h)), max(_steps(g["when"], small, 0)[-1] for g in games) + 26
    said = [f"{g['pick']} −{g['by']:.1f}" if g["by"] >= 0.05 else "Even" for g in games]
    end = W - M - max(_steps(x, bold, 0)[-1] for x in said) - 30
    half = (end - M - lead) / 2
    for i, (g, words) in enumerate(zip(games, said)):
        y = top + i * h
        base = round(y + h / 2 + 17)
        d.line((M, round(y), W - M - 1, round(y)), fill=LINE, width=2)
        write(d, (M, base), g["when"], small, INK2)
        for k, t in enumerate((g["a"], g["b"])):
            x = M + lead + k * half + (12 if k else 0)
            if k and g["at"]:
                write(d, (x - 16, base - 2), g["at"], font(26), INK3, "ms")
            x += 6 * k
            mark(img, d, t, x + art / 2, y + h / 2 + 1, art, logo)
            write(d, (x + art + 14, base), t["team"], fitted(t["team"], half - art - 60, 44, MID, -0.01), INK, "ls", -0.01)
        write(d, (W - M, base), words, bold, INK, "rs")
    return img


def game(brand, logo, *, what: str, at: str | None, sides: list[dict], done: bool):
    """One game, the visitors first: each team's chance to win, and our spread before the game or the score after it. The
    favorite's spread, or the winner's score, is on its color. sides: {"t": team, "sub": its rank and record, "p": its
    chance before the game, "n": the spread, if it's the favorite, or its score, "best": whether n goes on its color}."""
    img, d = bar(brand, what, at)
    number = font(72, BOLD, NARROW)
    middle = min(MIDDLE - 40, W - M - 26 - CUT * 96 - 24 - max(_steps(x["n"], number, 0)[-1] for x in sides))    # clear of the color
    heads(d, BAR + 28, (W - M, "Final" if done else "Our spread"), (middle, "We had" if done else "To win"))
    top, h, art = BAR + 44, (FLOOR - BAR - 44) / 2, 148
    for i, x in enumerate(sides):
        y, t, dim = top + i * h, x["t"], done and not x["best"]
        mid, left = y + h / 2, M + art + 32
        d.line((M, round(y), W - M - 1, round(y)), fill=LINE, width=2)
        mark(img, d, t, M + art / 2, mid, art, logo)
        if x["best"] and x["n"]:
            slab(img, d, mid - 48, mid + 48, x["n"], one_color(t), 72)
        elif x["n"]:
            write(d, (W - M, mid + 26), x["n"], font(72, MID, NARROW), INK3, "rs")
        wide = write(d, (middle, mid + 21), percent(x["p"]), font(58, READ, NARROW), INK2, "rs") if x["p"] is not None else 0
        room = middle - max(wide, 110) - left - 28
        write(d, (left - 2, mid + (12 if x["sub"] else 26)), t["team"], fitted(t["team"], room, 76, BOLD, -0.02), INK2 if dim else INK, "ls", -0.02)
        if x["sub"]:
            write(d, (left, mid + 56), x["sub"], fitted(x["sub"], room, 32, READ), INK3)
    return img


def top_of(img, d, logo, t: dict, *, name: str, sub: str, cap: str, big: str) -> int:
    """How a team's or a player's picture starts: the logo, the name, and the one number on the team's color. Returns where
    it ends."""
    top, art = BAR + 16, 136
    mark(img, d, t, M + art / 2, top + art / 2, art, logo)
    left = M + art + 32
    end = slab(img, d, top + 40, top + 136, big, one_color(t), 70)
    room = min(end, W - M - write(d, (W - M, top + 22), cap, font(30), INK3, "rs")) - left - 26
    write(d, (left - 3, top + 76), name, fitted(name, room, 88, BOLD, -0.022), INK, "ls", -0.022)
    write(d, (left, top + 129), sub, fitted(sub, room, 34, READ), INK2)
    return top + art


def team(brand, logo, t: dict, *, name: str, sub: str, what: str, at: str | None, cap: str, stats: list[tuple[str, str, str]], games: list[dict]):
    """A team's page, as it opens: the logo, the name, and its Power, then its season with a bar for every game, and a few
    more numbers. games: see season."""
    img, d = bar(brand, what, at)
    y = top_of(img, d, logo, t, name=name, sub=sub, cap=cap, big=signed(t.get("power")))
    small, bold, base = font(30), font(42, BOLD, NARROW), FLOOR - 8
    wide = sum(_steps(a, small, 0)[-1] + 12 + _steps(b, bold, 0)[-1] + (10 + _steps(c, small, 0)[-1] if c else 0) for a, b, c in stats)
    gap, x = min(56, (W - 2 * M - wide) / max(1, len(stats) - 1)), M
    for word, number, under in stats:
        x += write(d, (x, base), word, small, INK3) + 12
        x += write(d, (x, base), number, bold, INK)
        x += (10 + write(d, (x + 10, base), under, small, INK3) if under else 0) + gap
    season(img, d, logo, games, (M, y + 14, W - M, base - 50), one_color(t)[0])
    return img


def player(brand, logo, t: dict, *, name: str, sub: str, what: str, at: str | None, cap: str, big: str, stats: list[tuple[str, str, str]]):
    """A player's page: the team's logo, the name, and Impact, then up to six numbers, two to a line, each with its rank."""
    img, d = bar(brand, what, at)
    y = top_of(img, d, logo, t, name=name, sub=sub, cap=cap, big=big) + 34
    lines, gap = math.ceil(len(stats) / 2), 64
    h, wide = min(110, (FLOOR - y) / max(1, lines)), (W - 2 * M - gap) / 2
    for i, (word, number, place) in enumerate(stats):
        x, top = M + (i % 2) * (wide + gap), y + (i // 2) * h
        base = round(top + h / 2 + 16)
        d.line((round(x), round(top), round(x + wide), round(top)), fill=LINE, width=2)
        write(d, (x + wide, base), place, font(30), INK3, "rs")
        end = x + wide - 96
        end -= write(d, (end, base), number, font(52, BOLD, NARROW), INK, "rs", even=True) + 16
        write(d, (x, base), word, fitted(word, end - x, 34, READ), INK2)
    return img


def _pale(color: str, k: float) -> str:
    """A color mixed into white."""
    return "#" + "".join(f"{round(255 + (int(color[i:i + 2], 16) - 255) * k):02x}" for i in (1, 3, 5))


def season(img, d, logo, games: list[dict], box: tuple, color: str) -> None:
    """A bar for every game, in order: up for a win in the team's color, down for a loss in gray, as long as the margin.
    The games still to come are pale, as long as the margin we expect. games: {"t": the other team, "name", "done", "v":
    margin}. In football there's room for the other team's logo under each one."""
    games = [g for g in games if g.get("v") is not None]
    if not games:
        return
    x0, y0, x1, y1 = box
    step = min(120, (x1 - x0) / len(games))
    art = 40 if step >= 48 else 0
    hi, lo = max(8, *(g["v"] for g in games)), max(8, *(-g["v"] for g in games))
    top, bottom = y0 + 30, y1 - 30 - (art + 12 if art else 0)  # room for a name past the longest bar each way
    k = (bottom - top) / (hi + lo)
    zero, gap = round(top + hi * k), max(2, min(12, 0.22 * step))
    for i, g in enumerate(games):
        a, b, won = x0 + i * step + gap / 2, x0 + (i + 1) * step - gap / 2, g["v"] > 0
        far = round(zero - g["v"] * k) if abs(g["v"]) * k > 2 else zero + (-2 if won else 2)
        d.rectangle((round(a), min(far, zero), round(b) - 1, max(far, zero)), fill=_pale(color if won else LOST, 1 if g["done"] else 0.34))
        im = logo(g["t"].get("logo"), art) if art and g.get("t") else None
        if im is not None:
            img.alpha_composite(im, (round((a + b) / 2 - im.width / 2), round(y1 - art / 2 - im.height / 2)))
    d.line((x0, zero, x1, zero), fill=INK2, width=2)
    done = sorted((g["v"], i) for i, g in enumerate(games) if g["done"])
    f = font(30, BOLD, NARROW)
    for v, i in [x for x in done[:1] if x[0] < 0] + [x for x in done[-1:] if x[0] > 0]:    # the worst loss and the best win
        words = f"{(games[i].get('t') or {}).get('abbr') or games[i]['name']} {'+' if v > 0 else '−'}{abs(v):.0f}"
        w = _steps(words, f, 0)[-1]
        write(d, (min(max(x0 + (i + 0.5) * step, x0 + w / 2), x1 - w / 2), zero - v * k + (-8 if v > 0 else 30)), words, f, INK, "ms")


def signed(v, digits: int = 1) -> str:
    if v is None:
        return ""
    x = round(v, digits)
    return f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x):.{digits}f}"


def tenth(v) -> str:
    return "–" if v is None else f"{'−' if round(v, 1) < 0 else ''}{abs(v):.1f}"


def percent(p: float) -> str:
    """A chance, the way the pages write one (pct in util.js): only a sure thing is 0%, and nothing is 100%."""
    return ">99%" if p > 0.99 else "<1%" if 0 < p < 0.01 else f"{100 * p:.0f}%"


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
