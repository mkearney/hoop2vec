"""Small copies of the team logos, served from the site (docs/logos/) instead of ESPN's 500-pixel originals.

Pages show logos at 16 to 120 pixels, but ESPN's files are 500 pixels and 40 to 100 KB each. On a ratings page they
were most of what the browser downloaded. Each publish writes three sizes for every logo in the league data, as WebP:
64 pixels for lists and tables (about 2 KB), 160 for the big ones in the old look (class "lg", about 7 KB), and 240 for
the top of a page in the new look (about 11 KB). Each has a version for dark backgrounds, which is ESPN's 500-dark file,
or the usual one when a team has none.

Files: docs/logos/<espn league>/<id>.webp, <id>-lg.webp, and <id>-xl.webp, each with a -dark.webp beside it, named after
ESPN's URL, so the front end maps a logo URL in the data to its small copy (logoSrc in assets/js/colors.js and
assets/next/colors.js). A logo the site doesn't have falls back to ESPN's URL. The originals and the small copies are
kept in data/logos (the Pages workflow caches that folder), so a publish only downloads and resizes logos it hasn't
seen.
"""
from __future__ import annotations

import io
import re
import shutil

from .config import SITE_ROOT
from .share import LOGO_CACHE, _logo_file, fetch_logos

URL = re.compile(r"https://a\.espncdn\.com/i/teamlogos/([a-z]+)/500/([\w-]+)\.png")
SIZES = {"": 64, "-lg": 160, "-xl": 240}
OUT = SITE_ROOT / "logos"
SMALL = LOGO_CACHE / "site"


def dark_url(url: str) -> str:
    return url.replace("/500/", "/500-dark/", 1)


def site_logo(url: str | None) -> str | None:
    """The site path of a logo's small copy ("/logos/ncaa/150.webp"), or None if the site doesn't have it."""
    m = URL.fullmatch(url or "")
    if not m or not (OUT / m[1] / f"{m[2]}.webp").exists():
        return None
    return f"/logos/{m[1]}/{m[2]}.webp"


def urls() -> set[str]:
    """Every ESPN logo URL in the published league data."""
    found = set()
    for f in SITE_ROOT.glob("*/data/*.json"):
        found.update(m[0] for m in URL.finditer(f.read_text(errors="ignore")))
    return found


def _small(src: bytes, size: int) -> bytes:
    from PIL import Image
    im = Image.open(io.BytesIO(src)).convert("RGBA")
    im.thumbnail((size, size), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "WEBP", quality=85, method=4)
    return out.getvalue()


def write() -> int:
    """Write docs/logos/ for the logos in the league data. Returns how many logos the site has."""
    try:
        import PIL  # noqa: F401  (the Pages job installs Pillow; without it, pages keep ESPN's URLs)
    except ImportError:
        return 0
    want = sorted(urls())
    missing = lambda u: _logo_file(u).with_suffix(".none")   # noqa: E731  (a dark version ESPN doesn't have)
    darks = [dark_url(u) for u in want if not missing(dark_url(u)).exists()]
    fetch_logos(want + darks)
    for d in darks:
        if not _logo_file(d).exists():
            missing(d).touch()
    n = 0
    for u in want:
        light = _logo_file(u)
        if not light.exists():
            continue
        dark = _logo_file(dark_url(u))
        lg, name = URL.fullmatch(u).groups()
        for theme, src in (("", light), ("-dark", dark if dark.exists() else light)):
            for suffix, size in SIZES.items():
                fn = f"{name}{suffix}{theme}.webp"
                cached = SMALL / lg / fn
                if not cached.exists() or cached.stat().st_mtime < src.stat().st_mtime:
                    try:
                        data = _small(src.read_bytes(), size)
                    except Exception:   # a broken download: the page falls back to ESPN's URL
                        continue
                    cached.parent.mkdir(parents=True, exist_ok=True)
                    cached.write_bytes(data)
                (OUT / lg).mkdir(parents=True, exist_ok=True)
                shutil.copyfile(cached, OUT / lg / fn)
        n += 1
    return n
