"""The hoop2vec identity: the logo, the bracket mark, the ball, and four spot illustrations.

The logo is the bracket mark (a basketball between vector brackets, ⟨●⟩) followed by the wordmark "hoop2vec" set
in JetBrains Mono ExtraBold, with an orange 2. The brackets and the letters are SVG paths (the letters are the font's
own outlines), so they're sharp at any size, need no web font, and never shift while fonts load. The ball is a real
one: pebbled leather, black seams, lit from the upper left. It comes from the logo artwork (scripts/logo_ball.py).
The mark also stands alone (favicon, app icons, loading state, home hero), and so does the ball (the court strips, who
has the ball in a live game, our dot on Ratings Compared). The spot illustrations sit on the pages they describe:
Vector Seam (ratings), Neural Net (the matchup network), Shot Arc (game forecasts) and Latent Space (team identities).

Inline SVGs carry no colors of their own: classes map to theme tokens in style.css (``.art .f-ink`` etc.), so every
mark follows the light/dark theme. The ball looks the same in both. It's written into the page once, inside the logo,
and every other ball on the page points at it. The favicon and the PNG icons, which can't read the page's CSS, carry
their own colors.
"""
from __future__ import annotations

import base64
import math
import re
from pathlib import Path

# Light-theme brand colors. style.css holds the same values as tokens (--text, --bg, --brand) along with their
# dark-theme versions; these are for the favicon, icons and share images, which can't read it.
INK, BG, BRAND = "#0b0b0b", "#f6f6f4", "#f26a1b"
IMAGES = Path(__file__).resolve().parent / "images"    # the ball, cut from the logo artwork (scripts/logo_ball.py)
FONT = Path(__file__).resolve().parent / "fonts" / "JetBrainsMono-ExtraBold.ttf"    # the wordmark, for share images

# Default (light theme) colors written onto each shape, so the art renders correctly even before or without
# style.css. The theme classes in style.css override these attributes.
DEFAULTS = {"f-ink": ("fill", INK), "s-ink": ("stroke", INK), "f-brand": ("fill", BRAND), "s-brand": ("stroke", BRAND),
            "f-cut": ("fill", BG), "s-cut": ("stroke", BG),
            "f-blue": ("fill", "#2a78d6"), "f-soft": ("fill", "#fde3d7")}


def _paint(svg: str) -> str:
    def one(m):
        attrs = "".join(f' {a}="{v}"' for c in m.group(1).split() if c in DEFAULTS
                        for a, v in [DEFAULTS[c]] if f" {a}=" not in m.group(2))
        return f'class="{m.group(1)}"{attrs}{m.group(2)}'
    return re.sub(r'class="([^"]*)"([^>]*)', lambda m: one(m) if not m.group(1).startswith("art") else m.group(0), svg)


def _r(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".")


def _n(x: float) -> str:
    """Two decimals, trimmed: precise enough for the mark at any size it's drawn."""
    s = f"{x:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _xy(p) -> str:
    return f"{_n(p[0])} {_n(p[1])}"


# ------------------------------------------------------------------ the mark: ⟨●⟩
# Drawn on a grid 100 units tall, centred on (0, 0), and measured from the artwork. Each bracket is a solid chevron
# with flat, level ends. Its arms run 0.65 across for every unit down and are 12.45 units thick measured across. The
# outer corners are rounded more than the inner ones.
SLOPE, ARM = 0.65, 12.45
OUTER = 75.9                                   # centre to the outer point, before rounding
RADII = (5.0, 1.8, 2.2, 1.8, 5.0, 4.8)          # end (outer, inner), inner point, end (inner, outer), outer point


def _corners(pts, radii):
    """Round each corner of a polygon. Per corner: (tangent point in, tangent point out, arc centre, radius, sweep)."""
    out = []
    for i, (p, r) in enumerate(zip(pts, radii)):
        u = [(q[0] - p[0], q[1] - p[1]) for q in (pts[i - 1], pts[(i + 1) % len(pts)])]
        u = [(x / math.hypot(x, y), y / math.hypot(x, y)) for x, y in u]
        half = math.acos(max(-1.0, min(1.0, u[0][0] * u[1][0] + u[0][1] * u[1][1]))) / 2
        t, c = r / math.tan(half), r / math.sin(half)          # corner to tangent points; corner to arc centre
        bx, by = u[0][0] + u[1][0], u[0][1] + u[1][1]
        b = math.hypot(bx, by)
        out.append(((p[0] + u[0][0] * t, p[1] + u[0][1] * t), (p[0] + u[1][0] * t, p[1] + u[1][1] * t),
                    (p[0] + bx / b * c, p[1] + by / b * c), r, int(u[0][1] * u[1][0] - u[0][0] * u[1][1] > 0)))
    return out


def _chevron(side: int):
    """⟨ (side -1) or ⟩ (side 1), as rounded corners."""
    s = SLOPE * 50
    pts = [(-OUTER + s, -50), (-OUTER + ARM + s, -50), (-OUTER + ARM, 0), (-OUTER + ARM + s, 50), (-OUTER + s, 50),
           (-OUTER, 0)]
    return _corners([(-x, y) for x, y in pts] if side > 0 else pts, RADII)


def _round_path(cs) -> str:
    return ("M" + _xy(cs[-1][1]) + "".join(f"L{_xy(t1)}A{_n(r)} {_n(r)} 0 0 {sw} {_xy(t2)}" for t1, t2, _, r, sw in cs)
            + "Z")


def _round_points(cs, n: int = 12) -> list:
    """The same outline as points, for Pillow."""
    pts = []
    for t1, t2, c, r, _ in cs:
        a0, a1 = math.atan2(t1[1] - c[1], t1[0] - c[0]), math.atan2(t2[1] - c[1], t2[0] - c[0])
        da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi                    # the short way round
        pts += [(c[0] + r * math.cos(a0 + da * k / n), c[1] + r * math.sin(a0 + da * k / n)) for k in range(n + 1)]
    return pts


_LEFT, _RIGHT = _chevron(-1), _chevron(1)
BRACKETS = _round_path(_LEFT) + _round_path(_RIGHT)
HALF_W = RADII[5] - _LEFT[5][2][0]              # the rounded outer point: the mark is 2 x HALF_W wide, 100 tall
MARK_VIEWBOX = f"{_n(-HALF_W)} -50 {_n(2 * HALF_W)} 100"

BALL_R = 45.5                                  # the ball between the brackets


# ------------------------------------------------------------------ the ball
# One ball, prepared for the size it's shown at (scripts/logo_ball.py). images/ball.webp is for the icons and
# ball-home.webp for the home page. ball-site.webp has wider seams, for the logo, the court strips and the spot art: 17
# to 48 pixels across. Any smaller and the leather turns to mud, so "the dot" is a drawing of the same ball: its light
# as a gradient, and its four seams, traced from the artwork and twice as wide. All of them sit on a circle of radius
# 100 centred on (0, 0).
SEAMS = "M-101 -29C-47 6 34 32 98 37M-51 -94C-63 -41 -65 -1 -97 48M29 -100C-15 -60 -50 37 -42 95M95 -45C31 -36 -25 53 42 98"
SEAM, DOT_SEAM_W = "#14110f", 12
LEATHER = (("0", "#ff8a35"), (".33", "#f57a28"), (".5", "#e2661b"), (".66", "#c65212"), (".82", "#96400f"), ("1", "#7a3110"))


def _dot() -> str:
    """The ball as a drawing, with the gradient and the clip path it needs."""
    stops = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in LEATHER)
    return (f'<radialGradient id="h2v-lit" gradientUnits="userSpaceOnUse" cx="-40" cy="-80" r="190">{stops}'
            '</radialGradient><clipPath id="h2v-rim"><circle r="100"/></clipPath>'
            f'<g id="h2v-dot"><circle r="100" fill="url(#h2v-lit)"/><path d="{SEAMS}" clip-path="url(#h2v-rim)" '
            f'fill="none" stroke="{SEAM}" stroke-width="{DOT_SEAM_W}"/></g>')


def _picture(name: str, attrs: str) -> str:
    """One of the pictures of the ball, written into the page so it's there at first paint."""
    src = base64.b64encode((IMAGES / name).read_bytes()).decode()
    return f'<image {attrs} x="-100" y="-100" width="200" height="200" href="data:image/webp;base64,{src}"/>'


def _defs() -> str:
    """The page's one copy of the ball (as a picture and as the dot). It goes in the logo, which every page shows."""
    picture = _picture("ball-site.webp", 'id="h2v-ball"')
    return f"<defs>{picture}{_dot()}</defs>"


def _ball(cx: float = 0, cy: float = 0, r: float = BALL_R, which: str = "ball") -> str:
    """The ball inside another drawing, r units in radius and centred on (cx, cy). ``which`` is "ball" or "dot"."""
    move = f"translate({_r(cx)} {_r(cy)}) " if cx or cy else ""
    return f'<use href="#h2v-{which}" transform="{move}scale({r / 100:g})"/>'


def ball(which: str = "ball") -> str:
    """The ball alone, for inline use: "ball", or "dot" at 16 pixels or less."""
    return (f'<svg class="art {which}" viewBox="-100 -100 200 200" width="16" height="16" aria-hidden="true">'
            f'<use href="#h2v-{which}"/></svg>')


def _mark_shapes(ball: str | None = None) -> str:
    return f'<path class="f-ink" d="{BRACKETS}"/>{ball or _ball()}'


def mark(cls: str = "brand-mark", ball: str | None = None) -> str:
    """The bracket mark alone, for inline use. Its ball is the one defined in the page's logo, unless it brings one."""
    return _paint(f'<svg class="art {cls}" viewBox="{MARK_VIEWBOX}" width="{_n(0.24 * 2 * HALF_W)}" height="24" '
                  f'aria-hidden="true">{_mark_shapes(ball)}</svg>')


def hero() -> str:
    """The mark at the top of the home page, big enough to show the leather."""
    return mark("hero-mark", _picture("ball-home.webp", f'transform="scale({BALL_R / 100:g})"'))


# ------------------------------------------------------------------ the logo: ⟨●⟩ hoop2vec
# Laid out in font units (1,000 to the em). The mark is 1.3 em tall and centred on the cap height (730), 0.24 em
# before the first letter. Letters advance 0.6 em less 0.028 em of tracking.
WORD = "hoop2vec"
EM, MARK_EM, CAP_MID, GAP, ADVANCE, LAST_INK = 1000, 1300, 365, 240, 572, 552
# JetBrains Mono ExtraBold 2.304 (SIL OFL, fonts/OFL.txt): outlines in font units, y down, origin on the baseline.
GLYPHS = {
    "h": "M66 0V-730H216V-550L211-451Q224-501 263.5-530.5Q303-560 359-560Q439-560 487.5-504Q536-448 536-355V0H386V-340Q386-383 363.5-406.5Q341-430 301-430Q261-430 238.5-406.5Q216-383 216-340V0Z",
    "o": "M300 10Q227 10 173-17.5Q119-45 89.5-94.5Q60-144 60-210V-340Q60-406 89.5-455.5Q119-505 173-532.5Q227-560 300-560Q374-560 427.5-532.5Q481-505 510.5-455.5Q540-406 540-340V-210Q540-144 510.5-94.5Q481-45 427.5-17.5Q374 10 300 10ZM300-120Q344-120 367-143.5Q390-167 390-210V-340Q390-384 367-407Q344-430 300-430Q257-430 233.5-407Q210-384 210-340V-210Q210-167 233.5-143.5Q257-120 300-120Z",
    "p": "M66 180V-550H211V-450Q229-502 268-531Q307-560 362-560Q415-560 455-532.5Q495-505 517.5-457Q540-409 540-345V-205Q540-142 517.5-93.5Q495-45 455-17.5Q415 10 362 10Q308 10 269-18.5Q230-47 212-98L216 30V180ZM304-120Q345-120 367.5-143.5Q390-167 390-210V-340Q390-384 367.5-407Q345-430 304-430Q261-430 238.5-405.5Q216-381 216-335V-215Q216-169 238.5-144.5Q261-120 304-120Z",
    "2": "M65 0V-134L342-409Q384-451 384-510Q384-551 359.5-578Q335-605 295-605Q254-605 228.5-577Q203-549 203-505H53Q53-575 84.5-627.5Q116-680 171.5-710Q227-740 300-740Q371-740 424-712.5Q477-685 507-635.5Q537-586 537-521Q537-463 512-408.5Q487-354 431-301L257-135H545V0Z",
    "v": "M207 0L24-550H179L275-241Q284-213 291.5-183Q299-153 301-127Q303-153 310-183Q317-213 325-240L419-550H576L395 0Z",
    "e": "M301 10Q228 10 173.5-17.5Q119-45 89.5-94.5Q60-144 60-210V-340Q60-406 89.5-455.5Q119-505 173.5-532.5Q228-560 301-560Q374-560 427.5-532.5Q481-505 510.5-455.5Q540-406 540-340V-238H203V-210Q203-158 227.5-134Q252-110 301-110Q333-110 357-120Q381-130 385-150H532Q516-78 453-34Q390 10 301 10ZM203-340V-327L397-329V-342Q397-393 373.5-421Q350-449 301-449Q252-449 227.5-420Q203-391 203-340Z",
    "c": "M309 10Q236 10 181-17.5Q126-45 96-94.5Q66-144 66-210V-340Q66-407 96-456Q126-505 181-532.5Q236-560 309-560Q418-560 483-505Q548-450 552-355H406Q403-390 376.5-410Q350-430 309-430Q264-430 240-407Q216-384 216-340V-210Q216-167 240-143.5Q264-120 309-120Q350-120 376.5-139.5Q403-159 406-195H552Q548-100 483-45Q418 10 309 10Z",
}


def _shift(d: str, dx: float) -> str:
    """Move absolute path data (M L H V Q Z) right by dx."""
    out, cmd, i = [], "", 0
    for tok in re.findall(r"[A-Za-z]|-?[\d.]+", d):
        if tok.isalpha():
            cmd, i = tok, 0
            out.append(tok)
            continue
        v = float(tok)
        if cmd == "H" or (cmd != "V" and i % 2 == 0):
            v += dx
        s = _n(v)
        out.append(("" if out[-1].isalpha() or s.startswith("-") else " ") + s)
        i += 1
    return "".join(out)


MARK_SCALE = MARK_EM / 100                     # mark units -> font units
TEXT_X = round(2 * HALF_W * MARK_SCALE + GAP)  # the first letter's origin (whole units keep the paths short)
LOGO_W = TEXT_X + (len(WORD) - 1) * ADVANCE + LAST_INK
_INK_WORD = "".join(_shift(GLYPHS[c], TEXT_X + i * ADVANCE) for i, c in enumerate(WORD) if c != "2")
_TWO = _shift(GLYPHS["2"], TEXT_X + WORD.index("2") * ADVANCE)


def logo(height: int = 30) -> str:
    """The logo for the top bar: mark and wordmark in one SVG, sized by its height. It also carries the page's one
    copy of the ball."""
    top = -CAP_MID - MARK_EM / 2
    return _paint(f'<svg class="art brand-logo" viewBox="0 {_n(top)} {_n(LOGO_W)} {MARK_EM}" '
                  f'width="{_n(height * LOGO_W / MARK_EM)}" height="{height}" aria-hidden="true">'
                  f'{_defs()}<g transform="translate({_n(HALF_W * MARK_SCALE)} {-CAP_MID}) scale({_n(MARK_SCALE)})">'
                  f'{_mark_shapes()}</g>'
                  f'<path class="f-ink" d="{_INK_WORD}"/><path class="f-brand" d="{_TWO}"/></svg>')


def favicon() -> str:
    """SVG favicon as a data URI: the mark on a square canvas, its ball the dot, brackets dark on light browsers and
    light on dark ones."""
    s = HALF_W + 1
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{_n(-s)} {_n(-s)} {_n(2 * s)} {_n(2 * s)}">'
           f'<style>.k{{fill:{INK}}}@media (prefers-color-scheme:dark){{.k{{fill:#eef1f5}}}}</style>'
           f'<defs>{_dot()}</defs><path class="k" d="{BRACKETS}"/>{_ball(which="dot")}</svg>')
    return "data:image/svg+xml," + svg.replace('"', "'").replace("#", "%23")


# ------------------------------------------------------------------ spot illustrations (120 x 120)
def _vector() -> str:
    """Ratings: the ball, with a vector arrow leaving it."""
    return (_ball(42, 60, 34) + '<path class="s-ink" d="M82 60H104" stroke-width="5" stroke-linecap="round"/>'
            '<path class="f-ink s-ink" d="M99 49L113 60L99 71Z" stroke-width="3" stroke-linejoin="round"/>')


def _neural() -> str:
    layers = [[(27, 24), (47, 24), (73, 24), (93, 24)], [(38, 62), (60, 62), (82, 62)], [(49, 98), (71, 98)]]
    edges = "".join(f"M{p[0]} {p[1]}L{q[0]} {q[1]}" for A, B in zip(layers, layers[1:]) for p in A for q in B)
    out = f'<path class="s-ink" d="{edges}" fill="none" stroke-width="2.2" stroke-linecap="round" opacity=".9"/>'
    out += '<path class="s-brand" d="M15 24H105" stroke-width="12" stroke-linecap="round"/>'
    out += "".join(f'<circle class="f-cut" cx="{x}" cy="{y}" r="4"/>' for x, y in layers[0])
    out += "".join(f'<circle class="f-ink s-cut" cx="{x}" cy="{y}" r="6" stroke-width="2.5"/>' for x, y in layers[1])
    out += "".join(f'<circle class="f-blue s-cut" cx="{x}" cy="{y}" r="6.5" stroke-width="2.5"/>' for x, y in layers[2])
    return out


def _arc() -> str:
    p0, p1, p2 = 98, 18, 40                          # quadratic through (0, 98), (.5, 18), (1, 40); x = 12 + 72t
    qa = 2 * (p2 - 2 * p1 + p0)
    qb = p2 - p0 - qa
    pts = [(12 + 72 * t, qa * t * t + qb * t + p0) for t in (k / 2000 * 0.9 for k in range(2001))]
    cum = [0.0]
    for p, q in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
    dots, n = "", 8
    for i in range(n):
        target = cum[-1] * i / (n - 1)
        x, y = pts[min(range(len(cum)), key=lambda j: abs(cum[j] - target))]
        f = i / (n - 1)
        dots += f'<circle class="f-ink" cx="{_r(x)}" cy="{_r(y)}" r="{1.9 + 1.9 * f:.2f}" opacity="{0.45 + 0.55 * f:.2f}"/>'
    return (dots + '<path class="s-ink" d="M112 26V66" stroke-width="5" stroke-linecap="round"/>'
            '<path class="s-ink" d="M72 62L80 92M106 62L98 92M72 62L98 92M106 62L80 92M89 62L76 78M89 62L102 78" '
            'stroke-width="2.6" stroke-linecap="round" fill="none"/>'
            + _ball(89, 42, 13, "dot") +
            '<path class="s-brand" d="M70 62H108" stroke-width="6" stroke-linecap="round"/>')


def _latent() -> str:
    """Team styles: teams scattered across the ball, as points in a style space. They sit clear of the seams."""
    pts = [(46, 31, 4.6), (73, 32, 3.8), (62, 56, 4.6), (91, 59, 4), (33, 77, 4), (56, 86, 4.6), (80, 85, 3.8)]
    return _ball(60, 60, 44) + "".join(f'<circle fill="#fff" cx="{x}" cy="{y}" r="{r}"/>' for x, y, r in pts)


ART = {"vector": _vector, "neural": _neural, "arc": _arc, "latent": _latent}


def art(name: str, cls: str = "spot") -> str:
    return _paint(f'<svg class="art {cls}" viewBox="0 0 120 120" width="40" height="40" aria-hidden="true">{ART[name]()}</svg>')


def templates() -> str:
    """<template> elements holding the mark and the spot art, read by app.js (one source for the SVGs)."""
    return ("".join(f'<template id="art-{k}">{art(k)}</template>' for k in ART)
            + f'<template id="art-mark">{mark("spot")}</template><template id="art-ball">{ball()}</template>'
            + f'<template id="art-dot">{ball("dot")}</template>')


# ------------------------------------------------------------------ raster (share images, PNG icons)
def draw_mark(img, x: float, y: float, height: float, ink: str = INK) -> int:
    """Draw the mark with Pillow, its top-left at (x, y), ``height`` pixels tall (width = height x 2 x HALF_W / 100).
    Drawn at 4x and scaled down. Returns the width."""
    from PIL import Image, ImageDraw
    k = 4 * height / 100
    W, H = math.ceil(2 * HALF_W * k), math.ceil(100 * k)
    tx = lambda p: ((p[0] + HALF_W) * k, (p[1] + 50) * k)  # noqa: E731  grid -> layer pixels
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for cs in (_LEFT, _RIGHT):
        d.polygon([tx(p) for p in _round_points(cs)], fill=ink)
    size = round(2 * BALL_R * k)
    art = Image.open(IMAGES / ("ball.webp" if size > 4 * 48 else "ball-site.webp")).convert("RGBA")
    cx, cy = tx((0, 0))
    layer.alpha_composite(art.resize((size, size), Image.LANCZOS), (round(cx - size / 2), round(cy - size / 2)))
    layer = layer.resize((max(1, round(W / 4)), max(1, round(H / 4))), Image.LANCZOS)
    img.alpha_composite(layer, (round(x), round(y)))
    return layer.width


def draw_logo(img, x: float, y: float, height: float, ink: str = INK, two: str = BRAND) -> float:
    """Draw the whole logo with Pillow: the mark ``height`` pixels tall with its top-left at (x, y), then the wordmark
    in the bundled JetBrains Mono, laid out as in logo(). Returns the logo's width."""
    from PIL import ImageDraw, ImageFont
    draw_mark(img, x, y, height, ink=ink)
    px = height / MARK_EM                                    # pixels per font unit
    font = ImageFont.truetype(str(FONT), EM * px)
    d = ImageDraw.Draw(img)
    base = y + height / 2 + CAP_MID * px
    for i, c in enumerate(WORD):
        d.text((x + (TEXT_X + i * ADVANCE) * px, base), c, font=font, fill=two if c == "2" else ink, anchor="ls")
    return LOGO_W * px


ICONS = {"icon-32.png": 32, "apple-touch-icon.png": 180, "icon-512.png": 512}


def icons(out_dir):
    """icon-32.png and icon-512.png: the mark alone on a transparent background, like the SVG favicon.
    apple-touch-icon.png (180): the mark on the page background, since iOS fills transparent pixels with black."""
    from PIL import Image
    for name, size in ICONS.items():
        solid = name.startswith("apple")
        img = Image.new("RGBA", (size, size), BG if solid else (0, 0, 0, 0))
        w = size * (0.84 if solid else 0.98)
        h = w * 100 / (2 * HALF_W)
        draw_mark(img, (size - w) / 2, (size - h) / 2, h)
        img.save(out_dir / name, optimize=True)
