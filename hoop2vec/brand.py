"""The hoop2vec identity: the logo, the bracket mark, and four spot illustrations.

The logo is the bracket mark (a basketball between vector brackets, ⟨●⟩) followed by the wordmark "hoop2vec" set
in JetBrains Mono ExtraBold, with an orange 2. Both halves are SVG paths (the letters are the font's own outlines),
so the logo is identical everywhere, needs no web font, and never shifts while fonts load. The mark also stands alone
(favicon, app icons, loading state, home hero). The spot illustrations sit on the pages they describe: Vector Seam
(ratings), Neural Net (the matchup network), Shot Arc (game forecasts) and Latent Space (team identities).

Inline SVGs carry no colors of their own: classes map to theme tokens in style.css (``.art .f-ink`` etc.), so every
mark follows the light/dark theme. The ball's gradient is defined once per page, inside the logo, and every mark on
the page points at it. The favicon and the PNG icons, which can't read the page's CSS, carry their own colors.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

# Light-theme brand colors. style.css holds the same values as tokens (--text, --brand, --ball-hi, --ball-lo) along
# with their dark-theme versions; these are for the favicon, icons and share images, which can't read it.
INK, BG, BRAND, BALL_HI, BALL_LO = "#0b0b0b", "#f6f6f4", "#f26a1b", "#ff8a22", "#e8480a"
FONT = Path(__file__).resolve().parent / "fonts" / "JetBrainsMono-ExtraBold.ttf"    # the wordmark, for share images

# Default (light theme) colors written onto each shape, so the art renders correctly even before or without
# style.css. The theme classes in style.css override these attributes.
DEFAULTS = {"f-ink": ("fill", INK), "s-ink": ("stroke", INK), "f-ball": ("fill", BRAND), "s-ball": ("stroke", BRAND),
            "f-brand": ("fill", BRAND), "f-cut": ("fill", BG), "s-cut": ("stroke", BG),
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
# Drawn on a grid 100 units tall, centred on (0, 0). Each bracket is a solid chevron with flat, level ends. Its arms
# run 0.732 across for every unit down and are 18.6 units thick measured across. Corners are rounded by how much they
# turn: the outer corners of the ends generously, the outer point a little, the inner corners barely.
SLOPE, ARM = 0.732, 18.6
OUTER = 87.7                                   # centre to the outer point, before rounding
RADII = (5.0, 0.8, 1.2, 0.8, 5.0, 2.0)          # end (outer, inner), inner point, end (inner, outer), outer point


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

# The ball. Its seams are cut in the background color and run a little past the edge, so every cut is clean. The
# vertical seam is straight. The horizontal seam is the top of a wide, flat ellipse, so it rises toward the middle.
# The side seams are the inner halves of two tall ellipses, bending hardest near the edge.
BALL_R, SEAM_W = 42.8, 4.4
_HSEAM = (8.2, 46.0, 13.5, 44.5)               # ellipse centre y, semi-axes; drawn from x = -44.5 to 44.5
_SSEAM = (32.0, 16.4, 26.3, math.radians(104))  # ellipse centres (±32, 0), semi-axes; drawn ±104° round the inside


def _seams():
    """The seams as SVG path data and as point lists (for Pillow)."""
    r = BALL_R
    cy, a, b, x = _HSEAM
    t = math.acos(x / a)
    y = cy - b * math.sin(t)
    sc, sa, sb, th = _SSEAM
    sx, sy = sc - sa * math.cos(th), sb * math.sin(th)
    d = (f"M0 {_n(-r - 1.6)}V{_n(r + 1.6)}"
         f"M{_xy((-x, y))}A{_n(a)} {_n(b)} 0 0 1 {_xy((x, y))}"
         f"M{_xy((-sx, -sy))}A{_n(sa)} {_n(sb)} 0 1 1 {_xy((-sx, sy))}"
         f"M{_xy((sx, -sy))}A{_n(sa)} {_n(sb)} 0 1 0 {_xy((sx, sy))}")
    n = 64
    arc = [math.pi - t - (math.pi - 2 * t) * k / n for k in range(n + 1)]       # left to right, over the top
    lines = [[(0, -r - 1.6), (0, r + 1.6)], [(a * math.cos(u), cy - b * math.sin(u)) for u in arc]]
    for s in (-1, 1):
        lines.append([(s * (sc - sa * math.cos(-th + 2 * th * k / n)), sb * math.sin(-th + 2 * th * k / n))
                      for k in range(n + 1)])
    return d, lines


SEAMS, _SEAM_LINES = _seams()
BALL_GRADIENT = ('<linearGradient id="h2v-ball" x1="0" y1="0" x2="0" y2="1">'
                 f'<stop class="ball-hi" offset="0" stop-color="{BALL_HI}"/>'
                 f'<stop class="ball-lo" offset="1" stop-color="{BALL_LO}"/></linearGradient>')


def _mark_shapes() -> str:
    return (f'<path class="f-ink" d="{BRACKETS}"/>'
            f'<circle class="f-orb" r="{_n(BALL_R)}" fill="url(#h2v-ball) {BRAND}"/>'
            f'<path class="s-cut" d="{SEAMS}" fill="none" stroke-width="{_n(SEAM_W)}"/>')


def mark(cls: str = "brand-mark") -> str:
    """The bracket mark alone, for inline use. Its ball uses the gradient defined in the page's logo."""
    return _paint(f'<svg class="art {cls}" viewBox="{MARK_VIEWBOX}" width="{_n(0.24 * 2 * HALF_W)}" height="24" '
                  f'aria-hidden="true">{_mark_shapes()}</svg>')


# ------------------------------------------------------------------ the logo: ⟨●⟩ hoop2vec
# Laid out in font units (1,000 to the em). The mark is 1.13 em tall and centred on the cap height (730), 0.24 em
# before the first letter. Letters advance 0.6 em less 0.028 em of tracking.
WORD = "hoop2vec"
EM, MARK_EM, CAP_MID, GAP, ADVANCE, LAST_INK = 1000, 1130, 365, 240, 572, 552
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


def logo(height: int = 26) -> str:
    """The logo for the top bar: mark and wordmark in one SVG, sized by its height. It also carries the page's one
    copy of the ball gradient."""
    top = -CAP_MID - MARK_EM / 2
    return _paint(f'<svg class="art brand-logo" viewBox="0 {_n(top)} {_n(LOGO_W)} {MARK_EM}" '
                  f'width="{_n(height * LOGO_W / MARK_EM)}" height="{height}" aria-hidden="true">'
                  f'<defs>{BALL_GRADIENT}</defs>'
                  f'<g transform="translate({_n(HALF_W * MARK_SCALE)} {-CAP_MID}) scale({_n(MARK_SCALE)})">'
                  f'{_mark_shapes()}</g>'
                  f'<path class="f-ink" d="{_INK_WORD}"/><path class="f-brand" d="{_TWO}"/></svg>')


def favicon() -> str:
    """SVG favicon as a data URI: the mark on a square canvas, seams cut out with a mask so any tab color shows
    through, brackets dark on light browsers and light on dark ones."""
    s = HALF_W + 1
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='{_n(-s)} {_n(-s)} {_n(2 * s)} {_n(2 * s)}'>"
           f"<style>.k{{fill:{INK}}}@media (prefers-color-scheme:dark){{.k{{fill:#f0efec}}}}</style>"
           f"<defs><linearGradient id='g' x1='0' y1='0' x2='0' y2='1'><stop stop-color='{BALL_HI}'/>"
           f"<stop offset='1' stop-color='{BALL_LO}'/></linearGradient>"
           f"<mask id='m'><circle r='{_n(BALL_R)}' fill='#fff'/>"
           f"<path d='{SEAMS}' stroke='#000' stroke-width='{_n(SEAM_W + 1)}' fill='none'/></mask></defs>"
           f"<path class='k' d='{BRACKETS}'/><circle r='{_n(BALL_R)}' fill='url(#g)' mask='url(#m)'/></svg>")
    return "data:image/svg+xml," + svg.replace("#", "%23")


# ------------------------------------------------------------------ spot illustrations (120 x 120)
def _vector() -> str:
    a = math.radians(45)
    x0, y0 = 54 - 40 * math.sin(a), 60 - 40 * math.cos(a)
    x1 = 108 - x0
    return (f'<circle class="f-ball" cx="54" cy="60" r="40"/>'
            f'<path class="s-ink" d="M54 20V100M{_r(x0)} {_r(y0)}Q46 60 {_r(x0)} {_r(120 - y0)}M{_r(x1)} {_r(y0)}Q62 60 {_r(x1)} {_r(120 - y0)}" '
            f'fill="none" stroke-width="5"/>'
            f'<path class="s-ink" d="M14 60H104" stroke-width="5" stroke-linecap="round"/>'
            f'<path class="f-ink s-ink" d="M99 49L113 60L99 71Z" stroke-width="3" stroke-linejoin="round"/>')


def _neural() -> str:
    layers = [[(27, 24), (47, 24), (73, 24), (93, 24)], [(38, 62), (60, 62), (82, 62)], [(49, 98), (71, 98)]]
    edges = "".join(f"M{p[0]} {p[1]}L{q[0]} {q[1]}" for A, B in zip(layers, layers[1:]) for p in A for q in B)
    out = f'<path class="s-ink" d="{edges}" fill="none" stroke-width="2.2" stroke-linecap="round" opacity=".9"/>'
    out += '<path class="s-ball" d="M15 24H105" stroke-width="12" stroke-linecap="round"/>'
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
            '<circle class="f-ball" cx="89" cy="44" r="11"/>'
            '<path class="s-cut" d="M78 44H100M89 33V55" stroke-width="2"/>'
            '<path class="s-ball" d="M70 62H108" stroke-width="6" stroke-linecap="round"/>')


def _latent() -> str:
    a = math.radians(48)
    ex, ey = 60 - 40 * math.sin(a), 60 - 40 * math.cos(a)
    ex2 = 120 - ex
    nodes = [(60, 20), (60, 100), (20, 60), (100, 60)] + [(60 + sx * 40 * math.sin(a), 60 + sy * 40 * math.cos(a))
                                                          for sx in (-1, 1) for sy in (-1, 1)]
    pts = [(44, 44, 3.2), (78, 40, 2.4), (80, 79, 3.2), (41, 82, 2.4), (70, 50, 2.2), (49, 70, 2.2)]
    return (f'<circle class="f-soft s-ink" cx="60" cy="60" r="40" stroke-width="2.5"/>'
            f'<path class="s-ink" d="M20 60H100M60 20V100M{_r(ex)} {_r(ey)}Q50 60 {_r(ex)} {_r(120 - ey)}'
            f'M{_r(ex2)} {_r(ey)}Q70 60 {_r(ex2)} {_r(120 - ey)}" fill="none" stroke-width="2.5"/>'
            + "".join(f'<circle class="f-blue" cx="{x}" cy="{y}" r="{r}"/>' for x, y, r in pts)
            + "".join(f'<circle class="f-ink s-cut" cx="{_r(x)}" cy="{_r(y)}" r="5" stroke-width="2.5"/>' for x, y in nodes)
            + '<circle class="f-ball s-cut" cx="60" cy="60" r="8" stroke-width="2.5"/>')


ART = {"vector": _vector, "neural": _neural, "arc": _arc, "latent": _latent}


def art(name: str, cls: str = "spot") -> str:
    return _paint(f'<svg class="art {cls}" viewBox="0 0 120 120" width="40" height="40" aria-hidden="true">{ART[name]()}</svg>')


def templates() -> str:
    """<template> elements holding the mark and the spot art, read by app.js (one source for the SVGs)."""
    return "".join(f'<template id="art-{k}">{art(k)}</template>' for k in ART) + f'<template id="art-mark">{mark("spot")}</template>'


# ------------------------------------------------------------------ raster (share images, PNG icons)
def _gradient(size, y0: float, y1: float, hi: str, lo: str):
    """An RGBA image the size of the layer, fading from hi at y0 to lo at y1 (like the SVG's linearGradient)."""
    from PIL import Image
    col = Image.new("L", (1, size[1]))
    col.putdata([max(0, min(255, round(255 * (y + 0.5 - y0) / (y1 - y0)))) for y in range(size[1])])
    return Image.composite(Image.new("RGBA", size, lo), Image.new("RGBA", size, hi), col.resize(size))


def draw_mark(img, x: float, y: float, height: float, ink: str = INK, hi: str = BALL_HI, lo: str = BALL_LO,
              cut: str | None = None) -> int:
    """Draw the mark with Pillow, its top-left at (x, y), ``height`` pixels tall (width = height x 2 x HALF_W / 100).
    Drawn at 4x and scaled down. ``cut`` is the seam color (default: transparent cutouts). Returns the width."""
    from PIL import Image, ImageChops, ImageDraw
    k = 4 * height / 100
    W, H = math.ceil(2 * HALF_W * k), math.ceil(100 * k)
    tx = lambda p: ((p[0] + HALF_W) * k, (p[1] + 50) * k)  # noqa: E731  grid -> layer pixels
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for cs in (_LEFT, _RIGHT):
        d.polygon([tx(p) for p in _round_points(cs)], fill=ink)
    cx, cy = tx((0, 0))
    r = BALL_R * k
    ball = Image.new("L", (W, H), 0)
    ImageDraw.Draw(ball).ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
    seams = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(seams)
    for line in _SEAM_LINES:
        sd.line([tx(p) for p in line], fill=255, width=round(SEAM_W * k), joint="curve")
    layer.paste(_gradient((W, H), cy - r, cy + r, hi, lo), (0, 0), ImageChops.subtract(ball, seams))
    if cut:
        layer.paste(Image.new("RGBA", (W, H), cut), (0, 0), ImageChops.multiply(ball, seams))
    layer = layer.resize((max(1, round(W / 4)), max(1, round(H / 4))), Image.LANCZOS)
    img.alpha_composite(layer, (round(x), round(y)))
    return layer.width


def draw_logo(img, x: float, y: float, height: float, ink: str = INK, two: str = BRAND,
              cut: str | None = None) -> float:
    """Draw the whole logo with Pillow: the mark ``height`` pixels tall with its top-left at (x, y), then the wordmark
    in the bundled JetBrains Mono, laid out as in logo(). Returns the logo's width."""
    from PIL import ImageDraw, ImageFont
    draw_mark(img, x, y, height, ink=ink, cut=cut)
    px = height / MARK_EM                                    # pixels per font unit
    font = ImageFont.truetype(str(FONT), EM * px)
    d = ImageDraw.Draw(img)
    base = y + height / 2 + CAP_MID * px
    for i, c in enumerate(WORD):
        d.text((x + (TEXT_X + i * ADVANCE) * px, base), c, font=font, fill=two if c == "2" else ink, anchor="ls")
    return LOGO_W * px


ICONS = {"icon-32.png": 32, "apple-touch-icon.png": 180, "icon-512.png": 512}


def icons(out_dir):
    """icon-32.png and icon-512.png: the mark alone on a transparent background, seams cut out, like the SVG favicon.
    apple-touch-icon.png (180): the mark on the page background, since iOS fills transparent pixels with black."""
    from PIL import Image
    for name, size in ICONS.items():
        solid = name.startswith("apple")
        img = Image.new("RGBA", (size, size), BG if solid else (0, 0, 0, 0))
        w = size * (0.76 if solid else 0.96)
        h = w * 100 / (2 * HALF_W)
        draw_mark(img, (size - w) / 2, (size - h) / 2, h, cut=BG if solid else None)
        img.save(out_dir / name, optimize=True)
