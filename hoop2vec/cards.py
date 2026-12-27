"""The 1200x630 pictures people see when a page is shared, drawn the way the pages look: the logo on white, then the
page's own list or chart. A list is plain, with the number it goes by in bold. Only a team's own picture has its color, on
its Power and its wins. Both sites share this file (scripts/share_ui.py). Each site's share.py gathers the words and
numbers and hands them over.

The type is Google Sans, from the same file the pages load. Team colors follow the rules in docs/assets/js/colors.js for a
light page. Text is big enough to read in a phone's preview, where 24 pixels here end up around 10.
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

W, H = 1200, 630
M = 56                      # the side margins
BAR = 104                   # the height of the bar on top
CUT = 0.65                  # across per 1 down, the slope of the logo's brackets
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
    """A team's Power on its color, out to the picture's right edge. Returns where it starts."""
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
    """What every picture starts with: the site's logo, what the picture is about, and when its numbers are from. Returns
    the image and its draw."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), "#ffffff")
    d = ImageDraw.Draw(img)
    img.alpha_composite(brand, LOGO)
    if at:
        write(d, (W - M, 48 if what else 62), what, font(26, BOLD), INK, "rs")
        write(d, (W - M, 80 if what else 62), at, font(24), INK3, "rs")
    return img, d


# ------------------------------------------------------------------ the pictures
MIDDLE = 960                # where the plain number in a list ends


def rows(img, d, logo, xs: list[dict], top: float) -> None:
    """A list, a line for each team. xs: {"t": team, "first": what's before its logo, "note": a few words after its name,
    "mid": a plain number, "last": the one in bold, "same": no line above it, for another team in the same league}."""
    h, small, plain = (H - 20 - top) / len(xs), font(26), font(32)
    art, lead = round(min(70, 0.72 * h)), max(_steps(x["first"], plain, 0)[-1] for x in xs) + 28
    for i, x in enumerate(xs):
        y, t, left = top + i * h, x["t"], M + lead
        mid, base = y + h / 2 + 1, round(y + h / 2 + 17)
        if not x.get("same"):
            d.line((M, round(y), W - M - 1, round(y)), fill=LINE, width=2)
        write(d, (M, base), x["first"], plain, INK2)
        mark(img, d, t, left + art / 2, mid, art, logo)
        end = W - M - write(d, (W - M, base), x["last"], font(50, BOLD, NARROW), INK, "rs", even=True) - 24
        if x.get("mid"):
            write(d, (MIDDLE, base), x["mid"], font(42, READ, NARROW), INK2, "rs", even=True)
            end = MIDDLE - 120
        left += art + 24
        note = x.get("note") or ""
        f = fitted(t["team"], end - left - (_steps(note, small, 0)[-1] + 16 if note else 0), 46, MID, -0.01)
        wide = write(d, (left, base), t["team"], f, INK, "ls", -0.01)
        if note:
            write(d, (left + wide + 16, base), note, small, INK3)


def league(brand, logo, *, name: str, at: str | None, top: list[dict], word: str = "Power", mid: str = ""):
    """A league's page: its five best teams. mid: what the plain number is. Each team can bring one (mid) and a few words
    for after its name (note)."""
    img, d = bar(brand, "", at)
    write(d, (M - 1, BAR + 40), f"{name} top 5", font(46, BOLD), INK, "ls", -0.018)
    if mid:
        write(d, (MIDDLE, BAR + 40), mid, font(26), INK3, "rs")
    write(d, (W - M, BAR + 40), word, font(26), INK3, "rs")
    rows(img, d, logo, [{"t": t, "first": str(t["rank"]), "note": t.get("note"), "mid": t.get("mid") if mid else "", "last": signed(t.get("power"))} for t in top[:5]], BAR + 62)
    return img


def home(brand, logo, *, title: str, at: str | None, leagues: list[tuple[str, list[dict]]]):
    """The home page: what the site is, and the best teams in every league."""
    img, d = bar(brand, "", at)
    write(d, (M - 3, BAR + 72), title, fitted(title, W - 2 * M, 74, BOLD, -0.022), INK, "ls", -0.022)
    rows(img, d, logo, [{"t": t, "first": "" if i else name, "same": i > 0, "last": signed(t.get("power"))} for name, teams in leagues for i, t in enumerate(teams)], BAR + 116)
    return img


def team(brand, logo, t: dict, *, name: str, sub: str, what: str, at: str | None, cap: str, stats: list[tuple[str, str, str]], games: list[dict]):
    """A team's page, as it opens: the logo, the name, and its Power, then its season with a bar for every game, and a few
    more numbers. games: see season."""
    img, d = bar(brand, what, at)
    top, art = BAR + 26, 124
    mark(img, d, t, M + art / 2, top + art / 2, art, logo)
    left = M + art + 32
    end = slab(img, d, top + 36, top + 124, signed(t.get("power")), one_color(t), 62)
    room = min(end, W - M - write(d, (W - M, top + 18), cap, font(26), INK3, "rs")) - left - 26
    write(d, (left - 3, top + 72), name, fitted(name, room, 84, BOLD, -0.022), INK, "ls", -0.022)
    write(d, (left, top + 114), sub, fitted(sub, room, 30, READ), INK2)
    x, y = M, H - 34
    for word, number, under in stats:
        x += write(d, (x, y), word, font(26), INK3) + 12
        x += write(d, (x, y), number, font(34, BOLD, NARROW), INK) + 10
        x += write(d, (x, y), under, font(26), INK3) + 48
    season(img, d, logo, games, (M, top + art + 34, W - M, y - 58), one_color(t)[0])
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
    art = 38 if step >= 48 else 0
    hi, lo = max(8, *(g["v"] for g in games)), max(8, *(-g["v"] for g in games))
    top, bottom = y0 + 26, y1 - 26 - (art + 14 if art else 0)  # room for a name past the longest bar each way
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
    f = font(25, BOLD, NARROW)
    for v, i in [x for x in done[:1] if x[0] < 0] + [x for x in done[-1:] if x[0] > 0]:    # the worst loss and the best win
        words = f"{(games[i].get('t') or {}).get('abbr') or games[i]['name']} {'+' if v > 0 else '−'}{abs(v):.0f}"
        w = _steps(words, f, 0)[-1]
        write(d, (min(max(x0 + (i + 0.5) * step, x0 + w / 2), x1 - w / 2), zero - v * k + (-8 if v > 0 else 26)), words, f, INK, "ms")


def signed(v) -> str:
    if v is None:
        return ""
    x = round(v, 1)
    return f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x):.1f}"


def tenth(v) -> str:
    return "–" if v is None else f"{'−' if round(v, 1) < 0 else ''}{abs(v):.1f}"


def percent(p: float) -> str:
    """A chance, the way the pages write one (pct in util.js): only a sure thing is 0%, and nothing is 100%."""
    return ">99%" if p > 0.99 else "<1%" if 0 < p < 0.01 else f"{100 * p:.0f}%"


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
