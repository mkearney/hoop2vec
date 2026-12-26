"""The 1200x630 pictures people see when a page is shared, drawn the way the pages look: a white bar with the logo,
then color edge to edge, cut on the logo's slope. Both sites share this file (scripts/share_ui.py). Each site's share.py
gathers the words and numbers and hands them over.

The type is Archivo, from the same file the pages load. Team colors follow the rules in docs/assets/next/colors.js for a
light page. Text is big enough to read in a phone's preview, where 24 pixels here end up around 10.
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

W, H = 1200, 630
M = 56                      # the side margins
BAR = 104                   # the white bar's height
CUT = 0.65                  # across per 1 down, the slope of the logo's brackets
LOGO = (M, 29)              # where the site's logo goes in the bar
INK, INK2, INK3, LINE = "#0b0c0e", "#545b65", "#6a727c", "#e5e7ea"
FONT = Path(__file__).resolve().parents[1] / "docs/assets/fonts/archivo.woff2"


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


def two_colors(t: dict) -> tuple[str, str, str, str]:
    """A team's own two colors side by side, each with the color of the words on it."""
    m, a = _ok(t.get("color")), _ok(t.get("alt_color"))
    return (*_fill(_fit(_rgb(m or a or "6b6a65"), 1.15)[0]), *_fill(_fit(_rgb(a if m and a and a != m else "808080"), 1.15)[0]))


# ------------------------------------------------------------------ type and shapes
@lru_cache(maxsize=None)
def font(size: int, weight: int = 440, width: int = 100):
    """Archivo at a weight (100 to 900) and a width (62 to 125 percent)."""
    from PIL import ImageFont
    try:
        f = ImageFont.truetype(str(FONT), size)
        f.set_variation_by_axes([weight, width])
        return f
    except OSError:
        return ImageFont.load_default(size)


def _steps(text: str, f, track: float) -> list[float]:
    """Where each letter starts, and where the last one ends. track: letter spacing, as a share of the size. Spaces get a
    little more room than the font gives them, since these are read small."""
    out, x = [0.0], 0.0
    for a, b in zip(text, text[1:]):
        x += f.getlength(a + b) - f.getlength(b) + (track + (0.05 if a == " " else 0)) * f.size
        out.append(x)
    return [*out, x + f.getlength(text[-1:])]


def write(d, xy, text: str, f, fill: str, anchor: str = "ls", track: float = 0.0) -> float:
    """Text with letter spacing, which Pillow doesn't have. Returns its width."""
    text = text.replace("'", "’")
    at = _steps(text, f, track)
    x = xy[0] - (at[-1] if anchor[0] == "r" else at[-1] / 2 if anchor[0] == "m" else 0)
    for ch, dx in zip(text, at):
        d.text((x + dx, xy[1]), ch, font=f, fill=fill, anchor="l" + anchor[1])
    return at[-1]


def fitted(text: str, room: float, size: int, weight: int, width: int, narrowest: int = 62, track: float = 0.0):
    """A font whose letters get narrower, and then smaller, until the text fits."""
    for w in range(width, narrowest - 1, -3):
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


def slab(img, d, top: float, bottom: float, g: float, text: str, colors: tuple[str, str], size: int, pad: int = 40) -> float:
    """The one number in a row that gets the team's color, out to the picture's right edge. Its length is the number, g,
    from 0 to 1. Returns where it starts."""
    f, y, h = font(size, 730, 76), round(top), round(bottom) - round(top)
    w = round(pad + _steps(text, f, 0)[-1] + 8 + CUT * h + 46 * min(max(g, 0), 1))
    shape(img, (W - w, y, w, h), ((h * CUT, 0), (w, 0), (w, h), (0, h)), colors[0])
    write(d, (W - pad, y + h / 2 + 0.355 * size), text, f, colors[1], "rs")
    return W - w


def sticker(img, logo, cx: float, cy: float, edge: int = 3) -> None:
    """A logo on color: cut out with a thin white edge."""
    from PIL import Image, ImageFilter
    pad = edge + 2
    big = Image.new("RGBA", (logo.width + 2 * pad, logo.height + 2 * pad), (0, 0, 0, 0))
    big.paste(logo, (pad, pad))
    a = big.getchannel("A")
    under = a.filter(ImageFilter.MaxFilter(2 * edge + 1)).filter(ImageFilter.GaussianBlur(0.8))
    white = Image.new("RGBA", big.size, (255, 255, 255, 0))
    white.putalpha(under)
    white.alpha_composite(big)
    img.alpha_composite(white, (round(cx - big.width / 2), round(cy - big.height / 2)))


def initials(img, d, t: dict, cx: float, cy: float, size: int, fill: str) -> None:
    """What stands in for a logo that can't be fetched."""
    ab = str(t.get("abbr") or "".join(w[0] for w in str(t.get("team", "?")).split()[:3])).upper()[:4]
    write(d, (cx, cy + 0.17 * size), ab, fitted(ab, size, round(size * 0.48), 780, 100), fill, "ms")


def mark(img, d, t: dict, cx: float, cy: float, size: int, logo, on: str | None = None) -> None:
    """A team's logo: as it is on white, or with a white edge on a color. on: the color of words there."""
    im = logo(t.get("logo"), size)
    if im is None:
        initials(img, d, t, cx, cy, size, on or INK)
    elif on:
        sticker(img, im, cx, cy)
    else:
        img.alpha_composite(im, (round(cx - im.width / 2), round(cy - im.height / 2)))


def bar(brand, what: str, at: str | None):
    """The white bar every picture starts with: the site's logo, what the picture is about, and when its numbers are from.
    Returns the image and its draw."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), "#ffffff")
    d = ImageDraw.Draw(img)
    img.alpha_composite(brand, LOGO)
    if at:
        write(d, (W - M, 48 if what else 62), what, font(25, 690, 100), INK, "rs", -0.01)
        write(d, (W - M, 78 if what else 62), at, font(23, 440, 100), INK3, "rs")
    return img, d


def _slope(top_x: float, y: float) -> float:
    """Where a cut that starts at top_x, right under the bar, is by height y."""
    return top_x - CUT * (y - BAR)


# ------------------------------------------------------------------ the pictures
def league(brand, logo, *, name: str, at: str | None, lead: dict, label: str, number: str, top: list[dict], cap: str = "", word: str = "Power"):
    """A league's page: the title favorite on its own color, and the top five beside it. cap: what the big number is, when
    label doesn't say."""
    img, d = bar(brand, name, at)
    X = 716                                                     # where the cut starts
    fill, on = two_colors(lead)[:2]
    shape(img, (0, BAR, X, H - BAR), ((0, 0), (X, 0), (_slope(X, H), H - BAR), (0, H - BAR)), fill)
    mark(img, d, lead, M + 50, BAR + 92, 100, logo, on)
    x = M + 124
    write(d, (x, BAR + 66), label, font(28, 640, 100), on, "ls", -0.01)
    write(d, (x - 3, BAR + 134), lead["team"], fitted(lead["team"], _slope(X, BAR + 140) - x - 24, 70, 790, 122, 74, -0.04), on, "ls", -0.04)
    digits, sign = (number[:-1], "%") if number.endswith("%") else (number, "")
    y = H - (84 if cap else 48)
    f = fitted(number, _slope(X, y - 10) - M - 40, 252, 790, 74, 62, -0.035)
    x = M - 8 + write(d, (M - 8, y), digits, f, on, "ls", -0.035)
    if sign:
        write(d, (x + 4, y - 0.41 * f.size), sign, font(round(0.42 * f.size), 700, 74), on)
    if cap:
        write(d, (M, H - 36), cap, font(28, 640, 100), on, "ls", -0.01)
    write(d, (W - 40, BAR + 38), word, font(23, 440, 100), INK3, "rs")
    write(d, (_slope(X, BAR + 38) + 36, BAR + 38), "Top 5", font(25, 690, 100), INK, "ls", -0.01)
    top = top[:5]
    y0 = BAR + 56
    h = (H - y0) / 5
    most = max([t.get("power") or 0 for t in top] + [1e-9])
    for i, t in enumerate(top):
        y, mid = y0 + i * h, y0 + (i + 0.5) * h
        left = _slope(X, mid) + 36
        d.line((_slope(X, y) + 20, y, W, y), fill=LINE, width=2)
        end = slab(img, d, y + 1, y + h, (t.get("power") or 0) / most, signed(t.get("power")), one_color(t), 38) - 12
        write(d, (left, mid + 9), str(t["rank"]), font(26, 560, 76), INK3)
        mark(img, d, t, left + 54, mid, 50, logo)
        write(d, (left + 92, mid + 11), t["team"], fitted(t["team"], end - left - 92, 32, 660, 100, 62, -0.012), INK, "ls", -0.012)
    return img


def home(brand, logo, *, title: tuple[str, str], at: str | None, leagues: list[tuple[str, dict]]):
    """The home page: what the site is, and the best team in every league."""
    img, d = bar(brand, "", at)
    for i, line in enumerate(title):
        write(d, (M - 5, BAR + 86 + 88 * i), line, font(92, 790, 122), INK, "ls", -0.042)
    y0 = BAR + 224
    h, n, gap = H - y0, len(leagues), 6
    step = (W + CUT * h) / n                                    # each panel is as wide as the next, corners aside
    size, big, small, ys = (118, 36, 24, (88, 206, 244)) if n > 2 else (150, 52, 28, (100, 232, 274))
    for i, (name, t) in enumerate(leagues):
        fill, on = two_colors(t)[:2]
        lo = lambda y, i=i: i * step + gap - CUT * y if i else 0  # noqa: E731
        hi = lambda y, i=i: (i + 1) * step - CUT * y if i < n - 1 else W  # noqa: E731
        shape(img, (0, y0, W, h), ((lo(0), 0), (hi(0), 0), (hi(h), h), (lo(h), h)), fill)
        mid = lambda y: (lo(y) + hi(y)) / 2  # noqa: E731
        room = lambda y: hi(y) - lo(y) - 44  # noqa: E731
        mark(img, d, t, mid(ys[0]), y0 + ys[0], size, logo, on)
        write(d, (mid(ys[1] - 12), y0 + ys[1]), t["team"], fitted(t["team"], room(ys[1]), big, 780, 116, 70, -0.03), on, "ms", -0.03)
        write(d, (mid(ys[2] - 8), y0 + ys[2]), f"{name} No. 1", fitted(f"{name} No. 1", room(ys[2]), small, 540, 100), on, "ms")
    return img


def team(brand, logo, t: dict, *, name: str, sub: str, what: str, at: str | None, cap: str, stats: list[tuple[str, str, str]], line: dict | None):
    """A team's page: its name, its Power, and its logo on its own two colors, then a few more numbers and its season so
    far. line: {"title", "span", "points": [(place, value)], "ends": (first, last), "down": low numbers go on top}."""
    img, d = bar(brand, what, at)
    a, on, b, _ = two_colors(t)
    h, X = 356, 940
    shape(img, (0, BAR, W, h), ((0, 0), (W, 0), (W, h), (0, h)), a)
    shape(img, (0, BAR, W, h), ((X, 0), (W, 0), (W, h), (X - CUT * h, h)), b)
    im = logo(t.get("logo"), 250)
    if im is not None:
        sticker(img, im, 958, BAR + h / 2, 4)
    room = 958 - 125 - 24 - M
    write(d, (M - 5, BAR + 98), name, fitted(name, room, 92, 790, 122, 74, -0.042), on, "ls", -0.042)
    write(d, (M, BAR + 142), sub, fitted(sub, room, 29, 560, 100), on)
    write(d, (M - 6, BAR + h - 66), signed(t.get("power")), font(176, 790, 74), on, "ls", -0.04)
    write(d, (M, BAR + h - 24), cap, font(26, 600, 100), on)
    y = BAR + h
    for i, (word, number, under) in enumerate(stats):
        x = M + i * 178
        write(d, (x, y + 46), word, font(23, 440, 100), INK3)
        write(d, (x - 2, y + 104), number, font(56, 710, 76), INK, "ls", -0.01)
        write(d, (x, y + 138), under, font(23, 440, 100), INK2)
    if line:
        season(d, img, line, (M + len(stats) * 178 + 30, y + 26, W - M, H - 30), one_color(t)[0])
    return img


def season(d, img, line: dict, box: tuple, color: str) -> None:
    """A team's season as one line, with its latest number at the end."""
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = box
    write(d, (x0, y0 + 20), line["title"], font(23, 440, 100), INK3)
    pts = line["points"]
    vals = [v for _, v in pts]
    lo, hi = min(vals), max(vals)
    room = max((hi - lo) * 0.12, 0.5)
    lo, hi = lo - room, hi + room
    last = line["last"]
    end = x1 - _steps(last, font(38, 730, 76), 0)[-1] - 18
    top, bottom = y0 + 46, y1 - 6
    k0, k1 = pts[0][0], pts[-1][0]
    X = lambda k: x0 + (end - x0) * (k - k0) / max(k1 - k0, 1)  # noqa: E731
    def Y(v):
        f = (v - lo) / (hi - lo)
        return top + (bottom - top) * (f if line.get("down") else 1 - f)
    # drawn at four times the size, so the line is smooth
    w, h = round(x1 - x0) + 20, round(y1 - y0) + 20
    m = Image.new("L", (4 * w, 4 * h), 0)
    md = ImageDraw.Draw(m)
    path = [(4 * (X(k) - x0 + 10), 4 * (Y(v) - y0 + 10)) for k, v in pts]
    md.line(path, fill=255, width=20, joint="curve")
    for px, py in (path[0], path[-1]):
        r = 10 if (px, py) == path[0] else 30
        md.ellipse((px - r, py - r, px + r, py + r), fill=255)
    img.paste(color, (round(x0) - 10, round(y0) - 10), m.resize((w, h), Image.BOX))
    write(d, (x1, min(max(Y(vals[-1]) + 13, y0 + 34), y1)), last, font(38, 730, 76), INK, "rs")


def signed(v) -> str:
    if v is None:
        return ""
    x = round(v, 1)
    return f"{'+' if x > 0 else '−' if x < 0 else ''}{abs(x):.1f}"


def tenth(v) -> str:
    return "–" if v is None else f"{'−' if round(v, 1) < 0 else ''}{abs(v):.1f}"


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
